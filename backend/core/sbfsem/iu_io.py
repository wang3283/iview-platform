import json
import threading
from io import BytesIO
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from core.sbfsem import paths as sbfsem_paths

_ALIGNMENT_CACHE = {}

_ALIGNMENT_CACHE_LOCK = threading.Lock()

def list_tiff_files(stack_dir):
    """
    Get the list of TIFF files in a stack directory.

    Args:
        stack_dir (Path): stack directory

    Returns:
        list[Path]: TIFF file paths sorted by file name
    """
    image_dir = Path(stack_dir)
    suffixes = {".tif", ".tiff"}
    return sorted([path for path in image_dir.iterdir() if path.suffix.lower() in suffixes])

def get_image_metadata(image_path):
    """
    Read basic metadata of a single TIFF image.

    Args:
        image_path (Path): TIFF image path

    Returns:
        dict: image size, mode, bit depth and file size
    """
    path = Path(image_path)
    with Image.open(path) as image:
        bits_per_sample = image.tag_v2.get(258, "")
        samples_per_pixel = image.tag_v2.get(277, "")
        return {
            "fileName": path.name,
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "bitsPerSample": _stringify_tag_value(bits_per_sample),
            "samplesPerPixel": _stringify_tag_value(samples_per_pixel),
            "sizeBytes": path.stat().st_size
        }

def build_stack_summary(stack_dir, stack_id="default", name=None,
                        xy_micron_per_pixel=0.01125, z_micron_per_slice=0.5):
    """
    Build a stack summary.

    Args:
        stack_dir (Path): stack slice directory
        stack_id (str): stack business ID
        name (str | None): stack name
        xy_micron_per_pixel (float): physical size per XY pixel (μm)
        z_micron_per_slice (float): slice spacing (μm)

    Returns:
        dict: file count, first-image metadata and scale parameters of the stack
    """
    files = list_tiff_files(stack_dir)
    first_metadata = get_image_metadata(files[0]) if files else None

    return {
        "stackId": stack_id,
        "name": name or stack_id,
        "directory": str(Path(stack_dir)),
        "sliceCount": len(files),
        "slices": [path.name for path in files],
        "firstSlice": first_metadata,
        "calibration": {
            "xyMicronPerPixel": xy_micron_per_pixel,
            "zMicronPerSlice": z_micron_per_slice,
            "source": "stack metadata"
        }
    }

def get_slice_path(stack_dir, slice_index):
    """
    Get the TIFF file path for a slice index.

    Args:
        stack_dir (Path): stack directory
        slice_index (int): slice index

    Returns:
        Path: TIFF file path
    """
    files = list_tiff_files(stack_dir)
    if slice_index < 0 or slice_index >= len(files):
        raise IndexError("Slice index out of range")
    return files[slice_index]

def get_safe_stack_file(stack_dir, file_name):
    """
    Get a safe file path inside a stack directory, preventing unauthorized access.

    Args:
        stack_dir (Path): stack directory
        file_name (str): file name

    Returns:
        Path: safe image file path
    """
    if Path(file_name).name != file_name:
        raise ValueError("Invalid file name")
    if Path(file_name).suffix.lower() not in {".tif", ".tiff"}:
        raise ValueError("Only TIFF files are supported")

    path = Path(stack_dir) / file_name
    root = Path(stack_dir).resolve()
    resolved = path.resolve()
    if root not in resolved.parents and resolved != root:
        raise ValueError("Invalid file path")
    return path

def get_alignment_path(stack_id="default"):
    """
    Get the alignment parameter file path of the given stack.

    Args:
        stack_id (str): stack business ID

    Returns:
        Path: alignment parameter JSON file path
    """
    return Path(sbfsem_paths.alignment_path(stack_id))

def _array_to_preview_image(array, low_percentile, high_percentile, gamma, sharpen, enhance_mode):
    """
    Convert a grayscale array into an enhanced PIL preview image.

    Args:
        array (numpy.ndarray): grayscale array
        low_percentile (float): low percentile for display stretch
        high_percentile (float): high percentile for display stretch
        gamma (float): gamma correction parameter
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode

    Returns:
        PIL.Image.Image: enhanced 8-bit grayscale image
    """
    stretched = _stretch_to_uint8(array, low_percentile, high_percentile, gamma)
    preview = Image.fromarray(stretched, mode="L")
    return _apply_enhancement(preview, sharpen, enhance_mode)

def _image_to_jpeg_bytes(image):
    """
    Convert a PIL image to JPEG bytes.

    Args:
        image (PIL.Image.Image): image to convert

    Returns:
        bytes: JPEG image bytes
    """
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()

def _crop_array(array, x, y, width, height):
    """
    Crop an ROI from an array.

    Args:
        array (numpy.ndarray): original image array
        x (int): X coordinate of the ROI top-left corner
        y (int): Y coordinate of the ROI top-left corner
        width (int): ROI width
        height (int): ROI height

    Returns:
        numpy.ndarray: cropped array
    """
    safe_x = int(np.clip(x, 0, array.shape[1] - 1))
    safe_y = int(np.clip(y, 0, array.shape[0] - 1))
    safe_width = int(np.clip(width, 1, array.shape[1] - safe_x))
    safe_height = int(np.clip(height, 1, array.shape[0] - safe_y))
    return array[safe_y:safe_y + safe_height, safe_x:safe_x + safe_width]

def _translate_array(array, shift_x, shift_y):
    """
    Translate an array and fill the blank area with the median.

    Args:
        array (numpy.ndarray): original image array
        shift_x (int): translation along X
        shift_y (int): translation along Y

    Returns:
        numpy.ndarray: translated array
    """
    fill_value = np.median(array).astype(array.dtype)
    translated = np.full(array.shape, fill_value, dtype=array.dtype)

    source_x0 = max(0, -shift_x)
    source_x1 = min(array.shape[1], array.shape[1] - shift_x)
    target_x0 = max(0, shift_x)
    target_x1 = min(array.shape[1], array.shape[1] + shift_x)
    source_y0 = max(0, -shift_y)
    source_y1 = min(array.shape[0], array.shape[0] - shift_y)
    target_y0 = max(0, shift_y)
    target_y1 = min(array.shape[0], array.shape[0] + shift_y)

    if source_x1 <= source_x0 or source_y1 <= source_y0:
        return translated

    translated[target_y0:target_y1, target_x0:target_x1] = array[source_y0:source_y1, source_x0:source_x1]
    return translated

def _get_alignment_cache_key(stack_id="default"):
    """
    Get the cache invalidation token of the alignment parameters.

    Args:
        stack_id (str): stack business ID

    Returns:
        str: modification-time token of the alignment file
    """
    path = get_alignment_path(stack_id)
    if not path.exists():
        return "no-alignment"
    return str(path.stat().st_mtime_ns)

def _downsample_array(array, max_width):
    """
    Block-average downsample a large image to avoid noise and aliasing from skip sampling.

    Args:
        array (numpy.ndarray): original image array
        max_width (int): maximum output width

    Returns:
        numpy.ndarray: downsampled array
    """
    width = array.shape[1]
    step = max(1, int(np.ceil(width / max_width)))
    if step == 1:
        return array

    usable_height = array.shape[0] // step * step
    usable_width = array.shape[1] // step * step
    trimmed = array[:usable_height, :usable_width].astype(np.float32)
    reduced = trimmed.reshape(usable_height // step, step, usable_width // step, step).mean(axis=(1, 3))
    return reduced

def _stretch_to_uint8(array, low_percentile, high_percentile, gamma):
    """
    Stretch a raw grayscale array to the 8-bit display range by percentiles.

    Args:
        array (numpy.ndarray): raw grayscale array
        low_percentile (float): low percentile
        high_percentile (float): high percentile
        gamma (float): gamma correction parameter

    Returns:
        numpy.ndarray: 8-bit grayscale array
    """
    float_array = array.astype(np.float32)
    low = np.percentile(float_array, low_percentile)
    high = np.percentile(float_array, high_percentile)

    if high <= low:
        vmin = float(np.min(float_array))
        vmax = float(np.max(float_array))
        if vmax <= vmin:
            if vmax > 255:
                scaled = int(np.clip(vmin / 256.0, 0, 255))
            else:
                scaled = int(np.clip(vmin, 0, 255))
            return np.full(float_array.shape, scaled, dtype=np.uint8)
        low, high = vmin, vmax

    normalized = np.clip((float_array - low) / (high - low), 0, 1)
    corrected = np.power(normalized, max(gamma, 0.05))
    return np.clip(corrected * 255, 0, 255).astype(np.uint8)

def _apply_enhancement(image, sharpen, enhance_mode):
    """
    Apply display enhancement to a preview image without modifying the original TIFF data.

    Args:
        image (PIL.Image.Image): 8-bit grayscale preview image
        sharpen (float): sharpening strength
        enhance_mode (str): enhancement mode

    Returns:
        PIL.Image.Image: enhanced preview image
    """
    enhanced = image

    if enhance_mode == "local":
        enhanced = _apply_local_contrast(enhanced)
    elif enhance_mode == "equalize":
        enhanced = ImageOps.equalize(enhanced)
    elif enhance_mode == "autocontrast":
        enhanced = ImageOps.autocontrast(enhanced, cutoff=0.2)

    if sharpen > 0:
        percent = int(min(300, max(0, sharpen * 120)))
        enhanced = enhanced.filter(
            ImageFilter.UnsharpMask(radius=1.2, percent=percent, threshold=2)
        )

    return enhanced

def _apply_local_contrast(image):
    """
    Apply local contrast enhancement suited to SBF-SEM previews.

    Args:
        image (PIL.Image.Image): 8-bit grayscale preview image

    Returns:
        PIL.Image.Image: preview image after local background subtraction
    """
    normalized = np.asarray(image).astype(np.float32) / 255
    background = np.asarray(image.filter(ImageFilter.GaussianBlur(radius=20))).astype(np.float32) / 255
    enhanced = np.clip(normalized + 0.6 * (normalized - background), 0, 1)
    return Image.fromarray(np.clip(enhanced * 255, 0, 255).astype(np.uint8), mode="L")

def _stringify_tag_value(value):
    """
    Convert a TIFF tag value to a JSON-serializable string or list.

    Args:
        value (Any): raw TIFF tag value

    Returns:
        str | list: serializable tag value
    """
    if isinstance(value, tuple):
        return [str(item) for item in value]
    return str(value)
