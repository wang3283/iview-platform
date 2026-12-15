# Batch export of annotations as a ZIP by image / project
#
# Supported formats:
#   - labelme  one LabelMe JSON per image (compatible with X-AnyLabeling)
#   - coco     a single instances.json (COCO Instance Segmentation)
#   - yolo     YOLO-seg directory structure (images/, labels/, classes.txt)
#
# Entry point (routers/image.py):
#   POST /image/export-annotations
#   { "image_ids": [...], "format": "labelme" | "coco" | "yolo", "include_images": true,
#     "project_id": "...", "research_group_id": "..." }
#
# No train/val/test split is generated (kept simple; YOLO training still goes through the dataset module)
import json
import os
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject
from models.mysql.image import Image
from services import coco_io
from utils.class_name_util import sanitize_class_code
from utils.errors import BizError, ERR_ANNOTATION_INVALID
from utils.image_io import absolute_media_path
from utils.log_util import get_logger


logger = get_logger("annotation_export")


_SUPPORTED_FORMATS = ("labelme", "coco", "yolo")


def _resolve_image_ids(db: Session,
                      image_ids: Optional[List[str]],
                      project_id: Optional[str],
                      research_group_id: Optional[str],
                      user: Optional[dict] = None) -> List[str]:
    """Collect the image ID list from one of image_ids / project_id / research_group_id"""
    from services.research_group_service import (
        apply_group_scope,
        ensure_user_can_access_images,
        ensure_user_can_access_project,
        ensure_user_can_access_research_group,
    )

    if image_ids:
        ids = [i.strip() for i in image_ids if i and isinstance(i, str)]
        ids = list(dict.fromkeys(ids))
        if user is not None:
            ensure_user_can_access_images(db, user, ids)
        return ids

    if project_id and user is not None:
        ensure_user_can_access_project(db, user, project_id)
    if research_group_id and user is not None:
        ensure_user_can_access_research_group(db, user, research_group_id)

    q = db.query(Image)
    q = apply_group_scope(q, db, user)
    if project_id:
        q = q.filter(Image.project_id == project_id)
    if research_group_id:
        q = q.filter(Image.research_group_id == research_group_id)
    if not project_id and not research_group_id:
        raise BizError(ERR_ANNOTATION_INVALID,
                       "Provide at least one of image_ids / project_id / research_group_id")
    return [row.image_id for row in q.all()]


def _collect_objects_by_image(db: Session, image_ids: List[str]
                              ) -> Dict[str, List[DetectedObject]]:
    """Collect exportable annotation objects per image (included && not rejected && valid polygon)"""
    if not image_ids:
        return {}
    rows = (db.query(DetectedObject)
            .filter(DetectedObject.image_id.in_(image_ids))
            .filter(DetectedObject.included.is_(True))
            .filter(DetectedObject.review_status != "rejected")
            .all())
    by_image: Dict[str, List[DetectedObject]] = {}
    for obj in rows:
        if not obj.polygon or len(obj.polygon) < 3:
            continue
        by_image.setdefault(obj.image_id, []).append(obj)
    return by_image


def _zip_dir(src_dir: str, zip_path: str) -> None:
    """Zip a directory"""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(src_dir):
            for filename in files:
                abs_path = os.path.join(root, filename)
                rel_path = os.path.relpath(abs_path, src_dir)
                zf.write(abs_path, rel_path)


def _maybe_copy_image(img: Image, dst_dir: str) -> Optional[str]:
    """Copy an image into the target directory and return the new file name (with extension); None if missing"""
    if not img or not img.file_path:
        return None
    src_abs = absolute_media_path(img.file_path)
    if not os.path.isfile(src_abs):
        return None
    ext = os.path.splitext(img.file_path)[1] or ".png"
    dst_name = f"{img.image_id}{ext}"
    dst_abs = os.path.join(dst_dir, dst_name)
    shutil.copy2(src_abs, dst_abs)
    return dst_name


# =====================================================================
# labelme format
# =====================================================================


def _build_labelme_doc(img: Image, ext: str,
                      objs: List[DetectedObject]) -> Dict[str, Any]:
    shapes = []
    for o in objs:
        if not o.polygon or len(o.polygon) < 3:
            continue
        shapes.append({
            "label": sanitize_class_code(o.class_name) or "unknown",
            "points": [[float(p[0]), float(p[1])] for p in o.polygon],
            "group_id": None,
            "shape_type": "polygon",
            "flags": {},
        })
    return {
        "version": "0.4.0",
        "flags": {},
        "shapes": shapes,
        "imagePath": f"../images/{img.image_id}{ext}",
        "imageData": None,
        "imageHeight": int(img.height) if img.height else None,
        "imageWidth": int(img.width) if img.width else None,
    }


def _write_labelme_pkg(db: Session, image_ids: List[str],
                      objects_map: Dict[str, List[DetectedObject]],
                      out_dir: str, include_images: bool) -> Dict[str, Any]:
    """Write the LabelMe directory: images/, labels/, classes.txt"""
    images_dir = os.path.join(out_dir, "images")
    labels_dir = os.path.join(out_dir, "labels")
    os.makedirs(images_dir, exist_ok=True)
    os.makedirs(labels_dir, exist_ok=True)

    classes: List[str] = []
    classes_seen = set()
    image_count = 0
    label_count = 0

    for image_id in image_ids:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            continue
        ext = os.path.splitext(img.file_path or "")[1] or ".png"
        if include_images:
            _maybe_copy_image(img, images_dir)
        objs = objects_map.get(image_id, [])
        for o in objs:
            cls = sanitize_class_code(o.class_name) or "unknown"
            if cls not in classes_seen:
                classes_seen.add(cls)
                classes.append(cls)
        doc = _build_labelme_doc(img, ext, objs)
        out_path = os.path.join(labels_dir, f"{image_id}.json")
        with open(out_path, "w", encoding="utf-8") as fp:
            json.dump(doc, fp, ensure_ascii=False, indent=2)
        image_count += 1
        label_count += len(objs)

    with open(os.path.join(out_dir, "classes.txt"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(classes))

    return {"image_count": image_count, "label_count": label_count,
            "class_count": len(classes), "classes": classes}


# =====================================================================
# coco format
# =====================================================================


def _write_coco_pkg(db: Session, image_ids: List[str],
                   out_dir: str, include_images: bool) -> Dict[str, Any]:
    """Write the COCO package: instances.json + (optional) images/"""
    payload = coco_io.build_coco_payload(
        db, image_ids, task_id=None, only_included=True,
    )
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "instances.json")
    with open(json_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)

    if include_images:
        images_dir = os.path.join(out_dir, "images")
        os.makedirs(images_dir, exist_ok=True)
        for image_id in image_ids:
            img = db.query(Image).filter(Image.image_id == image_id).first()
            if img:
                _maybe_copy_image(img, images_dir)

    return {
        "image_count": len(payload.get("images") or []),
        "label_count": len(payload.get("annotations") or []),
        "class_count": len(payload.get("categories") or []),
        "classes": [c.get("name") for c in (payload.get("categories") or [])],
    }


# =====================================================================
# yolo format (no train/val split, simple single-level directory)
# =====================================================================


def _polygon_to_yolo_line(class_id: int, polygon: List[List[float]],
                         width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        raise ValueError("invalid image size")
    parts = [str(class_id)]
    for pt in polygon:
        x, y = float(pt[0]), float(pt[1])
        parts.append(f"{max(0.0, min(1.0, x / width)):.6f}")
        parts.append(f"{max(0.0, min(1.0, y / height)):.6f}")
    return " ".join(parts)


def _write_yolo_pkg(db: Session, image_ids: List[str],
                   objects_map: Dict[str, List[DetectedObject]],
                   out_dir: str, include_images: bool) -> Dict[str, Any]:
    images_dir = os.path.join(out_dir, "images")
    labels_dir = os.path.join(out_dir, "labels")
    os.makedirs(images_dir, exist_ok=True)
    os.makedirs(labels_dir, exist_ok=True)

    # Collect a stable class ID mapping
    class_names: List[str] = []
    name_to_id: Dict[str, int] = {}
    for image_id in image_ids:
        for o in objects_map.get(image_id, []):
            cls = sanitize_class_code(o.class_name) or "unknown"
            if cls not in name_to_id:
                name_to_id[cls] = len(class_names)
                class_names.append(cls)

    image_count = 0
    label_count = 0
    for image_id in image_ids:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            continue
        objs = objects_map.get(image_id, [])
        if not objs:
            continue
        width = int(img.width) if img.width else 0
        height = int(img.height) if img.height else 0
        # Skip the image if W/H is not stored in the DB (cannot normalize)
        if width <= 0 or height <= 0:
            continue
        if include_images:
            _maybe_copy_image(img, images_dir)
        lines: List[str] = []
        for o in objs:
            cls = sanitize_class_code(o.class_name) or "unknown"
            cid = name_to_id.get(cls, 0)
            try:
                lines.append(_polygon_to_yolo_line(cid, o.polygon, width, height))
            except Exception:
                continue
        if not lines:
            continue
        with open(os.path.join(labels_dir, f"{image_id}.txt"),
                  "w", encoding="utf-8") as fp:
            fp.write("\n".join(lines))
        image_count += 1
        label_count += len(lines)

    with open(os.path.join(out_dir, "classes.txt"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(class_names))
    # data.yaml lets users feed it directly to ultralytics
    data_yaml = (
        f"path: {os.path.abspath(out_dir)}\n"
        "train: images\n"
        "val: images\n"
        f"names:\n" + "\n".join(f"  {i}: {n}" for i, n in enumerate(class_names))
        + "\n"
    )
    with open(os.path.join(out_dir, "data.yaml"), "w", encoding="utf-8") as fp:
        fp.write(data_yaml)

    return {"image_count": image_count, "label_count": label_count,
            "class_count": len(class_names), "classes": class_names}


# =====================================================================
# Main entry
# =====================================================================


def export_annotations(db: Session, *,
                      image_ids: Optional[List[str]] = None,
                      project_id: Optional[str] = None,
                      research_group_id: Optional[str] = None,
                      fmt: str = "labelme",
                      include_images: bool = True,
                      user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch export annotations as a ZIP by image/project/research group

    Returns:
        {zip_path, filename, summary{}}
    """
    fmt = (fmt or "labelme").lower()
    if fmt not in _SUPPORTED_FORMATS:
        raise BizError(ERR_ANNOTATION_INVALID,
                       f"Unsupported export format: {fmt} (only {','.join(_SUPPORTED_FORMATS)} supported)")

    ids = _resolve_image_ids(
        db, image_ids, project_id, research_group_id, user=user)
    if not ids:
        raise BizError(ERR_ANNOTATION_INVALID, "No exportable images matched")
    objects_map = _collect_objects_by_image(db, ids)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    short = uuid.uuid4().hex[:6]
    base_name = f"annotations-{fmt}-{stamp}-{short}"
    tmp_root = tempfile.mkdtemp(prefix="emview-export-")
    work_dir = os.path.join(tmp_root, base_name)
    os.makedirs(work_dir, exist_ok=True)

    if fmt == "labelme":
        summary = _write_labelme_pkg(db, ids, objects_map, work_dir, include_images)
    elif fmt == "coco":
        summary = _write_coco_pkg(db, ids, work_dir, include_images)
    else:  # yolo
        summary = _write_yolo_pkg(db, ids, objects_map, work_dir, include_images)

    # Write a metadata file for later verification
    meta = {
        "format": fmt,
        "include_images": include_images,
        "image_ids_requested": ids,
        "project_id": project_id,
        "research_group_id": research_group_id,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        **summary,
    }
    with open(os.path.join(work_dir, "export_meta.json"), "w", encoding="utf-8") as fp:
        json.dump(meta, fp, ensure_ascii=False, indent=2)

    zip_path = os.path.join(tmp_root, f"{base_name}.zip")
    _zip_dir(work_dir, zip_path)
    # Remove the extracted directory, keep only the zip (saves disk)
    shutil.rmtree(work_dir, ignore_errors=True)
    logger.info("Batch annotation export done fmt=%s images=%d objs=%d zip=%s",
                fmt, summary.get("image_count", 0),
                summary.get("label_count", 0), zip_path)
    return {
        "zip_path": zip_path,
        "filename": f"{base_name}.zip",
        "summary": meta,
    }


def write_annotations_only(
    db: Session,
    image_ids: List[str],
    package_dir: str,
    fmt: str = "labelme",
) -> Dict[str, Any]:
    """Write annotation files under package_dir (images are not copied; assumes images/ exists or LabelMe relative paths are used)

    Args:
        db: Session
        image_ids: list of image IDs
        package_dir: package root directory (containing labels/ or instances.json etc.)
        fmt: labelme | coco | yolo
    """
    fmt = (fmt or "labelme").lower()
    if fmt not in _SUPPORTED_FORMATS:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Unsupported annotation format: {fmt} (only {','.join(_SUPPORTED_FORMATS)} supported)",
        )
    ids = [i for i in (image_ids or []) if i]
    if not ids:
        return {"image_count": 0, "label_count": 0, "class_count": 0, "classes": []}
    objects_map = _collect_objects_by_image(db, ids)
    if fmt == "labelme":
        return _write_labelme_pkg(db, ids, objects_map, package_dir, include_images=False)
    if fmt == "coco":
        return _write_coco_pkg(db, ids, package_dir, include_images=False)
    return _write_yolo_pkg(db, ids, objects_map, package_dir, include_images=False)
