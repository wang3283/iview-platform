"""annotation_svc_common — shared constants/helpers (split from annotation_service)"""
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

logger = get_logger("annotation_service")

CLASSIFICATION_ANNOTATION_TYPE = "classification"
SUPPORTED_ANNOTATION_TYPES = frozenset({"polygon", CLASSIFICATION_ANNOTATION_TYPE})
LABEL_SOURCE_SEGMENTATION = "segmentation"
LABEL_SOURCE_CLASSIFICATION_TASK = "classification_task"
METADATA_LABEL_SOURCES = frozenset({
    "metadata:microscope_code",
    "metadata:sample_type_code",
    "metadata:sample_group",
    "metadata:tissue",
    "metadata:organ",
})
STATUS_FLOW = ["unassigned", "pending_label", "labeling", "pending_review", "need_revision", "done", "in_training_set"]
HISTORY_TASK_STATUSES = frozenset({"done", "in_training_set"})
def _resolve_user_display_map(db: Session,
                              user_ids: List[str]) -> Dict[str, Dict[str, Optional[str]]]:
    """Batch-resolve user_id to login name / display name (for task list display)"""
    ids = list({u.strip() for u in user_ids if u and str(u).strip() and u != "unknown"})
    if not ids:
        return {}
    rows = db.query(User.user_id, User.username, User.full_name).filter(
        User.user_id.in_(ids)).all()
    return {
        r.user_id: {
            "username": r.username,
            "full_name": r.full_name,
        }
        for r in rows
    }
def evaluate(pred_polygon: List[List[float]], gt_polygon: List[List[float]],
             image_size: tuple = (1024, 1024)) -> Dict[str, float]:
    """Compute IoU / Dice for a pair of polygons

    Args:
        pred_polygon: predicted polygon
        gt_polygon: ground-truth polygon
        image_size: rendering resolution

    Returns:
        {iou, dice}
    """
    import cv2
    import numpy as np
    h, w = image_size
    pred_mask = np.zeros((h, w), dtype=np.uint8)
    gt_mask = np.zeros((h, w), dtype=np.uint8)
    if pred_polygon and len(pred_polygon) >= 3:
        cv2.fillPoly(pred_mask, [np.array(pred_polygon, dtype=np.int32)], 1)
    if gt_polygon and len(gt_polygon) >= 3:
        cv2.fillPoly(gt_mask, [np.array(gt_polygon, dtype=np.int32)], 1)
    inter = int((pred_mask & gt_mask).sum())
    union = int((pred_mask | gt_mask).sum())
    pred_sum = int(pred_mask.sum())
    gt_sum = int(gt_mask.sum())
    iou = inter / union if union > 0 else 0.0
    dice = 2 * inter / (pred_sum + gt_sum) if (pred_sum + gt_sum) > 0 else 0.0
    return {"iou": round(iou, 4), "dice": round(dice, 4)}

# star-import consumers rely on __all__ listing public names and _-prefixed helpers, otherwise NameError
__all__ = [
    "json",
    "os",
    "uuid",
    "datetime",
    "func",
    "or_",
    "text",
    "Session",
    "DetectedObject",
    "ModelVersion",
    "AnnotationTask",
    "Dataset",
    "DatasetImage",
    "ImageClassLabel",
    "TrainingJob",
    "DictSampleType",
    "Image",
    "User",
    "SessionLocal",
    "BizError",
    "ERR_ANNOTATION_INVALID",
    "ERR_TASK_FAILED",
    "absolute_media_path",
    "ensure_dir",
    "get_logger",
    "apply_annotation_task_scope",
    "apply_dataset_scope",
    "apply_training_job_scope",
    "ensure_user_can_access_annotation_task",
    "ensure_user_can_access_dataset",
    "ensure_user_can_access_training_job",
    "is_admin",
    "parse_target_codes",
    "logger",
    "CLASSIFICATION_ANNOTATION_TYPE",
    "SUPPORTED_ANNOTATION_TYPES",
    "LABEL_SOURCE_SEGMENTATION",
    "LABEL_SOURCE_CLASSIFICATION_TASK",
    "METADATA_LABEL_SOURCES",
    "STATUS_FLOW",
    "HISTORY_TASK_STATUSES",
    "_resolve_user_display_map",
    "evaluate",
]
