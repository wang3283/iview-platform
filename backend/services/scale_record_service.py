# Single entry point for writing scale bar records: validate -> unit normalization -> pixel size -> record source/time/operator -> plausibility check
"""All scale bar writes (OCR, upload preset reading, two-point, manual, file header, SBFSEM stack) go through record_scale.

Reading source priority: endpoint / manual (manual pixel length + reading) > preset (user reading) > header > ocr.
"""
from __future__ import annotations

from datetime import datetime
from math import log
from statistics import median
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import or_
from sqlalchemy.orm import Session

import config
from models.mysql.image import Image, ImageScale
from utils.errors import BizError, ERR_PARAM_INVALID
from utils.scale_bar_detect import ocr_unit_explicit
from utils.scale_util import compute_pixel_size_um, normalize_length_unit

REVIEW_OK = "ok"
REVIEW_NEEDS = "needs_review"
USER_PIXEL_SOURCES = ("endpoint", "manual")
USER_READING_SOURCES = ("endpoint", "manual", "preset")
_LEGACY_METHOD_SOURCE = {"auto": "ocr"}


def row_reading_source(row: Optional[ImageScale]) -> Optional[str]:
    """Reading source; for legacy rows without reading_source, infer from calibration_method

    Args:
        row: ImageScale or None
    """
    if row is None:
        return None
    if row.reading_source:
        return row.reading_source
    method = row.calibration_method
    return _LEGACY_METHOD_SOURCE.get(method, method)


def validate_reading(pixel_length: Any, real_length: Any, unit: Any) -> Tuple[float, float, str]:
    """Validate manual input: pixel length and reading must be > 0, unit must be recognizable

    Returns:
        (pixel_length, real_length, canonical unit)
    """
    try:
        px = float(pixel_length)
        real = float(real_length)
    except (TypeError, ValueError):
        raise BizError(ERR_PARAM_INVALID, "Scale bar pixel length and reading must be numbers")
    if px <= 0:
        raise BizError(ERR_PARAM_INVALID, "Scale bar pixel length must be greater than 0")
    if real <= 0:
        raise BizError(ERR_PARAM_INVALID, "Scale bar reading must be greater than 0")
    norm = normalize_length_unit(unit)
    if norm is None:
        raise BizError(ERR_PARAM_INVALID, f"Unrecognized scale bar unit: {unit} (supported: nm / μm / mm)")
    return px, real, norm


def to_original_pixels(pixel_length: float, base_image_width: Optional[float],
                       original_width: Optional[float]) -> float:
    """Convert points picked on a scaled base image (two-point calibration) to native-image pixels

    Args:
        pixel_length: pixel distance on the base image
        base_image_width: width of the base image used for picking (pixels); if empty, treated as the native image
        original_width: native image width
    """
    if base_image_width and original_width and base_image_width > 0:
        return float(pixel_length) * float(original_width) / float(base_image_width)
    return float(pixel_length)


def _xy(pt: Any) -> Optional[Tuple[float, float]]:
    """{x, y} or [x, y] -> (x, y); None if invalid"""
    try:
        if isinstance(pt, dict):
            return float(pt["x"]), float(pt["y"])
        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
            return float(pt[0]), float(pt[1])
    except (KeyError, TypeError, ValueError):
        return None
    return None


def with_bar_endpoints(bar_box: Optional[Dict[str, Any]], pixel_length: float,
                       original_width: Optional[float]) -> Optional[Dict[str, Any]]:
    """Write the scale bar line endpoints (native pixels) to bar_box["endpoints"] = [[x1, y1], [x2, y2]]

    - Two-point calibration: p1/p2 are base-image coordinates, converted to native by base_image_width
    - Auto detection: horizontal scale bar; take the left end of the bounding box + pixel length, y at the box midline

    Args:
        bar_box: original bar_box (not modified)
        pixel_length: scale bar pixel length (native pixels)
        original_width: native image width
    """
    if not isinstance(bar_box, dict):
        return bar_box
    box = dict(bar_box)
    p1, p2 = _xy(box.get("p1")), _xy(box.get("p2"))
    if p1 and p2:
        base_w = box.get("base_image_width")
        k = float(original_width) / float(base_w) if (base_w and original_width) else 1.0
        box["endpoints"] = [[round(p1[0] * k, 2), round(p1[1] * k, 2)],
                            [round(p2[0] * k, 2), round(p2[1] * k, 2)]]
    elif all(isinstance(box.get(key), (int, float)) for key in ("x", "y", "h")) and pixel_length:
        ym = round(float(box["y"]) + float(box["h"]) / 2.0, 2)
        x1 = float(box["x"])
        box["endpoints"] = [[round(x1, 2), ym], [round(x1 + float(pixel_length), 2), ym]]
    return box


def _microscope_constant(db: Session, img: Image) -> Tuple[Optional[float], str, float]:
    """Reference constant (μm) of pixel size x image width x magnification for the same microscope

    Returns:
        (constant, source description, tolerance); (None, "", default tolerance) if there are too few samples
    """
    history_tol = float(getattr(config, "SCALE_CONSTANT_TOLERANCE", 0.20))
    code = (img.microscope_code or "").strip()
    if not code:
        return None, "", history_tol
    presets = getattr(config, "SCALE_MICROSCOPE_CONSTANT_UM", {}) or {}
    preset_tol = float(getattr(config, "SCALE_PRESET_CONSTANT_TOLERANCE", 0.05))
    tol_by_key = getattr(config, "SCALE_PRESET_CONSTANT_TOLERANCE_BY_KEY", {}) or {}
    for key in (f"{code}@{int(img.width or 0)}", code):
        if presets.get(key):
            return float(presets[key]), f"{key} instrument reference constant", float(tol_by_key.get(key, preset_tol))
    rows = (
        db.query(ImageScale.pixel_size_um, Image.width, Image.magnification)
        .join(Image, Image.image_id == ImageScale.image_id)
        .filter(
            Image.microscope_code == code,
            Image.magnification > 0,
            Image.width > 0,
            ImageScale.pixel_size_um > 0,
            ImageScale.image_id != img.image_id,
            or_(ImageScale.review_status.is_(None), ImageScale.review_status != REVIEW_NEEDS),
        )
        .order_by(ImageScale.id.desc())
        .limit(500)
        .all()
    )
    values = [float(ps) * float(w) * float(m) for ps, w, m in rows]
    if len(values) < int(getattr(config, "SCALE_CONSTANT_MIN_PEERS", 5)):
        return None, "", history_tol
    return median(values), f"Median of {len(values)} images from the same microscope", history_tol


def reference_constant(db: Session, img: Image) -> Tuple[Optional[float], str, float]:
    """Instrument reference constant (μm) and tolerance: config instrument@width > instrument > median of same-microscope history

    Args:
        db: Session
        img: Image
    """
    return _microscope_constant(db, img)


def choose_ocr_reading(db: Session, img: Image, det: Dict[str, Any]) -> Tuple[Any, Any, List[str]]:
    """Choose between the reading near the scale bar and the full-text footer reading; returns (reading, unit, reasons to check)

    - Both have units but disagree: with magnification and a reference constant take the one closer to the constant, otherwise keep the reading near the bar; both flagged for checking
    - No unit-bearing reading near the bar and reading taken from the footer: no flag if magnification x constant check passes, otherwise flag to check the bar position

    Args:
        db: Session
        img: Image (magnification already filled in)
        det: _scale_detection result
    """
    real, unit = det.get("real_length"), det.get("unit")
    px = det.get("pixel_length")
    reasons: List[str] = []
    mag = float(img.magnification or 0) if img is not None else 0.0
    ref, ref_src, tol = reference_constant(db, img) if (img is not None and mag > 0) else (None, "", 0.0)

    def _deviation(value, value_unit):
        """Ratio of (pixel size x image width x magnification) for this reading to the reference constant (None if it cannot be computed)"""
        if not (ref and px and value and value_unit and img.width):
            return None
        ps = compute_pixel_size_um(px, value, value_unit)
        return (ps * img.width * mag / ref) if ps else None

    footer = det.get("footer_scale")
    if det.get("reading_conflict") and footer:
        local_dev = _deviation(real, unit)
        footer_dev = _deviation(footer[0], footer[1])
        msg = (f"Reading near scale bar {float(real):g} {unit} vs footer text reading "
               f"{float(footer[0]):g} {footer[1]} do not match")
        if local_dev and footer_dev and abs(log(footer_dev)) < abs(log(local_dev)):
            real, unit = footer
            reasons.append(f"{msg}; per {ref_src}, using footer reading")
        elif local_dev and footer_dev:
            reasons.append(f"{msg}; per {ref_src}, using reading near scale bar")
        else:
            reasons.append(f"{msg}; using reading near scale bar")
    elif det.get("reading_from") == "footer":
        dev = _deviation(real, unit)
        if dev is None or abs(dev - 1) > tol:
            local_raw = str(det.get("local_raw_text") or "").strip()
            reasons.append(
                "No unit-bearing reading found near the scale bar"
                + (f' (raw text "{local_raw[:20]}")' if local_raw else "")
                + "; reading taken from footer text, please check the scale bar position"
            )
    return real, unit, reasons


def evaluate_scale_review(db: Session, row: ImageScale, img: Optional[Image] = None,
                          extra_reasons: Optional[List[str]] = None) -> List[str]:
    """Plausibility check; result is written to row.review_status / review_reason

    Args:
        db: Session
        row: ImageScale (pixel_size_um already written)
        img: matching Image; queried if empty
        extra_reasons: problems already found by the caller (e.g. user reading conflicts with OCR)

    Returns:
        list of reasons to check (empty means passed)
    """
    reasons: List[str] = list(extra_reasons or [])
    ps = row.pixel_size_um
    source = row_reading_source(row)
    if source == "ocr" and row.ocr_raw_text and not ocr_unit_explicit(row.ocr_raw_text):
        reasons.append("OCR text has no recognized unit; reading assumed to be μm")
    if ps and ps > 0:
        lo, hi = getattr(config, "SCALE_PIXEL_SIZE_RANGE_UM", (1e-5, 50.0))
        if ps < lo or ps > hi:
            reasons.append(f"Pixel size {ps:.6g} μm/px outside plausible range [{lo:g}, {hi:g}]")
        header = row.header_pixel_size_um
        tol_h = float(getattr(config, "SCALE_HEADER_TOLERANCE", 0.05))
        if header and header > 0 and source != "header" and abs(ps / header - 1) > tol_h:
            reasons.append(f"Differs from header pixel size {header:.6g} μm/px by {abs(ps / header - 1):.0%}")
        if img is None:
            img = db.query(Image).filter(Image.image_id == row.image_id).first()
        if img and img.magnification and img.magnification > 0 and img.width and img.width > 0:
            ref, ref_src, tol = _microscope_constant(db, img)
            if ref:
                k = ps * img.width * img.magnification
                if abs(k / ref - 1) > tol:
                    reasons.append(
                        f"Pixel size x image width x magnification = {k:.4g} μm; differs from {ref_src} {ref:.4g} μm by {abs(k / ref - 1):.1%} (tolerance {tol:.0%})"
                    )
    row.review_status = REVIEW_NEEDS if reasons else REVIEW_OK
    row.review_reason = "; ".join(reasons)[:500] if reasons else None
    return reasons


def record_scale(db: Session, image_id: str, *,
                 pixel_length: Any,
                 real_length: Any,
                 unit: Any,
                 source: str,
                 user_id: Optional[str] = None,
                 method: Optional[str] = None,
                 ocr_text: Optional[str] = None,
                 strategy: Optional[str] = None,
                 bar_box: Optional[Dict[str, Any]] = None,
                 extra_reasons: Optional[List[str]] = None,
                 img: Optional[Image] = None) -> ImageScale:
    """Write one scale bar reading (the only DB write entry), without commit

    Args:
        db: Session
        image_id: image ID
        pixel_length: scale bar pixel length (native pixels)
        real_length: reading
        unit: unit (auto-normalized, including µm)
        source: reading source ocr/preset/endpoint/manual/header/stack
        user_id: operator; empty is recorded as system
        method: calibration_method; defaults to source if empty
        ocr_text: raw OCR text
        strategy: strategy that hit in detection
        bar_box: scale bar line coordinates
        extra_reasons: extra reasons to check
        img: matching Image (optional)

    Returns:
        ImageScale row
    """
    px, real, norm_unit = validate_reading(pixel_length, real_length, unit)
    row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    if not row:
        row = ImageScale(image_id=image_id)
        db.add(row)
    pixel_size = compute_pixel_size_um(px, real, norm_unit)
    old = row.pixel_size_um
    if old is None or abs(float(old) - pixel_size) > 1e-12 * max(1.0, abs(pixel_size)):
        row.scale_verified = False
        row.scale_verified_by = None
        row.scale_verified_at = None
    row.scale_bar_pixel_length = px
    row.scale_bar_real_length = real
    row.scale_bar_unit = norm_unit
    row.pixel_size_um = pixel_size
    row.reading_source = source
    row.calibration_method = method or source
    row.calibration_user = user_id or "system"
    row.calibration_time = datetime.now()
    row.ocr_raw_text = (str(ocr_text).strip()[:500] or None) if ocr_text else None
    row.detect_strategy = strategy
    if img is None:
        img = db.query(Image).filter(Image.image_id == image_id).first()
    row.bar_box = with_bar_endpoints(bar_box, px, img.width if img else None)
    db.flush()
    evaluate_scale_review(db, row, img=img, extra_reasons=extra_reasons)
    return row


def readings_conflict(a_real: Any, a_unit: Any, b_real: Any, b_unit: Any,
                      rel_tol: float = 0.01) -> bool:
    """Whether two readings (converted to μm) disagree; False if either is invalid"""
    a = compute_pixel_size_um(1.0, a_real, a_unit)
    b = compute_pixel_size_um(1.0, b_real, b_unit)
    if not a or not b:
        return False
    return abs(a / b - 1) > rel_tol
