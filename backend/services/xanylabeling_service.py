"""LabelMe JSON import and annotation task target_codes maintenance (web annotation + model service inference)."""
from __future__ import annotations

import io
import json
import os
import unicodedata
import uuid
import zipfile
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

import config
from models.mysql.analysis import DetectedObject
from models.mysql.annotation import AnnotationTask
from services import annotation_service
from utils.class_name_util import (
    merge_target_code_lists,
    parse_target_codes,
    sanitize_class_code,
)
from utils.errors import BizError, ERR_ANNOTATION_INVALID
from utils.log_util import get_logger


logger = get_logger("xanylabeling_service")

_LABEL_FILE_EXTENSIONS = (".json", ".txt")


def _is_label_upload_name(name: str) -> bool:
    """Whether the name is a LabelMe annotation upload file name (.json / .txt)"""
    lower = (name or "").lower()
    return lower.endswith(_LABEL_FILE_EXTENSIONS)


def _label_upload_stem(name: str) -> Optional[str]:
    """Extract the base file name (no extension) used to match images from an annotation file name"""
    base = os.path.basename((name or "").replace("\\", "/"))
    lower = base.lower()
    for ext in _LABEL_FILE_EXTENSIONS:
        if lower.endswith(ext):
            return os.path.splitext(base)[0]
    return None


def _decode_bytes_to_text(raw: bytes) -> str:
    """Try several encodings to decode annotation text"""
    for enc in ("utf-8-sig", "utf-8", "utf-16", "utf-16-le", "utf-16-be", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_label_json_objects(text: str) -> List[Dict[str, Any]]:
    """Extract LabelMe JSON objects from text (tolerates a {} prefix / concatenated JSON segments)"""
    text = (text or "").strip()
    if not text:
        return []
    decoder = json.JSONDecoder()
    idx = 0
    found: List[Dict[str, Any]] = []
    while idx < len(text):
        while idx < len(text) and text[idx].isspace():
            idx += 1
        if idx >= len(text):
            break
        try:
            obj, end = decoder.raw_decode(text, idx)
        except json.JSONDecodeError:
            break
        if isinstance(obj, dict):
            found.append(obj)
        idx = end
    return found


def _pick_best_labelme_dict(candidates: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Prefer LabelMe objects that contain shapes"""
    if not candidates:
        return None
    for item in candidates:
        shapes = item.get("shapes")
        if isinstance(shapes, list) and shapes:
            return item
    for item in candidates:
        if isinstance(item.get("shapes"), list):
            return item
    for item in reversed(candidates):
        if item:
            return item
    return candidates[-1]


def _parse_class_names_text(text: str) -> List[str]:
    """Parse classes.txt / one class name per line"""
    names: List[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            names.append(line)
    return names


def _normalize_yolo_names(names: Any) -> Optional[List[str]]:
    """Convert names in Ultralytics data.yaml to a list of class names indexed by ID"""
    if names is None:
        return None
    if isinstance(names, list):
        out = [str(n).strip() for n in names]
        if not any(out):
            return None
        return out
    if isinstance(names, dict):
        pairs: List[tuple] = []
        for key, value in names.items():
            try:
                idx = int(key)
            except (TypeError, ValueError):
                continue
            name = str(value).strip() if value is not None else ""
            if name:
                pairs.append((idx, name))
        if not pairs:
            return None
        max_idx = max(i for i, _ in pairs)
        out = [""] * (max_idx + 1)
        for idx, name in pairs:
            if idx < 0:
                continue
            if idx >= len(out):
                out.extend([""] * (idx - len(out) + 1))
            out[idx] = name
        return [
            sanitize_class_code(n) or n or f"class_{i}"
            for i, n in enumerate(out)
        ]
    return None


def _parse_yolo_names_from_yaml(text: str) -> Optional[List[str]]:
    """Parse the names field in Ultralytics data.yaml / dataset.yaml"""
    import yaml

    text = (text or "").strip()
    if not text:
        return None
    try:
        data = yaml.safe_load(text)
    except Exception as exc:
        logger.debug("Skipping invalid YAML class file: %s", exc)
        return None
    if not isinstance(data, dict):
        return None
    return _normalize_yolo_names(data.get("names"))


def _collect_yolo_class_names_from_zip(zf: zipfile.ZipFile) -> Optional[List[str]]:
    """Parse YOLO class names from a ZIP: data.yaml first, then other yaml files, finally classes.txt"""
    class_names_from_txt: Optional[List[str]] = None
    yaml_files: List[tuple] = []
    for name in zf.namelist():
        norm = name.replace("\\", "/")
        if norm.endswith("/"):
            continue
        base_lower = os.path.basename(norm).lower()
        if base_lower in ("classes.txt", "class_names.txt"):
            with zf.open(name) as fp:
                parsed = _parse_class_names_text(_decode_bytes_to_text(fp.read()))
            if parsed:
                class_names_from_txt = parsed
        elif base_lower.endswith((".yaml", ".yml")):
            priority = 0 if base_lower in ("data.yaml", "dataset.yaml") else 1
            yaml_files.append((priority, norm))
    yaml_files.sort(key=lambda item: (item[0], item[1]))
    for _, norm in yaml_files:
        with zf.open(norm) as fp:
            parsed = _parse_yolo_names_from_yaml(_decode_bytes_to_text(fp.read()))
        if parsed:
            return parsed
    return class_names_from_txt


def _class_name_for_yolo_id(cls_id: int, class_names: Optional[List[str]] = None) -> str:
    """Convert a YOLO class ID to class_name"""
    if class_names and 0 <= cls_id < len(class_names):
        name = sanitize_class_code(class_names[cls_id]) or class_names[cls_id].strip()
        if name:
            return name
    return f"class_{cls_id}"


def _looks_like_yolo_label_text(text: str) -> bool:
    """Whether the text is a YOLO detection/segmentation annotation (class_id + normalized coordinates)"""
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            int(float(parts[0]))
            nums = [float(x) for x in parts[1:]]
        except ValueError:
            return False
        if len(nums) == 4 or (len(nums) >= 6 and len(nums) % 2 == 0):
            if all(0.0 <= v <= 1.05 for v in nums):
                return True
    return False


def _parse_yolo_label_text(
    text: str,
    class_names: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Parse a YOLO .txt annotation into LabelMe shapes (coordinates stay normalized to 0-1)"""
    if not _looks_like_yolo_label_text(text):
        return None
    shapes: List[Dict[str, Any]] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            cls_id = int(float(parts[0]))
            nums = [float(x) for x in parts[1:]]
        except ValueError:
            continue
        points: List[List[float]] = []
        if len(nums) == 4:
            cx, cy, w, h = nums
            x1 = max(0.0, cx - w / 2.0)
            y1 = max(0.0, cy - h / 2.0)
            x2 = min(1.0, cx + w / 2.0)
            y2 = min(1.0, cy + h / 2.0)
            points = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
        elif len(nums) >= 6 and len(nums) % 2 == 0:
            points = [[nums[i], nums[i + 1]] for i in range(0, len(nums), 2)]
        else:
            continue
        if not points:
            continue
        shapes.append({
            "label": _class_name_for_yolo_id(cls_id, class_names),
            "points": points,
            "shape_type": "polygon",
            "_yolo_normalized": True,
        })
    if not shapes:
        return None
    return {"shapes": shapes, "_format": "yolo_txt"}


def _decode_label_file(
    raw: bytes,
    source_name: str,
    class_names: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Parse a LabelMe JSON or YOLO .txt annotation"""
    try:
        text = _decode_bytes_to_text(raw)
    except Exception as exc:
        logger.warning("Skipping undecodable annotation %s: %s", source_name, exc)
        return None

    candidates = _extract_label_json_objects(text)
    if not candidates:
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                candidates = [data]
        except json.JSONDecodeError:
            candidates = []

    picked = _pick_best_labelme_dict(candidates)
    if picked:
        return picked

    yolo = _parse_yolo_label_text(text, class_names)
    if yolo:
        return yolo

    logger.warning(
        "Skipping unrecognized annotation %s (neither LabelMe JSON nor YOLO txt)",
        source_name,
    )
    return None


def collect_task_class_names(db: Session, task_id: str) -> List[str]:
    """Summarize task classes: task target_codes + class_name of included objects in the database

    Args:
        db: Session
        task_id: annotation task ID
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        return []
    base = parse_target_codes(task.target_codes)
    obj_names: List[str] = []
    rows = (
        db.query(DetectedObject.class_name)
        .filter(
            DetectedObject.task_id == task_id,
            DetectedObject.included.is_(True),
        )
        .distinct()
        .all()
    )
    for (class_name,) in rows:
        code = sanitize_class_code(class_name)
        if code:
            obj_names.append(code)
    return merge_target_code_lists(base, obj_names)


def refresh_task_target_codes(db: Session, task_id: str) -> Dict[str, Any]:
    """Merge task classes and update AnnotationTask.target_codes

    Args:
        db: Session
        task_id: annotation task ID
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        return {"classes": [], "target_codes": "", "changed": False}
    classes = collect_task_class_names(db, task_id)
    merged = ",".join(classes)
    changed = (task.target_codes or "") != merged
    if changed:
        task.target_codes = merged
        db.commit()
    from services.dict_target_service import ensure_target_types

    dict_registry = ensure_target_types(db, classes, user_id=task.creator_id)
    if changed:
        logger.info("Task classes updated task=%s codes=%s", task_id, merged)
    return {
        "classes": classes,
        "target_codes": merged,
        "changed": changed,
        "dict_created": dict_registry.get("created"),
    }


def _collect_label_match_keys(label_data: Dict[str, Any], json_path: str) -> List[str]:
    """Collect keys usable for matching images in the database (JSON file name takes precedence over imagePath)"""
    keys: List[str] = []
    seen: set = set()

    def add(val: Any) -> None:
        if val is None:
            return
        text = str(val).strip()
        if not text or text in seen:
            return
        seen.add(text)
        keys.append(text)

    path_norm = (json_path or "").replace("\\", "/")
    stem = _label_upload_stem(path_norm)
    if stem:
        add(stem)

    for field in (
        "imagePath",
        "file_name",
        "filename",
        "image_name",
        "imageFileName",
    ):
        if label_data.get(field):
            add(label_data[field])

    img_id = label_data.get("image_id")
    if img_id and str(img_id).startswith("IMG-"):
        add(str(img_id))

    return keys


def _labelme_to_entry(label_data: Dict[str, Any], filename: str) -> Optional[Dict[str, Any]]:
    match_keys = _collect_label_match_keys(label_data, filename)
    if not match_keys:
        return None
    shapes = label_data.get("shapes") or []
    if not isinstance(shapes, list):
        shapes = []
    return {
        "match_keys": match_keys,
        "image_id": match_keys[0],
        "shapes": shapes,
    }


def _ensure_label_upload_size(content: bytes, filename: str = "") -> None:
    """Check the size of a single uploaded annotation file"""
    limit = int(getattr(config, "LABEL_UPLOAD_MAX_BYTES", 100 * 1024 * 1024))
    if len(content) > limit:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Annotation file {filename or 'upload'} exceeds the {limit // (1024 * 1024)}MB limit",
            http_status=400,
        )


def _ensure_label_zip_limits(zf: zipfile.ZipFile) -> None:
    """Check the file count in a ZIP and the total size after extraction to prevent zip bombs"""
    max_files = int(getattr(config, "LABEL_ZIP_MAX_FILES", 500))
    max_bytes = int(getattr(config, "LABEL_ZIP_MAX_UNCOMPRESSED", 200 * 1024 * 1024))
    names = [
        n.replace("\\", "/")
        for n in zf.namelist()
        if not n.endswith("/")
        and "/__MACOSX/" not in n.replace("\\", "/")
        and not os.path.basename(n).startswith(".")
    ]
    if len(names) > max_files:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Number of files in ZIP exceeds the limit of {max_files} files",
            http_status=400,
        )
    total = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        norm = info.filename.replace("\\", "/")
        if "/__MACOSX/" in norm or norm.startswith("__MACOSX/"):
            continue
        total += int(info.file_size or 0)
        if total > max_bytes:
            raise BizError(
                ERR_ANNOTATION_INVALID,
                f"Total size of ZIP after extraction exceeds the {max_bytes // (1024 * 1024)}MB limit",
                http_status=400,
            )


def parse_label_files_from_upload(filename: str, content: bytes) -> List[Dict[str, Any]]:
    """Parse LabelMe JSON / YOLO txt / a ZIP containing annotations

    Args:
        filename: uploaded file name
        content: file bytes
    """
    lower = (filename or "").lower()
    entries: List[Dict[str, Any]] = []
    _ensure_label_upload_size(content, filename)

    def append_label_file(raw: bytes, path: str, class_names: Optional[List[str]]) -> None:
        data = _decode_label_file(raw, path, class_names)
        if not data:
            return
        entry = _labelme_to_entry(data, path)
        if entry:
            entries.append(entry)

    if lower.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(content), "r") as zf:
            _ensure_label_zip_limits(zf)
            class_names = _collect_yolo_class_names_from_zip(zf)
            for name in zf.namelist():
                norm = name.replace("\\", "/")
                if norm.endswith("/"):
                    continue
                if "/__MACOSX/" in norm or norm.startswith("__MACOSX/"):
                    continue
                base = os.path.basename(norm)
                if base.startswith(".") or not _is_label_upload_name(norm):
                    continue
                with zf.open(name) as fp:
                    raw = fp.read()
                append_label_file(raw, norm, class_names)
        return entries

    if _is_label_upload_name(filename):
        append_label_file(content, filename, None)
        return entries

    data = json.loads(content.decode("utf-8-sig"))
    if isinstance(data, dict) and isinstance(data.get("label_files"), list):
        return data["label_files"]
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        entry = _labelme_to_entry(data, filename)
        return [entry] if entry else []
    return []


# Import overwrite rule (same for LabelMe / YOLO / COCO): only the importer's own objects of these sources on this image in this task are cleared
IMPORT_REPLACE_SOURCES = ("manual", "corrected", "ai_prelabel")


def clear_importer_objects(db: Session, task_id: str, image_id: str, importer: str) -> int:
    """Before re-import, clear the importer's own objects on this image in this task; other people's annotations are untouched

    Args:
        db: Session
        task_id: annotation task ID
        image_id: image ID
        importer: importer user_id

    Returns:
        number of rows deleted
    """
    n = (
        db.query(DetectedObject)
        .filter(
            DetectedObject.task_id == task_id,
            DetectedObject.image_id == image_id,
            DetectedObject.source.in_(IMPORT_REPLACE_SOURCES),
            DetectedObject.annotator == importer,
        )
        .delete(synchronize_session=False)
    )
    return int(n or 0)


def resolve_task_label_entries(
    db: Session,
    task: AnnotationTask,
    label_files: List[Dict[str, Any]],
) -> tuple:
    """Match import entries to images in the task and convert YOLO normalized coordinates to pixels

    Args:
        db: Session
        task: annotation task
        label_files: [{image_id, match_keys?, shapes}]

    Returns:
        (resolved_entries, unmatched_keys)
    """
    from models.mysql.image import Image as ImageModel
    from services.ingest_svc_labels import (
        enrich_remapped_label_entries,
        remap_label_entries_for_upload,
    )
    from services.ingest_svc_meta import build_upload_filename_map

    task_image_ids = [i for i in (task.image_ids_json or []) if i]
    pairs: List[tuple] = []
    if task_image_ids:
        for iid, name in (
            db.query(ImageModel.image_id, ImageModel.image_name)
            .filter(ImageModel.image_id.in_(task_image_ids))
            .all()
        ):
            pairs.append((name or iid, iid))
            pairs.append((iid, iid))
    filename_map = build_upload_filename_map(pairs)
    known = set(task_image_ids)
    direct: List[Dict[str, Any]] = []
    pending: List[Dict[str, Any]] = []
    for entry in label_files or []:
        iid = str(entry.get("image_id") or "").strip()
        if iid and (iid in known or (iid.startswith("IMG-") and db.query(ImageModel.image_id)
                                     .filter(ImageModel.image_id == iid).first())):
            direct.append(entry)
        else:
            pending.append(entry)
    resolved, unmatched = remap_label_entries_for_upload(db, pending, filename_map)
    return enrich_remapped_label_entries(db, direct + resolved), unmatched


def import_task_results(
    db: Session,
    task_id: str,
    label_files: List[Dict[str, Any]],
    reviewer: str,
) -> Dict[str, Any]:
    """Import LabelMe JSON / YOLO txt annotation results into detected_object

    Args:
        db: Session
        task_id: annotation task ID
        label_files: list of [{image_id, shapes}]
        reviewer: acting user
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_ANNOTATION_INVALID, "Task does not exist", http_status=404)
    if not label_files:
        raise BizError(ERR_ANNOTATION_INVALID, "No importable LabelMe annotation file was parsed")

    entries, unmatched = resolve_task_label_entries(db, task, label_files)
    imported = 0
    skipped = 0
    replaced = 0
    for entry in entries:
        image_id = entry.get("image_id")
        shapes = entry.get("shapes") or []
        if not image_id:
            skipped += 1
            continue
        replaced += clear_importer_objects(db, task_id, image_id, reviewer)
        for shape in shapes:
            label = sanitize_class_code(shape.get("label")) or "unknown"
            points = shape.get("points") or []
            if (shape.get("shape_type") == "rectangle" and isinstance(points, list)
                    and len(points) == 2):
                (x1, y1), (x2, y2) = points[0][:2], points[1][:2]
                points = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            if not isinstance(points, list) or len(points) < 3:
                skipped += 1
                continue
            from services.ai_svc_common import imported_object_morphology
            morph = imported_object_morphology(db, image_id, points, label)
            db.add(
                DetectedObject(
                    object_id=f"OBJ-{uuid.uuid4().hex[:12]}",
                    task_id=task_id,
                    image_id=image_id,
                    class_name=label,
                    confidence=1.0,
                    **{**morph, "polygon": points, "bbox": morph.get("bbox")},
                    source="corrected",
                    origin_task_id=task_id,
                    review_status="pending",
                    annotator=reviewer,
                )
            )
            imported += 1
    db.commit()
    class_registry = refresh_task_target_codes(db, task_id)
    progress = annotation_service.sync_task_progress(db, task_id)
    conflicts = annotation_service.detect_annotation_conflicts(db, task_id)
    return {
        "imported": imported,
        "skipped": skipped,
        "replaced": replaced,
        "unmatched": unmatched[:50],
        "unmatched_count": len(unmatched),
        "progress": progress,
        "conflict_count": conflicts.get("total", 0),
        "target_codes": class_registry.get("target_codes"),
        "classes": class_registry.get("classes"),
        "classes_updated": class_registry.get("changed"),
    }
