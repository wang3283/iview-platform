"""annotation_svc_objects — split from annotation_service (behavior unchanged)"""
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
from services.annotation_svc_tasks import ensure_task_annotator, sync_task_progress

def save_manual_annotation(db: Session, *,
                           image_id: str,
                           annotation_task_id: Optional[str],
                           class_name: str,
                           polygon: List[List[float]],
                           annotator: str,
                           bbox: Optional[List[float]] = None,
                           source: str = "manual",
                           holes: Optional[List[List[List[float]]]] = None) -> Dict[str, Any]:
    """Save one manual annotation (stored in the detected_object table)

    Args:
        db: Session
        image_id: image ID
        annotation_task_id: annotation task ID
        class_name: class (custom codes outside the dictionary are supported)
        polygon: polygon vertices
        annotator: annotator
        bbox: bounding box
        source: manual/corrected/ai_prelabel
        holes: list of inner-hole rings; if omitted, holes are split out of a bridged polygon automatically

    Returns:
        {object_id, target_codes?, classes?}
    """
    from utils.class_name_util import sanitize_class_code
    from services import xanylabeling_service

    safe_class = sanitize_class_code(class_name)
    if not safe_class:
        raise BizError(ERR_ANNOTATION_INVALID, "Invalid class name; use letters, digits or underscores")

    from services.ai_service import _compute_polygon_metrics
    from services.ai_svc_common import morphology_columns
    metrics = _compute_polygon_metrics(
        db, image_id, polygon, safe_class, 1.0, require_calibrated=False, holes=holes)

    object_id = f"OBJ-{uuid.uuid4().hex[:12]}"
    db.add(DetectedObject(
        object_id=object_id,
        task_id=annotation_task_id,
        image_id=image_id,
        class_name=safe_class,
        confidence=1.0,
        **morphology_columns(metrics),
        source=source,
        origin_task_id=annotation_task_id,
        review_status="pending",
        annotator=annotator,
    ))
    db.commit()
    from services.image_service import sync_image_status_from_annotation
    sync_image_status_from_annotation(db, image_id, commit=True)
    result: Dict[str, Any] = {
        "object_id": object_id,
        "class_name": safe_class,
        "scale_calibrated": metrics.get("area_real_um2") is not None,
    }
    if annotation_task_id:
        ensure_task_annotator(db, annotation_task_id, annotator, commit=True)
        sync_task_progress(db, annotation_task_id, auto_status=False)
        registry = xanylabeling_service.refresh_task_target_codes(db, annotation_task_id)
        result["target_codes"] = registry.get("target_codes")
        result["classes"] = registry.get("classes")
        result["dict_created"] = registry.get("dict_created")
    return result
def review_annotation(db: Session, object_id: str, status_label: str, reviewer: str) -> str:
    """Review an annotation (accepted/rejected/uncertain)

    Args:
        db: Session
        object_id: object ID
        status_label: accepted/rejected/uncertain
        reviewer: reviewer

    Returns:
        the resulting status
    """
    obj = db.query(DetectedObject).filter(DetectedObject.object_id == object_id).first()
    if not obj:
        raise BizError(ERR_ANNOTATION_INVALID, "Annotation not found", http_status=404)
    from services.ai_svc_common import apply_review_status
    st = apply_review_status(obj, status_label)
    obj.reviewer = reviewer
    db.commit()
    if obj.task_id:
        sync_task_progress(db, obj.task_id, auto_status=False)
    return st
def delete_annotation_object(db: Session,
                             object_id: str,
                             annotation_task_id: Optional[str] = None) -> Dict[str, Any]:
    """Delete one annotation object (object list of the web editor)

    Args:
        db: Session
        object_id: object ID
        annotation_task_id: optional, verifies the object belongs to this annotation task
    """
    obj = db.query(DetectedObject).filter(DetectedObject.object_id == object_id).first()
    if not obj:
        raise BizError(ERR_ANNOTATION_INVALID, "Annotation not found", http_status=404)
    if annotation_task_id:
        if obj.task_id and obj.task_id != annotation_task_id:
            raise BizError(ERR_ANNOTATION_INVALID, "Object does not belong to this annotation task", http_status=403)
        if not obj.task_id:
            task = db.query(AnnotationTask).filter(
                AnnotationTask.task_id == annotation_task_id
            ).first()
            if not task:
                raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
            if obj.image_id not in (task.image_ids_json or []):
                raise BizError(ERR_ANNOTATION_INVALID, "Object is not in an image of this annotation task", http_status=403)
    task_id = obj.task_id or annotation_task_id
    image_id = obj.image_id
    db.delete(obj)
    db.commit()
    from services.image_service import sync_image_status_from_annotation
    sync_image_status_from_annotation(db, image_id, commit=True)
    if task_id:
        sync_task_progress(db, task_id, auto_status=False)
    return {"object_id": object_id, "image_id": image_id, "deleted": True}
def batch_delete_annotation_objects(db: Session,
                                  object_ids: List[str],
                                  annotation_task_id: Optional[str] = None) -> Dict[str, Any]:
    """Delete annotation objects in batch (multi-select delete in the web editor)

    Args:
        db: Session
        object_ids: list of object IDs
        annotation_task_id: optional, restricts to objects belonging to this annotation task
    """
    ids = [str(x).strip() for x in (object_ids or []) if str(x).strip()]
    if not ids:
        return {"deleted": 0, "object_ids": []}
    q0 = db.query(DetectedObject.image_id).filter(DetectedObject.object_id.in_(ids))
    if annotation_task_id:
        q0 = q0.filter(DetectedObject.task_id == annotation_task_id)
    affected_images = {row[0] for row in q0.distinct().all()}
    total = 0
    batch_size = 300
    for i in range(0, len(ids), batch_size):
        chunk = ids[i:i + batch_size]
        q = db.query(DetectedObject).filter(DetectedObject.object_id.in_(chunk))
        if annotation_task_id:
            q = q.filter(DetectedObject.task_id == annotation_task_id)
        n = q.delete(synchronize_session=False)
        db.commit()
        total += int(n or 0)
    if total and affected_images:
        from services.image_service import sync_image_status_from_annotation
        for image_id in affected_images:
            sync_image_status_from_annotation(db, image_id, commit=False)
        db.commit()
    if annotation_task_id and total:
        sync_task_progress(db, annotation_task_id, auto_status=False)
    return {"deleted": total, "object_ids": ids}
