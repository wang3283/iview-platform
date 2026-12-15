from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.image import ImageScale
from utils.errors import BizError, ERR_SCALE_MISSING
from utils.scale_util import ScaleInfo, scale_info_from_row


def _scale_row(db: Session, image_id: str) -> Optional[ImageScale]:
    return db.query(ImageScale).filter(ImageScale.image_id == image_id).first()


def get_image_scale_info(db: Session, image_id: str) -> ScaleInfo:
    """Read the current scale bar ScaleInfo of the image"""
    row = _scale_row(db, image_id)
    if not row:
        return ScaleInfo(pixel_size_um=None, calibration_method=None)
    return scale_info_from_row(row)


def is_image_scale_calibrated(db: Session, image_id: str) -> bool:
    """Whether the image scale has been calibrated (pixel_size_um is valid)"""
    return get_image_scale_info(db, image_id).is_calibrated


def is_image_scale_verified(db: Session, image_id: str) -> bool:
    """Whether the image scale has passed manual review"""
    row = _scale_row(db, image_id)
    return bool(row and row.scale_verified)


def is_image_scale_ready(db: Session, image_id: str) -> bool:
    """Scale is calibrated and usable for AI recognition and physical statistics (OCR or two-point calibration)"""
    return is_image_scale_calibrated(db, image_id)


def require_image_scale_calibrated(db: Session, image_id: str,
                                   message: Optional[str] = None) -> ScaleInfo:
    """Require the image to be calibrated, otherwise raise ERR_SCALE_MISSING"""
    info = get_image_scale_info(db, image_id)
    if not info.is_calibrated:
        tip = message or (
            f"The scale of image {image_id} is not calibrated."
            "OCR runs automatically after upload; if the result is inaccurate, use \"Two-point calibration\" in the image details."
        )
        raise BizError(ERR_SCALE_MISSING, tip)
    return info


def require_image_scale_ready(db: Session, image_id: str,
                              message: Optional[str] = None) -> ScaleInfo:
    """Require the image scale to be calibrated (precondition for AI recognition / statistics summary)"""
    return require_image_scale_calibrated(db, image_id, message=message)


def check_images_scale_status(db: Session, image_ids: List[str]) -> Dict[str, Any]:
    """Batch check of scale status

    Returns:
        all_calibrated / all_ready (all calibrated), calibrated_count, missing_image_ids (uncalibrated),
        all_verified / verified_count (manual review, scale_verified), missing_verification_image_ids,
        needs_review_image_ids (pending check by the plausibility check)
    """
    ids = [str(i).strip() for i in (image_ids or []) if str(i).strip()]
    rows = {
        r.image_id: r for r in
        db.query(ImageScale).filter(ImageScale.image_id.in_(ids)).all()
    } if ids else {}
    missing_cal: List[str] = []
    unverified: List[str] = []
    needs_review: List[str] = []
    for iid in ids:
        row = rows.get(iid)
        if not scale_info_from_row(row).is_calibrated:
            missing_cal.append(iid)
            continue
        if not row.scale_verified:
            unverified.append(iid)
        if row.review_status == "needs_review":
            needs_review.append(iid)
    total = len(ids)
    calibrated = total - len(missing_cal)
    return {
        "all_calibrated": total == 0 or len(missing_cal) == 0,
        "all_ready": total == 0 or len(missing_cal) == 0,
        "calibrated_count": calibrated,
        "all_verified": total == 0 or (not missing_cal and not unverified),
        "verified_count": calibrated - len(unverified),
        "total": total,
        "missing_image_ids": missing_cal,
        "missing_verification_image_ids": unverified,
        "needs_review_image_ids": needs_review,
    }


def scale_review_pending(db: Session, image_ids: List[str]) -> List[str]:
    """List of image IDs whose scale bar is pending check (shown when statistics run)"""
    return check_images_scale_status(db, image_ids)["needs_review_image_ids"]
