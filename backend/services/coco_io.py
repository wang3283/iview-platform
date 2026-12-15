#
# Design notes:
#   - Only single-level instance / detection style COCO is supported (the most common training format)
#   - polygon uses segmentation: [[x1,y1,x2,y2,...]], bbox: [x,y,w,h]
#   - Import does not depend on the file extension of image.file_name; images are matched by the image_id field;
#     if file_name in COCO images looks like IMG-xxxx.png, the extension is dropped to get the image_id
#   - Import only overwrites the manual/corrected/ai_prelabel objects that the current importer (reviewer) already has on that image in this task,
#     consistent with xanylabeling_service.import_task_results, so other people's collaborative work is not destroyed
import json
import io
import os
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

import config
from models.mysql.analysis import DetectedObject
from models.mysql.annotation import AnnotationTask
from models.mysql.image import Image
from services import annotation_service
from utils.class_name_util import sanitize_class_code
from utils.errors import BizError, ERR_ANNOTATION_INVALID
from utils.image_io import absolute_media_path
from utils.log_util import get_logger


logger = get_logger("coco_io")


# =====================================================================
# Export: DetectedObject -> COCO JSON
# =====================================================================


def _polygon_bbox(polygon: List[List[float]]) -> List[float]:
    """Infer [x,y,w,h] from polygon points"""
    if not polygon:
        return [0.0, 0.0, 0.0, 0.0]
    xs = [float(p[0]) for p in polygon]
    ys = [float(p[1]) for p in polygon]
    x = min(xs)
    y = min(ys)
    w = max(xs) - x
    h = max(ys) - y
    return [round(x, 2), round(y, 2), round(w, 2), round(h, 2)]


def _polygon_area(polygon: List[List[float]]) -> float:
    """Shoelace formula for polygon area (pixels^2, absolute value)"""
    if not polygon or len(polygon) < 3:
        return 0.0
    n = len(polygon)
    s = 0.0
    for i in range(n):
        x1, y1 = float(polygon[i][0]), float(polygon[i][1])
        x2, y2 = float(polygon[(i + 1) % n][0]), float(polygon[(i + 1) % n][1])
        s += x1 * y2 - x2 * y1
    return abs(s) * 0.5


def _polygon_to_segmentation(polygon: List[List[float]]) -> List[List[float]]:
    """polygon -> flat COCO segmentation list"""
    flat: List[float] = []
    for p in polygon or []:
        flat.append(float(p[0]))
        flat.append(float(p[1]))
    return [flat] if flat else []


def build_coco_payload(db: Session,
                       image_ids: List[str],
                       *,
                       task_id: Optional[str] = None,
                       only_included: bool = True,
                       reviewer_required: bool = False
                       ) -> Dict[str, Any]:
    """Assemble the COCO data structure from image_ids

    Args:
        db: Session
        image_ids: list of image IDs to export
        task_id: restrict to an annotation task (None exports all task / AI detection objects of the image)
        only_included: export only objects with included=True
        reviewer_required: when True, export only objects with review_status='accepted'

    Returns:
        standard COCO dict
    """
    if not image_ids:
        return {
            "info": _coco_info(),
            "licenses": [],
            "images": [],
            "annotations": [],
            "categories": [],
        }

    images_rows = (db.query(Image)
                   .filter(Image.image_id.in_(image_ids))
                   .all())
    image_map = {img.image_id: img for img in images_rows}

    q = db.query(DetectedObject).filter(DetectedObject.image_id.in_(image_ids))
    if task_id:
        q = q.filter(DetectedObject.task_id == task_id)
    if only_included:
        q = q.filter(DetectedObject.included.is_(True))
        q = q.filter(DetectedObject.review_status != "rejected")
    if reviewer_required:
        q = q.filter(DetectedObject.review_status == "accepted")
    objs = q.all()

    # Collect categories (stable order: by first appearance)
    cat_id_map: Dict[str, int] = {}
    categories: List[Dict[str, Any]] = []
    for o in objs:
        cls = sanitize_class_code(o.class_name) or "unknown"
        if cls not in cat_id_map:
            cid = len(cat_id_map) + 1
            cat_id_map[cls] = cid
            categories.append({"id": cid, "name": cls, "supercategory": ""})

    coco_images: List[Dict[str, Any]] = []
    image_id_to_int: Dict[str, int] = {}
    for idx, image_id in enumerate(image_ids, start=1):
        img = image_map.get(image_id)
        if not img:
            continue
        image_id_to_int[image_id] = idx
        # file_name uses image_id + extension, to align with our images/ directory
        ext = ""
        if img.file_path:
            ext = os.path.splitext(img.file_path)[1]
        coco_images.append({
            "id": idx,
            "file_name": f"{image_id}{ext}",
            "width": int(img.width) if img.width else 0,
            "height": int(img.height) if img.height else 0,
            "emview_image_id": image_id,
        })

    annotations: List[Dict[str, Any]] = []
    ann_seq = 0
    for o in objs:
        if o.image_id not in image_id_to_int:
            continue
        polygon = o.polygon or []
        bbox = o.bbox
        if isinstance(bbox, list) and len(bbox) >= 4:
            bbox = [float(bbox[0]), float(bbox[1]),
                    float(bbox[2]), float(bbox[3])]
        elif polygon:
            bbox = _polygon_bbox(polygon)
        else:
            continue
        seg = _polygon_to_segmentation(polygon) if polygon and len(polygon) >= 3 else []
        cls = sanitize_class_code(o.class_name) or "unknown"
        ann_seq += 1
        annotations.append({
            "id": ann_seq,
            "image_id": image_id_to_int[o.image_id],
            "category_id": cat_id_map[cls],
            "bbox": bbox,
            "area": round(_polygon_area(polygon), 2) if polygon else round(bbox[2] * bbox[3], 2),
            "iscrowd": 0,
            "segmentation": seg,
            "emview_object_id": o.object_id,
            "emview_source": o.source,
            "emview_review_status": o.review_status,
        })

    return {
        "info": _coco_info(extra={"task_id": task_id} if task_id else None),
        "licenses": [],
        "images": coco_images,
        "annotations": annotations,
        "categories": categories,
    }


def _coco_info(extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    info = {
        "description": "iView annotation export (COCO Instance Segmentation)",
        "version": "1.0",
        "year": datetime.now().year,
        "date_created": datetime.now().isoformat(timespec="seconds"),
        "contributor": "iView",
    }
    if extra:
        info.update(extra)
    return info


def export_task_to_coco(db: Session, task_id: str) -> Dict[str, Any]:
    """Export one annotation task as COCO

    Returns:
        COCO dict
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_ANNOTATION_INVALID, "Task does not exist", http_status=404)
    return build_coco_payload(
        db, list(task.image_ids_json or []), task_id=task_id, only_included=True,
    )


# =====================================================================
# Import: COCO JSON -> DetectedObject
# =====================================================================


def _coco_seg_to_polygon(seg: Any) -> List[List[float]]:
    """COCO segmentation -> polygon[[x,y]]; only the first polygon ring is taken"""
    if not seg:
        return []
    if isinstance(seg, dict):
        # RLE form is not accepted by iView (the information is compressed and not suitable for manual re-editing)
        return []
    if isinstance(seg, list) and seg:
        ring = seg[0] if isinstance(seg[0], list) else seg
        if isinstance(ring, list) and len(ring) >= 6 and len(ring) % 2 == 0:
            pts: List[List[float]] = []
            for i in range(0, len(ring), 2):
                pts.append([float(ring[i]), float(ring[i + 1])])
            return pts
    return []


def _coco_image_to_emview_image_id(rec: Dict[str, Any]) -> Optional[str]:
    """COCO image record -> iView image_id

    Supported:
      - explicit emview_image_id field (an extension field written on export)
      - file_name without extension (IMG-xxx.png -> IMG-xxx)
    """
    if not rec:
        return None
    eid = rec.get("emview_image_id")
    if eid:
        return str(eid).strip()
    fn = rec.get("file_name")
    if fn:
        base = os.path.basename(str(fn))
        return os.path.splitext(base)[0]
    return None


def parse_coco_payload(payload: Any) -> Dict[str, Any]:
    """Normalize any COCO json/dict into a unified intermediate structure

    Returns:
        {
          "by_image": { image_id: {shapes: [{class_name, polygon, bbox}, ...]} },
          "categories": [class_name, ...],
          "stats": {images, annotations, skipped_rle, skipped_no_image}
        }
    """
    if isinstance(payload, (bytes, bytearray)):
        payload = json.loads(payload.decode("utf-8"))
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict):
        raise BizError(ERR_ANNOTATION_INVALID, "The COCO file must be a JSON object")

    images_arr = payload.get("images") or []
    cats_arr = payload.get("categories") or []
    anns_arr = payload.get("annotations") or []

    img_int_to_eid: Dict[int, str] = {}
    img_int_to_size: Dict[int, Tuple[int, int]] = {}
    for rec in images_arr:
        eid = _coco_image_to_emview_image_id(rec)
        if not eid:
            continue
        try:
            cid = int(rec.get("id"))
        except (TypeError, ValueError):
            continue
        img_int_to_eid[cid] = eid
        img_int_to_size[cid] = (int(rec.get("width") or 0), int(rec.get("height") or 0))

    cat_id_to_name: Dict[int, str] = {}
    for c in cats_arr:
        try:
            cid = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        name = sanitize_class_code(c.get("name")) or f"class_{cid}"
        cat_id_to_name[cid] = name

    by_image: Dict[str, Dict[str, Any]] = {}
    skipped_rle = 0
    skipped_no_image = 0
    for a in anns_arr:
        try:
            img_int = int(a.get("image_id"))
        except (TypeError, ValueError):
            continue
        eid = img_int_to_eid.get(img_int)
        if not eid:
            skipped_no_image += 1
            continue
        cat_id = a.get("category_id")
        try:
            cat_id = int(cat_id)
        except (TypeError, ValueError):
            cat_id = -1
        class_name = cat_id_to_name.get(cat_id) or "unknown"

        seg = a.get("segmentation")
        polygon = _coco_seg_to_polygon(seg)
        if not polygon and isinstance(seg, dict):
            skipped_rle += 1
            continue
        bbox = a.get("bbox")
        if isinstance(bbox, list) and len(bbox) == 4:
            bbox = [float(bbox[0]), float(bbox[1]),
                    float(bbox[2]), float(bbox[3])]
        else:
            bbox = None

        rec = by_image.setdefault(eid, {"shapes": []})
        rec["shapes"].append({
            "class_name": class_name,
            "polygon": polygon,
            "bbox": bbox,
        })

    return {
        "by_image": by_image,
        "categories": sorted({n for n in cat_id_to_name.values()}),
        "stats": {
            "images": len(img_int_to_eid),
            "annotations": len(anns_arr),
            "skipped_rle": skipped_rle,
            "skipped_no_image": skipped_no_image,
        },
    }


def import_coco_to_task(db: Session, task_id: str,
                       coco_payload: Any,
                       reviewer: str) -> Dict[str, Any]:
    """Import COCO annotations into the given annotation task

    Overwrite policy: only clear the manual/corrected/ai_prelabel objects of the "current importer" on that image in that task,
    consistent with the X-AnyLabeling import policy.
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_ANNOTATION_INVALID, "Task does not exist", http_status=404)

    parsed = parse_coco_payload(coco_payload)
    by_image = parsed["by_image"]
    if not by_image:
        raise BizError(ERR_ANNOTATION_INVALID,
                       "No importable annotations were parsed from the COCO file (make sure the images/annotations fields are not empty)")

    from services import xanylabeling_service
    from services.ai_svc_common import imported_object_morphology

    imported = 0
    skipped = 0
    replaced = 0
    for image_id, rec in by_image.items():
        replaced += xanylabeling_service.clear_importer_objects(db, task_id, image_id, reviewer)
        for shape in rec.get("shapes", []):
            polygon = shape.get("polygon") or []
            bbox = shape.get("bbox")
            if (not polygon or len(polygon) < 3) and bbox and len(bbox) >= 4:
                x, y, w, h = [float(v) for v in bbox[:4]]
                polygon = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
            if not polygon or len(polygon) < 3:
                skipped += 1
                continue
            morph = imported_object_morphology(
                db, image_id, polygon, shape.get("class_name") or "")
            db.add(DetectedObject(
                object_id=f"OBJ-{uuid.uuid4().hex[:12]}",
                task_id=task_id,
                image_id=image_id,
                class_name=shape.get("class_name") or "unknown",
                confidence=1.0,
                **{**morph, "polygon": polygon, "bbox": morph.get("bbox") or bbox},
                source="corrected",
                origin_task_id=task_id,
                review_status="pending",
                annotator=reviewer,
            ))
            imported += 1
    db.commit()

    # Reuse the class merge logic used after XAL import
    class_registry = xanylabeling_service.refresh_task_target_codes(db, task_id)
    progress = annotation_service.sync_task_progress(db, task_id)
    conflicts = annotation_service.detect_annotation_conflicts(db, task_id)
    return {
        "imported": imported,
        "skipped": skipped,
        "replaced": replaced,
        "files": 1,
        "progress": progress,
        "conflict_count": conflicts.get("total", 0),
        "target_codes": class_registry.get("target_codes"),
        "classes": class_registry.get("classes"),
        "classes_updated": class_registry.get("changed"),
        "coco_stats": parsed.get("stats"),
    }


def _ensure_coco_upload_size(content: bytes, filename: str = "") -> None:
    """Validate the size of a single uploaded COCO file"""
    limit = int(getattr(config, "COCO_UPLOAD_MAX_BYTES", 100 * 1024 * 1024))
    if len(content) > limit:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"COCO file {filename or 'upload'} exceeds the {limit // (1024 * 1024)}MB limit",
            http_status=400,
        )


def _ensure_coco_zip_limits(zf: zipfile.ZipFile) -> None:
    """Validate the file count and total uncompressed size inside a COCO ZIP"""
    max_files = int(getattr(config, "LABEL_ZIP_MAX_FILES", 500))
    max_bytes = int(getattr(config, "LABEL_ZIP_MAX_UNCOMPRESSED", 200 * 1024 * 1024))
    json_names = [
        n.replace("\\", "/")
        for n in zf.namelist()
        if n.lower().endswith(".json") and not n.endswith("/")
    ]
    if len(json_names) > max_files:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"The number of JSON files in the COCO ZIP exceeds the {max_files} limit",
            http_status=400,
        )
    total = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        total += int(info.file_size or 0)
        if total > max_bytes:
            raise BizError(
                ERR_ANNOTATION_INVALID,
                f"The total uncompressed size of the COCO ZIP exceeds the {max_bytes // (1024 * 1024)}MB limit",
                http_status=400,
            )


def parse_coco_upload(filename: str, content: bytes) -> Any:
    """Parse an uploaded file: either a .json, or a zip containing *.json"""
    lower = (filename or "").lower()
    _ensure_coco_upload_size(content, filename)
    if lower.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            _ensure_coco_zip_limits(zf)
            json_names = [n for n in zf.namelist() if n.lower().endswith(".json")]
            # Prefer names matching instances*/coco*/annotations
            json_names.sort(key=lambda n: (
                0 if "instances" in n.lower() else 1,
                0 if "coco" in n.lower() else 1,
                len(n),
            ))
            if not json_names:
                raise BizError(ERR_ANNOTATION_INVALID, "No .json annotation found in the ZIP")
            with zf.open(json_names[0]) as fp:
                return json.loads(fp.read().decode("utf-8"))
    return json.loads(content.decode("utf-8"))
