"""annotation_svc_metadata — split from annotation_service (behavior unchanged)"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject, ModelVersion
from models.mysql.annotation import (
    AnnotationTask,
    Dataset,
    DatasetImage,
    ImageClassLabel,
    TrainingJob,
)
from models.mysql.dict_data import DictSampleType
from models.mysql.image import Image
from models.mysql.user import User
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, ensure_dir
from utils.log_util import get_logger
from services.research_group_service import (
    apply_annotation_task_scope,
    apply_dataset_scope,
    apply_training_job_scope,
    ensure_user_can_access_annotation_task,
    ensure_user_can_access_dataset,
    ensure_user_can_access_training_job,
    is_admin,
)
from utils.class_name_util import parse_target_codes

from services.annotation_svc_common import *  # noqa: F403

def list_dataset_label_sources() -> List[Dict[str, str]]:
    """Return the label sources available to the front end for training sets"""
    return [
        {"value": LABEL_SOURCE_SEGMENTATION, "mode": "segmentation"},
        {"value": LABEL_SOURCE_CLASSIFICATION_TASK, "mode": "classification"},
        {"value": "metadata:microscope_code", "mode": "classification"},
        {"value": "metadata:sample_type_code", "mode": "classification"},
        {"value": "metadata:sample_group", "mode": "classification"},
        {"value": "metadata:tissue", "mode": "classification"},
        {"value": "metadata:organ", "mode": "classification"},
    ]
def _is_metadata_label_source(label_source: Optional[str]) -> bool:
    """Whether the whole-image class is read from image metadata"""
    src = (label_source or "").strip()
    return src in METADATA_LABEL_SOURCES
def _normalize_metadata_class(raw: Optional[str]) -> Optional[str]:
    """Normalize a metadata class string"""
    val = (raw or "").strip()
    if not val:
        return None
    return val[:60]
def _build_sample_type_parent_map(db: Session) -> Dict[str, Optional[str]]:
    """sample type code -> parent_code"""
    rows = db.query(DictSampleType.code, DictSampleType.parent_code).filter(
        DictSampleType.is_active.is_(True)).all()
    return {r[0]: r[1] for r in rows if r and r[0]}
def _resolve_sample_group(code: Optional[str],
                          parent_map: Dict[str, Optional[str]]) -> Optional[str]:
    """Map sample_type_code to its top-level group (PLANT / ANIMAL / MICROBE / MATERIAL)"""
    cur = _normalize_metadata_class(code)
    if not cur:
        return None
    seen = set()
    while cur and cur not in seen:
        seen.add(cur)
        parent = parent_map.get(cur)
        if not parent:
            return cur
        cur = parent
    return cur
def metadata_label_field_key(label_source: str) -> str:
    """Image table field name for a metadata label source (sample_group depends on sample_type_code)"""
    src = (label_source or "").strip()
    mapping = {
        "metadata:microscope_code": "microscope_code",
        "metadata:sample_type_code": "sample_type_code",
        "metadata:sample_group": "sample_type_code",
        "metadata:tissue": "tissue",
        "metadata:organ": "organ",
    }
    return mapping.get(src, "")
def _metadata_raw_field_value(img: Image, label_source: str,
                              parent_map: Optional[Dict[str, Optional[str]]] = None
                              ) -> Optional[str]:
    """Read the raw (non-normalized) metadata value on an image used for label resolution"""
    src = (label_source or "").strip()
    if src == "metadata:microscope_code":
        return img.microscope_code
    if src == "metadata:sample_type_code":
        return img.sample_type_code
    if src == "metadata:sample_group":
        return img.sample_type_code
    if src == "metadata:tissue":
        return img.tissue
    if src == "metadata:organ":
        return img.organ
    return None
def _build_unlabeled_metadata_details(db: Session, unlabeled_ids: List[str],
                                      label_source: str) -> List[Dict[str, Any]]:
    """Build the detail list of images with missing metadata (with current field values, for front-end filtering and completion)"""
    if not unlabeled_ids:
        return []
    field_key = metadata_label_field_key(label_source)
    parent_map = None
    if label_source == "metadata:sample_group":
        parent_map = _build_sample_type_parent_map(db)
    rows_by_id = {
        r.image_id: r
        for r in db.query(Image).filter(Image.image_id.in_(unlabeled_ids)).all()
    }
    details: List[Dict[str, Any]] = []
    for iid in unlabeled_ids:
        img = rows_by_id.get(iid)
        if not img:
            details.append({
                "image_id": iid,
                "image_name": "",
                "missing_field": field_key,
                "current_value": None,
                "not_found": True,
            })
            continue
        raw = _metadata_raw_field_value(img, label_source, parent_map)
        details.append({
            "image_id": iid,
            "image_name": img.image_name or "",
            "missing_field": field_key,
            "current_value": (raw or "").strip() or None,
            "not_found": False,
        })
    return details
def resolve_image_metadata_label(img: Image, label_source: str,
                                 parent_map: Optional[Dict[str, Optional[str]]] = None
                                 ) -> Optional[str]:
    """Resolve the whole-image classification label from image metadata fields

    Args:
        img: Image row
        label_source: e.g. metadata:microscope_code
        parent_map: parent mapping used for sample_group

    Returns:
        class code or None
    """
    src = (label_source or "").strip()
    if src == "metadata:microscope_code":
        return _normalize_metadata_class(img.microscope_code)
    if src == "metadata:sample_type_code":
        return _normalize_metadata_class(img.sample_type_code)
    if src == "metadata:sample_group":
        pmap = parent_map if parent_map is not None else {}
        return _resolve_sample_group(img.sample_type_code, pmap)
    if src == "metadata:tissue":
        return _normalize_metadata_class(img.tissue)
    if src == "metadata:organ":
        return _normalize_metadata_class(img.organ)
    return None
def build_metadata_label_map(db: Session, image_ids: List[str],
                             label_source: str) -> Dict[str, str]:
    """Batch-generate image_id -> class_name from metadata"""
    if not _is_metadata_label_source(label_source):
        return {}
    ids = list({str(i).strip() for i in (image_ids or []) if i and str(i).strip()})
    if not ids:
        return {}
    parent_map = None
    if label_source == "metadata:sample_group":
        parent_map = _build_sample_type_parent_map(db)
    rows = db.query(Image).filter(Image.image_id.in_(ids)).all()
    out: Dict[str, str] = {}
    for img in rows:
        cls = resolve_image_metadata_label(img, label_source, parent_map)
        if cls:
            out[img.image_id] = cls
    return out
def preview_metadata_labels(db: Session, image_ids: List[str],
                            label_source: str) -> Dict[str, Any]:
    """Preview metadata label coverage and class distribution (before creating a classification training set)"""
    if not _is_metadata_label_source(label_source):
        raise BizError(ERR_ANNOTATION_INVALID, f"Unsupported metadata label source: {label_source}")
    ids = list({str(i).strip() for i in (image_ids or []) if i and str(i).strip()})
    label_map = build_metadata_label_map(db, ids, label_source)
    labeled = list(label_map.keys())
    unlabeled = [i for i in ids if i not in label_map]
    distribution: Dict[str, int] = {}
    for cls in label_map.values():
        distribution[cls] = distribution.get(cls, 0) + 1
    classes = sorted(distribution.keys())
    unlabeled_details = _build_unlabeled_metadata_details(db, unlabeled, label_source)
    return {
        "ready": len(unlabeled) == 0 and len(ids) > 0,
        "mode": "classification",
        "label_source": label_source,
        "metadata_field": metadata_label_field_key(label_source),
        "total": len(ids),
        "labeled_count": len(labeled),
        "unlabeled_count": len(unlabeled),
        "unlabeled_image_ids": unlabeled,
        "unlabeled_images": unlabeled_details,
        "unlabeled_truncated": False,
        "class_distribution": distribution,
        "class_names": classes,
        "labels": label_map,
    }
def _infer_label_codes_from_map(label_map: Dict[str, str]) -> str:
    """Infer a comma-separated class list from an image_id -> class mapping"""
    names = sorted({v.strip() for v in label_map.values() if v and str(v).strip()})
    return ",".join(names)
def _is_classification_task(task: Optional[AnnotationTask]) -> bool:
    """Whether the annotation task is in whole-image classification mode"""
    if not task:
        return False
    return (task.annotation_type or "").strip().lower() == CLASSIFICATION_ANNOTATION_TYPE
def _is_classification_dataset(ds: Optional[Dataset]) -> bool:
    """Whether the training set is in whole-image classification mode"""
    if not ds:
        return False
    return (ds.annotation_mode or "segmentation").strip().lower() == "classification"
