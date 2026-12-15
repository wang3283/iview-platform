# SBFSEM browsing preview L1 pyramid disk cache (original kept, slice changes read JPEG directly)
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import (
    create_preview_image,
    get_slice_path,
    list_tiff_files,
)
from utils.log_util import get_logger

logger = get_logger("sbfsem.preview_cache")

# Same as the front end SbfsemWorkspace displayParams defaults
DEFAULT_PREVIEW_LOW = 0.5
DEFAULT_PREVIEW_HIGH = 99.5
DEFAULT_PREVIEW_GAMMA = 0.95
DEFAULT_PREVIEW_SHARPEN = 0.1
DEFAULT_PREVIEW_MODE = "local"


def default_preview_cache_width() -> int:
    """Target width of pre-generated previews"""
    return int(getattr(config, "SBFSEM_PREVIEW_CACHE_WIDTH", 1024))


def preview_params_match_defaults(
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool = False,
) -> bool:
    """
    Decide whether the request parameters hit the default browsing preview (can use the disk cache).

    Args:
        max_width (int): maximum preview width
        low/high/gamma/sharpen/mode: display parameters
        aligned (bool): whether this is an aligned preview (only affects the cache file name, does not prevent a hit)

    Returns:
        bool: whether it matches the default cache configuration
    """
    cache_width = default_preview_cache_width()
    if int(max_width) > cache_width:
        return False
    if str(mode or "").lower() != DEFAULT_PREVIEW_MODE:
        return False
    return (
        abs(float(low) - DEFAULT_PREVIEW_LOW) < 0.01
        and abs(float(high) - DEFAULT_PREVIEW_HIGH) < 0.01
        and abs(float(gamma) - DEFAULT_PREVIEW_GAMMA) < 0.02
        and abs(float(sharpen) - DEFAULT_PREVIEW_SHARPEN) < 0.02
    )


def _cache_file_name(slice_index: int, max_width: int, *, aligned: bool = False) -> str:
    """Cache file name under default parameters (def=unaligned, aln=aligned)"""
    suffix = "aln" if aligned else "def"
    return f"slice_{int(slice_index):05d}_w{int(max_width)}_{suffix}.jpg"


def preview_cache_rel_path(
    stack_id: str,
    slice_index: int,
    max_width: Optional[int] = None,
    *,
    aligned: bool = False,
) -> str:
    """
    Path of the L1 preview cache of a single slice relative to data/ (for direct /emview/media links).

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        max_width (int | None): cache width

    Returns:
        str: e.g. sbfsem/{stack_id}/previews/slice_00000_w1024_def.jpg
    """
    width = int(max_width or default_preview_cache_width())
    name = _cache_file_name(slice_index, width, aligned=aligned)
    return f"{sbfsem_paths.SBFSEM_SUBDIR}/{sbfsem_paths.safe_stack_id(stack_id)}/previews/{name}"


def preview_cache_file_exists(
    stack_id: str,
    slice_index: int,
    max_width: Optional[int] = None,
    *,
    aligned: bool = False,
) -> bool:
    """Whether the disk L1 preview cache has been generated"""
    cache_path = preview_cache_path(stack_id, slice_index, max_width, aligned=aligned)
    try:
        return cache_path.is_file() and cache_path.stat().st_size > 0
    except OSError:
        return False


def get_stack_preview_cache_info(stack_id: str) -> Dict[str, Any]:
    """
    Summary of the stack L1 preview cache (for the front end to choose static direct links).

    Args:
        stack_id (str): stack ID

    Returns:
        dict: available, width, cachedSlices, sliceCount
    """
    width = default_preview_cache_width()
    preview_dir = Path(sbfsem_paths.previews_dir(stack_id))
    cached_slices = 0
    if preview_dir.is_dir():
        cached_slices = sum(
            1 for path in preview_dir.glob("slice_*_def.jpg") if path.is_file() and path.stat().st_size > 0
        )
    stack_dir = sbfsem_paths.slices_dir(stack_id)
    slice_count = len(list_tiff_files(stack_dir))
    return {
        "available": cached_slices > 0,
        "width": width,
        "cachedSlices": cached_slices,
        "sliceCount": slice_count,
        "complete": slice_count > 0 and cached_slices >= slice_count,
    }


def preview_cache_path(
    stack_id: str,
    slice_index: int,
    max_width: Optional[int] = None,
    *,
    aligned: bool = False,
) -> Path:
    """
    Absolute path of the preview cache of a single slice.

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        max_width (int | None): cache width, default SBFSEM_PREVIEW_CACHE_WIDTH

    Returns:
        Path: JPEG cache path
    """
    width = int(max_width or default_preview_cache_width())
    return Path(sbfsem_paths.previews_dir(stack_id)) / _cache_file_name(slice_index, width, aligned=aligned)


def read_preview_cache(
    stack_id: str,
    slice_index: int,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
) -> Optional[bytes]:
    """
    Read the disk preview cache (hit only with default parameters and unaligned).

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        max_width/low/high/gamma/sharpen/mode/aligned: same as the API

    Returns:
        bytes | None: JPEG bytes; None on a miss
    """
    if not preview_params_match_defaults(max_width, low, high, gamma, sharpen, mode, aligned):
        return None
    cache_path = preview_cache_path(stack_id, slice_index, default_preview_cache_width(), aligned=aligned)
    if not cache_path.is_file():
        return None
    try:
        return cache_path.read_bytes()
    except OSError as exc:
        logger.warning("Failed to read preview cache %s: %s", cache_path, exc)
        return None


def write_preview_cache(
    stack_id: str,
    slice_index: int,
    jpeg_bytes: bytes,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
) -> None:
    """
    Write the disk preview cache (only with default parameters and unaligned).

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        jpeg_bytes (bytes): JPEG content
        max_width/low/high/gamma/sharpen/mode/aligned: same as the API
    """
    if not preview_params_match_defaults(max_width, low, high, gamma, sharpen, mode, aligned):
        return
    cache_path = preview_cache_path(stack_id, slice_index, default_preview_cache_width(), aligned=aligned)
    try:
        cache_path.write_bytes(jpeg_bytes)
    except OSError as exc:
        logger.warning("Failed to write preview cache %s: %s", cache_path, exc)


def clear_aligned_preview_cache(stack_id: str) -> int:
    """
    Clear only the aligned preview cache (*_aln.jpg). Alignment parameter changes do not affect the unaligned L1 cache.

    Args:
        stack_id (str): stack ID

    Returns:
        int: number of deleted files
    """
    preview_dir = Path(sbfsem_paths.previews_dir(stack_id))
    if not preview_dir.is_dir():
        return 0
    removed = 0
    for path in preview_dir.glob("slice_*_aln.jpg"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def clear_stack_preview_cache(stack_id: str) -> int:
    """
    Clear all disk preview caches of the given stack.

    Args:
        stack_id (str): stack ID

    Returns:
        int: number of deleted files
    """
    preview_dir = Path(sbfsem_paths.previews_dir(stack_id))
    if not preview_dir.is_dir():
        return 0
    removed = 0
    for path in preview_dir.glob("slice_*.jpg"):
        try:
            path.unlink()
            removed += 1
        except OSError:
            pass
    meta_path = preview_dir / "cache_meta.json"
    if meta_path.is_file():
        try:
            meta_path.unlink()
        except OSError:
            pass
    return removed


def build_slice_preview_cached(
    stack_id: str,
    slice_index: int,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
    shift_x: int = 0,
    shift_y: int = 0,
) -> bytes:
    """
    Get the slice browsing preview: disk cache first, otherwise generate and write back to the cache.

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        max_width/low/high/gamma/sharpen/mode/aligned/shift_x/shift_y: preview parameters

    Returns:
        bytes: JPEG bytes
    """
    cached = read_preview_cache(
        stack_id, slice_index, max_width, low, high, gamma, sharpen, mode, aligned
    )
    if cached is not None:
        return cached

    stack_dir = sbfsem_paths.slices_dir(stack_id)
    slice_path = get_slice_path(stack_dir, slice_index)
    jpeg_bytes = create_preview_image(
        slice_path,
        max_width,
        low,
        high,
        gamma,
        sharpen,
        mode,
        shift_x,
        shift_y,
    )
    write_preview_cache(
        stack_id,
        slice_index,
        jpeg_bytes,
        max_width,
        low,
        high,
        gamma,
        sharpen,
        mode,
        aligned,
    )
    return jpeg_bytes


def generate_stack_preview_cache(
    stack_id: str,
    max_width: Optional[int] = None,
    slice_indices: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    Batch pre-generate default browsing preview JPEGs for slices in the stack.

    Args:
        stack_id (str): stack ID
        max_width (int | None): cache width
        slice_indices (list[int] | None): specific slices; defaults to all TIFFs

    Returns:
        dict: {generated, skipped, failed, width, total}
    """
    width = int(max_width or default_preview_cache_width())
    stack_dir = sbfsem_paths.slices_dir(stack_id)
    files = list_tiff_files(stack_dir)
    if slice_indices is None:
        targets = list(range(len(files)))
    else:
        targets = [int(item) for item in slice_indices]

    generated = 0
    skipped = 0
    failed = 0
    errors: List[str] = []

    for slice_index in targets:
        cache_path = preview_cache_path(stack_id, slice_index, width)
        if cache_path.is_file() and cache_path.stat().st_size > 0:
            skipped += 1
            continue
        try:
            build_slice_preview_cached(
                stack_id,
                slice_index,
                width,
                DEFAULT_PREVIEW_LOW,
                DEFAULT_PREVIEW_HIGH,
                DEFAULT_PREVIEW_GAMMA,
                DEFAULT_PREVIEW_SHARPEN,
                DEFAULT_PREVIEW_MODE,
                False,
                0,
                0,
            )
            generated += 1
        except Exception as exc:
            failed += 1
            errors.append(f"slice {slice_index}: {exc}")
            logger.warning("Pre-generating preview failed stack=%s slice=%s: %s", stack_id, slice_index, exc)

    meta = {
        "stackId": stack_id,
        "width": width,
        "low": DEFAULT_PREVIEW_LOW,
        "high": DEFAULT_PREVIEW_HIGH,
        "gamma": DEFAULT_PREVIEW_GAMMA,
        "sharpen": DEFAULT_PREVIEW_SHARPEN,
        "mode": DEFAULT_PREVIEW_MODE,
        "sliceCount": len(files),
    }
    meta_path = Path(sbfsem_paths.previews_dir(stack_id)) / "cache_meta.json"
    try:
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass

    return {
        "stackId": stack_id,
        "width": width,
        "total": len(targets),
        "generated": generated,
        "skipped": skipped,
        "failed": failed,
        "errors": errors[:20],
    }


def get_aligned_preview_cache_info(stack_id: str) -> Dict[str, Any]:
    """
    Summary of the stack aligned preview L1 cache.

    Args:
        stack_id (str): stack ID

    Returns:
        dict: width, cachedSlices, sliceCount, complete
    """
    width = default_preview_cache_width()
    preview_dir = Path(sbfsem_paths.previews_dir(stack_id))
    cached_slices = 0
    if preview_dir.is_dir():
        cached_slices = sum(
            1 for path in preview_dir.glob("slice_*_aln.jpg") if path.is_file() and path.stat().st_size > 0
        )
    stack_dir = sbfsem_paths.slices_dir(stack_id)
    slice_count = len(list_tiff_files(stack_dir))
    return {
        "available": cached_slices > 0,
        "width": width,
        "cachedSlices": cached_slices,
        "sliceCount": slice_count,
        "complete": slice_count > 0 and cached_slices >= slice_count,
    }


def generate_aligned_stack_preview_cache(
    stack_id: str,
    max_width: Optional[int] = None,
    slice_indices: Optional[List[int]] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Batch pre-generate aligned browsing preview JPEGs (*_aln.jpg) for slices in the stack.

    Args:
        stack_id (str): stack ID
        max_width (int | None): cache width
        slice_indices (list[int] | None): specific slices; defaults to all
        progress_callback (callable | None): (current, total, message) progress callback

    Returns:
        dict: generation statistics
    """
    from core.sbfsem.image_util import get_slice_shift, load_alignment

    width = int(max_width or default_preview_cache_width())
    alignment = load_alignment(stack_id)
    transforms = alignment.get("transforms") or []
    if not transforms:
        return {
            "stackId": stack_id,
            "status": "skipped",
            "reason": "no_alignment",
            "width": width,
            "total": 0,
            "generated": 0,
            "skipped": 0,
            "failed": 0,
            "errors": [],
        }

    stack_dir = sbfsem_paths.slices_dir(stack_id)
    files = list_tiff_files(stack_dir)
    if slice_indices is None:
        targets = list(range(min(len(files), len(transforms))))
    else:
        targets = [int(item) for item in slice_indices]

    generated = 0
    skipped = 0
    failed = 0
    errors: List[str] = []
    total = len(targets)

    for index, slice_index in enumerate(targets):
        if progress_callback:
            progress_callback(index, total, f"Aligned preview {index + 1}/{total}")
        cache_path = preview_cache_path(stack_id, slice_index, width, aligned=True)
        if cache_path.is_file() and cache_path.stat().st_size > 0:
            skipped += 1
            continue
        try:
            shift_x, shift_y = get_slice_shift(stack_id, slice_index)
            build_slice_preview_cached(
                stack_id,
                slice_index,
                width,
                DEFAULT_PREVIEW_LOW,
                DEFAULT_PREVIEW_HIGH,
                DEFAULT_PREVIEW_GAMMA,
                DEFAULT_PREVIEW_SHARPEN,
                DEFAULT_PREVIEW_MODE,
                True,
                shift_x,
                shift_y,
            )
            generated += 1
        except Exception as exc:
            failed += 1
            errors.append(f"slice {slice_index}: {exc}")
            logger.warning(
                "Pre-generating aligned preview failed stack=%s slice=%s: %s",
                stack_id,
                slice_index,
                exc,
            )

    if progress_callback:
        progress_callback(total, total, "Aligned preview cache done")

    return {
        "stackId": stack_id,
        "status": "success",
        "width": width,
        "total": total,
        "generated": generated,
        "skipped": skipped,
        "failed": failed,
        "errors": errors[:20],
    }
