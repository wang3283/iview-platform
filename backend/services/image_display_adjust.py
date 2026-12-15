# Lookup table for annotation-page display adjustment; matches the front end imageAdjust.js
# Only produces a temporary image for this recognition (the caller deletes it); the original is not modified and pixel coordinates are unchanged
"""Apply display parameters such as brightness/contrast to a copy of the original image for SAM recognition."""
from __future__ import annotations

import math
import os
import tempfile
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional, Tuple

from PIL import Image as PILImage


def _clamp(value: float, low: float, high: float) -> float:
    """Clamp a value to a range.

    Args:
        value: input value
        low: lower bound
        high: upper bound
    """
    return max(low, min(high, value))


def _as_bool(value: Any) -> bool:
    """Parse the invert switch. Accepts JSON booleans and 'true'/'false' strings.

    Args:
        value: raw value
    """
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _js_round(value: float) -> int:
    """Match JavaScript Math.round (half rounds up for positive numbers).

    Args:
        value: non-negative real number
    """
    return int(math.floor(value + 0.5))


def parse_display_adjust(raw: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Normalize display parameters from the front end. Returns None when missing or unparsable.

    Args:
        raw: black/white/brightness/contrast/gamma/invert
    """
    if not isinstance(raw, dict):
        return None
    try:
        black = int(round(float(raw.get("black", 0))))
        white = int(round(float(raw.get("white", 255))))
        brightness = float(raw.get("brightness", 0) or 0)
        contrast = float(raw.get("contrast", 0) or 0)
        gamma = float(raw.get("gamma", 1) or 1)
    except (TypeError, ValueError):
        return None
    return {
        "black": int(_clamp(black, 0, 255)),
        "white": int(_clamp(white, 0, 255)),
        "brightness": _clamp(brightness, -100, 100),
        "contrast": _clamp(contrast, -100, 100),
        "gamma": _clamp(gamma, 0.05, 5),
        "invert": _as_bool(raw.get("invert")),
    }


def is_default_display_adjust(raw: Optional[Dict[str, Any]]) -> bool:
    """Whether equivalent to the original image (no temporary image needed).

    Args:
        raw: display parameters; None counts as default
    """
    parsed = parse_display_adjust(raw)
    if not parsed:
        return True
    return (
        parsed["black"] == 0
        and parsed["white"] == 255
        and abs(parsed["brightness"]) < 1e-6
        and abs(parsed["contrast"]) < 1e-6
        and abs(parsed["gamma"] - 1) < 1e-6
        and not parsed["invert"]
    )


def build_lut(raw: Optional[Dict[str, Any]]) -> list:
    """Build a 256-level lookup table. Order matches the front end: black/white points, gamma, contrast, brightness, invert.

    Args:
        raw: display parameters
    """
    p = parse_display_adjust(raw) or {
        "black": 0,
        "white": 255,
        "brightness": 0,
        "contrast": 0,
        "gamma": 1,
        "invert": False,
    }
    black = p["black"] / 255.0
    white = p["white"] / 255.0
    span = max(1 / 255.0, white - black)
    gamma = max(0.05, p["gamma"])
    contrast = _clamp(p["contrast"], -100, 100) * 2.55
    factor = (259 * (contrast + 255)) / (255 * (259 - contrast))
    bright = (_clamp(p["brightness"], -100, 100) / 100.0) * 0.5
    lut = []
    for i in range(256):
        x = (i / 255.0 - black) / span
        x = _clamp(x, 0, 1)
        x = x ** (1 / gamma)
        x = factor * (x - 0.5) + 0.5
        x = _clamp(x + bright, 0, 1)
        if p["invert"]:
            x = 1 - x
        lut.append(_js_round(x * 255))
    return lut


def write_adjusted_png(image_abs: str, raw: Optional[Dict[str, Any]]) -> str:
    """Write a temporary PNG through the lookup table, same size as the original. The caller deletes the file.

    Args:
        image_abs: absolute path of the original image
        raw: display parameters

    Returns:
        temporary PNG path
    """
    lut = build_lut(raw)
    with PILImage.open(image_abs) as im:
        rgb = im.convert("RGB")
        channels = [ch.point(lut) for ch in rgb.split()]
        out = PILImage.merge("RGB", channels)
        handle = tempfile.NamedTemporaryFile(
            prefix="emview-display-adj-",
            suffix=".png",
            delete=False,
        )
        path = handle.name
        handle.close()
        try:
            out.save(path, format="PNG", compress_level=1)
        except Exception:
            try:
                os.remove(path)
            except OSError:
                pass
            raise
    return path


@contextmanager
def adjusted_inference_image(
    image_abs: str,
    raw: Optional[Dict[str, Any]],
) -> Iterator[Tuple[str, bool]]:
    """Image for recognition: a temporary copy when display adjustment applies (deleted afterwards); otherwise the original.

    Args:
        image_abs: absolute path of the original image
        raw: front end display_adjust; no copy is made for default parameters

    Yields:
        (path for recognition, whether the adjusted copy was used)
    """
    if is_default_display_adjust(raw):
        yield image_abs, False
        return
    path = write_adjusted_png(image_abs, raw)
    try:
        yield path, True
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
