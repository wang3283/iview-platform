"""Block-browser volume brick: shared helpers (cache paths, atomic writes, grayscale slice loading)."""
import fcntl
import hashlib
import json
import logging
import os
import uuid
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import _translate_array, get_slice_shift, load_alignment
from core.sbfsem.segmentation_util import resolve_reconstruction_roi
from core.sbfsem.volume_recon_common import (
    _apply_reconstruction_roi_to_indices,
    _report_reconstruction_progress,
)

logger = logging.getLogger("emview")


def _atomic_write_u8_raw(path, arr):
    """
    Atomically write a uint8 raw file: unique temporary file + inter-process file lock, then os.replace.

    A fixed `.tmp` name shared by several workers or concurrent requests raises
    FileNotFoundError after another writer has replaced it; a unique name plus flock avoids that race.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = np.asarray(arr, dtype=np.uint8)
    lock_path = Path(str(target) + ".lock")
    tmp = Path(str(target) + f".{os.getpid()}.{uuid.uuid4().hex}.tmp")
    with open(lock_path, "a+b") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            data.tofile(tmp)
            if not tmp.exists():
                raise OSError(f"Atomic write failed: temporary file not created {tmp}")
            os.replace(tmp, target)
        finally:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
    return target


def _atomic_write_json(path, payload):
    tmp = Path(str(path) + ".tmp")
    with open(tmp, "w", encoding="utf-8") as file:
        json.dump(payload, file, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _volume_dir(stack_id):
    """Volume brick cache directory."""
    target = Path(sbfsem_paths.reconstruction_dir(stack_id)) / "volume_brick"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _brick_paths(stack_id, fingerprint):
    root = _volume_dir(stack_id)
    return root / f"{fingerprint}.raw", root / f"{fingerprint}.json"


def _slice_files_signature(files):
    """
    Stable signature of the slice file list (name + byte size); changes when slices are added, removed or replaced.

    Args:
        files (list[Path]): source slice file paths

    Returns:
        str: signature string
    """
    parts = []
    for item in files or []:
        try:
            parts.append(f"{Path(item).name}:{os.path.getsize(item)}")
        except Exception:
            parts.append(f"{Path(item).name}:0")
    raw = "|".join(parts)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _list_stack_slice_files(stack_id):
    """List the source slice files; the grayscale brick reads them directly."""
    slice_dir = Path(sbfsem_paths.slices_dir(stack_id))
    if not slice_dir.exists():
        return []
    files = []
    for pattern in ("*.tif", "*.tiff", "*.png", "*.jpg", "*.jpeg", "*.bmp"):
        files.extend(slice_dir.glob(pattern))
    return sorted(files, key=lambda item: item.name.lower())


def _resolve_default_spacing_um(meta=None):
    """Stack-level voxel size from segmentation meta, falling back to the config defaults."""
    data = meta or {}
    pixel_um = float(data.get("pixelUm") or getattr(config, "SBFSEM_IMAGE_PIXEL_UM", 0.01125))
    z_um = float(data.get("sliceZUm") or getattr(config, "SBFSEM_SLICE_Z_UM", 0.5))
    return z_um, pixel_um, pixel_um


def _resolve_brick_source_spacing_um(stack_id, meta=None, stack_calibration=None):
    """
    Resolve the physical brick spacing: stack calibration first (DB / segmentation meta), then config defaults.

    Args:
        stack_id (str): stack ID
        meta (dict | None): segmentation meta
        stack_calibration (dict | None): explicit {pixelUm, sliceZUm}
    Returns:
        tuple[float,float,float]: (z_um, y_um, x_um)
    """
    data = dict(meta or {})
    cal = dict(stack_calibration or data.get("stackCalibration") or {})
    pixel = cal.get("pixelUm") or data.get("pixelUm")
    z_um = cal.get("sliceZUm") or data.get("sliceZUm")
    if pixel and z_um and float(pixel) > 0 and float(z_um) > 0:
        px = float(pixel)
        return float(z_um), px, px
    return _resolve_default_spacing_um(data)


def _normalize_grayscale_image(array, low=None, high=None):
    arr = np.asarray(array, dtype=np.float32)
    lo = float(np.percentile(arr, 1.0 if low is None else low))
    hi = float(np.percentile(arr, 99.5 if high is None else high))
    if hi <= lo:
        hi = lo + 1.0
    return np.clip((arr - lo) / (hi - lo), 0.0, 1.0)


def _choose_brick_slice_indices(files, roi=None, preview_mode=False, z_step=1):
    selected = list(range(len(files)))
    selected = _apply_reconstruction_roi_to_indices(selected, resolve_reconstruction_roi(roi))
    if not selected:
        raise ValueError("No usable slices for the volume brick")
    z_step = int(z_step if preview_mode else 1)
    z_step = max(1, z_step)
    if preview_mode:
        selected = selected[::z_step]
    return selected, z_step


def _block_mean_downsample_2d(arr, step):
    """
    Block-mean downsampling of a 2D grayscale image (keeps low-frequency tissue contrast; plain striding gives noise).

    Args:
      arr: 2D ndarray
      step: downsampling step (>=1)
    Returns:
      float32 downsampled image, cropped to a multiple of step
    """
    step = max(1, int(step or 1))
    if step <= 1:
        return np.asarray(arr, dtype=np.float32)
    src = np.asarray(arr, dtype=np.float32)
    if src.ndim != 2:
        src = np.asarray(src[..., 0] if src.ndim >= 3 else src, dtype=np.float32)
    h, w = int(src.shape[0]), int(src.shape[1])
    h2 = (h // step) * step
    w2 = (w // step) * step
    if h2 <= 0 or w2 <= 0:
        return src[::step, ::step]
    cropped = src[:h2, :w2]
    reshaped = cropped.reshape(h2 // step, step, w2 // step, step)
    return reshaped.mean(axis=(1, 3))


def _volume_brick_use_alignment(stack_id):
    """
    Whether grayscale brick sampling applies the stack alignment shifts (same as the 2D aligned preview).
    """
    alignment = load_alignment(stack_id)
    transforms = alignment.get("transforms") or []
    if not transforms:
        return False
    return bool(alignment.get("enabled", True))


def _apply_stack_slice_alignment(stack_id, slice_index, array):
    """
    Translate one slice according to alignment.json (full-resolution pixel coordinates).

    Args:
        stack_id (str): stack ID
        slice_index (int): source slice index
        array (numpy.ndarray): 2D grayscale slice

    Returns:
        numpy.ndarray: translated slice
    """
    if not _volume_brick_use_alignment(stack_id):
        return array
    shift_x, shift_y = get_slice_shift(stack_id, slice_index)
    if shift_x or shift_y:
        return _translate_array(np.asarray(array), int(shift_x), int(shift_y))
    return array


def _preview_downsample_from_array(arr, max_xy, roi=None):
    """
    Large-image preview: ROI crop + PIL BOX downsampling of a loaded 2D array.

    Args:
      arr: 2D uint8/float grayscale array (may be the aligned full image)
      max_xy: target length of the longest side in pixels
      roi: optional ROI dict (x/y/width/height)
    Returns:
      (float32 ndarray, xy_step, source_wh)
    """
    arr = np.asarray(arr)
    if arr.ndim == 3:
        arr = arr[:, :, 0]
    full_h, full_w = arr.shape[:2]
    if roi:
        x = int(roi.get("x") or 0)
        y = int(roi.get("y") or 0)
        w = int(roi.get("width") or 0)
        h = int(roi.get("height") or 0)
        if w > 0 and h > 0:
            y0 = max(0, y)
            x0 = max(0, x)
            y1 = min(full_h, y0 + h)
            x1 = min(full_w, x0 + w)
            arr = arr[y0:y1, x0:x1]
    full_w = max(1, int(arr.shape[1]))
    full_h = max(1, int(arr.shape[0]))
    max_xy = max(64, int(max_xy or 320))
    xy_step = max(1, int(np.ceil(max(full_w, full_h) / float(max_xy))))
    out_w = max(1, full_w // xy_step)
    out_h = max(1, full_h // xy_step)
    if out_w != full_w or out_h != full_h:
        image = Image.fromarray(np.asarray(arr))
        image = image.resize((out_w, out_h), Image.Resampling.BOX)
        arr = np.asarray(image)
    return np.asarray(arr, dtype=np.float32), int(xy_step), (full_w, full_h)


def _build_reconstruction_roi_local_mask(roi, offset_x, offset_y, width, height):
    """Binary mask of the reconstruction ROI inside its cropped bounding box."""
    if not roi or width <= 0 or height <= 0:
        return None
    shape_type = str(roi.get("shape_type") or roi.get("shapeType") or "rectangle").lower()
    if shape_type not in ("ellipse", "polygon"):
        return None
    mask_image = Image.new("L", (int(width), int(height)), 0)
    draw = ImageDraw.Draw(mask_image)
    if shape_type == "polygon":
        points = roi.get("points") or []
        if len(points) < 3:
            return None
        polygon = [(float(point[0]) - offset_x, float(point[1]) - offset_y) for point in points]
        draw.polygon(polygon, fill=255)
    else:
        x = int(roi.get("x") or 0) - offset_x
        y = int(roi.get("y") or 0) - offset_y
        w = int(roi.get("width") or 0)
        h = int(roi.get("height") or 0)
        draw.ellipse([x, y, x + w, y + h], fill=255)
    return np.asarray(mask_image, dtype=np.uint8) > 0


def _load_grayscale_volume(stack_id, roi=None, preview_mode=False, progress_state=None, z_step=1, max_xy=0):
    """Read the source grayscale stack, downsampled in XY/Z for previews; applies alignment shifts per slice when enabled."""
    files = _list_stack_slice_files(stack_id)
    if not files:
        raise ValueError("Stack has no source slice files")
    selected, z_step = _choose_brick_slice_indices(files, roi, preview_mode, z_step=z_step)
    effective_roi = resolve_reconstruction_roi(roi)
    max_xy = int(max_xy or 0) if preview_mode else 0

    frames = []
    source_shape = None
    xy_step = 1
    roi_mask = None
    # Large previews are downsampled with PIL so that very large slices never become full float32 arrays
    large_xy_thr = int(getattr(config, "SBFSEM_BLOCK_LARGE_XY_THRESHOLD", 2048) or 2048)
    use_pil_preview = bool(preview_mode and max_xy > 0)

    for pos, slice_index in enumerate(selected):
        if progress_state and (pos == 0 or pos % 16 == 0):
            _report_reconstruction_progress(progress_state, f"Reading grayscale slice {pos + 1}/{len(selected)}")
        with Image.open(files[slice_index]) as image:
            peek_w = max(1, int(image.width))
            peek_h = max(1, int(image.height))
            if source_shape is None:
                source_shape = [peek_w, peek_h, int(len(files))]
            # Large preview: downsample before further processing (rectangular ROI is cropped directly; ellipse/polygon ROI uses the numpy path)
            shape_type = ""
            if effective_roi:
                shape_type = str(
                    effective_roi.get("shape_type") or effective_roi.get("shapeType") or "rectangle"
                ).lower()
            if (
                use_pil_preview
                and max(peek_w, peek_h) >= large_xy_thr
                and shape_type not in ("ellipse", "polygon")
            ):
                arr = np.asarray(image)
                if arr.ndim == 3:
                    arr = arr[:, :, 0]
                arr = _apply_stack_slice_alignment(stack_id, slice_index, arr)
                arr, xy_step, _src_wh = _preview_downsample_from_array(arr, max_xy, effective_roi)
                frames.append(arr)
                continue

            arr = np.asarray(image)
        if arr.ndim == 3:
            arr = arr[:, :, 0]
        arr = _apply_stack_slice_alignment(stack_id, slice_index, arr)
        if source_shape is None:
            source_shape = [int(arr.shape[1]), int(arr.shape[0]), int(len(files))]
        # Crop the ROI first, then compute xy_step from the cropped size
        if effective_roi:
            x = int(effective_roi.get("x") or 0)
            y = int(effective_roi.get("y") or 0)
            w = int(effective_roi.get("width") or 0)
            h = int(effective_roi.get("height") or 0)
            if w > 0 and h > 0:
                y0 = max(0, y)
                x0 = max(0, x)
                y1 = min(arr.shape[0], y0 + h)
                x1 = min(arr.shape[1], x0 + w)
                arr = arr[y0:y1, x0:x1]
                if shape_type in ("ellipse", "polygon"):
                    if roi_mask is None or roi_mask.shape != arr.shape:
                        roi_mask = _build_reconstruction_roi_local_mask(
                            effective_roi, x0, y0, arr.shape[1], arr.shape[0]
                        )
                    if roi_mask is not None:
                        background = float(np.min(arr)) if arr.size else 0.0
                        arr = np.where(roi_mask, arr, background)
        if max_xy and max(arr.shape[:2]) > max_xy:
            xy_step = int(np.ceil(max(arr.shape[:2]) / float(max_xy)))
            xy_step = max(1, xy_step)
        else:
            xy_step = 1
        if xy_step > 1:
            # Block-mean downsampling: with large steps plain striding samples only high-frequency
            # noise; averaging each xy_step x xy_step window keeps the tissue contrast.
            arr = _block_mean_downsample_2d(arr, xy_step)
        frames.append(np.asarray(arr, dtype=np.float32))
    volume = np.stack(frames, axis=0)
    return volume, {
        "sourceShapeXyz": source_shape,
        "sampledShapeZyx": [int(volume.shape[0]), int(volume.shape[1]), int(volume.shape[2])],
        "sliceIndices": selected,
        "zStep": int(z_step),
        "xyStep": int(xy_step),
        "roi": effective_roi,
        "xyDownsample": "pil_box" if (use_pil_preview and xy_step > 1) else (
            "block_mean" if xy_step > 1 else "none"
        ),
        "alignmentApplied": _volume_brick_use_alignment(stack_id),
    }
