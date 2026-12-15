"""ingest_svc_scale — split from ingest_service (behavior unchanged)"""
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
from utils.scale_ocr import ocr_scale_label_from_path
from utils.sample_tags import build_sample_tags_from_metadata
try:
    import imagehash  # type: ignore
    _HAS_IMAGEHASH = True
except Exception:  # pragma: no cover
    _HAS_IMAGEHASH = False
import config

from services.ingest_svc_common import logger

def _scale_detection(abs_path: str) -> Dict[str, Any]:
    """Multi-strategy scale bar detection: pixel length, OCR reading, matched strategy, scale bar coordinates

    Returns:
        {pixel_length, real_length, unit, ocr_raw_text, strategy, region}
    """
    from utils.scale_bar_detect import detect_scale_bar, supplement_scale_ocr
    det = detect_scale_bar(abs_path)
    if det.get("pixel_length") and not (det.get("real_length") and det.get("unit")):
        supplement_scale_ocr(abs_path, det)
    out = {
        "pixel_length": det.get("pixel_length"),
        "real_length": det.get("real_length"),
        "unit": det.get("unit"),
        "ocr_raw_text": det.get("ocr_raw_text"),
        "strategy": det.get("method"),
        "region": det.get("region"),
        "magnification": det.get("magnification"),
        "footer_scale": det.get("footer_scale"),
        "reading_from": det.get("reading_from"),
        "reading_conflict": det.get("reading_conflict"),
        "local_raw_text": det.get("local_raw_text"),
    }
    if det.get("reading_from") == "footer" and out["strategy"]:
        out["strategy"] = f"{out['strategy']}+footer"
    if out["pixel_length"]:
        return out
    region = _find_scale_bar_region(abs_path)
    if not region:
        return out
    out["pixel_length"] = region["pixel_length"]
    out["strategy"] = "white_bar_legacy"
    out["region"] = {k: region[k] for k in ("x", "y", "w", "h")}
    ocr = ocr_scale_label_from_path(abs_path, region)
    out["ocr_raw_text"] = ocr.get("raw_text")
    if ocr.get("parsed"):
        out["real_length"] = float(ocr["real_length"])
        out["unit"] = str(ocr["unit"])
    else:
        from utils.scale_bar_detect import supplement_scale_ocr
        stub = {"pixel_length": region["pixel_length"], "region": region}
        supplement_scale_ocr(abs_path, stub)
        out["real_length"] = stub.get("real_length")
        out["unit"] = stub.get("unit")
        out["ocr_raw_text"] = stub.get("ocr_raw_text") or out["ocr_raw_text"]
    return out


def _header_pixel_size(db: Session, img: Image) -> Optional[float]:
    """Pixel size (μm/px) from the raw file header; None if unreadable"""
    from utils.scale_header import read_header_pixel_size_um
    try:
        return read_header_pixel_size_um(absolute_media_path(img.file_path))
    except Exception as exc:
        logger.warning("header pixel size failed image_id=%s: %s", img.image_id, exc)
        return None


def auto_detect_scale(image_id: str, db: Optional[Session] = None,
                      force: bool = False) -> Dict[str, Any]:
    """Auto-detect scale bar pixel length + OCR reading and calibrate via record_scale

    Reading priority: user reading (upload preset / two-point / manual) > OCR; on conflict the user reading is used and flagged "to check".
    Images already calibrated manually (two-point/manual) are not overwritten by default; with force=True (user clicks "auto detect") the pixel length is detected again.
    The header pixel size is also read: used as the reading source when there is no scale bar, and for cross-checking when there is.

    Args:
        image_id: image ID
        db: optional Session (created and committed internally if omitted)
        force: whether to overwrite the manual pixel length

    Returns:
        {pixel_detected, ocr_applied, is_calibrated, scale_bar_*, pixel_size_um,
         calibration_method, ocr_raw_text, reading_source, review_status, review_reason}
    """
    from services.scale_record_service import (
        USER_PIXEL_SOURCES, USER_READING_SOURCES, choose_ocr_reading, readings_conflict,
        record_scale, row_reading_source, with_bar_endpoints,
    )
    result: Dict[str, Any] = {
        "pixel_detected": False,
        "ocr_applied": False,
        "is_calibrated": False,
        "scale_bar_pixel_length": None,
        "scale_bar_real_length": None,
        "scale_bar_unit": None,
        "pixel_size_um": None,
        "calibration_method": None,
        "ocr_raw_text": None,
    }
    own_session = db is None
    if own_session:
        db = SessionLocal()
    try:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            return result
        row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
        src = row_reading_source(row)
        user_calibrated = bool(row and src in USER_PIXEL_SOURCES
                               and row.pixel_size_um and row.pixel_size_um > 0)

        abs_path = get_inference_image_abs(db, image_id)
        det = _scale_detection(abs_path)
        header_ps = _header_pixel_size(db, img)
        bar_px = det["pixel_length"]
        ocr_real, ocr_unit = det["real_length"], det["unit"]
        result["ocr_raw_text"] = det["ocr_raw_text"]

        # The magnification read from the footer is written back to the image (existing manual values are kept) for plausibility checks
        if det.get("magnification") and not (img.magnification and img.magnification > 0):
            img.magnification = float(det["magnification"])

        if header_ps and not row:
            row = ImageScale(image_id=image_id)
            db.add(row)
        if row is not None and header_ps:
            row.header_pixel_size_um = header_ps

        if user_calibrated and not force:
            out = _scale_summary_dict(row, image_id, {"user_calibration_kept": True,
                                                       "ocr_raw_text": det["ocr_raw_text"]})
            if own_session:
                db.commit()
            else:
                db.flush()
            return out

        user_reading = None
        if row is not None and src in USER_READING_SOURCES and row.scale_bar_real_length:
            user_reading = (row.scale_bar_real_length, row.scale_bar_unit or "μm")

        common = dict(user_id=None, ocr_text=det["ocr_raw_text"], strategy=det["strategy"],
                      bar_box=det["region"], img=img)
        if bar_px and user_reading:
            reasons = []
            if ocr_real and ocr_unit and readings_conflict(user_reading[0], user_reading[1],
                                                           ocr_real, ocr_unit):
                reasons.append(f"User reading {user_reading[0]:g} {user_reading[1]} vs OCR reading "
                               f"{float(ocr_real):g} {ocr_unit} differ; user reading used")
            row = record_scale(db, image_id, pixel_length=bar_px, real_length=user_reading[0],
                               unit=user_reading[1], source="preset", extra_reasons=reasons,
                               **common)
        elif bar_px and ocr_real and ocr_unit:
            ocr_real, ocr_unit, reasons = choose_ocr_reading(db, img, det)
            row = record_scale(db, image_id, pixel_length=bar_px, real_length=ocr_real,
                               unit=ocr_unit, source="ocr", extra_reasons=reasons or None, **common)
            result["ocr_applied"] = True
        elif header_ps:
            ref_px = float(bar_px or img.width or 1000)
            row = record_scale(db, image_id, pixel_length=ref_px, real_length=header_ps * ref_px,
                               unit="μm", source="header", **common)
        elif bar_px:
            if row is None:
                row = ImageScale(image_id=image_id)
                db.add(row)
            row.scale_bar_pixel_length = float(bar_px)
            row.ocr_raw_text = (str(det["ocr_raw_text"]).strip()[:500] or None) \
                if det["ocr_raw_text"] else None
            row.detect_strategy = det["strategy"]
            row.bar_box = with_bar_endpoints(det["region"], float(bar_px), img.width)

        if bar_px:
            quality = db.query(ImageQuality).filter(ImageQuality.image_id == image_id).first()
            if quality:
                quality.scale_bar_detected = True
                quality.has_scale_bar = True

        if own_session:
            db.commit()
        else:
            db.flush()
        if row is None:
            return result
        out = _scale_summary_dict(row, image_id, {"ocr_raw_text": det["ocr_raw_text"]})
        out["pixel_detected"] = bool(bar_px) or out["pixel_detected"]
        out["ocr_applied"] = result["ocr_applied"]
        return out
    finally:
        if own_session:
            db.close()

def ensure_image_scale(db: Session, image_id: str) -> Dict[str, Any]:
    """If the image is not yet scale-calibrated, auto-detect pixel length + OCR/preset reading and calibrate

    Args:
        db: Session (shared with the caller so AI inference/contour correction stays in the same transaction context)
        image_id: image ID

    Returns:
        scale summary; with skipped=True if already calibrated
    """
    scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    if scale and scale.pixel_size_um and scale.pixel_size_um > 0:
        return {
            "pixel_detected": True,
            "is_calibrated": True,
            "scale_bar_pixel_length": scale.scale_bar_pixel_length,
            "scale_bar_real_length": scale.scale_bar_real_length,
            "scale_bar_unit": scale.scale_bar_unit,
            "pixel_size_um": scale.pixel_size_um,
            "calibration_method": scale.calibration_method,
            "skipped": True,
        }
    # Scale bar pixel length exists but no physical reading yet: in batch AI ingest, do not re-run OCR for every contour
    if scale and scale.scale_bar_pixel_length:
        return {
            "pixel_detected": True,
            "is_calibrated": False,
            "scale_bar_pixel_length": scale.scale_bar_pixel_length,
            "scale_bar_real_length": scale.scale_bar_real_length,
            "scale_bar_unit": scale.scale_bar_unit,
            "pixel_size_um": scale.pixel_size_um,
            "calibration_method": scale.calibration_method,
            "skipped": True,
        }
    out = auto_detect_scale(image_id, db=db)
    db.expire_all()
    scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    if scale:
        out["scale_bar_pixel_length"] = scale.scale_bar_pixel_length
        out["scale_bar_real_length"] = scale.scale_bar_real_length
        out["scale_bar_unit"] = scale.scale_bar_unit
        out["pixel_size_um"] = scale.pixel_size_um
        out["is_calibrated"] = bool(scale.pixel_size_um and scale.pixel_size_um > 0)
        out["calibration_method"] = scale.calibration_method
    return out

def _scale_summary_dict(scale: Optional[ImageScale], image_id: str,
                        extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Convert an ImageScale row to an API summary (all fields JSON-safe types)"""
    out: Dict[str, Any] = {
        "image_id": image_id,
        "pixel_detected": bool(scale and scale.scale_bar_pixel_length),
        "is_calibrated": bool(
            scale and scale.pixel_size_um and scale.pixel_size_um > 0
        ),
        "scale_bar_pixel_length": json_safe(
            scale.scale_bar_pixel_length if scale else None
        ),
        "scale_bar_real_length": json_safe(
            scale.scale_bar_real_length if scale else None
        ),
        "scale_bar_unit": json_safe(scale.scale_bar_unit if scale else None),
        "pixel_size_um": json_safe(scale.pixel_size_um if scale else None),
        "calibration_method": json_safe(
            scale.calibration_method if scale else None
        ),
        "scale_verified": bool(scale and scale.scale_verified),
        "scale_verified_by": json_safe(
            scale.scale_verified_by if scale else None
        ),
        "scale_verified_at": (
            scale.scale_verified_at.isoformat()
            if scale and scale.scale_verified_at else None
        ),
        "is_scale_ready": bool(
            scale and scale.pixel_size_um and scale.pixel_size_um > 0
        ),
        "reading_source": json_safe(scale.reading_source if scale else None),
        "ocr_raw_text": json_safe(scale.ocr_raw_text if scale else None),
        "detect_strategy": json_safe(scale.detect_strategy if scale else None),
        "bar_box": json_safe(scale.bar_box if scale else None),
        "header_pixel_size_um": json_safe(scale.header_pixel_size_um if scale else None),
        "review_status": json_safe(scale.review_status if scale else None),
        "review_reason": json_safe(scale.review_reason if scale else None),
        "needs_review": bool(scale and scale.review_status == "needs_review"),
        "calibration_user": json_safe(scale.calibration_user if scale else None),
        "calibration_time": (
            scale.calibration_time.isoformat()
            if scale and scale.calibration_time else None
        ),
    }
    if extra:
        out.update({k: json_safe(v) for k, v in extra.items()})
    return out

def set_scale_label(db: Session, image_id: str, *,
                    scale_bar_real_length: float,
                    scale_bar_unit: str = "μm",
                    user_id: Optional[str] = None,
                    scale_bar_pixel_length: Optional[float] = None,
                    base_image_width: Optional[float] = None,
                    bar_points: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Record the actual scale bar reading (e.g. 10 μm) and complete calibration with the pixel length

    The user reading takes priority: it is stored as-is and not overwritten by the OCR reading; on conflict with existing OCR text it is flagged "to check".
    Pixel length source priority: front-end two-point calibration > existing stored value > auto detection.
    If two-point calibration picks points on a scaled base image, they are converted to native pixels via base_image_width.

    Args:
        db: Session
        image_id: image ID
        scale_bar_real_length: actual length represented by the scale bar (>0)
        scale_bar_unit: nm/μm/mm (including µm)
        user_id: operating user
        scale_bar_pixel_length: optional, pixel distance between the two ends marked by the user
        base_image_width: optional, width of the base image used for picking (pixels)
        bar_points: optional, two-point coordinates {p1, p2} (base-image coordinates)

    Returns:
        latest scale info (including is_calibrated, review_status)
    """
    from services.scale_record_service import (
        readings_conflict, record_scale, to_original_pixels, validate_reading,
    )
    from utils.scale_ocr import parse_scale_label

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found")
    _px, real, unit = validate_reading(1.0, scale_bar_real_length, scale_bar_unit or "μm")

    if scale_bar_pixel_length is not None:
        px = to_original_pixels(float(scale_bar_pixel_length), base_image_width, img.width)
        box = dict(bar_points or {})
        if base_image_width:
            box["base_image_width"] = float(base_image_width)
        record_scale(db, image_id, pixel_length=px, real_length=real, unit=unit,
                     source="endpoint", user_id=user_id, bar_box=box or None, img=img)
    else:
        scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
        if scale and scale.scale_bar_pixel_length and scale.scale_bar_pixel_length > 0:
            reasons = []
            ocr = parse_scale_label(scale.ocr_raw_text or "")
            if ocr and readings_conflict(real, unit, ocr[0], ocr[1]):
                reasons.append(f"User reading {real:g} {unit} vs OCR reading {ocr[0]:g} {ocr[1]} differ, "
                               "user reading used")
            record_scale(db, image_id, pixel_length=scale.scale_bar_pixel_length,
                         real_length=real, unit=unit, source="preset", user_id=user_id,
                         ocr_text=scale.ocr_raw_text, strategy=scale.detect_strategy,
                         bar_box=scale.bar_box, extra_reasons=reasons, img=img)
        else:
            if not scale:
                scale = ImageScale(image_id=image_id)
                db.add(scale)
            scale.scale_bar_real_length = real
            scale.scale_bar_unit = unit
            scale.reading_source = "preset"
            scale.calibration_method = "preset"
            scale.calibration_user = user_id
            scale.calibration_time = datetime.now()
            db.flush()
            try:
                auto_detect_scale(image_id, db=db)
            except Exception as exc:
                logger.warning(
                    "Auto scale bar detection failed image_id=%s: %s", image_id, exc, exc_info=True
                )

    db.commit()
    scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    return _scale_summary_dict(scale, image_id)

def verify_image_scale(db: Session, image_id: str, *,
                       user_id: Optional[str] = None,
                       verified: bool = True) -> Dict[str, Any]:
    """Manually confirm the scale bar is reviewed (required after calibration before AI recognition/statistics)

    Args:
        db: Session
        image_id: image ID
        user_id: reviewer
        verified: True to confirm / False to revoke review

    Returns:
        latest scale summary
    """
    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found")

    scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    if not scale or not scale.pixel_size_um or scale.pixel_size_um <= 0:
        raise BizError(ERR_PARAM_INVALID, "Complete scale bar calibration before review")

    scale.scale_verified = bool(verified)
    if verified:
        scale.scale_verified_by = user_id
        scale.scale_verified_at = datetime.now()
        if scale.review_status == "needs_review":
            scale.review_status = "ok"
            scale.review_reason = ("Manually verified; original note: " + (scale.review_reason or ""))[:500]
    else:
        from services.scale_record_service import evaluate_scale_review
        scale.scale_verified_by = None
        scale.scale_verified_at = None
        evaluate_scale_review(db, scale, img=img)
    db.commit()
    db.refresh(scale)
    return _scale_summary_dict(scale, image_id)

def _find_scale_bar_region(abs_path: str) -> Optional[Dict[str, float]]:
    """Detect the bottom scale bar region

    Args:
        abs_path: absolute image path

    Returns:
        {pixel_length, x, y, w, h} or None
    """
    img = imread_gray(abs_path)
    if img is None:
        return None
    h, w = img.shape
    y0 = int(h * 0.75)
    bottom = img[y0:, :]
    _, thr = cv2.threshold(bottom, 220, 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (60, 1))
    horiz = cv2.morphologyEx(thr, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    best_rect = None
    for c in contours:
        x, y, ww, hh = cv2.boundingRect(c)
        if ww > w * 0.05 and hh < 15:
            if best is None or ww > best:
                best = ww
                best_rect = (x, y, ww, hh)
    if best is None or best_rect is None:
        return None
    x, y, ww, hh = best_rect
    return {
        "pixel_length": float(best),
        "x": float(x),
        "y": float(y0 + y),
        "w": float(ww),
        "h": float(hh),
    }

def _detect_scale_bar_pixel_length(abs_path: str) -> Optional[float]:
    """Try to detect the pixel length of the bottom white scale bar

    Args:
        abs_path: absolute image path

    Returns:
        pixel length (float) or None
    """
    region = _find_scale_bar_region(abs_path)
    return region["pixel_length"] if region else None

def manual_calibrate_scale(db: Session, image_id: str,
                           scale_bar_pixel_length: float,
                           scale_bar_real_length: float,
                           scale_bar_unit: str,
                           user_id: str,
                           base_image_width: Optional[float] = None) -> Dict[str, Any]:
    """Submit manual scale bar calibration (value > 0, unit normalized, time and operator recorded)

    Args:
        db: Session
        image_id: image ID
        scale_bar_pixel_length: pixel length of the line segment drawn by the user on the image
        scale_bar_real_length: actual length
        scale_bar_unit: unit nm/μm/mm (including µm)
        user_id: operating user
        base_image_width: optional, width of the base image used for picking, for conversion to native pixels

    Returns:
        scale info dict
    """
    from services.scale_record_service import record_scale, to_original_pixels, validate_reading

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found")
    px, real, unit = validate_reading(scale_bar_pixel_length, scale_bar_real_length, scale_bar_unit)
    px = to_original_pixels(px, base_image_width, img.width)
    box = {"base_image_width": float(base_image_width)} if base_image_width else None
    scale = record_scale(db, image_id, pixel_length=px, real_length=real, unit=unit,
                         source="manual", user_id=user_id, bar_box=box, img=img)
    db.commit()
    db.refresh(scale)
    return _scale_summary_dict(scale, image_id)
