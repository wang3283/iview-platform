"""Recognize scale bar text at the bottom of EM images: parse the actual length and unit."""
import re
import shutil
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

import config
from utils.image_io import imread_bgr
from utils.log_util import get_logger

logger = get_logger("scale_ocr")

_SCALE_LABEL_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(nm|um|μm|mm|µm|micron|microns|nanometer|nanometers|"
    r"micrometer|micrometers)",
    re.IGNORECASE,
)

_tesseract_ready: Optional[bool] = None


def normalize_unit(unit: str) -> Optional[str]:
    """Normalize an OCR-recognized unit to nm/μm/mm

    Args:
        unit: raw unit string

    Returns:
        normalized unit or None
    """
    if not unit:
        return None
    u = unit.strip().lower().replace("µ", "μ")
    if u in ("nm", "nanometer", "nanometers"):
        return "nm"
    if u in ("um", "μm", "micron", "microns", "micrometer", "micrometers"):
        return "μm"
    if u == "mm":
        return "mm"
    return None


def parse_scale_label(text: str) -> Optional[Tuple[float, str]]:
    """Parse the scale bar value and unit from OCR text

    Args:
        text: raw OCR text

    Returns:
        (actual length, unit) or None
    """
    if not text:
        return None
    cleaned = text.replace(",", "").replace("·", " ").replace("|", " ")
    match = _SCALE_LABEL_RE.search(cleaned)
    if not match:
        return None
    value = float(match.group(1))
    unit = normalize_unit(match.group(2))
    if not unit or value <= 0:
        return None
    return value, unit


# Footer fields that are not scale bar readings: working distance WD, accelerating voltage, date/time
_FOOTER_SKIP_RES = (
    re.compile(r"\bWD\s*[=:]?\s*\d+(?:\.\d+)?\s*mm", re.IGNORECASE),
    re.compile(r"(?:acc\.?\s*voltage|HV|EHT)\s*[=:]?\s*\d+(?:\.\d+)?\s*k?V", re.IGNORECASE),
    re.compile(r"\d+(?:\.\d+)?\s*kV", re.IGNORECASE),
    re.compile(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}(?:\s+\d{1,2}:\d{2}(?::\d{2})?)?"),
)
_MAG_RES = (
    re.compile(r"mag(?:nification)?\s*[=:]?\s*[x×]?\s*(\d+(?:\.\d+)?)\s*([kK])?\s*[x×]?", re.IGNORECASE),
    re.compile(r"(?:^|[\s=:|(])[x×X]\s*(\d+(?:\.\d+)?)\s*([kK])?(?![\w.])"),
)


def parse_footer_text(text: Optional[str]) -> Dict[str, Any]:
    """Parse the full text of an EM footer: scale bar reading (excluding WD/voltage/date) and magnification

    Rules: after removing WD, kV and date fields, look for "number + length unit"; if both mm and μm/nm are present, mm is treated as working distance and dropped;
    magnification is recognized from Magnification=x1.0k / x300 / X500 / Mag = 10.00 K X.

    Args:
        text: raw OCR text

    Returns:
        {scale: (value, unit) | None, magnification: float | None}
    """
    out: Dict[str, Any] = {"scale": None, "magnification": None}
    if not text:
        return out
    cleaned = str(text).replace(",", "").replace("·", " ").replace("|", " ").replace("~", "")
    for pattern in _MAG_RES:
        match = pattern.search(cleaned)
        if match:
            value = float(match.group(1)) * (1000.0 if match.group(2) else 1.0)
            if value > 0:
                out["magnification"] = value
                cleaned = cleaned[:match.start()] + " " + cleaned[match.end():]
                break
    for pattern in _FOOTER_SKIP_RES:
        cleaned = pattern.sub(" ", cleaned)
    candidates = []
    for match in _SCALE_LABEL_RE.finditer(cleaned):
        unit = normalize_unit(match.group(2))
        value = float(match.group(1))
        if unit and value > 0:
            candidates.append((value, unit))
    fine = [c for c in candidates if c[1] in ("nm", "μm")]
    pool = fine or candidates
    if pool:
        out["scale"] = pool[-1]
    return out


def ocr_footer_text(abs_path: str, footer_ratio: float = 0.12) -> Optional[str]:
    """OCR the whole bottom strip (psm 6, multi-line), once on the original and once inverted, and keep the one that yields a reading

    Args:
        abs_path: absolute image path
        footer_ratio: fraction of the image height taken by the bottom strip

    Returns:
        raw OCR text or None
    """
    if not _ensure_tesseract():
        return None
    import pytesseract
    from utils.image_io import imread_gray

    gray = imread_gray(abs_path)
    if gray is None or gray.size == 0:
        return None
    h = gray.shape[0]
    footer = gray[int(h * (1 - footer_ratio)):, :]
    if footer.size == 0:
        return None
    best = None
    for candidate in (footer, 255 - footer):
        try:
            text = pytesseract.image_to_string(candidate, config="--psm 6 --oem 3 -l eng")
        except Exception as exc:
            logger.debug("footer OCR failed: %s", exc)
            continue
        text = " | ".join(line.strip() for line in (text or "").splitlines() if line.strip())
        parsed = parse_footer_text(text)
        if parsed["scale"]:
            return text
        best = best or text
    return best


def _ensure_tesseract() -> bool:
    """Check whether Tesseract is available (checked only once)"""
    global _tesseract_ready
    if _tesseract_ready is not None:
        return _tesseract_ready
    try:
        import pytesseract
        cmd = getattr(config, "TESSERACT_CMD", "") or shutil.which("tesseract")
        if cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        pytesseract.get_tesseract_version()
        _tesseract_ready = True
    except Exception as exc:
        logger.warning("Tesseract unavailable, scale bar OCR will be skipped: %s", exc)
        _tesseract_ready = False
    return _tesseract_ready


def crop_scale_label_region(abs_path: str, region: Dict[str, float]) -> Optional[np.ndarray]:
    """Crop the scale bar text region (above the line segment)

    Args:
        abs_path: absolute image path
        region: {x,y,w,h} in full-image pixel coordinates

    Returns:
        BGR crop or None
    """
    img = imread_bgr(abs_path)
    if img is None:
        return None
    h, w = img.shape[:2]
    x = max(0, int(region["x"] - region["w"] * 0.25))
    y = max(0, int(region["y"] - 55))
    x2 = min(w, int(region["x"] + region["w"] * 1.25))
    y2 = min(h, int(region["y"] + region["h"] + 20))
    if x2 <= x or y2 <= y:
        return None
    return img[y:y2, x:x2]


def ocr_scale_label_from_crop(crop_bgr: np.ndarray) -> Dict[str, Any]:
    """Run OCR on the cropped region and parse the scale bar

    Args:
        crop_bgr: BGR image patch

    Returns:
        {raw_text, real_length, unit, parsed}
    """
    result: Dict[str, Any] = {
        "raw_text": None,
        "real_length": None,
        "unit": None,
        "parsed": False,
    }
    if crop_bgr is None or crop_bgr.size == 0:
        return result
    if not _ensure_tesseract():
        return result

    import pytesseract

    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
    candidates = [gray, 255 - gray]
    last_text = ""
    for candidate in candidates:
        _, bin_img = cv2.threshold(
            candidate, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        text = pytesseract.image_to_string(
            bin_img, config="--psm 7 --oem 3 -l eng")
        last_text = (text or "").strip()
        parsed = parse_scale_label(last_text)
        if parsed:
            result["raw_text"] = last_text
            result["real_length"] = parsed[0]
            result["unit"] = parsed[1]
            result["parsed"] = True
            return result
    result["raw_text"] = last_text or None
    return result


def ocr_scale_label_from_path(abs_path: str,
                              region: Dict[str, float]) -> Dict[str, Any]:
    """Run OCR from the full-image path + scale bar region

    Args:
        abs_path: absolute image path
        region: scale bar bbox

    Returns:
        OCR result dict
    """
    crop = crop_scale_label_region(abs_path, region)
    if crop is None:
        return {"raw_text": None, "real_length": None, "unit": None, "parsed": False}
    return ocr_scale_label_from_crop(crop)
