"""ingest_svc_labels — split from ingest_service (behavior unchanged)"""
import csv
import io
import json
import os
import re
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional
import unicodedata
import cv2
import numpy as np
from PIL import Image as PilImage
from sqlalchemy.orm import Session
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from services.image_service import get_inference_image_abs
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_IMAGE_FORMAT, ERR_IMAGE_NOT_FOUND, ERR_IMAGE_TOO_LARGE, ERR_PARAM_INVALID
from utils.json_util import json_safe
from utils.image_io import (
    absolute_media_path,
    ensure_dir,
    gen_image_id,
    imread_bgr,
    imread_gray,
    make_thumbnail,
    normalize_raster_to_png,
    probe_image,
    save_uploaded,
    sync_media_to_minio,
    normalize_media_rel_path,
)
from utils.log_util import get_logger
from utils.scale_util import build_scale
from utils.scale_ocr import ocr_scale_label_from_path
from utils.sample_tags import build_sample_tags_from_metadata
try:
    import imagehash  # type: ignore
    _HAS_IMAGEHASH = True
except Exception:  # pragma: no cover
    _HAS_IMAGEHASH = False
import config

from services.ingest_svc_common import logger
from services.ingest_svc_meta import _label_match_keys

# Default task name used when the front end leaves the task name empty on annotation import; any other name means a new task is requested
DEFAULT_IMPORT_TASK_NAME = "Upload batch annotations"

def _resolve_label_entry_image_id(
    db: Session,
    raw: str,
    filename_map: Dict[str, str],
    allowed_image_ids: Optional[set] = None,
) -> Optional[str]:
    """Resolve the imagePath / file name of a LabelMe entry to an image_id in the library"""
    from models.mysql.image import Image as ImageModel

    raw = (raw or "").strip()
    if not raw:
        return None
    if raw.startswith("IMG-"):
        if allowed_image_ids and raw not in allowed_image_ids:
            return None
        hit = db.query(ImageModel.image_id).filter(
            ImageModel.image_id == raw).first()
        if hit:
            return raw
    for key in _label_match_keys(raw):
        if key in filename_map:
            iid = filename_map[key]
            if allowed_image_ids and iid not in allowed_image_ids:
                continue
            return iid
    base = os.path.basename(raw.replace("\\", "/"))
    q = db.query(ImageModel).filter(ImageModel.image_name == base)
    if allowed_image_ids:
        q = q.filter(ImageModel.image_id.in_(allowed_image_ids))
    row = q.first()
    if not row:
        stem_part = os.path.splitext(base)[0]
        if stem_part:
            q2 = db.query(ImageModel).filter(
                ImageModel.image_name.like(f"{stem_part}.%"))
            if allowed_image_ids:
                q2 = q2.filter(ImageModel.image_id.in_(allowed_image_ids))
            row = q2.first()
    if row:
        return row.image_id
    return None

def _entry_match_keys(entry: Dict[str, Any]) -> List[str]:
    """Extract all matching keys of one parsed LabelMe entry"""
    keys: List[str] = []
    seen: set = set()
    for raw in entry.get("match_keys") or []:
        text = str(raw or "").strip()
        if text and text not in seen:
            seen.add(text)
            keys.append(text)
    fallback = (entry.get("image_id") or "").strip()
    if fallback and fallback not in seen:
        keys.append(fallback)
    return keys

def remap_label_entries_for_upload(
    db: Session,
    entries: List[Dict[str, Any]],
    filename_map: Dict[str, str],
) -> tuple:
    """Map LabelMe entries to image_ids in the library

    Returns:
        (resolved_entries, unmatched_raw_keys)
    """
    resolved: List[Dict[str, Any]] = []
    unmatched: List[str] = []
    allowed_ids = set(filename_map.values()) if filename_map else None
    for entry in entries or []:
        image_id = None
        tried: List[str] = []
        for raw in _entry_match_keys(entry):
            tried.append(raw)
            image_id = _resolve_label_entry_image_id(
                db, raw, filename_map, allowed_ids)
            if image_id:
                break
        if image_id:
            resolved.append({**entry, "image_id": image_id})
        elif tried:
            unmatched.append(tried[0])
    return resolved, unmatched

def _resolve_image_pixel_size(db: Session, image_id: str) -> tuple:
    """Get the pixel width and height of an image (library fields first, otherwise read the file)"""
    from models.mysql.image import Image as ImageModel
    from utils.image_io import absolute_media_path

    row = db.query(ImageModel).filter(ImageModel.image_id == image_id).first()
    if not row:
        return None, None
    if row.width and row.height and row.width > 0 and row.height > 0:
        return int(row.width), int(row.height)
    rel = (row.file_path or "").strip()
    if not rel:
        return None, None
    try:
        from PIL import Image as PilImage
        with PilImage.open(absolute_media_path(rel)) as im:
            return int(im.size[0]), int(im.size[1])
    except Exception as exc:
        logger.warning("Failed to read image size %s: %s", image_id, exc)
        return None, None

def enrich_remapped_label_entries(
    db: Session,
    entries: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Convert YOLO normalized coordinates to a pixel polygon"""
    enriched: List[Dict[str, Any]] = []
    size_cache: Dict[str, tuple] = {}
    for entry in entries or []:
        item = dict(entry)
        shapes = item.get("shapes") or []
        needs_norm = item.get("_format") == "yolo_txt" or any(
            s.get("_yolo_normalized") for s in shapes)
        if needs_norm and shapes:
            image_id = item.get("image_id")
            if image_id not in size_cache:
                size_cache[image_id] = _resolve_image_pixel_size(db, image_id)
            width, height = size_cache.get(image_id) or (None, None)
            if width and height:
                converted: List[Dict[str, Any]] = []
                for shape in shapes:
                    ns = dict(shape)
                    pts = ns.get("points") or []
                    if ns.get("_yolo_normalized") or all(
                            0 <= float(c) <= 1.05 for p in pts for c in p):
                        ns["points"] = [
                            [float(p[0]) * width, float(p[1]) * height]
                            for p in pts
                        ]
                    ns.pop("_yolo_normalized", None)
                    converted.append(ns)
                item["shapes"] = converted
            else:
                logger.warning("Image %s has no width/height; YOLO annotations cannot be converted to pixel coordinates", image_id)
        item.pop("_format", None)
        enriched.append(item)
    return enriched

def resolve_reimport_task_id(
    db: Session,
    *,
    batch_ids: Optional[List[str]] = None,
    image_ids: Optional[List[str]] = None,
    explicit_task_id: Optional[str] = None,
) -> Optional[str]:
    """When re-importing annotations, reuse the existing task ID so one batch does not produce several duplicate annotation sets

    Only reuse annotation tasks that still exist (the task recorded on the batch may have been deleted)
    """
    if explicit_task_id:
        return explicit_task_id
    from models.mysql.analysis import DetectedObject
    from models.mysql.annotation import AnnotationTask
    from models.mysql.upload_batch import UploadBatch
    from sqlalchemy import func

    def _alive(tid: Optional[str]) -> bool:
        """The annotation task still exists"""
        return bool(tid) and db.query(AnnotationTask.task_id).filter(
            AnnotationTask.task_id == tid).first() is not None

    for bid in batch_ids or []:
        if not bid or str(bid).startswith("LEG-"):
            continue
        row = db.query(UploadBatch).filter(UploadBatch.batch_id == bid).first()
        if row and row.label_task_id and _alive(row.label_task_id):
            return str(row.label_task_id)
    ids = [i for i in (image_ids or []) if i]
    if ids:
        rows = db.query(UploadBatch).filter(
            UploadBatch.label_task_id.isnot(None),
        ).all()
        for row in rows:
            batch_images = row.image_ids_json or []
            if (isinstance(batch_images, list) and any(i in batch_images for i in ids)
                    and _alive(row.label_task_id)):
                return str(row.label_task_id)
    if not ids:
        return None
    row = (
        db.query(DetectedObject.task_id, func.count(DetectedObject.object_id))
        .filter(
            DetectedObject.image_id.in_(ids),
            DetectedObject.source.in_(("manual", "corrected", "ai_prelabel")),
            DetectedObject.task_id.in_(db.query(AnnotationTask.task_id)),
        )
        .group_by(DetectedObject.task_id)
        .order_by(func.count(DetectedObject.object_id).desc())
        .first()
    )
    if row and row[0]:
        return str(row[0])
    return None

def clear_prior_upload_labels(db: Session, image_ids: List[str],
                              importer: Optional[str] = None) -> int:
    """Before re-importing annotations, clear the objects the importer previously imported/corrected in annotation tasks, to avoid stacking duplicates across tasks

    Args:
        db: Session
        image_ids: image IDs
        importer: the importer; when empty nothing is cleared (other people's annotations are never deleted)
    """
    from models.mysql.analysis import DetectedObject
    from models.mysql.annotation import AnnotationTask

    ids = [i for i in (image_ids or []) if i]
    if not ids or not importer:
        return 0
    ann_task_ids = db.query(AnnotationTask.task_id)
    deleted = (
        db.query(DetectedObject)
        .filter(
            DetectedObject.image_id.in_(ids),
            DetectedObject.source.in_(("manual", "corrected", "ai_prelabel")),
            DetectedObject.annotator == importer,
            DetectedObject.task_id.in_(ann_task_ids),
        )
        .delete(synchronize_session=False)
    )
    if deleted:
        db.flush()
    return int(deleted or 0)

def import_label_entries_after_upload(
    db: Session,
    *,
    entries: List[Dict[str, Any]],
    filename_map: Dict[str, str],
    task_id: Optional[str] = None,
    task_name: str = "Upload batch annotations",
    target_codes: str = "",
    creator_id: str = "unknown",
    upload_batch_id: Optional[str] = None,
    batch_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Import parsed LabelMe entries into an annotation task"""
    from services.ingest_svc_history import update_upload_batch_labels
    from services import annotation_service, xanylabeling_service

    remapped, unmatched = remap_label_entries_for_upload(
        db, entries, filename_map)
    if not remapped:
        label_samples = unmatched[:8]
        image_names = sorted({
            k for k in filename_map.keys()
            if "." in k and not k.startswith("img-")
        })[:12]
        if not image_names:
            image_names = sorted(filename_map.keys())[:12]
        raise BizError(
            ERR_PARAM_INVALID,
            "Could not match the annotations to the images in this upload. "
            f"Annotation-side examples (imagePath / JSON name): {label_samples}; "
            f"Image file name examples in the library: {image_names}. "
            "Make sure the file name of each annotation file (.json or .txt) in the ZIP matches the PNG base name "
            "(e.g. image-1.txt for image-1.png), "
            "or matches the trailing basename of the LabelMe imagePath.",
            http_status=400,
        )
    image_ids = list({e["image_id"] for e in remapped})
    reused_task = False
    # A new task name was given: create a new task, do not reuse the old task of the images
    custom_name = (task_name or "").strip() not in ("", DEFAULT_IMPORT_TASK_NAME)
    if not task_id and not custom_name:
        task_id = resolve_reimport_task_id(
            db,
            batch_ids=batch_ids or ([upload_batch_id] if upload_batch_id else None),
            image_ids=image_ids,
        )
        if task_id:
            reused_task = True
    if not task_id:
        task_id = annotation_service.create_annotation_task(
            db,
            task_name=task_name,
            image_ids=image_ids,
            target_codes=target_codes or "unknown",
            annotation_type="polygon",
            creator_id=creator_id,
            enable_ai_prelabel=False,
        )
    remapped = enrich_remapped_label_entries(db, remapped)
    cleared = clear_prior_upload_labels(db, image_ids, creator_id)
    result = xanylabeling_service.import_task_results(
        db, task_id, remapped, creator_id)
    result["task_id"] = task_id
    result["reused_task"] = reused_task
    result["cleared_objects"] = cleared
    result["matched_images"] = len(image_ids)
    result["unmatched_count"] = len(unmatched)
    result["unmatched_samples"] = unmatched[:20]
    update_upload_batch_labels(
        db, upload_batch_id, result, task_name=task_name)
    return result

def get_batch_post_progress(db: Session, image_ids: List[str]) -> Dict[str, Any]:
    """Query post-processing progress after a batch upload (whether thumbnails / previews are ready)"""
    items: List[Dict[str, Any]] = []
    ready = 0
    for iid in image_ids or []:
        img = db.query(Image).filter(Image.image_id == iid).first()
        thumb = bool(img and img.thumbnail_path)
        display = False
        if img:
            from services.image_service import resolve_display_media
            display_url, _src = resolve_display_media(img)
            display = bool(display_url)
        done = thumb and display
        if done:
            ready += 1
        items.append({
            "image_id": iid,
            "thumbnail_ready": thumb,
            "display_ready": display,
            "ready": done,
        })
    total = len(image_ids or [])
    percent = int(100 * ready / total) if total else 100
    return {
        "total": total,
        "ready": ready,
        "percent": percent,
        "all_ready": total > 0 and ready >= total,
        "items": items,
    }

def import_labels_after_upload(
    db: Session,
    *,
    label_filename: str,
    label_content: bytes,
    filename_map: Dict[str, str],
    task_id: Optional[str] = None,
    task_name: str = "Upload batch annotations",
    target_codes: str = "",
    creator_id: str = "unknown",
    upload_batch_id: Optional[str] = None,
    batch_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """After upload, import existing LabelMe / ZIP annotations and attach them to an annotation task"""
    from services import xanylabeling_service

    entries = xanylabeling_service.parse_label_files_from_upload(
        label_filename or "labels.json", label_content)
    if not entries:
        raise BizError(
            ERR_PARAM_INVALID,
            "No valid annotations were parsed. Supported: (1) LabelMe JSON (.json/.txt); "
            "(2) YOLO segmentation txt (each line: class ID + normalized polygon coordinates, e.g. 0 0.1 0.2 ...). "
            "The file base name must match the image (e.g. image-1.txt <-> image-1.png). "
            "A YOLO ZIP may include data.yaml (names: 0: xxx) or classes.txt to specify class names. "
            "Importing the same batch again overwrites existing annotations of matched images in that task.",
            http_status=400,
        )
    return import_label_entries_after_upload(
        db,
        entries=entries,
        filename_map=filename_map,
        task_id=task_id,
        task_name=task_name,
        target_codes=target_codes,
        creator_id=creator_id,
        upload_batch_id=upload_batch_id,
        batch_ids=batch_ids,
    )

