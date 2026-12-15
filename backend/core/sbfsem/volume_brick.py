"""Block-browser volume brick: downsampled uint8 grayscale volume of a serial-section stack, cached on disk."""
import base64
import hashlib
import json
import logging
import os
import time

import numpy as np
from PIL import Image

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.segmentation_util import load_segmentation_meta, resolve_reconstruction_roi
from core.sbfsem.volume_brick_common import (
    _atomic_write_json,
    _atomic_write_u8_raw,
    _brick_paths,
    _list_stack_slice_files,
    _load_grayscale_volume,
    _normalize_grayscale_image,
    _resolve_brick_source_spacing_um,
    _slice_files_signature,
)

logger = logging.getLogger("emview")


def _peek_stack_xy_size(stack_id):
    """Read the width and height of the first slice to decide whether the stack is sampled as a large image."""
    files = _list_stack_slice_files(stack_id)
    if not files:
        return 0, 0
    try:
        with Image.open(files[0]) as image:
            width, height = image.size
        return int(width or 0), int(height or 0)
    except Exception:
        return 0, 0


def _peek_stack_slice_count(stack_id):
    """Number of stack slices (used for high-Z downsampling and the async-build decision)."""
    if not stack_id:
        return 0
    try:
        return len(_list_stack_slice_files(stack_id) or [])
    except Exception:
        return 0


def _is_large_sbfsem_stack(stack_id):
    """
    Whether the stack is treated as a large SBF-SEM stack (stronger downsampling + per-slice contrast).

    Args:
      stack_id: stack ID
    Returns:
      bool
    """
    if not stack_id:
        return False
    width, height = _peek_stack_xy_size(stack_id)
    large_thr = int(getattr(config, "SBFSEM_BLOCK_LARGE_XY_THRESHOLD", 2048) or 2048)
    return max(int(width or 0), int(height or 0)) >= large_thr


def _volume_preview_params(stack_id=None):
    """
    Block-browser sampling parameters.

    Large SBF-SEM stacks and high-Z stacks use stronger downsampling so the first build/download does not time out.
    """
    z_step = int(getattr(config, "SBFSEM_VOLUME_BRICK_PREVIEW_Z_STEP", 2) or 2)
    max_xy = int(getattr(config, "SBFSEM_VOLUME_BRICK_PREVIEW_MAX_XY", 384) or 384)
    if stack_id and _is_large_sbfsem_stack(stack_id):
        z_step = int(getattr(config, "SBFSEM_BLOCK_PREVIEW_Z_STEP", 4) or 4)
        max_xy = int(getattr(config, "SBFSEM_BLOCK_PREVIEW_MAX_XY", 256) or 256)
    slice_count = _peek_stack_slice_count(stack_id) if stack_id else 0
    soft = int(getattr(config, "SBFSEM_BLOCK_HIGH_Z_SOFT", 500) or 500)
    hard = int(getattr(config, "SBFSEM_BLOCK_HIGH_Z_HARD", 1000) or 1000)
    extreme = int(getattr(config, "SBFSEM_BLOCK_HIGH_Z_EXTREME", 2000) or 2000)
    if slice_count >= extreme:
        z_step = max(z_step, 8)
        max_xy = min(max_xy, 256)
    elif slice_count >= hard:
        z_step = max(z_step, 4)
        max_xy = min(max_xy, 288)
    elif slice_count >= soft:
        z_step = max(z_step, 3)
        max_xy = min(max_xy, 320)
    return max(1, z_step), max(64, max_xy)


def volume_brick_cache_ready(stack_id, roi=None, preview_mode=True):
    """Whether a usable volume brick cache exists on disk."""
    effective_roi = resolve_reconstruction_roi(roi)
    fingerprint = _brick_fingerprint(stack_id, effective_roi, preview_mode)
    raw_path, meta_path = _brick_paths(stack_id, fingerprint)
    if not (raw_path.exists() and meta_path.exists()):
        return False
    try:
        with open(meta_path, "r", encoding="utf-8") as file:
            meta = json.load(file)
        shape = tuple(int(v) for v in (meta.get("shapeZyx") or [0, 0, 0]))
        if shape[0] <= 0:
            return False
        return raw_path.stat().st_size == int(np.prod(shape))
    except Exception:
        return False


def should_build_volume_brick_async(stack_id, force_rebuild=False, preview_mode=True, roi=None):
    """
    Whether the brick should be built asynchronously (large stack without cache), to avoid gateway/browser timeouts.
    """
    if force_rebuild:
        # Forced rebuilds also run asynchronously (a synchronous build of a large stack times out)
        pass
    elif volume_brick_cache_ready(stack_id, roi=roi, preview_mode=preview_mode):
        return False
    thr = int(getattr(config, "SBFSEM_VOLUME_BRICK_ASYNC_SLICE_THRESHOLD", 600) or 600)
    if _peek_stack_slice_count(stack_id) >= thr:
        return True
    # Large-XY stacks block the request for minutes even with few slices, so they build asynchronously too
    return _is_large_sbfsem_stack(stack_id)


def _brick_contrast_mode(stack_id):
    """
    Brick contrast mode.

    Large SBF-SEM stacks: per-slice percentile stretch (matches the 2D browse p0.5-p99.5 + gamma and evens out brightness drift).
    Small stacks: global percentile stretch over the whole volume.
    """
    if _is_large_sbfsem_stack(stack_id):
        # Historical mode name; actual parameters are in _to_uint8_volume_per_slice
        return "per_slice_p1_p99"
    return "global_p1_p99_5"


def _brick_fingerprint(stack_id, roi, preview_mode):
    from core.sbfsem.image_util import _get_alignment_cache_key

    files = _list_stack_slice_files(stack_id)
    slice_sig = _slice_files_signature(files)
    z_step, max_xy = _volume_preview_params(stack_id)
    contrast_mode = _brick_contrast_mode(stack_id)
    payload = {
        "slice": slice_sig,
        "roi": roi or None,
        "preview": bool(preview_mode),
        "zStep": z_step,
        "maxXy": max_xy,
        "contrastMode": contrast_mode,
        # Same as the 2D BrowseTab displayParams defaults
        "perSliceLow": 0.5,
        "perSliceHigh": 99.5,
        "perSliceGamma": 0.95,
        "alignmentKey": _get_alignment_cache_key(stack_id),
        "alignedVolume": True,
        "version": 8,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _to_uint8_volume(grayscale):
    """Global percentile normalization of the grayscale volume to uint8."""
    norm = _normalize_grayscale_image(grayscale)
    return np.clip(np.round(norm * 255.0), 0, 255).astype(np.uint8)


def _to_uint8_volume_per_slice(grayscale, low=0.5, high=99.5, gamma=0.95):
    """
    Per-slice percentile stretch along Z, then conversion to uint8.

    Matches the default 2D slice browse displayParams:
      low=0.5 / high=99.5 / gamma=0.95
    Each slice gets its own contrast, so a global window does not flatten local contrast
    and brightness drift along Z does not show as bands in side views.

    Args:
      grayscale: float/int volume (Z,Y,X)
      low/high: per-slice lower/upper percentile
      gamma: exponent after stretching (<1 slightly brightens mid-gray, as in the slice preview)
    Returns:
      uint8 ndarray of the same shape
    """
    vol = np.asarray(grayscale)
    if vol.ndim != 3 or vol.size == 0:
        return _to_uint8_volume(grayscale)
    out = np.empty(vol.shape, dtype=np.uint8)
    lo_p = float(low)
    hi_p = float(high)
    g = float(gamma) if gamma is not None else 1.0
    if hi_p <= lo_p:
        hi_p = lo_p + 1.0
    if g <= 0:
        g = 1.0
    for zi in range(int(vol.shape[0])):
        sl = np.asarray(vol[zi], dtype=np.float32)
        if sl.size == 0:
            out[zi] = 0
            continue
        lo = float(np.percentile(sl, lo_p))
        hi = float(np.percentile(sl, hi_p))
        if hi <= lo:
            hi = lo + 1.0
        stretched = np.clip((sl - lo) / (hi - lo), 0.0, 1.0)
        if abs(g - 1.0) > 1e-6:
            stretched = np.power(stretched, g)
        out[zi] = np.clip(np.round(stretched * 255.0), 0, 255).astype(np.uint8)
    return out


def _grayscale_to_preview_uint8(stack_id, grayscale):
    """
    Choose the brick grayscale mapping by stack type.

    Args:
      stack_id: stack ID
      grayscale: source / downsampled grayscale volume
    Returns:
      (volume_u8, contrast_mode)
    """
    mode = _brick_contrast_mode(stack_id)
    if mode == "per_slice_p1_p99":
        # Same as the BrowseTab defaults: p0.5-p99.5 + gamma 0.95
        return _to_uint8_volume_per_slice(grayscale, low=0.5, high=99.5, gamma=0.95), mode
    return _to_uint8_volume(grayscale), mode


def _percentiles(volume_u8):
    flat = volume_u8.ravel()
    if flat.size == 0:
        return {"p1": 0, "p10": 0, "p25": 0, "p50": 0, "p75": 0, "p90": 0, "p95": 0, "p99": 255}
    vals = np.percentile(flat, [1, 10, 25, 50, 75, 90, 95, 99]).tolist()
    keys = ["p1", "p10", "p25", "p50", "p75", "p90", "p95", "p99"]
    return {key: float(vals[i]) for i, key in enumerate(keys)}


def _resolve_brick_physical_extent_um(effective_roi, source_spacing, slice_count_fallback=0):
    """
    Physical bounding box (um) from the ROI and the source stack calibration.
    Z uses source slice count x slice_z, not brick voxel count x sampled spacing.
    """
    pixel_y = float(source_spacing[1])
    pixel_x = float(source_spacing[2])
    slice_z = float(source_spacing[0])
    if not effective_roi:
        return None
    width = int(effective_roi.get("width") or 0)
    height = int(effective_roi.get("height") or 0)
    z_min = effective_roi.get("zMin")
    z_max = effective_roi.get("zMax")
    if width <= 0 or height <= 0:
        return None
    extent = {
        "x": width * pixel_x,
        "y": height * pixel_y,
    }
    if z_min is not None and z_max is not None:
        z_span = int(z_max) - int(z_min) + 1
        if z_span > 0:
            extent["z"] = z_span * slice_z
    elif slice_count_fallback > 0:
        extent["z"] = int(slice_count_fallback) * slice_z
    return extent


def _normalize_brick_spacing_um(shape_zyx, spacing_um, source_spacing, sampling, effective_roi):
    """
    Correct the brick Z voxel spacing so zStep is not counted twice (which stretches side views along Z).
    """
    spacing = dict(spacing_um or {})
    z_dim = max(1, int(shape_zyx[0]))
    sample = sampling if isinstance(sampling, dict) else {}
    z_step = max(1, int(sample.get("zStep") or sample.get("z_step") or 1))
    source_z = float(source_spacing[0])
    expected_sz = source_z * z_step
    spacing["z"] = float(spacing.get("z") or expected_sz)
    if abs(spacing["z"] - expected_sz) > expected_sz * 0.05:
        spacing["z"] = expected_sz
    extent = _resolve_brick_physical_extent_um(effective_roi, source_spacing)
    if extent and extent.get("z"):
        max_sz = float(extent["z"]) / float(z_dim)
        if spacing["z"] > max_sz * 1.01:
            spacing["z"] = max_sz
    spacing["y"] = float(spacing.get("y") or (float(source_spacing[1]) * max(1, int(sample.get("xyStep") or 1))))
    spacing["x"] = float(spacing.get("x") or (float(source_spacing[2]) * max(1, int(sample.get("xyStep") or 1))))
    return spacing


def _brick_display_size_um(shape_zyx, spacing_um):
    """Display bounding-box edge lengths from the brick voxel shape and the (corrected) spacing."""
    z, y, x = [max(1, int(v)) for v in shape_zyx]
    return {
        "x": x * float(spacing_um.get("x") or 1.0),
        "y": y * float(spacing_um.get("y") or 1.0),
        "z": z * float(spacing_um.get("z") or 1.0),
    }


def resolve_display_spacing_um(shape_zyx, spacing_um, max_anisotropy=8.0, sampling=None):
    """
    Display spacing for the 3D preview.

    When the physical calibration makes the bounding box too anisotropic (e.g. Z and XY calibration do not match),
    assume near-isotropic source voxels and restore relative sizes from the sampling steps zStep/xyStep,
    which avoids:
      1) a wrong calibration stretching the volume into a needle;
      2) "equal length per sampled voxel" stretching Z further (about 1.5x for zStep=2, xyStep=3).
    Measurements still use spacingUm.
    """
    z, y, x = [max(1, int(v)) for v in shape_zyx]
    if isinstance(spacing_um, dict):
        sz = float(spacing_um.get("z") or 1.0)
        sy = float(spacing_um.get("y") or 1.0)
        sx = float(spacing_um.get("x") or 1.0)
    else:
        sz, sy, sx = [float(v or 1.0) for v in list(spacing_um)[:3]]
    sz = sz if sz > 0 else 1.0
    sy = sy if sy > 0 else 1.0
    sx = sx if sx > 0 else 1.0
    phys = [z * sz, y * sy, x * sx]
    max_p = max(phys)
    min_p = min(v for v in phys if v > 0)
    anisotropy = float(max_p / min_p) if min_p > 0 else 1.0
    if min_p > 0 and anisotropy > float(max_anisotropy):
        sample = sampling if isinstance(sampling, dict) else {}
        z_step = max(1, int(sample.get("zStep") or sample.get("z_step") or 1))
        xy_step = max(1, int(sample.get("xyStep") or sample.get("xy_step") or 1))
        return {
            "z": float(z_step),
            "y": float(xy_step),
            "x": float(xy_step),
            "clamped": True,
            "mode": "source_isotropic_steps",
            "anisotropy": anisotropy,
            "zStep": z_step,
            "xyStep": xy_step,
        }
    return {
        "z": sz,
        "y": sy,
        "x": sx,
        "clamped": False,
        "mode": "physical",
        "anisotropy": anisotropy,
    }


def build_or_load_volume_brick(
    stack_id,
    roi=None,
    preview_mode=True,
    force_rebuild=False,
    stack_calibration=None,
    progress_callback=None,
):
    """
    Build or load the block-browser volume brick.

    Args:
        progress_callback: optional (percent, message, stage_key) progress callback (used by the Celery build)

    Returns:
        tuple: meta (with media URLs) and the uint8 volume ndarray
    """
    effective_roi = resolve_reconstruction_roi(roi)
    fingerprint = _brick_fingerprint(stack_id, effective_roi, preview_mode)
    raw_path, meta_path = _brick_paths(stack_id, fingerprint)

    def _progress(percent, message, stage_key=None):
        if not callable(progress_callback):
            return
        try:
            progress_callback(int(percent), str(message or ""), stage_key)
        except Exception:
            logger.debug("volume brick progress_callback failed", exc_info=True)

    if (not force_rebuild) and raw_path.exists() and meta_path.exists():
        with open(meta_path, "r", encoding="utf-8") as file:
            meta = json.load(file)
        shape = tuple(int(v) for v in (meta.get("shapeZyx") or [0, 0, 0]))
        volume = np.fromfile(raw_path, dtype=np.uint8)
        if volume.size == int(np.prod(shape)) and shape[0] > 0:
            volume = volume.reshape(shape)
            os.utime(raw_path, None)
            os.utime(meta_path, None)
            meta["fingerprint"] = fingerprint
            meta["cacheHit"] = True
            meta["displaySpacingUm"] = resolve_display_spacing_um(
                shape,
                meta.get("spacingUm") or {},
                sampling=meta.get("sampling"),
            )
            if not meta.get("contrastMode"):
                meta["contrastMode"] = _brick_contrast_mode(stack_id)
            # Cache hit: refresh the spacing from the current stack calibration (no need to re-read the slices)
            shape = tuple(int(v) for v in (meta.get("shapeZyx") or shape))
            live_source = None
            try:
                live_source = _resolve_brick_source_spacing_um(
                    stack_id,
                    load_segmentation_meta() or {},
                    stack_calibration=stack_calibration,
                )
            except Exception:
                live_source = None
            src = meta.get("sourceSpacingUm") or {}
            if live_source and live_source[0] > 0 and live_source[1] > 0:
                source_tuple = (
                    float(live_source[0]),
                    float(live_source[1]),
                    float(live_source[2]),
                )
                meta["sourceSpacingUm"] = {
                    "z": source_tuple[0],
                    "y": source_tuple[1],
                    "x": source_tuple[2],
                }
            elif src.get("z"):
                source_tuple = (
                    float(src.get("z") or 1),
                    float(src.get("y") or 1),
                    float(src.get("x") or 1),
                )
            else:
                source_tuple = None
            if source_tuple and shape[0] > 0:
                norm_spacing = _normalize_brick_spacing_um(
                    shape,
                    meta.get("spacingUm") or {},
                    source_tuple,
                    meta.get("sampling") or {},
                    meta.get("roi"),
                )
                meta["spacingUm"] = norm_spacing
                meta["physicalExtentUm"] = _resolve_brick_physical_extent_um(
                    meta.get("roi"),
                    source_tuple,
                    slice_count_fallback=int(
                        ((meta.get("sampling") or {}).get("sourceShapeXyz") or [0, 0, 0])[2] or 0
                    ),
                )
                meta["displaySizeUm"] = _brick_display_size_um(shape, norm_spacing)
                meta["displaySpacingUm"] = resolve_display_spacing_um(
                    shape, norm_spacing, sampling=meta.get("sampling")
                )
                # Write back so the next load does not read a stale Z (common after recalibration)
                try:
                    with open(meta_path, "w", encoding="utf-8") as meta_file:
                        json.dump(meta, meta_file, ensure_ascii=False, indent=2)
                except Exception:
                    logger.warning("Failed to write back brick meta after refreshing spacing: %s", meta_path)
            return meta, volume

    z_step, max_xy = _volume_preview_params(stack_id)
    _progress(2, "Preparing to read slices (preview brick)...", "read_slices")
    progress_state = None
    if callable(progress_callback):
        progress_state = {
            "callback": progress_callback,
            "current": 2,
            "total": 100,
            "stage_counters": {},
        }
    grayscale, sampling = _load_grayscale_volume(
        stack_id,
        roi=effective_roi,
        preview_mode=bool(preview_mode),
        progress_state=progress_state,
        z_step=z_step,
        max_xy=max_xy,
    )

    _progress(85, "Contrast mapping and writing...", "encode")
    volume, contrast_mode = _grayscale_to_preview_uint8(stack_id, grayscale)
    shape_zyx = [int(volume.shape[0]), int(volume.shape[1]), int(volume.shape[2])]
    meta_seg = load_segmentation_meta() or {}
    source_spacing = _resolve_brick_source_spacing_um(
        stack_id,
        meta_seg,
        stack_calibration=stack_calibration,
    )
    sampled_spacing = (
        float(source_spacing[0]) * int(sampling.get("zStep") or 1),
        float(source_spacing[1]) * int(sampling.get("xyStep") or 1),
        float(source_spacing[2]) * int(sampling.get("xyStep") or 1),
    )
    media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
    rel_base = f"{sbfsem_paths.reconstruction_rel_dir(stack_id)}/volume_brick"
    spacing_um = _normalize_brick_spacing_um(
        shape_zyx,
        {"z": sampled_spacing[0], "y": sampled_spacing[1], "x": sampled_spacing[2]},
        source_spacing,
        sampling,
        effective_roi,
    )
    physical_extent = _resolve_brick_physical_extent_um(
        effective_roi,
        source_spacing,
        slice_count_fallback=int((sampling.get("sourceShapeXyz") or [0, 0, 0])[2] or 0),
    )
    display_size = _brick_display_size_um(shape_zyx, spacing_um)
    if physical_extent and physical_extent.get("z") and display_size["z"] > physical_extent["z"] * 1.01:
        spacing_um["z"] = float(physical_extent["z"]) / max(1, int(shape_zyx[0]))
        display_size = _brick_display_size_um(shape_zyx, spacing_um)
    meta = {
        "fingerprint": fingerprint,
        "cacheHit": False,
        "dtype": "uint8",
        "shapeZyx": shape_zyx,
        "spacingUm": spacing_um,
        "displaySpacingUm": resolve_display_spacing_um(shape_zyx, spacing_um, sampling=sampling),
        "sourceSpacingUm": {"z": source_spacing[0], "y": source_spacing[1], "x": source_spacing[2]},
        "physicalExtentUm": physical_extent,
        "displaySizeUm": display_size,
        "sampling": sampling,
        "roi": effective_roi,
        "contrastMode": contrast_mode,
        "qualityTier": "preview",
        "percentiles": _percentiles(volume),
        "byteLength": int(volume.size),
        "rawRelPath": f"{rel_base}/{fingerprint}.raw",
        "rawUrl": f"{media_prefix}/{rel_base}/{fingerprint}.raw",
        "metaUrl": f"{media_prefix}/{rel_base}/{fingerprint}.json",
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    _atomic_write_u8_raw(raw_path, volume)
    _atomic_write_json(meta_path, meta)
    _progress(100, "Block-face data ready", "done")
    return meta, volume


def get_volume_brick_meta(
    stack_id,
    roi=None,
    preview_mode=True,
    include_preview_b64=False,
    force_rebuild=False,
    stack_calibration=None,
    progress_callback=None,
):
    """Public API: return the brick metadata; optionally a small base64 preview (debugging only)."""
    meta, volume = build_or_load_volume_brick(
        stack_id,
        roi=roi,
        preview_mode=preview_mode,
        force_rebuild=bool(force_rebuild),
        stack_calibration=stack_calibration,
        progress_callback=progress_callback,
    )
    payload = dict(meta)
    if include_preview_b64 and volume.size <= 2_000_000:
        payload["dataBase64"] = base64.b64encode(volume.tobytes()).decode("ascii")
    return payload
