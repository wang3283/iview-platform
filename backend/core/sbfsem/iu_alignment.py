import json
import threading
from io import BytesIO
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.iu_io import (
    _ALIGNMENT_CACHE,
    _ALIGNMENT_CACHE_LOCK,
    get_alignment_path,
    list_tiff_files,
)

def load_alignment(stack_id="default"):
    """
    Read saved alignment parameters (cached in-process by file mtime).

    Args:
        stack_id (str): stack business ID

    Returns:
        dict: alignment parameter data
    """
    path = get_alignment_path(stack_id)
    if not path.exists():
        return {
            "enabled": False,
            "transforms": []
        }
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        mtime_ns = -1
    with _ALIGNMENT_CACHE_LOCK:
        cached = _ALIGNMENT_CACHE.get(stack_id)
        if cached and cached[0] == mtime_ns:
            return cached[1]
    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)
    # Break detection now uses the similarity of the two aligned slices (pairs[].similarity).
    # Breaks computed by the old algorithm (phase score vs. whole-stack median, which over-reports) or old results without this field:
    # are not recomputed, only flagged breaksUnverified so the UI can prompt "re-align before per-segment alignment"
    pairs_list = data.get("pairs") or []
    if data.get("breaks") and any(item.get("similarity") is None for item in pairs_list):
        data["breaksUnverified"] = True
    with _ALIGNMENT_CACHE_LOCK:
        _ALIGNMENT_CACHE[stack_id] = (mtime_ns, data)
    return data

def save_alignment(stack_id, alignment):
    """
    Save alignment parameters.

    Args:
        stack_id (str): stack business ID
        alignment (dict): alignment parameter data

    Returns:
        dict: saved alignment parameters
    """
    path = get_alignment_path(stack_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        json.dump(alignment, file, ensure_ascii=False, indent=2)
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        mtime_ns = -1
    with _ALIGNMENT_CACHE_LOCK:
        _ALIGNMENT_CACHE[stack_id] = (mtime_ns, alignment)
    # Only invalidate the in-memory preview and aligned-preview caches; unaligned L1 JPEGs do not depend on shifts, so keep them to avoid regenerating the whole stack
    clear_preview_cache()
    try:
        from core.sbfsem.preview_cache import clear_aligned_preview_cache

        clear_aligned_preview_cache(stack_id)
    except Exception:
        pass
    return alignment

def reset_alignment(stack_id="default"):
    """
    Reset alignment parameters.

    Args:
        stack_id (str): stack business ID

    Returns:
        dict: alignment parameters after reset
    """
    alignment = {
        "enabled": False,
        "transforms": []
    }
    return save_alignment(stack_id, alignment)

def set_alignment_enabled(stack_id, enabled):
    """
    Set whether alignment is enabled.

    Args:
        stack_id (str): stack business ID
        enabled (bool): whether to enable alignment

    Returns:
        dict: updated alignment parameters
    """
    alignment = load_alignment(stack_id)
    alignment["enabled"] = bool(enabled)
    return save_alignment(stack_id, alignment)

def update_slice_alignment_shift(stack_id, slice_index, shift_x, shift_y):
    """
    Update the translation alignment parameters of the given slice.

    Args:
        stack_id (str): stack business ID
        slice_index (int): slice index
        shift_x (int): translation along X (pixels)
        shift_y (int): translation along Y (pixels)

    Returns:
        dict: updated alignment parameters
    """
    alignment = load_alignment(stack_id)
    transforms = alignment.get("transforms") or []
    if slice_index < 0 or slice_index >= len(transforms):
        raise ValueError("Invalid slice index")
    transforms[slice_index]["shiftX"] = int(shift_x)
    transforms[slice_index]["shiftY"] = int(shift_y)
    alignment["transforms"] = transforms
    alignment["enabled"] = True
    return save_alignment(stack_id, alignment)

def apply_alignment_offset(stack_id, offset_x, offset_y):
    """
    Add a uniform translation offset to all slices (manual global fine adjustment).

    Args:
        stack_id (str): stack business ID
        offset_x (int): offset along X
        offset_y (int): offset along Y

    Returns:
        dict: updated alignment parameters
    """
    alignment = load_alignment(stack_id)
    transforms = alignment.get("transforms") or []
    if not transforms:
        raise ValueError("No alignment parameters yet")
    delta_x = int(offset_x)
    delta_y = int(offset_y)
    for transform in transforms:
        transform["shiftX"] = int(transform.get("shiftX", 0) + delta_x)
        transform["shiftY"] = int(transform.get("shiftY", 0) + delta_y)
    alignment["transforms"] = transforms
    alignment["enabled"] = True
    return save_alignment(stack_id, alignment)

def get_slice_shift(stack_id, slice_index):
    """
    Get the display translation parameters of the given slice.

    Args:
        stack_id (str): stack business ID
        slice_index (int): slice index

    Returns:
        tuple[int, int]: translation along X and Y
    """
    alignment = load_alignment(stack_id)
    transforms = alignment.get("transforms", [])
    if slice_index < 0 or slice_index >= len(transforms):
        return 0, 0
    transform = transforms[slice_index]
    return int(transform.get("shiftX", 0)), int(transform.get("shiftY", 0))

def compute_translation_alignment(
    stack_dir,
    target_width=512,
    roi=None,
    method="smart",
    progress_callback=None,
    stack_id="default"
):
    """
    Compute translation alignment parameters of an image stack; supports several strategies.

    Args:
        stack_dir (Path): stack directory
        target_width (int): downsampled width used for the alignment computation
        roi (dict | None): optional ROI parameters
        method (str): alignment strategy, smart / reference-gradient / pairwise-gradient / pairwise
        progress_callback (callable | None): optional progress callback

    Returns:
        dict: alignment parameters and relative shift of each slice pair
    """
    files = list_tiff_files(stack_dir)
    if not files:
        alignment = {
            "enabled": False,
            "method": method,
            "transforms": [],
            "pairs": []
        }
        return save_alignment(stack_id, alignment)

    # No automatic alignment ROI
    # Register inside an ROI only when the user passes one explicitly; otherwise use the whole image (which averages out local gradient bias).
    effective_roi = roi
    reference_index = len(files) // 2
    normalized_method = method or "smart"

    if normalized_method == "smart":
        # smart = whole-image adjacent-gradient registration + automatic detrending; no need to detect a texture ROI
        normalized_method = "pairwise-gradient"

    if normalized_method == "reference-gradient":
        alignment = _compute_reference_gradient_alignment(
            files,
            target_width,
            effective_roi,
            reference_index,
            progress_callback
        )
        alignment["method"] = "reference-gradient"
    elif normalized_method == "pairwise-gradient":
        alignment = _compute_pairwise_gradient_alignment(
            files,
            target_width,
            effective_roi,
            progress_callback
        )
        alignment["method"] = "pairwise-gradient"
        # Automatically remove low-frequency drift
        # Layer-by-layer accumulation can introduce smooth drift (real slow drift or residual bias); a uniform high-pass keeps only the high-frequency slice-to-slice corrections.
        # Cut into continuous segments at breaks first; accumulate and detrend each segment independently so shifts are not carried across a break
        _apply_alignment_segments(alignment)
    else:
        alignment = _compute_pairwise_intensity_alignment(
            files,
            target_width,
            effective_roi,
            progress_callback
        )
        alignment["method"] = "roi-phase-correlation-translation" if effective_roi else "phase-correlation-translation"
        _apply_alignment_segments(alignment)

    alignment["targetWidth"] = target_width
    alignment["roi"] = effective_roi
    alignment["referenceSliceIndex"] = reference_index
    alignment["referenceSliceName"] = files[reference_index].name
    alignment["enabled"] = True
    alignment["quality"] = _summarize_alignment_quality(alignment)
    saved_alignment = save_alignment(stack_id, alignment)
    if progress_callback:
        progress_callback(len(files), len(files), "Alignment complete")
    return saved_alignment

def _summarize_alignment_quality(alignment):
    """
    Summarize alignment quality measures for front end display (confidence + large slice-to-slice jumps).

    Args:
        alignment (dict): alignment result containing transforms / pairs

    Returns:
        dict: meanScore / minScore / lowScoreRatio / largeJumpCount / maxPairStep
    """
    pairs = alignment.get("pairs") or []
    transforms = alignment.get("transforms") or []
    scores = [float(item.get("score") or 0) for item in pairs]
    mean_score = float(sum(scores) / len(scores)) if scores else None
    min_score = float(min(scores)) if scores else None
    low_ratio = (
        float(sum(1 for score in scores if score < 0.25) / len(scores))
        if scores else None
    )

    large_jump_count = 0
    max_pair_step = 0.0
    break_to = {int(item.get("toSlice")) for item in (alignment.get("breaks") or [])}
    for index in range(1, len(transforms)):
        if index in break_to:
            # The two sides of a break are different continuous segments; discontinuous shifts are expected and not counted as a "large slice-to-slice jump"
            continue
        prev = transforms[index - 1]
        curr = transforms[index]
        dx = int(curr.get("shiftX", 0)) - int(prev.get("shiftX", 0))
        dy = int(curr.get("shiftY", 0)) - int(prev.get("shiftY", 0))
        mag = float((dx * dx + dy * dy) ** 0.5)
        if mag > max_pair_step:
            max_pair_step = mag
        if mag >= 20:
            large_jump_count += 1

    return {
        "meanScore": mean_score,
        "minScore": min_score,
        "lowScoreRatio": low_ratio,
        "largeJumpCount": large_jump_count,
        "maxPairStep": max_pair_step,
        "breakCount": len(alignment.get("breaks") or []),
        "suspectSliceCount": len(alignment.get("suspectSlices") or []),
        "scoreVersion": 2,
    }

def _compute_pairwise_intensity_alignment(files, target_width, roi, progress_callback):
    """
    Align by phase correlation of adjacent slices on the raw intensity images (legacy strategy).

    Args:
        files (list[Path]): TIFF file list
        target_width (int): alignment thumbnail width
        roi (dict | None): ROI parameters
        progress_callback (callable | None): progress callback

    Returns:
        dict: alignment result
    """
    transforms = []
    pairs = []

    if progress_callback:
        progress_callback(0, len(files), "Reading first slice")

    previous, step = _load_alignment_thumbnail(files[0], target_width, roi)
    previous_hp = _highpass_thumbnail(previous)
    current_shift_x = 0
    current_shift_y = 0
    transforms.append({
        "fileName": files[0].name,
        "shiftX": 0,
        "shiftY": 0
    })

    for index in range(1, len(files)):
        if progress_callback:
            progress_callback(index, len(files), f"Computing slice {index + 1} ...")
        current, step = _load_alignment_thumbnail(files[index], target_width, roi)
        current_hp = _highpass_thumbnail(current)
        dx, dy, score = _estimate_shift(previous, current, use_gradient=False)
        raw_dx = int(round(dx * step))
        raw_dy = int(round(dy * step))
        raw_dx, raw_dy = _sanitize_alignment_shift(raw_dx, raw_dy, score, _MAX_RELATIVE_SHIFT_PX)
        if score < _MIN_ALIGNMENT_SCORE:
            raw_dx = 0
            raw_dy = 0
        # Dead zone for adjacent shifts
        # Prevents sub-pixel noise from accumulating into false drift: relative shifts shorter than the threshold are treated as no movement.
        if abs(raw_dx) < _MIN_PAIR_SHIFT_PX:
            raw_dx = 0
        if abs(raw_dy) < _MIN_PAIR_SHIFT_PX:
            raw_dy = 0
        # Verify the shift actually adopted; if it does not match, search within +/-32 px and correct it (not a break)
        raw_dx, raw_dy, similarity, _corrected = _verify_pair_shift(
            previous_hp, current_hp, raw_dx, raw_dy, step, _highpass_factor(current.shape[1]),
            estimated=(dx, dy)
        )
        current_shift_x += raw_dx
        current_shift_y += raw_dy
        pairs.append({
            "from": files[index - 1].name,
            "to": files[index].name,
            "relativeShiftX": raw_dx,
            "relativeShiftY": raw_dy,
            "score": score,
            "similarity": similarity
        })
        transforms.append({
            "fileName": files[index].name,
            "shiftX": current_shift_x,
            "shiftY": current_shift_y
        })
        previous = current
        previous_hp = current_hp

    return {
        "transforms": transforms,
        "pairs": pairs
    }

def _compute_pairwise_gradient_alignment(files, target_width, roi, progress_callback):
    """
    Align adjacent slices on gradient images, ignoring low-confidence shifts.

    Args:
        files (list[Path]): TIFF file list
        target_width (int): alignment thumbnail width
        roi (dict | None): ROI parameters
        progress_callback (callable | None): progress callback

    Returns:
        dict: alignment result
    """
    transforms = []
    pairs = []

    if progress_callback:
        progress_callback(0, len(files), "Reading first slice")

    previous, step = _load_alignment_thumbnail(files[0], target_width, roi)
    previous_hp = _highpass_thumbnail(previous)
    previous_signal = _alignment_gradient_signal(previous)
    current_shift_x = 0
    current_shift_y = 0
    transforms.append({
        "fileName": files[0].name,
        "shiftX": 0,
        "shiftY": 0,
        "score": 1.0
    })

    for index in range(1, len(files)):
        if progress_callback:
            progress_callback(index, len(files), f"Computing slice {index + 1} ...")
        current, step = _load_alignment_thumbnail(files[index], target_width, roi)
        current_signal = _alignment_gradient_signal(current)
        current_hp = _highpass_thumbnail(current)
        dx, dy, score = _estimate_shift(previous_signal, current_signal, use_gradient=False)
        raw_dx = int(round(dx * step))
        raw_dy = int(round(dy * step))
        raw_dx, raw_dy = _sanitize_alignment_shift(raw_dx, raw_dy, score, _MAX_RELATIVE_SHIFT_PX)
        if score < _MIN_ALIGNMENT_SCORE:
            raw_dx = 0
            raw_dy = 0
        # Dead zone for adjacent shifts
        # Prevents sub-pixel noise from accumulating into false drift: relative shifts shorter than the threshold are treated as no movement.
        if abs(raw_dx) < _MIN_PAIR_SHIFT_PX:
            raw_dx = 0
        if abs(raw_dy) < _MIN_PAIR_SHIFT_PX:
            raw_dy = 0
        # Verify the shift actually adopted; if it does not match, search within +/-32 px and correct it (not a break)
        raw_dx, raw_dy, similarity, _corrected = _verify_pair_shift(
            previous_hp, current_hp, raw_dx, raw_dy, step, _highpass_factor(current.shape[1]),
            estimated=(dx, dy)
        )
        current_shift_x += raw_dx
        current_shift_y += raw_dy
        pairs.append({
            "from": files[index - 1].name,
            "to": files[index].name,
            "relativeShiftX": raw_dx,
            "relativeShiftY": raw_dy,
            "score": score,
            "similarity": similarity
        })
        transforms.append({
            "fileName": files[index].name,
            "shiftX": current_shift_x,
            "shiftY": current_shift_y,
            "score": score
        })
        previous_signal = current_signal
        previous_hp = current_hp

    return {
        "transforms": transforms,
        "pairs": pairs
    }

def _compute_reference_gradient_alignment(files, target_width, roi, reference_index, progress_callback):
    """
    Align all slices to a reference slice using gradient images and sub-pixel phase correlation.

    Args:
        files (list[Path]): TIFF file list
        target_width (int): alignment thumbnail width
        roi (dict | None): ROI parameters
        reference_index (int): reference slice index
        progress_callback (callable | None): progress callback

    Returns:
        dict: alignment result
    """
    transforms = [None] * len(files)
    pairs = []

    if progress_callback:
        progress_callback(0, len(files), f"Reading reference slice {reference_index + 1}")

    reference_thumb, step = _load_alignment_thumbnail(files[reference_index], target_width, roi)
    reference_signal = _alignment_gradient_signal(reference_thumb)
    transforms[reference_index] = {
        "fileName": files[reference_index].name,
        "shiftX": 0,
        "shiftY": 0,
        "score": 1.0
    }

    for index in range(len(files)):
        if index == reference_index:
            continue
        if progress_callback:
            progress_callback(index, len(files), f"Aligning slice {index + 1} ...")
        current_thumb, _ = _load_alignment_thumbnail(files[index], target_width, roi)
        current_signal = _alignment_gradient_signal(current_thumb)
        dx, dy, score = _estimate_shift(reference_signal, current_signal, use_gradient=False)
        shift_x = int(round(dx * step))
        shift_y = int(round(dy * step))
        shift_x, shift_y = _sanitize_alignment_shift(shift_x, shift_y, score, _MAX_REFERENCE_SHIFT_PX)
        if score < _MIN_ALIGNMENT_SCORE:
            shift_x = 0
            shift_y = 0
        pairs.append({
            "from": files[reference_index].name,
            "to": files[index].name,
            "relativeShiftX": shift_x,
            "relativeShiftY": shift_y,
            "score": score
        })
        transforms[index] = {
            "fileName": files[index].name,
            "shiftX": shift_x,
            "shiftY": shift_y,
            "score": score
        }

    return {
        "transforms": transforms,
        "pairs": pairs
    }

# Break / bad-slice detection thresholds
# Suspected bad slice: match confidence on both sides is below this value, and one side is a break or the relative shift is >= _SUSPECT_JUMP_PX
_SUSPECT_SCORE = 0.4
_SUSPECT_SIMILARITY = 0.35
_SUSPECT_JUMP_PX = 60


def _highpass_thumbnail(thumbnail):
    """
    Take the local texture component of a thumbnail (high-pass image after removing large-scale brightness/vignetting) to judge whether adjacent slices are continuous in content.

    Thumbnails wider than 512 are first downsampled by an integer factor so the similarity cost is independent of the alignment precision.

    Args:
        thumbnail (numpy.ndarray): normalized thumbnail

    Returns:
        numpy.ndarray: high-pass thumbnail (float32)
    """
    from scipy.ndimage import gaussian_filter

    array = np.asarray(thumbnail, dtype=np.float32)
    factor = max(1, int(array.shape[1] // 512))
    if factor > 1:
        height = (array.shape[0] // factor) * factor
        width = (array.shape[1] // factor) * factor
        array = array[:height, :width].reshape(
            height // factor, factor, width // factor, factor).mean(axis=(1, 3))
    highpass = array - gaussian_filter(array, 6)
    return gaussian_filter(highpass, 1.0).astype(np.float32, copy=False)


def _ncc_at_shift(first, second, shift_x, shift_y):
    """Normalized cross-correlation of the overlapping region of two same-size images under a given integer shift."""
    height, width = first.shape
    a = first[max(0, shift_y):height + min(0, shift_y), max(0, shift_x):width + min(0, shift_x)]
    b = second[max(0, -shift_y):height + min(0, -shift_y), max(0, -shift_x):width + min(0, -shift_x)]
    if a.size < 1000:
        return -1.0
    a = a - a.mean()
    b = b - b.mean()
    denom = float(np.sqrt((a * a).sum() * (b * b).sum())) + 1e-9
    return float((a * b).sum() / denom)


def _highpass_factor(thumbnail_width):
    """Integer downsampling factor that _highpass_thumbnail uses for thumbnails wider than 512 (must stay consistent with the shift scaling)."""
    return max(1, int(int(thumbnail_width) // 512))


def _aligned_similarity(previous_hp, current_hp, dx, dy, factor=1):
    """
    Similarity of two slices under a given shift (normalized cross-correlation of high-pass images, allowing only a +/-1 px residual at the rounding-error level).

    Unlike the phase-correlation score: in continuous stacks with weak texture the phase score is low overall, whereas this measures
    "how similar the two slices actually look after alignment". True breaks (discontinuous content) are near 0, continuous slices are mostly above 0.4;
    continuous pairs with scratches/folds/slight rotation are about 0.1-0.3.

    Args:
        previous_hp / current_hp (numpy.ndarray): results of _highpass_thumbnail
        dx, dy (float): shift (thumbnail pixels, same convention as the phase-correlation dx/dy)
        factor (int): downsampling factor of the high-pass image relative to the thumbnail; the shift must be scaled down by the same factor

    Returns:
        float: similarity (-1 to 1)
    """
    center_x = int(round(float(dx) / factor))
    center_y = int(round(float(dy) / factor))
    # The residual tolerance only absorbs the error of rounding the shift to high-pass pixels (at most 0.5 px at 2x downsampling),
    # and must not be enlarged: a large tolerance would find high similarity where the shift does not actually match, recording uncorrected pairs as aligned
    tolerance = 1 if factor > 1 else 0
    best_value = -2.0
    for extra_y in range(-tolerance, tolerance + 1):
        for extra_x in range(-tolerance, tolerance + 1):
            value = _ncc_at_shift(previous_hp, current_hp, center_x + extra_x, center_y + extra_y)
            if value > best_value:
                best_value = value
    return round(float(best_value), 4)


# Wide shift search before a break: maximum radius (high-pass pixels; about +/-32 px for a 1024-wide thumbnail) and the minimum similarity to be considered continuous.
# The actual radius is also limited by _MAX_RELATIVE_SHIFT_PX (full-resolution pixels) to avoid spurious peaks far beyond the single-slice shift limit in large-step stacks
_WIDE_SEARCH_RADIUS = 16
_WIDE_SEARCH_MIN_SIMILARITY = 0.4
# Use a candidate shift when it is clearly better than the adopted shift: similarity at least 0.25 and 0.15 higher (the maximum found for true breaks is mostly below 0.2)
_ADOPT_MIN_SIMILARITY = 0.25
_ADOPT_MIN_GAIN = 0.15


def _wide_shift_search(previous_hp, current_hp, radius=_WIDE_SEARCH_RADIUS, candidates=8):
    """
    Search within +/-radius for the shift that makes two high-pass images most similar (several FFT cross-correlation peaks, rechecked with exact NCC +/-1 px).

    Args:
        previous_hp / current_hp (numpy.ndarray): high-pass images
        radius (int): search radius (high-pass pixels)
        candidates (int): number of cross-correlation peaks to recheck

    Returns:
        tuple[int, int, float]: (shift_x, shift_y, similarity), same convention as _ncc_at_shift
    """
    first = previous_hp - float(previous_hp.mean())
    second = current_hp - float(current_hp.mean())
    height, width = first.shape
    pad_h = height + radius
    pad_w = width + radius
    corr = np.fft.irfft2(
        np.fft.rfft2(first, s=(pad_h, pad_w)) * np.conj(np.fft.rfft2(second, s=(pad_h, pad_w))),
        s=(pad_h, pad_w)
    )
    offsets = range(-radius, radius + 1)
    window = np.empty((len(offsets), len(offsets)), dtype=np.float32)
    for row, sy in enumerate(offsets):
        for col, sx in enumerate(offsets):
            window[row, col] = corr[sy % pad_h, sx % pad_w]
    best = (0, 0, -2.0)
    work = window.copy()
    for _ in range(candidates):
        row, col = np.unravel_index(int(np.argmax(work)), work.shape)
        if not np.isfinite(work[row, col]):
            break
        work[max(0, row - 3):row + 4, max(0, col - 3):col + 4] = -np.inf
        sy = offsets[row]
        sx = offsets[col]
        for extra_y in (-1, 0, 1):
            for extra_x in (-1, 0, 1):
                value = _ncc_at_shift(previous_hp, current_hp, sx + extra_x, sy + extra_y)
                if value > best[2]:
                    best = (sx + extra_x, sy + extra_y, value)
    return best[0], best[1], float(best[2])


def _verify_pair_shift(previous_hp, current_hp, raw_dx, raw_dy, step, factor, estimated=None):
    """
    Verify the shift actually adopted for a pair of adjacent slices; use a better shift when it is wrong (low similarity).

    Low similarity has two possible causes: a true break (discontinuous content, no shift matches) or a shift that does not match (phase correlation failed,
    zeroed by confidence / dead zone / clamping). Procedure:
      1. Measure the similarity at the adopted shift first;
      2. If below 0.4, measure two candidates: the raw phase-correlation estimate and the best shift found within +/-32 px (1024-wide thumbnail, bounded by the single-slice shift limit);
      3. Use a candidate if its similarity is >= 0.25 and at least 0.15 above the adopted shift (or >= 0.4 and higher);
      4. The returned similarity is always the value at the finally adopted shift, not the maximum found in the search.

    Args:
        previous_hp / current_hp (numpy.ndarray): high-pass images
        raw_dx, raw_dy (int): adopted relative shift (full-resolution pixels)
        step (int): factor from thumbnail to full resolution
        factor (int): downsampling factor of the high-pass image relative to the thumbnail
        estimated (tuple[float, float] | None): raw phase-correlation estimated shift (thumbnail pixels)

    Returns:
        tuple[int, int, float, bool]: final raw_dx, raw_dy, similarity at the final shift, whether it was corrected
    """
    scale = float(step) * factor
    radius = int(max(2, min(_WIDE_SEARCH_RADIUS, np.ceil(_MAX_RELATIVE_SHIFT_PX / scale))))
    similarity = _aligned_similarity(previous_hp, current_hp, raw_dx / float(step), raw_dy / float(step), factor)
    if similarity >= _WIDE_SEARCH_MIN_SIMILARITY:
        return raw_dx, raw_dy, similarity, False

    candidates = []
    if estimated is not None:
        est_dx = int(round(estimated[0] * step))
        est_dy = int(round(estimated[1] * step))
        if abs(est_dx) <= _MAX_RELATIVE_SHIFT_PX and abs(est_dy) <= _MAX_RELATIVE_SHIFT_PX:
            candidates.append((
                est_dx,
                est_dy,
                _aligned_similarity(previous_hp, current_hp, estimated[0], estimated[1], factor)
            ))
    shift_x, shift_y, found = _wide_shift_search(previous_hp, current_hp, radius)
    candidates.append((int(round(shift_x * scale)), int(round(shift_y * scale)), round(found, 4)))

    best_dx, best_dy, best_value = max(candidates, key=lambda item: item[2])
    clearly_better = best_value >= _ADOPT_MIN_SIMILARITY and best_value >= similarity + _ADOPT_MIN_GAIN
    confident = best_value >= _WIDE_SEARCH_MIN_SIMILARITY and best_value > similarity
    if clearly_better or confident:
        return best_dx, best_dy, round(best_value, 4), True
    # No trustworthy better shift: keep the adopted shift and its similarity (do not take the search maximum, or repeated attempts would raise the similarity of true breaks)
    return raw_dx, raw_dy, similarity, False


# Break criterion (similarity of the two aligned slices): very low in absolute terms and clearly below the neighboring pairs
# A break requires the two aligned high-pass images to be almost uncorrelated (<0.25) and phase correlation to have no peak (<0.1);
# low similarity with a normal phase score is mostly caused by scratches/folds/slight rotation; the content is still continuous and is not split
_BREAK_SIMILARITY_MAX = 0.25
# and phase correlation itself finds no peak (score < 0.1): pairs with low similarity from scratches/folds still have a high phase score (>= 0.3)
_BREAK_PHASE_SCORE_MAX = 0.1
_BREAK_SIMILARITY_RATIO = 0.5
_BREAK_NEIGHBOR_WINDOW = 5


def _find_alignment_breaks(pairs):
    """
    Identify breaks in the stack: the two aligned slices still look almost different (very low similarity, clearly below the neighboring pairs).

    No longer compares the phase-correlation score with the whole-stack median (in continuous stacks with weak texture the score is low overall and would over-report).
    Old results without a similarity field are not judged and return an empty list; re-alignment is required.

    Args:
        pairs (list[dict]): adjacent pair results; pairs[i] is slice i -> slice i+1

    Returns:
        list[dict]: list of breaks, each with fromSlice / toSlice (0-based), score, similarity
    """
    if len(pairs) < 3 or any(item.get("similarity") is None for item in pairs):
        return []
    values = [float(item["similarity"]) for item in pairs]
    breaks = []
    for index, value in enumerate(values):
        if value >= _BREAK_SIMILARITY_MAX:
            continue
        if float(pairs[index].get("score") or 0.0) >= _BREAK_PHASE_SCORE_MAX:
            continue
        lo = max(0, index - _BREAK_NEIGHBOR_WINDOW)
        hi = min(len(values), index + _BREAK_NEIGHBOR_WINDOW + 1)
        neighbors = [values[j] for j in range(lo, hi) if j != index]
        if neighbors and value >= _BREAK_SIMILARITY_RATIO * float(np.median(neighbors)):
            continue
        breaks.append({
            "fromSlice": index,
            "toSlice": index + 1,
            "score": round(float(pairs[index].get("score") or 0.0), 4),
            "similarity": round(value, 4),
        })
    return breaks


def _find_suspect_slices(pairs, breaks):
    """
    Find suspected bad slices: matches on both sides are poor, and the slice is next to a break or the shifts before/after are large.

    Args:
        pairs (list[dict]): adjacent pair results
        breaks (list[dict]): list of breaks

    Returns:
        list[int]: indexes of suspected bad slices (0-based)
    """
    break_to = {int(item["toSlice"]) for item in breaks}
    suspects = []
    for index in range(1, len(pairs)):
        before = pairs[index - 1]
        after = pairs[index]
        if before.get("similarity") is not None and after.get("similarity") is not None:
            # Use the similarity when available (the phase score is unreliable and low overall in weak-texture stacks)
            if float(before["similarity"]) >= _SUSPECT_SIMILARITY or float(after["similarity"]) >= _SUSPECT_SIMILARITY:
                continue
        elif float(before.get("score") or 0) >= _SUSPECT_SCORE or float(after.get("score") or 0) >= _SUSPECT_SCORE:
            continue
        adjacent_break = index in break_to or (index + 1) in break_to
        big_jump = max(
            (float(item.get("relativeShiftX") or 0) ** 2 + float(item.get("relativeShiftY") or 0) ** 2) ** 0.5
            for item in (before, after)
        ) >= _SUSPECT_JUMP_PX
        if adjacent_break or big_jump:
            suspects.append(index)
    return suspects


def _apply_alignment_segments(alignment):
    """
    Split the stack into continuous segments at breaks; accumulate shifts and detrend each segment independently (modifies alignment in place).

    Previously the whole stack used one accumulation chain: the shift at a break propagated to all later slices and pulled the later part off.
    Now accumulation resets at each break; each segment is aligned, detrended and centered on its own; the result also gets
    breaks / segments / suspectSlices so the front end can mark breaks in the Browse / 3D pages.

    Args:
        alignment (dict): alignment result containing transforms / pairs
    """
    transforms = alignment.get("transforms") or []
    pairs = alignment.get("pairs") or []
    count = len(transforms)
    if count == 0:
        return
    breaks = _find_alignment_breaks(pairs)
    break_to = {int(item["toSlice"]) for item in breaks}

    segments = []
    seg_start = 0
    shift_x = 0
    shift_y = 0
    segment_no = 0
    for index in range(count):
        if index == 0:
            shift_x = shift_y = 0
        elif index in break_to:
            segments.append({"start": seg_start, "end": index - 1})
            seg_start = index
            segment_no += 1
            shift_x = shift_y = 0
        else:
            pair = pairs[index - 1]
            shift_x += int(pair.get("relativeShiftX") or 0)
            shift_y += int(pair.get("relativeShiftY") or 0)
        transforms[index]["shiftX"] = shift_x
        transforms[index]["shiftY"] = shift_y
        transforms[index]["segment"] = segment_no
    segments.append({"start": seg_start, "end": count - 1})

    for segment in segments:
        _detrend_alignment_transforms(transforms[segment["start"]:segment["end"] + 1])

    for item in breaks:
        pair_index = int(item["fromSlice"])
        if 0 <= pair_index < len(pairs):
            pairs[pair_index]["isBreak"] = True
    alignment["breaks"] = breaks
    alignment["segments"] = segments
    alignment["suspectSlices"] = _find_suspect_slices(pairs, breaks)


_MIN_ALIGNMENT_SCORE = 0.18

_MAX_RELATIVE_SHIFT_PX = 120

_MAX_REFERENCE_SHIFT_PX = 450

_MIN_PAIR_SHIFT_PX = 4

def _detrend_alignment_transforms(transforms):
    """
    Remove low-frequency drift from the accumulated shift trajectory, keeping only high-frequency slice-to-slice corrections.

    Rationale:
        The layer-by-layer accumulated shift trajectory often carries smooth, slow drift (real stage drift or residual sub-pixel bias),
        which shows up as the tissue slowly moving as a whole. A moving-average baseline high-pass is used, with a window adapting to the stack length,
        so no per-sample tuning is needed; after subtracting the baseline the trajectory is re-centered on the median to minimize the overall shift.

    Args:
        transforms (list[dict]): accumulated shift list with shiftX/shiftY, modified in place

    Returns:
        None
    """
    count = len(transforms)
    if count < 5:
        return

    shift_x = np.array([float(item.get("shiftX", 0)) for item in transforms])
    shift_y = np.array([float(item.get("shiftY", 0)) for item in transforms])

    # Adaptive window: a quarter of the stack length, made odd; enough to track slow overall drift
    window = max(5, count // 4)
    if window % 2 == 0:
        window += 1

    detrended_x = _high_pass_detrend(shift_x, window)
    detrended_y = _high_pass_detrend(shift_y, window)

    # Re-center on the median to reduce the overall offset of the tissue relative to the original coordinates
    detrended_x = detrended_x - np.median(detrended_x)
    detrended_y = detrended_y - np.median(detrended_y)

    for index, item in enumerate(transforms):
        item["shiftX"] = int(round(detrended_x[index]))
        item["shiftY"] = int(round(detrended_y[index]))

def _high_pass_detrend(values, window):
    """
    High-pass detrend a 1D sequence with a moving-average baseline.

    Args:
        values (numpy.ndarray): input sequence
        window (int): moving-average window (odd)

    Returns:
        numpy.ndarray: sequence after subtracting the low-frequency baseline
    """
    pad = window // 2
    padded = np.pad(values, pad, mode="edge")
    kernel = np.ones(window) / window
    baseline = np.convolve(padded, kernel, mode="valid")[:len(values)]
    return values - baseline

def _sanitize_alignment_shift(shift_x, shift_y, score, max_shift):
    """
    Limit the alignment shift by confidence and maximum shift, suppressing wrong large jumps of phase correlation.

    Args:
        shift_x (int): raw X shift
        shift_y (int): raw Y shift
        score (float): match confidence
        max_shift (int): maximum allowed shift magnitude

    Returns:
        tuple[int, int]: corrected X/Y shift
    """
    if score < _MIN_ALIGNMENT_SCORE:
        return 0, 0
    shift_x = int(shift_x)
    shift_y = int(shift_y)
    magnitude = float((shift_x * shift_x + shift_y * shift_y) ** 0.5)
    if magnitude <= max_shift or magnitude <= 0:
        return shift_x, shift_y
    scale = max_shift / magnitude
    return int(round(shift_x * scale)), int(round(shift_y * scale))

def _alignment_gradient_signal(array):
    """
    Generate a gradient signal suited to SBF-SEM registration, reducing the effect of intensity drift.

    Args:
        array (numpy.ndarray): grayscale array

    Returns:
        numpy.ndarray: normalized gradient image
    """
    float_array = array.astype(np.float32)
    gradient_y, gradient_x = np.gradient(float_array)
    gradient = np.sqrt(gradient_x * gradient_x + gradient_y * gradient_y)
    low, high = np.percentile(gradient, [5, 99])
    gradient = np.clip((gradient - low) / (high - low + 1e-6), 0, 1)
    gradient = gradient - gradient.mean()
    return gradient / (gradient.std() + 1e-6)

def _estimate_shift(reference, current, use_gradient=True):
    """
    Estimate the shift between two images (single phase correlation, integer-pixel precision on thumbnails).

    Note:
        The old implementation ran both skimage upsample_factor=10 and a custom FFT, i.e. two correlations per slice pair,
        which is very slow for stacks of several hundred slices. Thumbnail pixels x step mapped back to full resolution is enough for EM shift correction.

    Args:
        reference (numpy.ndarray): reference image
        current (numpy.ndarray): current image
        use_gradient (bool): whether to convert to a gradient signal first; False means the caller already provides a usable signal

    Returns:
        tuple[float, float, float]: X shift, Y shift and confidence
    """
    if use_gradient:
        reference_signal = _alignment_gradient_signal(reference)
        current_signal = _alignment_gradient_signal(current)
    else:
        reference_signal = np.asarray(reference, dtype=np.float32)
        current_signal = np.asarray(current, dtype=np.float32)
        # If the caller already normalized the gradient (mean ~ 0), skip the repeated normalization
        if abs(float(reference_signal.mean())) > 1e-2:
            reference_signal = _normalize_alignment_signal(reference_signal)
            current_signal = _normalize_alignment_signal(current_signal)

    dx, dy, score = _phase_correlation_shift(reference_signal, current_signal)
    return float(dx), float(dy), float(score)

def _normalize_alignment_signal(array):
    """
    Normalize a grayscale array into a signal suited to phase correlation.

    Args:
        array (numpy.ndarray): grayscale array

    Returns:
        numpy.ndarray: normalized array
    """
    float_array = array.astype(np.float32)
    low, high = np.percentile(float_array, [1, 99])
    normalized = np.clip((float_array - low) / (high - low + 1e-6), 0, 1)
    normalized = normalized - normalized.mean()
    return normalized / (normalized.std() + 1e-6)

def _load_alignment_thumbnail(image_path, target_width, roi=None):
    """
    Read a low-resolution normalized thumbnail for the alignment computation.

    Performance notes:
        Shrink to the target width with PIL BOX first, then convert to float32, to avoid loading the whole TIFF into a large array before block averaging.

    Args:
        image_path (Path): TIFF image path
        target_width (int): target width
        roi (dict | None): optional ROI parameters

    Returns:
        tuple[numpy.ndarray, int]: normalized thumbnail and downsampling factor
    """
    target_width = max(64, int(target_width or 512))
    with Image.open(image_path) as image:
        if roi:
            x = int(roi["x"])
            y = int(roi["y"])
            width = int(roi["width"])
            height = int(roi["height"])
            image = image.crop((x, y, x + width, y + height))

        full_width = max(1, int(image.width))
        full_height = max(1, int(image.height))
        step = max(1, int(np.ceil(full_width / target_width)))
        out_w = max(1, full_width // step)
        out_h = max(1, full_height // step)
        if out_w != full_width or out_h != full_height:
            # BOX ~ block average; saves memory and is faster than whole-image float32 + numpy reshape
            image = image.resize((out_w, out_h), Image.Resampling.BOX)

        thumbnail = np.asarray(image)
        if thumbnail.ndim == 3:
            thumbnail = thumbnail.mean(axis=2)
        thumbnail = thumbnail.astype(np.float32, copy=False)

    low, high = np.percentile(thumbnail, [1, 99])
    thumbnail = np.clip((thumbnail - low) / (high - low + 1e-6), 0, 1)
    thumbnail = thumbnail - thumbnail.mean()
    thumbnail = thumbnail / (thumbnail.std() + 1e-6)
    return thumbnail, step

def _phase_correlation_shift(previous, current):
    """
    Estimate the shift between two images by phase correlation.

    Args:
        previous (numpy.ndarray): previous normalized image
        current (numpy.ndarray): current normalized image

    Returns:
        tuple[float, float, float]: X shift, Y shift (thumbnail pixels, with sub-pixel fraction) and confidence (0-1, higher is more reliable)

    Confidence notes:
        The old version used peak-to-sidelobe ratio /8, which saturates at 1.0 and cannot tell good from bad.
        Now a weighted combination of "main peak height" and "main/secondary peak ratio": the more similar the adjacent slices' texture and the sharper the peak, the higher.
    """
    previous_fft = np.fft.fft2(previous)
    current_fft = np.fft.fft2(current)
    cross_power = previous_fft * np.conj(current_fft)
    cross_power = cross_power / (np.abs(cross_power) + 1e-9)
    correlation = np.fft.ifft2(cross_power).real
    peak_y, peak_x = np.unravel_index(np.argmax(correlation), correlation.shape)
    peak_val = float(correlation[peak_y, peak_x])

    # Mask the neighborhood of the main peak, then take the secondary peak to measure whether the peak is unique and sharp
    masked = correlation.copy()
    y0 = max(0, peak_y - 2)
    y1 = min(correlation.shape[0], peak_y + 3)
    x0 = max(0, peak_x - 2)
    x1 = min(correlation.shape[1], peak_x + 3)
    masked[y0:y1, x0:x1] = -np.inf
    second_val = float(np.max(masked))
    if not np.isfinite(second_val):
        second_val = 0.0

    # Phase-correlation main peak: close to 1 for identical images, often <0.1 for weak correlation; a square root stretches the middle range
    peak_norm = max(0.0, peak_val)
    score_peak = float(min(1.0, peak_norm ** 0.5))

    # Main peak vs. secondary peak: =1 means two peaks are hard to tell apart, larger is more reliable
    sharpness = peak_norm / (abs(second_val) + 1e-6)
    score_sharp = float(min(1.0, max(0.0, (sharpness - 1.0) / 5.0)))

    score = float(min(1.0, max(0.0, 0.65 * score_peak + 0.35 * score_sharp)))

    # Parabolic sub-pixel peak interpolation: at thumbnail scale 1 px corresponds to step px at full resolution (e.g. 32),
    # so an integer peak would quantize the shift to multiples of step; interpolation gives fractional shifts that are then mapped back to full resolution
    sub_y = _parabolic_peak_offset(
        correlation[(peak_y - 1) % correlation.shape[0], peak_x],
        peak_val,
        correlation[(peak_y + 1) % correlation.shape[0], peak_x],
    )
    sub_x = _parabolic_peak_offset(
        correlation[peak_y, (peak_x - 1) % correlation.shape[1]],
        peak_val,
        correlation[peak_y, (peak_x + 1) % correlation.shape[1]],
    )

    if peak_y > previous.shape[0] // 2:
        peak_y -= previous.shape[0]
    if peak_x > previous.shape[1] // 2:
        peak_x -= previous.shape[1]

    return float(peak_x) + sub_x, float(peak_y) + sub_y, score


def _parabolic_peak_offset(left, center, right):
    """
    Sub-pixel offset of a three-point parabolic peak fit (range [-0.5, 0.5]).

    Args:
        left (float): correlation value left of the peak
        center (float): peak value
        right (float): correlation value right of the peak

    Returns:
        float: offset from the integer peak position; 0 if the denominator is too small or there is no maximum
    """
    denom = float(left) - 2.0 * float(center) + float(right)
    if denom >= -1e-12:
        return 0.0
    offset = 0.5 * (float(left) - float(right)) / denom
    return float(max(-0.5, min(0.5, offset)))

# Deferred import: avoids a circular dependency with iu_preview (save_alignment calls clear_preview_cache)
from core.sbfsem.iu_preview import clear_preview_cache  # noqa: E402, F401
