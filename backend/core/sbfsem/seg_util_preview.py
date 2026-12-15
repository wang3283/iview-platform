"""seg_util_preview — split from segmentation_util (behavior unchanged)"""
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

from core.sbfsem.seg_util_common import _current_stack, _hex_to_rgb, load_segmentation_meta
from core.sbfsem.seg_util_mask import _mask_for_display, load_mask_array

def _stretch_gray_to_rgb(gray_array):
    """
    Stretch a 16-bit grayscale array to an RGB uint8 image.

    Args:
        gray_array (numpy.ndarray): grayscale array

    Returns:
        PIL.Image: RGB image
    """
    float_array = gray_array.astype(np.float32)
    low = np.percentile(float_array, 1.0)
    high = np.percentile(float_array, 99.0)
    if high <= low:
        stretched = np.zeros(float_array.shape, dtype=np.uint8)
    else:
        stretched = np.clip((float_array - low) / (high - low) * 255.0, 0, 255).astype(np.uint8)
    return Image.fromarray(stretched, mode="L").convert("RGB")

def _mask_edge_image(mask_image):
    """
    Extract the mask contour lines (for high-contrast outlines).

    Args:
        mask_image (PIL.Image): L-mode mask

    Returns:
        PIL.Image: L-mode contour
    """
    expanded = mask_image.filter(ImageFilter.MaxFilter(size=5))
    shrunk = mask_image.filter(ImageFilter.MinFilter(size=5))
    return ImageChops.subtract(expanded, shrunk)

def _composite_mask_on_rgb(base_rgb, mask_l, fill_alpha=120, contour_rgb=(255, 120, 40)):
    """
    Overlay a semi-transparent mask and contour lines on an RGB base image.

    Args:
        base_rgb (PIL.Image): base image
        mask_l (PIL.Image): mask
        fill_alpha (int): fill opacity
        contour_rgb (tuple): contour color

    Returns:
        PIL.Image: composite result
    """
    if mask_l.size != base_rgb.size:
        mask_l = mask_l.resize(base_rgb.size, Image.Resampling.NEAREST)

    result = base_rgb.copy()
    fill_layer = Image.new("RGBA", base_rgb.size, (34, 197, 94, 0))
    fill_alpha_layer = mask_l.point(lambda value: fill_alpha if value > 0 else 0)
    fill_layer.putalpha(fill_alpha_layer)
    result = Image.alpha_composite(result.convert("RGBA"), fill_layer)

    edge = _mask_edge_image(mask_l)
    contour_layer = Image.new("RGBA", base_rgb.size, (*contour_rgb, 0))
    contour_alpha = edge.point(lambda value: 255 if value > 0 else 0)
    contour_layer.putalpha(contour_alpha)
    result = Image.alpha_composite(result, contour_layer)
    return result.convert("RGB")

def _normalize_label_display_mode(value, fallback="contour"):
    """
    Normalize the display style of an annotation type.

    Args:
        value: raw config value
        fallback (str): default value

    Returns:
        str: contour / fill / both
    """
    mode = str(value or fallback).strip().lower()
    if mode not in {"contour", "fill", "both"}:
        return fallback
    return mode

def _composite_labels_on_rgb(base_rgb, mask_array, labels=None, display_mode=None, label_ids=None):
    """
    Overlay a multi-label mask using annotation type colors.

    Args:
        base_rgb (PIL.Image): base image
        mask_array (numpy.ndarray): label ID mask
        labels (list | None): annotation type definitions
        display_mode (str | None): global default style; each type may set its own displayMode
        label_ids (list | None): render only these label IDs; None means all

    Returns:
        PIL.Image: composite result
    """
    global_mode = _normalize_label_display_mode(display_mode, "contour") if display_mode else "contour"
    meta = load_segmentation_meta()
    label_defs = labels if labels is not None else meta.get("labels") or []
    color_map = {}
    display_map = {}
    for item in label_defs:
        label_id = int(item["id"])
        color_map[label_id] = _hex_to_rgb(item.get("color"))
        display_map[label_id] = _normalize_label_display_mode(
            item.get("displayMode") or item.get("display_mode"),
            global_mode
        )

    if not color_map:
        color_map[1] = (34, 197, 94)
        display_map[1] = global_mode

    allowed_ids = None
    if label_ids is not None:
        allowed_ids = {int(value) for value in label_ids if value is not None}

    result = base_rgb.convert("RGBA")
    preview_size = base_rgb.size
    for label_id, rgb in color_map.items():
        if allowed_ids is not None and int(label_id) not in allowed_ids:
            continue
        region = ((mask_array == label_id).astype(np.uint8) * 255)
        if not np.any(region):
            continue
        mask_l = Image.fromarray(region, mode="L")
        if mask_l.size != preview_size:
            mask_l = mask_l.resize(preview_size, Image.Resampling.NEAREST)

        label_mode = display_map.get(label_id, global_mode)
        show_fill = label_mode in {"fill", "both"}
        show_contour = label_mode in {"contour", "both"}

        if show_fill:
            fill_layer = Image.new("RGBA", preview_size, (*rgb, 0))
            fill_alpha_layer = mask_l.point(lambda value: 110 if value > 0 else 0)
            fill_layer.putalpha(fill_alpha_layer)
            result = Image.alpha_composite(result, fill_layer)

        if show_contour:
            edge = _mask_edge_image(mask_l)
            contour_layer = Image.new("RGBA", preview_size, (*rgb, 0))
            contour_alpha = edge.point(lambda value: 235 if value > 0 else 0)
            contour_layer.putalpha(contour_alpha)
            result = Image.alpha_composite(result, contour_layer)

    return result.convert("RGB")

def _roi_array_to_rgb_uint8(roi_array):
    """
    Convert an ROI grayscale array to an RGB uint8 image.

    Args:
        roi_array (numpy.ndarray): ROI grayscale array

    Returns:
        numpy.ndarray: RGB image
    """
    float_array = roi_array.astype(np.float32)
    low = np.percentile(float_array, 1.0)
    high = np.percentile(float_array, 99.0)
    if high <= low:
        stretched = np.zeros(float_array.shape, dtype=np.uint8)
    else:
        stretched = np.clip((float_array - low) / (high - low) * 255.0, 0, 255).astype(np.uint8)
    return np.stack([stretched, stretched, stretched], axis=-1)

def create_mask_only_preview(stack_dir, slice_index, max_width=720, aligned=False, display_mode="contour"):
    """
    Generate a whole-image comparison preview: original on the left, segmentation overlay (with contours) on the right.

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        max_width (int): maximum width of a single preview
        aligned (bool): whether to use the aligned image
        display_mode (str): contour / fill / both

    Returns:
        bytes: JPEG image
    """
    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        empty = Image.new("RGB", (640, 240), (24, 32, 42))
        return _image_to_jpeg_bytes(empty)

    # The side-panel comparison preview uses the L1 browse cache, avoiding decoding a full 10k x 10k TIFF per slice
    slice_path = get_slice_path(stack_dir, slice_index)
    shift_x, shift_y = get_slice_shift(_current_stack(), slice_index) if aligned else (0, 0)
    preview_bytes = create_preview_image(
        slice_path,
        int(max_width),
        0.5,
        99.5,
        0.95,
        0.1,
        "local",
        shift_x,
        shift_y,
    )
    with Image.open(BytesIO(preview_bytes)) as base_image:
        base_rgb = base_image.convert("RGB")

    mask = _mask_for_display(mask, slice_index, aligned=aligned)
    mask_l = Image.fromarray(mask, mode="L").resize(base_rgb.size, Image.Resampling.NEAREST)
    original = base_rgb.copy()
    mask_resized = np.asarray(mask_l)
    overlay = _composite_labels_on_rgb(base_rgb, mask_resized, display_mode=display_mode)

    gap = 8
    panel_width = max(original.width, overlay.width)
    panel_height = max(original.height, overlay.height)
    canvas = Image.new("RGB", (panel_width * 2 + gap, panel_height + 28), (18, 24, 32))

    from PIL import ImageDraw

    draw = ImageDraw.Draw(canvas)
    draw.text((8, 4), "Original", fill=(200, 210, 220))
    draw.text((panel_width + gap + 8, 4), "Segmentation (contour)", fill=(200, 210, 220))
    canvas.paste(original, (0, 24))
    canvas.paste(overlay, (panel_width + gap, 24))

    scale = min(1.0, float(max_width * 2 + gap) / canvas.width)
    if scale < 1.0:
        canvas = canvas.resize(
            (max(1, int(canvas.width * scale)), max(1, int(canvas.height * scale))),
            Image.Resampling.LANCZOS
        )
    return _image_to_jpeg_bytes(canvas)

def create_mask_overlay_preview(
    stack_dir,
    slice_index,
    display_params,
    aligned=False,
    display_mode="contour",
    label_id=None,
):
    """
    Generate a slice preview with segmentation contour overlay (same base image as the browse preview, pixel-level overlay respecting each label displayMode).

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        display_params (dict): display parameters
        aligned (bool): whether to apply alignment
        display_mode (str): default style when there is no per-label config
        label_id (int | None): overlay a single label only (image library click-to-filter by category)

    Returns:
        bytes: JPEG image
    """
    slice_path = get_slice_path(stack_dir, slice_index)
    shift_x, shift_y = get_slice_shift(_current_stack(), slice_index) if aligned else (0, 0)
    preview_bytes = create_preview_image(
        slice_path,
        int(display_params["max_width"]),
        float(display_params["low"]),
        float(display_params["high"]),
        float(display_params["gamma"]),
        float(display_params["sharpen"]),
        display_params["mode"],
        shift_x,
        shift_y
    )

    meta = load_segmentation_meta()
    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        return preview_bytes

    mask = _mask_for_display(mask, slice_index, aligned=aligned)

    with Image.open(BytesIO(preview_bytes)) as base_image:
        base_rgb = base_image.convert("RGB")
        preview_width, preview_height = base_rgb.size
        image_width = int(meta.get("imageWidth") or preview_width)
        image_height = int(meta.get("imageHeight") or preview_height)
        mask_resized = np.asarray(
            Image.fromarray(mask, mode="L").resize(
                (image_width, image_height),
                Image.Resampling.NEAREST
            ).resize(
                (preview_width, preview_height),
                Image.Resampling.NEAREST
            )
        )
        composited = _composite_labels_on_rgb(
            base_rgb,
            mask_resized,
            display_mode=display_mode,
            label_ids=[int(label_id)] if label_id is not None else None,
        )
        return _image_to_jpeg_bytes(composited)

