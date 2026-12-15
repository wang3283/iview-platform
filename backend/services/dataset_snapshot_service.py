"""At dataset creation, labels are frozen into a snapshot (COCO JSON + image list + per-image MD5); training export and evaluation both read the snapshot.

Included objects: included=1, not rejected, polygon with >=3 points, and source in {manual, corrected} or review_status = accepted.
If one image has several source tasks, only one task's objects are used: if source tasks are given, the first one with objects in the given order; 
otherwise the task with the most manual objects (ties go to the smaller task_id), so the same structure is not included twice from two tasks.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject
from models.mysql.annotation import Dataset, DatasetImage
from models.mysql.image import Image
from utils.image_io import absolute_media_path, ensure_dir

HUMAN_SOURCES = ("manual", "corrected")
LABEL_RULE = "manual annotation/manual correction (source=manual/corrected) or approved (review_status=accepted), not rejected and included in statistics"
SNAPSHOT_NAME = "labels_snapshot.json"
_CHUNK = 800


def human_object_filter():
    """Object conditions usable as training/evaluation reference annotations"""
    return and_(
        DetectedObject.included.is_(True),
        or_(DetectedObject.review_status.is_(None), DetectedObject.review_status != "rejected"),
        DetectedObject.polygon.isnot(None),
        func.json_length(DetectedObject.polygon) >= 3,
        or_(DetectedObject.source.in_(HUMAN_SOURCES), DetectedObject.review_status == "accepted"),
    )


def _is_human(obj: DetectedObject) -> bool:
    """Re-check on the Python side (fallback when SQLite etc. lacks json_length)"""
    if obj.included is False or obj.review_status == "rejected":
        return False
    if not obj.polygon or len(obj.polygon) < 3:
        return False
    return obj.source in HUMAN_SOURCES or obj.review_status == "accepted"


def select_image_objects(db: Session, image_ids: Sequence[str],
                         source_task_ids: Optional[Sequence[str]] = None
                         ) -> Dict[str, Tuple[str, List[DetectedObject]]]:
    """Select the manual objects of one source task per image

    Args:
        db: Session
        image_ids: image IDs
        source_task_ids: source tasks (by priority); if empty, automatically use the task with the most manual objects

    Returns:
        {image_id: (task_id, [DetectedObject])}; images without manual objects are omitted
    """
    ids = sorted({str(i).strip() for i in image_ids if str(i).strip()})
    sources = [str(t).strip() for t in (source_task_ids or []) if str(t).strip()]
    by_img: Dict[str, Dict[str, List[DetectedObject]]] = {}
    for k in range(0, len(ids), _CHUNK):
        q = db.query(DetectedObject).filter(
            DetectedObject.image_id.in_(ids[k:k + _CHUNK]),
            DetectedObject.included.is_(True),
            or_(DetectedObject.source.in_(HUMAN_SOURCES), DetectedObject.review_status == "accepted"),
        )
        if sources:
            q = q.filter(DetectedObject.task_id.in_(sources))
        for obj in q.all():
            if _is_human(obj):
                by_img.setdefault(obj.image_id, {}).setdefault(obj.task_id or "", []).append(obj)
    out: Dict[str, Tuple[str, List[DetectedObject]]] = {}
    for iid, tasks in by_img.items():
        if sources:
            tid = next((t for t in sources if tasks.get(t)), None)
        else:
            tid = sorted(tasks, key=lambda t: (-len(tasks[t]), t))[0]
        if tid is not None:
            out[iid] = (tid, sorted(tasks[tid], key=lambda o: o.object_id))
    return out


def split_image_ids(db: Session, image_ids: Sequence[str], split: Dict[str, float],
                    seed: int, split_by: str = "image") -> Dict[str, List[str]]:
    """Fixed-seed train/val/test split; with split_by=replicate, images of the same biological replicate go to the same split together

    Args:
        db: Session
        image_ids: image IDs
        split: {train, val, test} ratios
        seed: random seed
        split_by: image / replicate
    """
    ids = sorted({str(i).strip() for i in image_ids if str(i).strip()})
    rng = random.Random(int(seed))
    n = len(ids)
    n_train = int(n * float(split.get("train", 0.8)))
    n_val = int(n * float(split.get("val", 0.1)))
    if split_by == "replicate":
        rep: Dict[str, str] = {}
        for k in range(0, n, _CHUNK):
            for iid, rid in db.query(Image.image_id, Image.replicate_id).filter(
                    Image.image_id.in_(ids[k:k + _CHUNK])).all():
                rep[iid] = (rid or "").strip()
        groups: Dict[str, List[str]] = {}
        for iid in ids:
            key = f"R:{rep[iid]}" if rep.get(iid) else f"I:{iid}"
            groups.setdefault(key, []).append(iid)
        keys = sorted(groups)
        rng.shuffle(keys)
        out = {"train": [], "val": [], "test": []}
        target = {"train": n_train, "val": n_val, "test": n - n_train - n_val}
        # With >=3 groups, first give test and val one smallest group each (when the target count is >0), so evaluation and validation sets are not empty
        if len(keys) >= 3:
            for name in ("test", "val"):
                if target[name] > 0:
                    smallest = min(keys, key=lambda k: len(groups[k]))
                    keys.remove(smallest)
                    out[name].extend(groups[smallest])
        # Put each remaining group into the split with the largest "target - assigned" gap (ties: train -> val -> test)
        for key in keys:
            name = max(("train", "val", "test"),
                       key=lambda k: (target[k] - len(out[k]), -("train", "val", "test").index(k)))
            out[name].extend(groups[key])
        return out
    rng.shuffle(ids)
    return {"train": ids[:n_train], "val": ids[n_train:n_train + n_val],
            "test": ids[n_train + n_val:]}


def file_md5(abs_path: str) -> Optional[str]:
    """File MD5; returns None if the file does not exist"""
    if not os.path.isfile(abs_path):
        return None
    h = hashlib.md5()
    with open(abs_path, "rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _bbox(poly: List[List[float]]) -> List[float]:
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def build_snapshot(db: Session, ds: Dataset, rows: Sequence[DatasetImage],
                   picked: Dict[str, Tuple[str, List[DetectedObject]]],
                   note: Optional[str] = None) -> Dict[str, Any]:
    """Build a COCO-style snapshot (images sorted by image_id, objects by object_id, classes by name)

    Args:
        db: Session
        ds: Dataset
        rows: DatasetImage rows
        picked: result of select_image_objects
        note: extra note (e.g. "rebuilt after training")
    """
    rows = sorted(rows, key=lambda r: r.image_id)
    img_map = {
        im.image_id: im for im in db.query(Image).filter(
            Image.image_id.in_([r.image_id for r in rows])).all()
    } if rows else {}
    names = sorted({(o.class_name or "").strip() or "object"
                    for _tid, objs in picked.values() for o in objs})
    cat_id = {n: i + 1 for i, n in enumerate(names)}
    images, annotations = [], []
    ann_id = 0
    for idx, row in enumerate(rows, start=1):
        im = img_map.get(row.image_id)
        if not im:
            continue
        abs_path = absolute_media_path(im.file_path) if im.file_path else ""
        tid, objs = picked.get(row.image_id, (None, []))
        images.append({
            "id": idx,
            "image_id": row.image_id,
            "file_name": im.file_path,
            "width": im.width,
            "height": im.height,
            "md5": file_md5(abs_path) if abs_path else None,
            "split": row.split_type,
            "class_name": row.class_name,
            "replicate_id": im.replicate_id,
            "source_task_id": tid,
        })
        for o in objs:
            ann_id += 1
            name = (o.class_name or "").strip() or "object"
            poly = [[float(p[0]), float(p[1])] for p in o.polygon]
            annotations.append({
                "id": ann_id,
                "image_id": idx,
                "category_id": cat_id[name],
                "class_name": name,
                "segmentation": [[v for p in poly for v in p]],
                "holes": o.holes or [],
                "bbox": _bbox(poly),
                "area": float(o.area_pixel or 0.0),
                "iscrowd": 0,
                "object_id": o.object_id,
                "task_id": o.task_id,
                "source": o.source,
                "origin_model_id": o.origin_model_id,
                "review_status": o.review_status,
            })
    return {
        "info": {
            "dataset_id": ds.dataset_id,
            "label_rule": ds.label_rule or LABEL_RULE,
            "source_task_ids": ds.source_task_ids or [],
            "split_seed": ds.split_seed,
            "split_by": ds.split_by,
            "note": note,
        },
        "images": images,
        "annotations": annotations,
        "categories": [{"id": cat_id[n], "name": n} for n in names],
    }


def snapshot_content_md5(snap: Dict[str, Any]) -> str:
    """Label content MD5: covers only the image list (with split and image MD5), objects and classes; excludes dataset ID / note

    Two datasets built from the same images, source tasks and seed have the same content MD5; the snapshot file MD5 differs because dataset_id differs.

    Args:
        snap: result of build_snapshot
    """
    images = [{k: v for k, v in im.items() if k != "id"} for im in snap.get("images") or []]
    content = {
        "images": images,
        "annotations": [{k: v for k, v in a.items() if k != "id"} for a in snap.get("annotations") or []],
        "categories": snap.get("categories") or [],
    }
    body = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.md5(body.encode("utf-8")).hexdigest()


def split_warnings(train_count: int, val_count: int, test_count: int) -> List[str]:
    """Hint for empty splits (an empty test set prevents model evaluation)"""
    out = []
    if not test_count:
        out.append("Test set is empty: model evaluation needs a test set; add images, adjust the split ratio, or switch to splitting by image")
    if not val_count:
        out.append("Validation set is empty: no independent validation set during training")
    if not train_count:
        out.append("Training set is empty")
    return out


def write_snapshot(db: Session, ds: Dataset, note: Optional[str] = None) -> Dict[str, Any]:
    """Generate and write a snapshot from the current database and backfill ds.snapshot_* (no commit)"""
    rows = db.query(DatasetImage).filter(DatasetImage.dataset_id == ds.dataset_id).all()
    picked = select_image_objects(db, [r.image_id for r in rows], ds.source_task_ids)
    snap = build_snapshot(db, ds, rows, picked, note=note)
    snap["info"]["content_md5"] = snapshot_content_md5(snap)
    rel = os.path.join("datasets", ds.dataset_id, SNAPSHOT_NAME)
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    body = json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    with open(abs_path, "w", encoding="utf-8") as fp:
        fp.write(body)
    ds.snapshot_path = rel
    ds.snapshot_md5 = hashlib.md5(body.encode("utf-8")).hexdigest()
    ds.content_md5 = snap["info"]["content_md5"]
    ds.object_count = len(snap["annotations"])
    ds.snapshot_at = datetime.now()
    if not ds.label_rule:
        ds.label_rule = LABEL_RULE
    return snap


def load_snapshot(db: Session, ds: Dataset) -> Dict[str, Any]:
    """Read the snapshot; for legacy datasets without one, rebuild from the current database (noted in info.note) and verify MD5"""
    if not ds.snapshot_path or not os.path.isfile(absolute_media_path(ds.snapshot_path)):
        snap = write_snapshot(db, ds, note="The dataset had no snapshot when it was created; this snapshot was rebuilt afterwards")
        db.commit()
        return snap
    with open(absolute_media_path(ds.snapshot_path), encoding="utf-8") as fp:
        body = fp.read()
    if ds.snapshot_md5 and hashlib.md5(body.encode("utf-8")).hexdigest() != ds.snapshot_md5:
        raise ValueError(f"Dataset {ds.dataset_id} label snapshot MD5 mismatch; the file may have been modified")
    return json.loads(body)


class SnapshotObject:
    """Snapshot object (for export/evaluation; fields named as in DetectedObject)"""

    def __init__(self, ann: Dict[str, Any]):
        seg = (ann.get("segmentation") or [[]])[0]
        self.polygon = [[seg[i], seg[i + 1]] for i in range(0, len(seg) - 1, 2)]
        self.holes = ann.get("holes") or []
        self.class_name = ann.get("class_name")
        self.object_id = ann.get("object_id")
        self.task_id = ann.get("task_id")


def snapshot_images(snap: Dict[str, Any], splits: Optional[Sequence[str]] = None
                    ) -> List[Tuple[Dict[str, Any], List[SnapshotObject]]]:
    """Snapshot -> [(image entry, object list)] in snapshot order; splits restricts the splits"""
    anns: Dict[int, List[SnapshotObject]] = {}
    for ann in snap.get("annotations") or []:
        anns.setdefault(ann["image_id"], []).append(SnapshotObject(ann))
    out = []
    for im in snap.get("images") or []:
        if splits and im.get("split") not in splits:
            continue
        out.append((im, anns.get(im["id"], [])))
    return out


def verify_image_md5(entry: Dict[str, Any]) -> str:
    """Check that the image MD5 in the snapshot matches the current file; returns the absolute path

    Args:
        entry: snapshot image entry
    """
    abs_path = absolute_media_path(entry["file_name"])
    want = entry.get("md5")
    if want and os.path.isfile(abs_path) and file_md5(abs_path) != want:
        raise ValueError(f"Image {entry['image_id']} file does not match the snapshot MD5")
    return abs_path
