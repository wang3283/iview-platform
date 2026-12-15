"""Scale bar detection strategies combining detect_rect.py and ingest, shared by upload and AI inference."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from utils.image_io import imread_bgr, imread_gray
from utils.log_util import get_logger
from utils.scale_ocr import (
    crop_scale_label_region,
    ocr_scale_label_from_crop,
    ocr_scale_label_from_path,
    parse_scale_label,
)

logger = get_logger("scale_bar_detect")

_SCALE_NUM_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(nm|um|μm|mm|µm|micron|microns)?",
    re.IGNORECASE,
)


_UNIT_TOKEN_RE = re.compile(r"(nm|um|μm|µm|mm|micron|nanometer|micrometer)",
                            re.IGNORECASE)


def ocr_unit_explicit(text: Optional[str]) -> bool:
    """Whether the OCR text explicitly contains a length unit; when False, the reading unit is assumed to be um and needs manual verification

    Args:
        text: raw OCR text
    """
    if not text:
        return False
    return bool(_UNIT_TOKEN_RE.search(str(text).replace(" ", "")))


def _parse_scale_um(text: str) -> Optional[Tuple[float, str]]:
    """Parse OCR text into (real length, unit)"""
    parsed = parse_scale_label(text or "")
    if parsed:
        return parsed
    if not text:
        return None
    cleaned = text.replace(" ", "").replace("u", "μ").replace("µ", "μ")
    match = _SCALE_NUM_RE.search(cleaned)
    if not match:
        return None
    value = float(match.group(1))
    unit_raw = (match.group(2) or "μm").lower().replace("µ", "μ")
    if unit_raw == "nm":
        return value, "nm"
    if unit_raw == "mm":
        return value, "mm"
    return value, "μm"


def _ocr_scale_text(crop_bgr: np.ndarray) -> Optional[Tuple[float, str, str]]:
    """OCR a cropped region; returns (length, unit, raw_text)"""
    if crop_bgr is None or crop_bgr.size == 0:
        return None
    ocr = ocr_scale_label_from_crop(crop_bgr)
    if ocr.get("parsed"):
        return float(ocr["real_length"]), str(ocr["unit"]), str(ocr.get("raw_text") or "")
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    up = cv2.resize(gray, None, fx=3.0, fy=3.0, interpolation=cv2.INTER_CUBIC)
    try:
        import pytesseract
        for img_bin in [up, 255 - up]:
            _, bin_img = cv2.threshold(img_bin, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            raw = pytesseract.image_to_string(
                bin_img,
                config="--psm 7 --oem 3 -l eng -c tessedit_char_whitelist=0123456789.nNmMμuµ",
            )
            parsed = _parse_scale_um(raw)
            if parsed:
                return parsed[0], parsed[1], raw.strip()
    except Exception as exc:
        logger.debug("Tesseract OCR failed: %s", exc)
    return None


def _find_dark_footer_band(gray: np.ndarray) -> Optional[Tuple[int, int]]:
    """Locate the black metadata strip at the bottom (Hitachi, etc.)

    Returns:
        (y0, y1) closed-open row range; y0 is the start row
    """
    if gray is None or gray.size == 0:
        return None
    h, _w = gray.shape
    row_mean = gray.mean(axis=1)
    dark_rows = np.where(row_mean < 45)[0]
    if dark_rows.size < 8:
        return None
    # Take the bottom-most contiguous dark region
    y1 = h
    y0 = int(dark_rows[0])
    for i in range(len(dark_rows) - 1, 0, -1):
        if dark_rows[i] - dark_rows[i - 1] <= 2:
            y0 = int(dark_rows[i - 1])
        else:
            break
    if y1 - y0 < 8:
        return None
    return y0, y1


def _tick_span_in_footer(footer_gray: np.ndarray) -> Optional[Tuple[float, int, int, int, int]]:
    """Detect the horizontal span of tick lines inside the footer gray strip"""
    if footer_gray is None or footer_gray.size == 0:
        return None
    fh, fw = footer_gray.shape
    _, bin_white = cv2.threshold(footer_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    vert = cv2.morphologyEx(
        bin_white,
        cv2.MORPH_OPEN,
        cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, fh // 3))),
    )
    col_sum = vert.sum(axis=0).astype(np.float32)
    if col_sum.max() <= 0:
        return None
    thresh = col_sum.max() * 0.4
    xs = np.where(col_sum >= thresh)[0]
    if xs.size < 3:
        return None
    groups: List[List[int]] = [[int(xs[0])]]
    for x in xs[1:]:
        if x - groups[-1][-1] <= 4:
            groups[-1].append(int(x))
        else:
            groups.append([int(x)])
    if len(groups) < 3:
        return None
    centers = [int(np.mean(g)) for g in groups]
    span = float(centers[-1] - centers[0])
    if span < 25 or span > fw * 0.98:
        return None
    x0, x1 = centers[0], centers[-1]
    row_sum = vert.sum(axis=1)
    active = np.where(row_sum > fw * 255 * 0.02)[0]
    if active.size == 0:
        ty, th = 0, max(1, fh - 1)
    else:
        ty = int(active[0])
        th = max(1, int(active[-1]) - ty)
    tw = max(1, x1 - x0)
    return span, x0, ty, tw, th


def _find_horizontal_bar_in_band(gray_band: np.ndarray, img_w: int,
                                y_offset: int) -> Optional[Tuple[float, int, int, int, int]]:
    """Find the widest horizontal scale bar in the bottom strip of the image (any left/right/center position)

    Args:
        gray_band: gray crop of the bottom strip
        img_w: original image width (for ratio thresholds)
        y_offset: y start of the strip in the original image

    Returns:
        (pixel_length, x, y, w, h) or None
    """
    h, w = gray_band.shape
    if h < 4 or w < 20:
        return None
    min_len = max(30.0, img_w * 0.04)
    max_len = img_w * 0.92
    kernels = (
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(20, w // 25), 1)),
        cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, w // 15), 1)),
    )
    bin_variants: List[np.ndarray] = []
    for thr in (210, 190, 170):
        _, b = cv2.threshold(gray_band, thr, 255, cv2.THRESH_BINARY)
        bin_variants.append(b)
    _, otsu = cv2.threshold(gray_band, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if float(gray_band.mean()) < 115:
        bin_variants.append(otsu)
    else:
        bin_variants.append(255 - otsu)

    best_score = None
    best_rect = None
    for base in bin_variants:
        for kernel in kernels:
            horiz = cv2.morphologyEx(base, cv2.MORPH_OPEN, kernel)
            contours, _ = cv2.findContours(
                horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            for c in contours:
                x, y, ww, hh = cv2.boundingRect(c)
                if ww < min_len or ww > max_len:
                    continue
                if hh > max(18, h * 0.55):
                    continue
                if ww / max(hh, 1) < 3.5:
                    continue
                # Lower and longer scores higher (y is the row within the strip; larger means lower)
                score = float(ww) + y * 0.5 - hh * 3
                if best_score is None or score > best_score:
                    best_score = score
                    best_rect = (x, y, ww, hh)
    if best_rect is None:
        return None
    x, y, ww, hh = best_rect
    return float(ww), int(x), int(y + y_offset), int(ww), int(hh)


def _detect_bottom_band_scale(abs_path: str) -> Optional[Dict[str, Any]]:
    """Horizontal scale bar anywhere in the bottom strip (including a centered white line + magnification/um text below)"""
    gray = imread_gray(abs_path)
    if gray is None:
        return None
    h, w = gray.shape
    y0 = int(h * 0.68)
    band = gray[y0:, :]
    found = _find_horizontal_bar_in_band(band, w, y0)
    if not found:
        return None
    span_px, x, y, ww, hh = found
    region = {
        "pixel_length": span_px,
        "x": float(x),
        "y": float(y),
        "w": float(ww),
        "h": float(hh),
    }
    bgr = imread_bgr(abs_path)
    real_len, unit, raw_text = (None, None, None)
    if bgr is not None:
        y1 = max(0, int(y - 8))
        y2 = min(h, int(y + hh + max(50, hh * 4)))
        x1 = max(0, int(x - w * 0.08))
        x2 = min(w, int(x + ww + w * 0.08))
        crop = bgr[y1:y2, x1:x2]
        parsed = _ocr_scale_text(crop)
        if parsed:
            real_len, unit, raw_text = parsed
    if not (real_len and unit):
        ocr = ocr_scale_label_from_path(abs_path, region)
        raw_text = ocr.get("raw_text")
        if ocr.get("parsed"):
            real_len = float(ocr["real_length"])
            unit = str(ocr["unit"])
    if not (real_len and unit):
        footer_hit = _ocr_full_footer_band(abs_path)
        if footer_hit:
            real_len, unit, raw_text = footer_hit
    return {
        "pixel_length": span_px,
        "real_length": real_len,
        "unit": unit,
        "ocr_raw_text": raw_text,
        "method": "bottom_band",
        "region": region,
    }


def _detect_hitachi_footer_scale(abs_path: str) -> Optional[Dict[str, Any]]:
    """Hitachi and similar EM: black footer at the bottom + tick line at lower right + um text"""
    gray = imread_gray(abs_path)
    if gray is None:
        return None
    h, w = gray.shape
    band = _find_dark_footer_band(gray)
    if not band:
        return None
    y0, y1 = band
    footer_gray = gray[y0:y1, :]
    # The ticks may be at the right of the footer or centered: try multiple regions
    tick = None
    span_px = tx = ty = tw = th = rx0 = 0
    for rx0_try, rx1_try in (
        (int(w * 0.62), w),
        (int(w * 0.35), int(w * 0.65)),
        (0, w),
    ):
        tick_area = footer_gray[:, rx0_try:rx1_try]
        tick = _tick_span_in_footer(tick_area)
        if tick:
            span_px, tx, ty, tw, th = tick
            rx0 = rx0_try
            break
    if not tick:
        return None

    footer_bgr = cv2.cvtColor(footer_gray, cv2.COLOR_GRAY2BGR)
    fh = footer_bgr.shape[0]
    parsed = _ocr_scale_text(footer_bgr[fh // 2:, :])
    if not parsed:
        parsed = _ocr_scale_text(footer_bgr)
    real_len, unit, raw_text = (None, None, None)
    if parsed:
        real_len, unit, raw_text = parsed
    return {
        "pixel_length": float(span_px),
        "real_length": real_len,
        "unit": unit,
        "ocr_raw_text": raw_text,
        "method": "hitachi_footer",
        "region": {
            "x": float(rx0 + tx),
            "y": float(y0 + ty),
            "w": float(tw),
            "h": float(th),
        },
    }


def _detect_white_bar_bottom(abs_path: str) -> Optional[Dict[str, Any]]:
    """Traditional white-background image: white scale bar at the bottom (original ingest strategy)"""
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
    region = {
        "pixel_length": float(best),
        "x": float(x),
        "y": float(y0 + y),
        "w": float(ww),
        "h": float(hh),
    }
    ocr = ocr_scale_label_from_path(abs_path, region)
    real_len, unit, raw_text = (None, None, None)
    if ocr.get("parsed"):
        real_len = float(ocr["real_length"])
        unit = str(ocr["unit"])
        raw_text = ocr.get("raw_text")
    return {
        "pixel_length": float(best),
        "real_length": real_len,
        "unit": unit,
        "ocr_raw_text": raw_text,
        "method": "white_bar",
        "region": region,
    }


def _ocr_full_footer_band(abs_path: str) -> Optional[Tuple[float, str, str]]:
    """Run full-text OCR on the bottom strip of the image and parse the scale reading (when footer text of Hitachi etc. is scattered)"""
    gray = imread_gray(abs_path)
    if gray is None:
        return None
    h, _w = gray.shape
    y0 = int(h * 0.82)
    footer = gray[y0:, :]
    if footer.size == 0:
        return None
    footer_bgr = cv2.cvtColor(footer, cv2.COLOR_GRAY2BGR)
    parsed = _ocr_scale_text(footer_bgr)
    if parsed:
        return parsed
    # Dark footer: invert, then OCR again
    if footer.mean() < 80:
        inv = cv2.cvtColor(255 - footer, cv2.COLOR_GRAY2BGR)
        return _ocr_scale_text(inv)
    return None


def supplement_scale_ocr(abs_path: str, det: Dict[str, Any]) -> Dict[str, Any]:
    """When a pixel length was detected but the real reading is missing, try several OCR strategies to fill it in

    Args:
        abs_path: absolute image path
        det: return structure of detect_scale_bar (real_length/unit are filled in place)

    Returns:
        det after filling in
    """
    if not det or not det.get("pixel_length"):
        return det
    if det.get("real_length") and det.get("unit"):
        return det

    region = det.get("region")
    if region:
        ocr = ocr_scale_label_from_path(abs_path, region)
        if ocr.get("parsed"):
            det["real_length"] = float(ocr["real_length"])
            det["unit"] = str(ocr["unit"])
            det["ocr_raw_text"] = ocr.get("raw_text")
            return det
        crop = crop_scale_label_region(abs_path, region)
        if crop is not None:
            parsed = _ocr_scale_text(crop)
            if parsed:
                det["real_length"], det["unit"], det["ocr_raw_text"] = parsed
                return det

    footer_hit = _ocr_full_footer_band(abs_path)
    if footer_hit:
        det["real_length"], det["unit"], det["ocr_raw_text"] = footer_hit
    return det


def _detect_bottom_left_bar(abs_path: str) -> Optional[Dict[str, Any]]:
    """detect_rect.py strategy for a dark scale bar at the lower left"""
    bgr = imread_bgr(abs_path)
    if bgr is None:
        return None
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, gray.min(), 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    img_h, img_w = bgr.shape[:2]
    best = None
    best_rect = None
    for cnt in contours:
        area = cv2.contourArea(cnt)
        x, y, ww, hh = cv2.boundingRect(cnt)
        if hh == 0:
            continue
        if not (y > img_h * 0.8 and x < img_w * 0.25):
            continue
        aspect = float(ww) / hh
        if area > 500 and aspect > 5.0 and ww < img_w * 0.5:
            if best is None or ww > best:
                best = ww
                best_rect = (x, y, ww, hh)
    if best is None or best_rect is None:
        return None
    x, y, ww, hh = best_rect
    crop = bgr[max(0, int(y * 0.95)): y + hh, x: x + ww]
    parsed = _ocr_scale_text(crop)
    real_len, unit, raw_text = (None, None, None)
    if parsed:
        real_len, unit, raw_text = parsed
    return {
        "pixel_length": float(best),
        "real_length": real_len,
        "unit": unit,
        "ocr_raw_text": raw_text,
        "method": "bottom_left",
        "region": {"x": float(x), "y": float(y), "w": float(ww), "h": float(hh)},
    }


def detect_scale_bar(abs_path: str) -> Dict[str, Any]:
    """Detect the scale bar with multiple strategies; returns a structure compatible with auto_detect_scale

    Args:
        abs_path: absolute image path

    Returns:
        {pixel_detected, pixel_length, real_length, unit, ocr_raw_text, method, region}
    """
    result: Dict[str, Any] = {
        "pixel_detected": False,
        "pixel_length": None,
        "real_length": None,
        "unit": None,
        "ocr_raw_text": None,
        "method": None,
        "region": None,
    }
    strategies = (
        _detect_bottom_band_scale,
        _detect_hitachi_footer_scale,
        _detect_white_bar_bottom,
        _detect_bottom_left_bar,
    )
    for fn in strategies:
        try:
            hit = fn(abs_path)
        except Exception as exc:
            logger.warning("scale detect %s failed: %s", fn.__name__, exc)
            hit = None
        if not hit or not hit.get("pixel_length"):
            continue
        result["pixel_detected"] = True
        result["pixel_length"] = hit["pixel_length"]
        result["real_length"] = hit.get("real_length")
        result["unit"] = hit.get("unit")
        result["ocr_raw_text"] = hit.get("ocr_raw_text")
        result["method"] = hit.get("method")
        result["region"] = hit.get("region")
        if result["real_length"] and result["unit"]:
            break
    if result["pixel_detected"] and not (result["real_length"] and result["unit"]):
        supplement_scale_ocr(abs_path, result)
    apply_footer_reading(abs_path, result)
    return result


def apply_footer_reading(abs_path: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """Footer full-text OCR cross-check: take magnification and the footer reading

    When the reading near the scale bar is missing or has no unit, use the footer reading (reading_from=footer; local_raw_text keeps the original text);
    when both have units but disagree, do not replace; set reading_conflict and let the caller choose by magnification reference constants and flag for verification.

    Args:
        abs_path: absolute image path
        result: detect_scale_bar result (magnification / footer_text / footer_scale /
                reading_from / reading_conflict are filled in place)

    Returns:
        result
    """
    result.setdefault("reading_from", "local")
    result.setdefault("reading_conflict", False)
    try:
        from utils.scale_ocr import ocr_footer_text, parse_footer_text
        text = ocr_footer_text(abs_path)
    except Exception as exc:
        logger.warning("footer OCR failed: %s", exc)
        return result
    if not text:
        return result
    parsed = parse_footer_text(text)
    result["footer_text"] = text if len(text) <= 500 else "…" + text[-499:]
    result["magnification"] = parsed.get("magnification")
    footer_scale = parsed.get("scale")
    result["footer_scale"] = footer_scale
    if not footer_scale or not result.get("pixel_detected"):
        return result
    real, unit = result.get("real_length"), result.get("unit")
    local_ok = bool(real and unit and ocr_unit_explicit(result.get("ocr_raw_text")))
    if local_ok:
        from utils.scale_util import compute_pixel_size_um
        a = compute_pixel_size_um(1.0, real, unit)
        b = compute_pixel_size_um(1.0, footer_scale[0], footer_scale[1])
        result["reading_conflict"] = not bool(a and b and abs(a / b - 1) <= 0.01)
        return result
    result["local_raw_text"] = result.get("ocr_raw_text")
    result["real_length"], result["unit"] = footer_scale
    # DB field is 500 chars; footer readings are mostly at the end, so keep the tail when too long
    result["ocr_raw_text"] = text if len(text) <= 500 else "…" + text[-499:]
    result["reading_from"] = "footer"
    return result
