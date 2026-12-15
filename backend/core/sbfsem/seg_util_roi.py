"""seg_util_roi — split from segmentation_util (behavior unchanged)"""
import base64
import json
import os
import shutil
import tempfile
import threading
from datetime import datetime
from io import BytesIO
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageFilter
import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import (
    _array_to_preview_image,
    _crop_array,
    _image_to_jpeg_bytes,
    create_preview_image,
    get_slice_path,
    get_slice_shift,
    list_tiff_files
)

from core.sbfsem.seg_util_common import _current_stack, load_segmentation_meta, save_segmentation_meta

def _read_full_slice_array(stack_dir, slice_index, aligned=False):
    """
    Read the 16-bit grayscale array of a whole slice.

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        aligned (bool): whether to apply the alignment shift

    Returns:
        numpy.ndarray: full-image grayscale array
    """
    slice_path = get_slice_path(stack_dir, slice_index)
    shift_x, shift_y = get_slice_shift(_current_stack(), slice_index) if aligned else (0, 0)
    with Image.open(slice_path) as image:
        array = np.asarray(image)
    if shift_x or shift_y:
        from core.sbfsem.image_util import _translate_array
        array = _translate_array(array, shift_x, shift_y)
    return array

def _read_roi_array(stack_dir, slice_index, roi, aligned=False):
    """
    Read the 16-bit grayscale array of the ROI region of a slice (still used by the alignment module).

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        roi (dict): ROI parameters
        aligned (bool): whether to apply the alignment shift

    Returns:
        numpy.ndarray: ROI grayscale array
    """
    array = _read_full_slice_array(stack_dir, slice_index, aligned)
    return _crop_array(
        array,
        int(roi["x"]),
        int(roi["y"]),
        int(roi["width"]),
        int(roi["height"])
    )

def get_roi_intensity_stats(stack_dir, slice_index, roi, aligned=False):
    """
    Compute the 16-bit grayscale distribution inside the ROI, used to suggest thresholds.

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        roi (dict): ROI parameters
        aligned (bool): whether to apply alignment

    Returns:
        dict: grayscale statistics and suggested thresholds
    """
    roi_array = _read_roi_array(stack_dir, slice_index, roi, aligned)
    flat = roi_array.astype(np.float32).reshape(-1)
    min_value = int(flat.min())
    max_value = int(flat.max())
    p5 = int(np.percentile(flat, 5))
    p10 = int(np.percentile(flat, 10))
    p50 = int(np.percentile(flat, 50))
    p90 = int(np.percentile(flat, 90))
    p95 = int(np.percentile(flat, 95))
    return {
        "min": min_value,
        "max": max_value,
        "p5": p5,
        "p10": p10,
        "p50": p50,
        "p90": p90,
        "p95": p95,
        "suggestedMin": p10,
        "suggestedMax": p90
    }

def _normalize_reconstruction_roi(roi):
    """
    Normalize the 3D reconstruction ROI: image-pixel shape ROI + optional Z layer range (0-based).

    Args:
        roi (dict | None): raw ROI

    Returns:
        dict | None: valid ROI or None
    """
    if not roi:
        return None
    shape_type = (roi.get("shape_type") or roi.get("shapeType") or "rectangle").lower()
    points = roi.get("points") or []
    if shape_type == "polygon":
        if len(points) < 3:
            raise ValueError("Polygon ROI needs at least 3 vertices")
        xs = [float(point[0]) for point in points]
        ys = [float(point[1]) for point in points]
        x = int(min(xs))
        y = int(min(ys))
        width = int(max(xs) - x)
        height = int(max(ys) - y)
        if width < 1 or height < 1:
            raise ValueError("Invalid polygon ROI")
        normalized_points = [[float(px), float(py)] for px, py in points]
    else:
        if shape_type not in ("rectangle", "ellipse"):
            shape_type = "rectangle"
        x = int(roi.get("x") or 0)
        y = int(roi.get("y") or 0)
        width = int(roi.get("width") or 0)
        height = int(roi.get("height") or 0)
        normalized_points = None
    if width <= 0 or height <= 0:
        return None
    normalized = {
        "shape_type": shape_type,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
    }
    if normalized_points:
        normalized["points"] = normalized_points
    z_min = roi.get("zMin")
    z_max = roi.get("zMax")
    if z_min is not None and str(z_min).strip() != "":
        normalized["zMin"] = int(z_min)
    if z_max is not None and str(z_max).strip() != "":
        normalized["zMax"] = int(z_max)
    if "zMin" in normalized and "zMax" in normalized:
        if normalized["zMax"] < normalized["zMin"]:
            normalized["zMin"], normalized["zMax"] = normalized["zMax"], normalized["zMin"]
    return normalized

def get_reconstruction_roi():
    """
    Read the 3D reconstruction ROI saved in the stack segmentation meta.

    Args:
        None

    Returns:
        dict | None: ROI, or None to use the whole image
    """
    meta = load_segmentation_meta()
    stored = meta.get("reconstructionRoi")
    if not stored:
        return None
    return _normalize_reconstruction_roi(stored)

def set_reconstruction_roi(roi):
    """
    Save or clear the 3D reconstruction ROI in segmentation meta.json.

    Args:
        roi (dict | None): ROI, or None to clear

    Returns:
        dict: updated segmentation metadata
    """
    meta = load_segmentation_meta()
    if roi:
        normalized = _normalize_reconstruction_roi(roi)
        if not normalized:
            meta.pop("reconstructionRoi", None)
        else:
            meta["reconstructionRoi"] = normalized
    else:
        meta.pop("reconstructionRoi", None)
    return save_segmentation_meta(meta)

def resolve_reconstruction_roi(request_roi=None):
    """
    Resolve the 3D reconstruction ROI: request body first, otherwise meta.json.

    Args:
        request_roi (dict | None): ROI in the request

    Returns:
        dict | None: valid ROI
    """
    if request_roi and int(request_roi.get("width") or 0) > 0:
        return _normalize_reconstruction_roi(request_roi)
    return get_reconstruction_roi()

