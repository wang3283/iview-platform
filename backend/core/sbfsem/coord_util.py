"""Continuous-coordinate convention for serial slices (pixel i covers [i, i+1))

- Native coordinates: pixels of the slice TIFF; size = meta.imageWidth / imageHeight; the scale bar pixelUm refers to this
- Mask coordinates: pixels of the mask PNG; size = meta.maskWidth / maskHeight (downscaled when the native longest side exceeds the limit)
- Processing scale: the array extracted from the ROI crop and then downscaled by processScale
- Alignment: aligned[y + shiftY, x + shiftX] = native[y, x]; shifts are in native pixels; masks are stored on disk in native coordinates
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import numpy as np


def image_size(meta: Dict[str, Any]) -> Tuple[int, int]:
    """Native width and height"""
    return max(int(meta.get("imageWidth") or 1), 1), max(int(meta.get("imageHeight") or 1), 1)


def mask_size(meta: Dict[str, Any]) -> Tuple[int, int]:
    """Mask width and height (equal to native when unset)"""
    w, h = image_size(meta)
    return max(int(meta.get("maskWidth") or w), 1), max(int(meta.get("maskHeight") or h), 1)


def mask_scale_xy(meta: Dict[str, Any]) -> Tuple[float, float]:
    """Mask pixels / native pixels (<= 1)"""
    iw, ih = image_size(meta)
    mw, mh = mask_size(meta)
    return mw / float(iw), mh / float(ih)


def spacing_for_scale(z_um: float, original_pixel_um: float, scale: float) -> Tuple[float, float, float]:
    """Voxel spacing (z, y, x) after scaling the native image by scale

    Args:
        z_um: slice thickness
        original_pixel_um: native pixel size
        scale: new pixel count / native pixel count
    """
    s = float(scale) if scale and scale > 0 else 1.0
    return float(z_um), float(original_pixel_um) / s, float(original_pixel_um) / s


def roi_original_to_mask(roi: Optional[Dict[str, Any]], meta: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Native-coordinate rectangular ROI -> mask coordinates (rounded outward so the original ROI stays covered)"""
    if not roi:
        return roi
    width = float(roi.get("width") or 0)
    height = float(roi.get("height") or 0)
    if width <= 0 or height <= 0:
        return roi
    sx, sy = mask_scale_xy(meta)
    x0 = float(roi.get("x") or 0) * sx
    y0 = float(roi.get("y") or 0) * sy
    x1 = (float(roi.get("x") or 0) + width) * sx
    y1 = (float(roi.get("y") or 0) + height) * sy
    out = dict(roi)
    out.update({
        "x": int(np.floor(x0)),
        "y": int(np.floor(y0)),
        "width": max(1, int(np.ceil(x1)) - int(np.floor(x0))),
        "height": max(1, int(np.ceil(y1)) - int(np.floor(y0))),
        "coordinateSpace": "mask",
    })
    return out


def sample_process_labels_to_mask(label_slice: np.ndarray, *, meta: Dict[str, Any],
                                  process_scale: float, crop_x: int, crop_y: int,
                                  shift_x: int = 0, shift_y: int = 0) -> np.ndarray:
    """Sample a processing-scale label slice into mask coordinates (native) by nearest neighbor; returns a label array the size of the mask

    Mapping: mask pixel center -> native coordinates -> aligned coordinates (+shift) -> minus ROI crop origin -> x processScale

    Args:
        label_slice: processing-scale label (H_p, W_p)
        meta: segmentation meta (imageWidth/Height, maskWidth/Height)
        process_scale: processing-array pixels / native pixels
        crop_x / crop_y: crop origin of the ROI in (aligned) native coordinates at extraction
        shift_x / shift_y: alignment shift of this slice at extraction (0 if unaligned)
    """
    mw, mh = mask_size(meta)
    sx, sy = mask_scale_xy(meta)
    scale = float(process_scale) if process_scale and process_scale > 0 else 1.0
    hp, wp = label_slice.shape[:2]
    u = (np.arange(mw, dtype=np.float64) + 0.5) / sx + float(shift_x) - float(crop_x)
    v = (np.arange(mh, dtype=np.float64) + 0.5) / sy + float(shift_y) - float(crop_y)
    px = np.floor(u * scale).astype(np.int64)
    py = np.floor(v * scale).astype(np.int64)
    vx = (px >= 0) & (px < wp)
    vy = (py >= 0) & (py < hp)
    out = np.zeros((mh, mw), dtype=label_slice.dtype)
    if not vx.any() or not vy.any():
        return out
    cols = np.where(vx)[0]
    rows = np.where(vy)[0]
    out[np.ix_(rows, cols)] = label_slice[np.ix_(py[rows], px[cols])]
    return out
