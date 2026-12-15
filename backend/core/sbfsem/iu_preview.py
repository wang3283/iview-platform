# Split from image_util: preview / orthogonal view / ROI
# Orthogonal view Z stretch follows the physical Z/XY ratio; uncalibrated stacks keep the nominal 24x stretch
import json
import threading
from io import BytesIO
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.iu_io import (
    _array_to_preview_image,
    _downsample_array,
    _get_alignment_cache_key,
    _image_to_jpeg_bytes,
    _translate_array,
    list_tiff_files,
)
from core.sbfsem.iu_alignment import (
    _alignment_gradient_signal,
    load_alignment,
)

def create_preview_image(
    image_path,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
    shift_x=0,
    shift_y=0
):
    """
    Convert a 16-bit TIFF image to a contrast-stretched JPEG preview.

    Args:
        image_path (Path): path of the TIFF image
        max_width (int): maximum preview width
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction; values below 1 enhance shadow detail
        sharpen (float): sharpening strength; 0 means no sharpening
        enhance_mode (str): enhancement mode; linear is linear stretch, equalize is histogram equalization
        shift_x (int): display shift in X
        shift_y (int): display shift in Y

    Returns:
        bytes: JPEG image bytes
    """
    return _create_preview_image_cached(
        str(Path(image_path)),
        Path(image_path).stat().st_mtime_ns,
        max_width,
        low_percentile,
        high_percentile,
        gamma,
        sharpen,
        enhance_mode,
        None,
        None,
        None,
        None,
        shift_x,
        shift_y
    )

def create_scale_reference_preview_image(
    image_path,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
):
    """
    Scale bar reference image preview: supports 16-bit TIFF and RGB PNG/JPEG (converted to grayscale, then percentile stretch).

    Args:
        image_path: source image path
        max_width (int): maximum preview width
        low_percentile/high_percentile/gamma/sharpen/enhance_mode: same as the slice preview

    Returns:
        bytes: JPEG bytes
    """
    with Image.open(image_path) as probe:
        mode = probe.mode
    if mode in ("RGB", "RGBA", "P", "CMYK"):
        gray_array = _load_scale_reference_gray_array(image_path, max_width)
    else:
        gray_array = _load_preview_display_array(
            image_path,
            max_width,
            None,
            None,
            None,
            None,
            0,
            0,
        )
    preview = _array_to_preview_image(
        gray_array,
        low_percentile,
        high_percentile,
        gamma,
        sharpen,
        enhance_mode,
    )
    return _image_to_jpeg_bytes(preview)

def _load_scale_reference_gray_array(image_path, max_width):
    """Load an RGB/palette reference image as a 2D grayscale array (use _load_preview_display_array for 16-bit TIFF)"""
    with Image.open(image_path) as image:
        image = image.convert("L")
        array = np.asarray(image, dtype=np.float32)
    if array.ndim == 3:
        array = np.dot(array[..., :3], [0.299, 0.587, 0.114])
    long_edge = max(array.shape[1], array.shape[0], 1)
    target_long = max(int(max_width) * 2, int(max_width))
    if long_edge > target_long * 1.2:
        scale = min(1.0, target_long / long_edge)
        new_w = max(1, int(round(array.shape[1] * scale)))
        new_h = max(1, int(round(array.shape[0] * scale)))
        pil_img = Image.fromarray(array.astype(np.uint8), mode="L")
        pil_img = pil_img.resize((new_w, new_h), Image.Resampling.BOX)
        array = np.asarray(pil_img, dtype=np.float32)
    return _downsample_array(array, max_width)

def create_roi_preview_image(
    image_path,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
    x,
    y,
    width,
    height,
    shift_x=0,
    shift_y=0
):
    """
    Generate a high-resolution preview of the given ROI.

    Args:
        image_path (Path): path of the TIFF image
        max_width (int): maximum preview width
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode
        x (int): X coordinate of the ROI top-left corner
        y (int): Y coordinate of the ROI top-left corner
        width (int): ROI width
        height (int): ROI height
        shift_x (int): display shift in X
        shift_y (int): display shift in Y

    Returns:
        bytes: JPEG image bytes
    """
    return _create_preview_image_cached(
        str(Path(image_path)),
        Path(image_path).stat().st_mtime_ns,
        max_width,
        low_percentile,
        high_percentile,
        gamma,
        sharpen,
        enhance_mode,
        x,
        y,
        width,
        height,
        shift_x,
        shift_y
    )

def create_orthogonal_preview(
    stack_dir,
    axis,
    position,
    x,
    y,
    width,
    height,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
    aligned=False,
    max_slices=36,
    stack_id="default",
    z_scale=None
):
    """
    Generate an XZ or YZ orthogonal view preview from an ROI.

    Args:
        stack_dir (Path): image stack directory
        axis (str): orthogonal direction, xz or yz
        position (int): row or column position within the ROI
        x (int): X coordinate of the ROI top-left corner
        y (int): Y coordinate of the ROI top-left corner
        width (int): ROI width
        height (int): ROI height
        max_width (int): maximum preview width
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode
        aligned (bool): whether to apply the saved shift alignment parameters
        max_slices (int): maximum number of slices sampled for the orthogonal preview
        z_scale (float | None): slice spacing / XY pixel size; None means uncalibrated, stretched by the nominal factor

    Returns:
        bytes: JPEG image bytes
    """
    files = list_tiff_files(stack_dir)
    cache_key = "|".join([f"{path.name}:{path.stat().st_mtime_ns}" for path in files])
    return _create_orthogonal_preview_cached(
        str(Path(stack_dir)),
        cache_key,
        axis,
        position,
        x,
        y,
        width,
        height,
        max_width,
        low_percentile,
        high_percentile,
        gamma,
        sharpen,
        enhance_mode,
        aligned,
        max_slices,
        stack_id,
        _get_alignment_cache_key(stack_id),
        float(z_scale) if z_scale else None
    )

def detect_texture_roi(stack_dir, roi_size=2200, preview_width=1600):
    """
    Automatically detect the most texture-rich square ROI on the middle reference slice.

    Args:
        stack_dir (Path): image stack directory
        roi_size (int): ROI side length (pixels)
        preview_width (int): downsampled width used for detection

    Returns:
        dict: automatically detected ROI parameters
    """
    files = list_tiff_files(stack_dir)
    reference_index = len(files) // 2
    with Image.open(files[reference_index]) as image:
        full_width, full_height = image.size
        array = np.asarray(image).astype(np.float32)

    thumbnail = _downsample_array(array, preview_width)
    step = max(1, int(np.ceil(full_width / thumbnail.shape[1])))
    gradient = _alignment_gradient_signal(thumbnail)
    window = max(32, int(np.ceil(roi_size / step)))
    window = min(window, gradient.shape[0], gradient.shape[1])
    stride = max(16, window // 6)

    best_score = -1.0
    best_x = 0
    best_y = 0
    for y in range(0, gradient.shape[0] - window + 1, stride):
        for x in range(0, gradient.shape[1] - window + 1, stride):
            patch = gradient[y:y + window, x:x + window]
            score = float(patch.var()) + float(patch.mean()) * 0.15
            if score > best_score:
                best_score = score
                best_x = x
                best_y = y

    origin_x = int(best_x * step)
    origin_y = int(best_y * step)
    width = int(min(roi_size, full_width - origin_x))
    height = int(min(roi_size, full_height - origin_y))

    return {
        "x": origin_x,
        "y": origin_y,
        "width": max(1, width),
        "height": max(1, height),
        "referenceSliceIndex": reference_index,
        "referenceSliceName": files[reference_index].name,
        "textureScore": best_score,
        "autoDetected": True
    }

def clear_preview_cache():
    """
    Clear the preview cache.

    Args:
        None

    Returns:
        None
    """
    _create_preview_image_cached.cache_clear()
    _create_orthogonal_preview_cached.cache_clear()

@lru_cache(maxsize=256)
def _create_preview_image_cached(
    image_path,
    modified_time,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
    x,
    y,
    width,
    height,
    shift_x,
    shift_y
):
    """
    Generate a cached preview of a single slice or ROI.

    Args:
        image_path (str): path of the TIFF image
        modified_time (int): file modification time, used for cache invalidation
        max_width (int): maximum preview width
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode
        x (int | None): X coordinate of the ROI top-left corner
        y (int | None): Y coordinate of the ROI top-left corner
        width (int | None): ROI width
        height (int | None): ROI height
        shift_x (int): display shift in X
        shift_y (int): display shift in Y

    Returns:
        bytes: JPEG image bytes
    """
    _ = modified_time
    display_array = _load_preview_display_array(
        image_path,
        max_width,
        x,
        y,
        width,
        height,
        shift_x,
        shift_y,
    )
    preview = _array_to_preview_image(display_array, low_percentile, high_percentile, gamma, sharpen, enhance_mode)
    return _image_to_jpeg_bytes(preview)

def _load_preview_display_array(
    image_path,
    max_width,
    x,
    y,
    width,
    height,
    shift_x,
    shift_y,
):
    """
    Load a downsampled grayscale array for browsing previews.

    For large images, shrink with PIL BOX first and then convert to numpy, avoiding loading a whole 16-bit TIFF into memory (about 200MB per slice).

    Args:
        image_path (str): TIFF path
        max_width (int): maximum preview width
        x/y/width/height (int | None): ROI; None means the whole image
        shift_x/shift_y (int): full-resolution shift (alignment preview)

    Returns:
        numpy.ndarray: downsampled grayscale array
    """
    with Image.open(image_path) as image:
        if x is not None:
            crop_x = int(x)
            crop_y = int(y)
            crop_w = int(width)
            crop_h = int(height)
            image = image.crop((crop_x, crop_y, crop_x + crop_w, crop_y + crop_h))

        full_w, full_h = image.size
        long_edge = max(full_w, full_h, 1)
        shift_margin = max(abs(int(shift_x)), abs(int(shift_y)))
        # Pre-shrink target: at most 2x max_width, leaving margin for the shift
        target_long = max(int(max_width) * 2, int(max_width) + shift_margin * 2)

        if long_edge > target_long * 1.2:
            scale = min(1.0, target_long / long_edge)
            new_w = max(1, int(round(full_w * scale)))
            new_h = max(1, int(round(full_h * scale)))
            image = image.resize((new_w, new_h), Image.Resampling.BOX)
            array = np.asarray(image)
            if shift_x or shift_y:
                sx = int(round(shift_x * scale))
                sy = int(round(shift_y * scale))
                array = _translate_array(array, sx, sy)
        else:
            array = np.asarray(image)
            if shift_x or shift_y:
                array = _translate_array(array, int(shift_x), int(shift_y))

    return _downsample_array(array, max_width)

@lru_cache(maxsize=64)
def _create_orthogonal_preview_cached(
    stack_dir,
    cache_key,
    axis,
    position,
    x,
    y,
    width,
    height,
    max_width,
    low_percentile,
    high_percentile,
    gamma,
    sharpen,
    enhance_mode,
    aligned,
    max_slices,
    stack_id,
    alignment_cache_key,
    z_scale=None
):
    """
    Generate a cached orthogonal view preview.

    Args:
        stack_dir (str): image stack directory
        cache_key (str): combined modification times of the stack files
        axis (str): orthogonal direction
        position (int): row or column position within the ROI
        x (int): X coordinate of the ROI top-left corner
        y (int): Y coordinate of the ROI top-left corner
        width (int): ROI width
        height (int): ROI height
        max_width (int): maximum preview width
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode
        aligned (bool): whether to apply alignment
        max_slices (int): maximum number of slices sampled for the orthogonal preview
        alignment_cache_key (str): alignment cache invalidation key
        z_scale (float | None): slice spacing / XY pixel size

    Returns:
        bytes: JPEG image bytes
    """
    _ = cache_key
    _ = alignment_cache_key
    files = list_tiff_files(stack_dir)
    sample_indexes = _build_slice_sample_indexes(len(files), max_slices)
    alignment = load_alignment(stack_id) if aligned else {}
    transforms = alignment.get("transforms", [])
    rows = []

    for index in sample_indexes:
        image_path = files[index]
        shift_x = 0
        shift_y = 0
        if aligned and index < len(transforms):
            shift_x = int(transforms[index].get("shiftX", 0))
            shift_y = int(transforms[index].get("shiftY", 0))
        rows.append(_read_orthogonal_line(image_path, axis, position, x, y, width, height, shift_x, shift_y))

    orthogonal = np.stack(rows, axis=0)
    if axis == "yz":
        orthogonal = orthogonal[:, :]

    scaled = _downsample_array(orthogonal, max_width)
    preview = _array_to_preview_image(scaled, low_percentile, high_percentile, gamma, sharpen, enhance_mode)
    preview = _stretch_orthogonal_z(preview, len(files), orthogonal.shape[1], z_scale)
    return _image_to_jpeg_bytes(preview)

ORTHOGONAL_DEMO_Z_STRETCH = 24
ORTHOGONAL_MAX_HEIGHT = 2400


def orthogonal_output_size(preview_width, preview_height, slice_count, source_width, z_scale):
    """
    Output size of the orthogonal view.

    When calibrated: output horizontal pixels = source_width / preview_width source pixels,
    total Z length slice_count × z_scale source pixels -> proportional height; if too tall, width and height are scaled down proportionally.
    Uncalibrated: keep the nominal 24x stretch per sampled row (not a physical ratio).

    Returns:
        tuple: (width, height, to_scale)
    """
    if not z_scale or z_scale <= 0 or slice_count <= 0:
        return preview_width, max(160, preview_height * ORTHOGONAL_DEMO_Z_STRETCH), False
    px_per_out = float(source_width) / max(preview_width, 1)
    height = slice_count * float(z_scale) / px_per_out
    width = float(preview_width)
    if height > ORTHOGONAL_MAX_HEIGHT:
        width *= ORTHOGONAL_MAX_HEIGHT / height
        height = ORTHOGONAL_MAX_HEIGHT
    return max(1, int(round(width))), max(1, int(round(height))), True


def _stretch_orthogonal_z(preview, slice_count, source_width, z_scale):
    """Scale the orthogonal view by orthogonal_output_size"""
    width, height, to_scale = orthogonal_output_size(
        preview.width, preview.height, slice_count, source_width, z_scale
    )
    if not to_scale:
        return preview.resize((width, height), Image.Resampling.NEAREST)
    # When shrinking width, BOX-average first, then stretch the slice bands with NEAREST
    if width < preview.width:
        preview = preview.resize((width, preview.height), Image.Resampling.BOX)
    return preview.resize((width, height), Image.Resampling.NEAREST)

def _build_slice_sample_indexes(slice_count, max_slices):
    """
    Generate evenly spaced slice indices from the maximum sample count.

    Args:
        slice_count (int): total number of slices in the stack
        max_slices (int): maximum number of slices to sample

    Returns:
        list[int]: deduplicated list of slice indices
    """
    if slice_count <= 0:
        return []
    safe_max = max(1, int(max_slices))
    if slice_count <= safe_max:
        return list(range(slice_count))
    indexes = np.linspace(0, slice_count - 1, safe_max)
    return sorted(set(int(round(index)) for index in indexes))

def _read_orthogonal_line(image_path, axis, position, x, y, width, height, shift_x, shift_y):
    """
    Read the row or column needed by the orthogonal view directly from a single TIFF.

    Args:
        image_path (Path): path of the TIFF image
        axis (str): orthogonal direction; xz reads a horizontal row, yz reads a vertical column
        position (int): row or column position within the ROI
        x (int): X coordinate of the ROI top-left corner
        y (int): Y coordinate of the ROI top-left corner
        width (int): ROI width
        height (int): ROI height
        shift_x (int): X shift of the aligned display
        shift_y (int): Y shift of the aligned display

    Returns:
        numpy.ndarray: one sampled line of the orthogonal view
    """
    source_x = int(x - shift_x)
    source_y = int(y - shift_y)

    with Image.open(image_path) as image:
        if axis == "xz":
            line_y = source_y + int(np.clip(position, 0, max(0, height - 1)))
            crop = image.crop((source_x, line_y, source_x + width, line_y + 1))
            return np.asarray(crop)[0, :]

        line_x = source_x + int(np.clip(position, 0, max(0, width - 1)))
        crop = image.crop((line_x, source_y, line_x + 1, source_y + height))
        return np.asarray(crop)[:, 0]
