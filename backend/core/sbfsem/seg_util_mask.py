"""seg_util_mask — split from segmentation_util (behavior unchanged)"""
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

from core.sbfsem.seg_util_common import _current_stack, _read_mask_dimensions_from_disk, get_mask_path, get_segmentation_dir, load_segmentation_meta, save_segmentation_meta

def _ensure_mask_size(mask_array, meta):
    """
    Resize the mask array to the size defined by the session.

    Args:
        mask_array (numpy.ndarray): input mask
        meta (dict): segmentation metadata

    Returns:
        numpy.ndarray: resized binary mask
    """
    target = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)
    if mask_array is None:
        return target

    source = np.asarray(mask_array)
    if source.ndim == 3:
        source = source[:, :, 0]
    source = source.astype(np.uint8)
    source[source > 0] = np.maximum(source[source > 0], 1)

    if source.shape != target.shape:
        image = Image.fromarray(source, mode="L")
        image = image.resize((meta["maskWidth"], meta["maskHeight"]), Image.Resampling.NEAREST)
        source = np.asarray(image)

    active_pixels = source > 0
    target[active_pixels] = source[active_pixels]
    return target

def _translate_mask_array(mask_array, shift_x, shift_y):
    """
    Shift the mask array, filling blank areas with 0 (same direction as the alignment preview shift).

    Args:
        mask_array (numpy.ndarray): mask array
        shift_x (int): shift along X
        shift_y (int): shift along Y

    Returns:
        numpy.ndarray: shifted mask
    """
    if not shift_x and not shift_y:
        return mask_array

    translated = np.zeros(mask_array.shape, dtype=mask_array.dtype)
    source_x0 = max(0, -shift_x)
    source_x1 = min(mask_array.shape[1], mask_array.shape[1] - shift_x)
    target_x0 = max(0, shift_x)
    target_x1 = min(mask_array.shape[1], mask_array.shape[1] + shift_x)
    source_y0 = max(0, -shift_y)
    source_y1 = min(mask_array.shape[0], mask_array.shape[0] - shift_y)
    target_y0 = max(0, shift_y)
    target_y1 = min(mask_array.shape[0], mask_array.shape[0] + shift_y)

    if source_x1 <= source_x0 or source_y1 <= source_y0:
        return translated

    translated[target_y0:target_y1, target_x0:target_x1] = mask_array[source_y0:source_y1, source_x0:source_x1]
    return translated

def _scale_shift_to_mask(meta, shift_x, shift_y):
    """
    Convert a shift in full-image coordinates to mask resolution.

    Args:
        meta (dict): segmentation metadata
        shift_x (int): full-image X shift
        shift_y (int): full-image Y shift

    Returns:
        tuple[int, int]: shift at mask resolution
    """
    image_width = max(int(meta.get("imageWidth") or 1), 1)
    image_height = max(int(meta.get("imageHeight") or 1), 1)
    scale_x = meta["maskWidth"] / image_width
    scale_y = meta["maskHeight"] / image_height
    return int(round(shift_x * scale_x)), int(round(shift_y * scale_y))

def _mask_for_display(mask_array, slice_index, aligned=False):
    """
    Convert a native-coordinate mask on disk to alignment preview coordinates (only the native space needs a shift).

    Args:
        mask_array (numpy.ndarray): mask array
        slice_index (int): slice index
        aligned (bool): whether it is used for the alignment preview

    Returns:
        numpy.ndarray: mask for display
    """
    if mask_array is None or not aligned:
        return mask_array

    meta = load_segmentation_meta()
    if meta.get("maskCoordinateSpace", "display") != "native":
        return mask_array

    shift_x, shift_y = get_slice_shift(_current_stack(), slice_index)
    scaled_x, scaled_y = _scale_shift_to_mask(meta, shift_x, shift_y)
    return _translate_mask_array(mask_array, scaled_x, scaled_y)

def _mark_mask_coordinate_native():
    """
    Mark that masks saved afterwards use the native (unaligned) coordinate system.

    Args:
        None
    """
    meta = load_segmentation_meta()
    if meta.get("maskCoordinateSpace") != "native":
        meta["maskCoordinateSpace"] = "native"
        save_segmentation_meta(meta)

def _mask_for_storage(mask_array, slice_index, from_aligned_display=False):
    """
    Normalize the mask to native coordinates before saving (masks drawn on the aligned canvas need the inverse shift).

    Args:
        mask_array (numpy.ndarray): mask to save
        slice_index (int): slice index
        from_aligned_display (bool): whether it comes from the alignment preview canvas

    Returns:
        numpy.ndarray: native-coordinate mask
    """
    stored = mask_array
    if from_aligned_display:
        meta = load_segmentation_meta()
        shift_x, shift_y = get_slice_shift(_current_stack(), slice_index)
        scaled_x, scaled_y = _scale_shift_to_mask(meta, -shift_x, -shift_y)
        stored = _translate_mask_array(mask_array, scaled_x, scaled_y)
    _mark_mask_coordinate_native()
    return stored

def load_mask_array(slice_index):
    """
    Read the mask array of the given slice.

    Args:
        slice_index (int): slice index

    Returns:
        numpy.ndarray | None: mask array
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        return None

    mask_path = get_mask_path(slice_index)
    if not mask_path.exists():
        return _ensure_mask_size(None, meta)

    with Image.open(mask_path) as image:
        return _ensure_mask_size(np.asarray(image), meta)

def _backup_mask_file(slice_index):
    """
    Back up the current slice mask before saving so it can be restored after an accidental overwrite.

    Args:
        slice_index (int): slice index

    Returns:
        Path | None: backup file path
    """
    src = get_mask_path(slice_index)
    if not src.exists():
        return None
    backup_dir = get_segmentation_dir() / "masks" / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = backup_dir / f"slice_{slice_index:05d}_{stamp}.png"
    shutil.copy2(src, dst)
    return dst

def save_mask_array(slice_index, mask_array):
    """
    Save the mask array of the given slice.

    Args:
        slice_index (int): slice index
        mask_array (numpy.ndarray): mask array

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    mask = _ensure_mask_size(mask_array, meta)
    mask_path = get_mask_path(slice_index)
    if mask_path.exists():
        _backup_mask_file(slice_index)
    Image.fromarray(mask, mode="L").save(mask_path, format="PNG")

    masked_slices = set(meta.get("maskedSlices", []))
    if np.any(mask > 0):
        masked_slices.add(slice_index)
    elif slice_index in masked_slices:
        masked_slices.remove(slice_index)
        if mask_path.exists():
            mask_path.unlink()

    meta["maskedSlices"] = sorted(masked_slices)
    return save_segmentation_meta(meta)

def save_mask_png(slice_index, png_bytes, aligned=False):
    """
    Save a PNG mask uploaded by the front end.

    Args:
        slice_index (int): slice index
        png_bytes (bytes): PNG binary content
        aligned (bool): whether the upload comes from the alignment preview canvas

    Returns:
        dict: updated metadata
    """
    with Image.open(BytesIO(png_bytes)) as image:
        mask_array = np.asarray(image.convert("L"))
    mask_array = _mask_for_storage(mask_array, slice_index, from_aligned_display=aligned)
    return save_mask_array(slice_index, mask_array)

def export_mask_png_bytes(slice_index, aligned=False):
    """
    Export the mask PNG of the given slice (can be output in alignment preview coordinates).

    Args:
        slice_index (int): slice index
        aligned (bool): whether to output alignment preview coordinates

    Returns:
        bytes: PNG binary
    """
    mask = load_mask_array(slice_index)
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")
    if mask is None:
        mask = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)
    display_mask = _mask_for_display(mask, slice_index, aligned=aligned)
    buffer = BytesIO()
    Image.fromarray(display_mask, mode="L").save(buffer, format="PNG")
    return buffer.getvalue()

def clear_mask(slice_index):
    """
    Clear the mask of the given slice.

    Args:
        slice_index (int): slice index

    Returns:
        dict: updated metadata
    """
    mask_path = get_mask_path(slice_index)
    if mask_path.exists():
        mask_path.unlink()
    meta = load_segmentation_meta()
    masked_slices = [item for item in meta.get("maskedSlices", []) if item != slice_index]
    meta["maskedSlices"] = masked_slices
    return save_segmentation_meta(meta)

def clear_mask_label(slice_index, label_id):
    """
    Clear the pixels of one label type on the given slice, keeping other types.

    Args:
        slice_index (int): slice index
        label_id (int): label type ID

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    target_id = int(label_id)
    labels = meta.get("labels") or []
    if not any(int(item["id"]) == target_id for item in labels):
        raise ValueError("Label type does not exist")

    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask == target_id):
        return meta

    updated_mask = mask.copy()
    updated_mask[updated_mask == target_id] = 0
    return save_mask_array(slice_index, updated_mask)

def get_mask_stats(slice_index):
    """
    Compute the mask coverage of the current slice.

    Args:
        slice_index (int): slice index

    Returns:
        dict: mask statistics
    """
    meta = load_segmentation_meta()
    mask_path = get_mask_path(slice_index)
    mask_file_exists = mask_path.exists()
    mask = load_mask_array(slice_index)
    if mask is None:
        return {
            "hasMask": False,
            "maskFileExists": mask_file_exists,
            "foregroundPixels": 0,
            "totalPixels": int((meta.get("maskHeight") or 0) * (meta.get("maskWidth") or 0)),
            "coveragePercent": 0.0
        }
    foreground_pixels = int(np.count_nonzero(mask))
    total_pixels = int(mask.size)
    coverage_percent = round(foreground_pixels / total_pixels * 100.0, 2) if total_pixels else 0.0
    return {
        "hasMask": foreground_pixels > 0,
        "maskFileExists": mask_file_exists,
        "foregroundPixels": foreground_pixels,
        "totalPixels": total_pixels,
        "coveragePercent": coverage_percent
    }

def restore_mask_from_latest_backup(slice_index):
    """
    Restore the most recent mask backup of the given slice from the backups directory.

    Args:
        slice_index (int): slice index

    Returns:
        dict: updated metadata
    """
    backup_dir = get_segmentation_dir() / "masks" / "backups"
    if not backup_dir.exists():
        raise ValueError("Mask backup directory not found")
    pattern = f"slice_{int(slice_index):05d}_*.png"
    backups = sorted(backup_dir.glob(pattern))
    if not backups:
        raise ValueError(f"Slice {int(slice_index) + 1} has no mask backup to restore")

    latest = backups[-1]
    mask_path = get_mask_path(slice_index)
    shutil.copy2(latest, mask_path)

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    with Image.open(mask_path) as image:
        restored = np.asarray(image.convert("L"), dtype=np.uint8)
    if restored.ndim == 3:
        restored = restored[:, :, 0]

    disk_width, disk_height = _read_mask_dimensions_from_disk()
    if disk_width and disk_height:
        meta["maskWidth"] = disk_width
        meta["maskHeight"] = disk_height

    normalized = _ensure_mask_size(restored, meta)
    Image.fromarray(normalized, mode="L").save(mask_path, format="PNG")
    return save_mask_array(slice_index, normalized)

