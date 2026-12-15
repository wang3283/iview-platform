from models.mysql.analysis import AnalysisResult, DetectedObject, AnalysisTask
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session

from services.img_svc_common import (
    _ANNOTATION_SYNC_STATUSES,
    _sbfsem_slice_mask_exists,
    logger,
)

def image_has_structure_annotation(db: Session, image_id: str) -> bool:
    """Whether an image already has structure annotation objects (consistent with detail has_annotation and the list badge)

    Args:
        db: Session
        image_id: image ID

    Returns:
        whether a valid detected_object or SBFSEM slice mask exists (pure AI analysis records excluded)
    """
    if _sbfsem_slice_mask_exists(db, image_id):
        return True
    return (
        db.query(DetectedObject.id)
        .filter(
            DetectedObject.image_id == image_id,
            DetectedObject.included.is_(True),
            DetectedObject.review_status != "rejected",
            DetectedObject.class_name.isnot(None),
        )
        .first()
        is not None
    )


def sync_image_status_from_annotation(db: Session, image_id: str,
                                      *, commit: bool = True) -> Optional[str]:
    """Sync "unorganized" / "annotated" by whether structure annotation exists, replacing the hard-coded status of upload/QC

    Args:
        db: Session
        image_id: image ID
        commit: whether to commit immediately

    Returns:
        updated status; None if unchanged
    """
    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item or item.status not in _ANNOTATION_SYNC_STATUSES:
        return None
    has_labels = image_has_structure_annotation(db, image_id)
    if has_labels:
        target = "annotated"
    elif item.status == "pending_label":
        target = "pending_label"
    else:
        target = "unorganized"
    if item.status == target:
        return None
    old = item.status
    item.status = target
    if commit:
        db.commit()
    else:
        db.flush()
    logger.info(
        "Sync image status by annotation %s: %s -> %s (has_labels=%s)",
        image_id, old, target, has_labels,
    )
    return target


def _sync_list_status_from_annotation(db: Session, items: List[Image]) -> None:
    """List page: batch-correct the statuses on the current page that can be derived from annotations"""
    changed = False
    for item in items:
        if item.status not in _ANNOTATION_SYNC_STATUSES:
            continue
        if sync_image_status_from_annotation(db, item.image_id, commit=False):
            changed = True
    if changed:
        db.commit()
