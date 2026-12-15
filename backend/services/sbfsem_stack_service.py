from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem import segmentation_util as seg_util
from core.sbfsem.image_util import (
    build_stack_summary,
    create_orthogonal_preview,
    create_preview_image,
    create_roi_preview_image,
    create_scale_reference_preview_image,
    get_image_metadata,
    get_slice_path,
    get_slice_shift,
    load_alignment,
)
from core.sbfsem.preview_cache import build_slice_preview_cached, get_stack_preview_cache_info
from models.mysql.image import Image, ImageVersion
from models.mysql.sbfsem import SbfsemStack
from services.sbfsem_service import (
    STACK_MICROSCOPE_CODES,
    assert_stack_access,
)
from utils.errors import BizError, ERR_PARAM_INVALID
from utils.image_io import absolute_media_path, normalize_media_rel_path, to_media_url
from utils.scale_util import build_scale, normalize_length_unit


def get_slices_dir(stack_id: str) -> str:
    """Absolute path of the stack slice TIFF directory"""
    return sbfsem_paths.slices_dir(stack_id)


def list_stack_images(db: Session, stack_id: str) -> List[Image]:
    """List the slice image rows in the stack by slice_index (pending slices not yet merged into the stack, with empty slice_index, are excluded)"""
    return (
        db.query(Image)
        .filter(
            Image.project_id == stack_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
            Image.slice_index.isnot(None),
        )
        .order_by(Image.slice_index.asc(), Image.id.asc())
        .all()
    )


def _resolve_stack_microscope_code(db: Session, stack_id: str) -> Optional[str]:
    """Return the microscope code shared by the stack images, if available."""
    row = (
        db.query(Image.microscope_code)
        .filter(
            Image.project_id == stack_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
        )
        .order_by(Image.slice_index.asc(), Image.id.asc())
        .first()
    )
    return row[0] if row else None


def _resolve_xy_pixel_um(stack: SbfsemStack) -> tuple[float, str]:
    """Resolve the stack XY pixel size and a description of its source

    Args:
        stack: SbfsemStack ORM

    Returns:
        (pixel_um, source) tuple
    """
    if stack.pixel_um and stack.pixel_um > 0:
        method = (stack.calibration_method or "configured").strip()
        return float(stack.pixel_um), method
    return float(config.SBFSEM_IMAGE_PIXEL_UM), "default"


def _effective_calibration_slice_count(stack: SbfsemStack, uploaded_count: int) -> int:
    """Layer count used for physical calibration: the user-entered value if present, otherwise the uploaded layer count"""
    cal = int(stack.calibration_slice_count or 0)
    if cal > 0:
        return cal
    return int(uploaded_count or stack.slice_count or 0)


def _resolve_z_spacing_um(stack: SbfsemStack, uploaded_count: int) -> tuple[float, str]:
    """Resolve the stack Z spacing and a description of its source (inferred from the total Z thickness and the calibration layer count)

    Args:
        stack: SbfsemStack ORM
        uploaded_count: number of slices currently uploaded

    Returns:
        (z_spacing_um, source) tuple
    """
    effective_count = _effective_calibration_slice_count(stack, uploaded_count)
    if (
        stack.z_extent_um
        and stack.z_extent_um > 0
        and effective_count > 1
    ):
        spacing = float(stack.z_extent_um) / max(effective_count - 1, 1)
        return spacing, "z_extent"
    if stack.slice_z_um and stack.slice_z_um > 0:
        return float(stack.slice_z_um), "configured"
    return float(config.SBFSEM_SLICE_Z_UM), "default"


def orthogonal_z_scale(stack: SbfsemStack) -> Optional[float]:
    """Physical Z/XY ratio for orthogonal views (layer spacing / XY pixel size); None if uncalibrated"""
    uploaded = int(stack.slice_count or 0)
    status = stack_calibration_status(stack, uploaded)
    if not status["calibrated"]:
        return None
    xy_um, _ = _resolve_xy_pixel_um(stack)
    z_um, _ = _resolve_z_spacing_um(stack, uploaded)
    return z_um / xy_um if xy_um > 0 else None


def stack_calibration_status(stack: SbfsemStack, uploaded_count: int) -> Dict[str, Any]:
    """Stack physical calibration status: calibrated only if both XY and Z are not system defaults

    Args:
        stack: SbfsemStack ORM
        uploaded_count: number of uploaded slices

    Returns:
        dict: calibrated, xyCalibrated, zCalibrated, note
    """
    _xy, xy_source = _resolve_xy_pixel_um(stack)
    _z, z_source = _resolve_z_spacing_um(stack, uploaded_count)
    xy_ok = xy_source != "default"
    z_ok = z_source != "default"
    missing = [name for name, ok in (("XY pixel size", xy_ok), ("Z spacing", z_ok)) if not ok]
    return {
        "calibrated": xy_ok and z_ok,
        "xyCalibrated": xy_ok,
        "zCalibrated": z_ok,
        "note": "" if not missing else f"Not calibrated: {', '.join(missing)} use system defaults, so physical sizes are unreliable",
    }


def _recalculate_z_spacing_from_extent(stack: SbfsemStack, uploaded_count: int = 0) -> None:
    """Write slice_z_um automatically from z_extent_um and the calibration layer count"""
    count = _effective_calibration_slice_count(stack, uploaded_count)
    extent = stack.z_extent_um
    if extent and extent > 0 and count > 1:
        stack.slice_z_um = float(extent) / max(count - 1, 1)


# Scale reference image preview parameters (same defaults as SbfsemWorkspace displayParams / build_sbfsem_preview_png)
_SCALE_PREVIEW_MAX_WIDTH = 1200
_SCALE_PREVIEW_LOW = 0.5
_SCALE_PREVIEW_HIGH = 99.5
_SCALE_PREVIEW_GAMMA = 0.95
_SCALE_PREVIEW_SHARPEN = 0.1
_SCALE_PREVIEW_MODE = "local"


def _find_scale_source_abs(stack_id: str, db_rel: Optional[str] = None) -> Optional[str]:
    """Locate the stack scale reference source file (scale_reference_source.* preferred, legacy png supported)"""
    from pathlib import Path

    root = sbfsem_paths.stack_root(stack_id)
    sources = sorted(Path(root).glob("scale_reference_source.*"))
    if sources:
        return str(sources[0])
    legacy_png = os.path.join(root, "scale_reference.png")
    if os.path.isfile(legacy_png):
        return legacy_png
    if db_rel:
        abs_path = absolute_media_path(db_rel)
        if os.path.isfile(abs_path):
            return abs_path
    return None


def _write_scale_preview_jpeg(
    stack_id: str,
    source_abs: str,
    *,
    max_width: int = _SCALE_PREVIEW_MAX_WIDTH,
    low: float = _SCALE_PREVIEW_LOW,
    high: float = _SCALE_PREVIEW_HIGH,
    gamma: float = _SCALE_PREVIEW_GAMMA,
    sharpen: float = _SCALE_PREVIEW_SHARPEN,
    mode: str = _SCALE_PREVIEW_MODE,
) -> Dict[str, Any]:
    """Generate a percentile-stretched JPEG preview from the source image (including 16-bit TIFF)"""
    from io import BytesIO

    from PIL import Image

    jpeg_bytes = create_scale_reference_preview_image(
        source_abs,
        int(max_width),
        float(low),
        float(high),
        float(gamma),
        float(sharpen),
        mode,
    )
    preview_abs = sbfsem_paths.scale_preview_abs_path(stack_id)
    with open(preview_abs, "wb") as handle:
        handle.write(jpeg_bytes)
    with Image.open(source_abs) as src:
        orig_w, orig_h = src.size
    with Image.open(BytesIO(jpeg_bytes)) as prev:
        prev_w, prev_h = prev.size
    preview_rel = normalize_media_rel_path(sbfsem_paths.scale_preview_rel_path(stack_id))
    return {
        "previewRel": preview_rel,
        "originalWidth": int(orig_w),
        "originalHeight": int(orig_h),
        "previewWidth": int(prev_w),
        "previewHeight": int(prev_h),
    }


def _ensure_scale_reference_preview(
    stack_id: str,
    stack: SbfsemStack,
) -> Optional[Dict[str, Any]]:
    """Ensure the scale reference image has a browsing preview; generate it with the same parameters as slices if missing"""
    source_abs = _find_scale_source_abs(stack_id, stack.scale_image_path)
    if not source_abs or not os.path.isfile(source_abs):
        return None
    preview_abs = sbfsem_paths.scale_preview_abs_path(stack_id)
    source_mtime = os.path.getmtime(source_abs)
    preview_mtime = os.path.getmtime(preview_abs) if os.path.isfile(preview_abs) else 0
    if os.path.isfile(preview_abs) and preview_mtime >= source_mtime:
        from PIL import Image

        try:
            with Image.open(source_abs) as src:
                orig_w, orig_h = src.size
            with Image.open(preview_abs) as prev:
                prev_w, prev_h = prev.size
            preview_rel = normalize_media_rel_path(sbfsem_paths.scale_preview_rel_path(stack_id))
            return {
                "previewRel": preview_rel,
                "originalWidth": int(orig_w),
                "originalHeight": int(orig_h),
                "previewWidth": int(prev_w),
                "previewHeight": int(prev_h),
            }
        except OSError:
            pass
    try:
        return _write_scale_preview_jpeg(stack_id, source_abs)
    except Exception:
        return None


def build_scale_reference_preview_bytes(
    stack_id: str,
    stack: SbfsemStack,
    display_params: Dict[str, Any],
) -> bytes:
    """Generate a JPEG preview of the scale reference image with the given display parameters (not written to disk)"""
    source_abs = _find_scale_source_abs(stack_id, stack.scale_image_path)
    if not source_abs:
        raise BizError(ERR_PARAM_INVALID, "No scale reference image has been uploaded")
    return create_scale_reference_preview_image(
        source_abs,
        int(display_params.get("max_width") or _SCALE_PREVIEW_MAX_WIDTH),
        float(display_params.get("low") or _SCALE_PREVIEW_LOW),
        float(display_params.get("high") or _SCALE_PREVIEW_HIGH),
        float(display_params.get("gamma") or _SCALE_PREVIEW_GAMMA),
        float(display_params.get("sharpen") or _SCALE_PREVIEW_SHARPEN),
        str(display_params.get("mode") or _SCALE_PREVIEW_MODE),
    )


def _scale_pixel_length_to_original(
    pixel_length: float,
    preview_info: Optional[Dict[str, Any]],
    display_preview_width: Optional[int] = None,
) -> float:
    """Convert the scale bar pixel length on the preview image to the reference source image coordinate system

    Args:
        pixel_length: pixel length measured by the front end on the displayed JPEG
        preview_info: reference source image and cached preview sizes
        display_preview_width: naturalWidth of the preview image actually loaded by the front end (may differ from the cached preview width)
    """
    if not preview_info:
        return float(pixel_length)
    original_w = int(preview_info.get("originalWidth") or 0)
    display_w = int(display_preview_width or preview_info.get("previewWidth") or 0)
    if original_w > 0 and display_w > 0 and original_w != display_w:
        return float(pixel_length) * (original_w / display_w)
    return float(pixel_length)


def _get_stack_slice_native_size(stack_id: str) -> tuple[int, int]:
    """Read the native width and height of the first slice in the stack (for converting reference image to slice coordinates)"""
    stack_dir = get_slices_dir(stack_id)
    files = list_tiff_files_safe(stack_dir)
    if not files:
        return 0, 0
    meta = get_image_metadata(files[0]) or {}
    return int(meta.get("width") or 0), int(meta.get("height") or 0)


def _reference_pixel_um_to_slice_pixel_um(
    reference_pixel_um: float,
    reference_width: int,
    slice_width: int,
) -> float:
    """Convert the μm/px on the reference image to μm/px in the slice TIFF coordinate system

    When the reference image and the slice have the same field of view, a wider slice means a smaller physical size per pixel.
    """
    if reference_width <= 0 or slice_width <= 0 or reference_width == slice_width:
        return float(reference_pixel_um)
    return float(reference_pixel_um) * (reference_width / slice_width)


def _stack_metadata_dict(
    stack: SbfsemStack,
    uploaded_count: int,
    microscope_code: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the stack physical calibration metadata dict (for front-end editing)"""
    cal_count = _effective_calibration_slice_count(stack, uploaded_count)
    xy_um, xy_source = _resolve_xy_pixel_um(stack)
    z_um, z_source = _resolve_z_spacing_um(stack, uploaded_count)
    scale_path = (stack.scale_image_path or "").strip()
    source_url = to_media_url(scale_path) if scale_path else None
    preview_info = _ensure_scale_reference_preview(stack.stack_id, stack)
    preview_url = (
        to_media_url(preview_info["previewRel"])
        if preview_info and preview_info.get("previewRel")
        else None
    )
    display_url = preview_url or source_url
    slice_native_w, slice_native_h = _get_stack_slice_native_size(stack.stack_id)
    is_xy_calibrated = bool(
        stack.pixel_um and stack.pixel_um > 0
        and stack.calibration_method in ("endpoint", "manual", "preset")
    )
    code = str(microscope_code or "").strip().upper() or None
    calibration_warnings = []
    default_z_um = float(getattr(config, "SBFSEM_SLICE_Z_UM", 0.5) or 0.5)
    has_manual_like_z = bool(
        stack.slice_z_um
        and stack.slice_z_um > 0
        and abs(float(stack.slice_z_um) - default_z_um) > 1e-9
    )
    return {
        "microscopeCode": code,
        "pixelUm": stack.pixel_um,
        "sliceZUm": stack.slice_z_um,
        "zExtentUm": stack.z_extent_um,
        "sliceCount": cal_count,
        "uploadedSliceCount": int(uploaded_count or 0),
        "calibrationSliceCount": stack.calibration_slice_count,
        "resolvedPixelUm": xy_um,
        "resolvedSliceZUm": z_um,
        "xySource": xy_source,
        "zSource": z_source,
        "isXyCalibrated": is_xy_calibrated,
        "scaleImagePath": scale_path or None,
        "scaleImageUrl": display_url,
        "scaleImageSourceUrl": source_url,
        "scaleImagePreviewUrl": preview_url,
        "scaleImageWidth": preview_info.get("originalWidth") if preview_info else None,
        "scaleImageHeight": preview_info.get("originalHeight") if preview_info else None,
        "scaleImagePreviewWidth": preview_info.get("previewWidth") if preview_info else None,
        "scaleImagePreviewHeight": preview_info.get("previewHeight") if preview_info else None,
        "sliceNativeWidth": slice_native_w or None,
        "sliceNativeHeight": slice_native_h or None,
        "scaleBarPixelLength": stack.scale_bar_pixel_length,
        "scaleBarRealLength": stack.scale_bar_real_length,
        "scaleBarUnit": stack.scale_bar_unit or "μm",
        "calibrationMethod": stack.calibration_method,
        "calibrationWarnings": calibration_warnings,
        "calibrationStatus": stack_calibration_status(stack, uploaded_count),
    }


def _operator_id(user: Optional[dict]) -> Optional[str]:
    """user_id of the current operator (None if absent, recorded as system)"""
    if isinstance(user, dict) and user.get("user_id"):
        return str(user["user_id"]).strip()[:40] or None
    return None


def _is_stack_xy_calibrated(stack: SbfsemStack) -> bool:
    """Whether the stack XY has a valid calibration (not the system default)"""
    return bool(
        stack.pixel_um and stack.pixel_um > 0
        and (stack.calibration_method or "").strip() in ("endpoint", "manual", "preset")
    )


def ensure_image_scales_from_stack_calibration(
    db: Session,
    stack_id: str,
    stack: Optional[SbfsemStack] = None,
) -> int:
    """Sync the stack-level XY calibration to the image_scale records of all SBFSEM slices under the project

    Args:
        db: database session
        stack_id: stack / project ID
        stack: optional, an already loaded stack ORM object

    Returns:
        int: number of image_scale rows written or updated
    """
    if stack is None:
        stack = db.query(SbfsemStack).filter(SbfsemStack.stack_id == stack_id).first()
    if not stack or not _is_stack_xy_calibrated(stack):
        return 0

    from models.mysql.image import Image, ImageScale

    images = (
        db.query(Image)
        .filter(
            Image.project_id == stack_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
        )
        .all()
    )
    if not images:
        return 0

    from services.scale_record_service import record_scale
    from utils.scale_util import compute_pixel_size_um

    target_px = float(stack.pixel_um)
    real = float(stack.scale_bar_real_length or 0)
    unit = stack.scale_bar_unit or "μm"
    real_um = compute_pixel_size_um(1.0, real, unit)
    if not real_um:
        real, unit, real_um = target_px, "μm", target_px
    # The stack reading is taken on the reference image; slice rows convert it to an equivalent pixel length by slice pixel size, so the three values stay consistent with pixel_size_um
    equiv_px = real_um / target_px
    updated = 0
    for img in images:
        row = db.query(ImageScale).filter(ImageScale.image_id == img.image_id).first()
        operator = stack.calibration_user or None
        if (row and row.reading_source == "stack" and row.pixel_size_um
                and abs(row.pixel_size_um / target_px - 1) < 1e-9
                and row.scale_bar_pixel_length
                and abs(row.scale_bar_pixel_length / equiv_px - 1) < 1e-6
                and (row.calibration_user or "system") == (operator or "system")):
            continue
        # Do not set scale_verified automatically; stack-level calibration is not a per-slice manual check; the operator is the person who calibrated the stack
        record_scale(db, img.image_id, pixel_length=equiv_px, real_length=real, unit=unit,
                     source="stack", user_id=operator, img=img)
        updated += 1
    return updated


def sync_stack_calibration_to_segmentation_meta(stack_id: str, stack: SbfsemStack) -> None:
    """Sync the stack physical calibration into segmentation/meta.json (used by 3D reconstruction)"""
    uploaded = int(stack.slice_count or 0)
    xy_um, _ = _resolve_xy_pixel_um(stack)
    z_um, _ = _resolve_z_spacing_um(stack, uploaded)
    status = stack_calibration_status(stack, uploaded)
    seg_util.set_active_stack(stack_id)
    try:
        meta = seg_util.load_segmentation_meta() or {}
        meta["pixelUm"] = xy_um
        meta["sliceZUm"] = z_um
        meta["calibrated"] = status["calibrated"]
        meta["stackCalibration"] = {
            "pixelUm": xy_um,
            "sliceZUm": z_um,
            "zExtentUm": stack.z_extent_um,
            "calibrationMethod": stack.calibration_method,
            **status,
        }
        if meta.get("initialized"):
            seg_util.save_segmentation_meta(meta)
        else:
            # Write the calibration even when segmentation is not initialized, so the volume/reconstruction reads the correct physical scale
            cal_path = seg_util.get_segmentation_dir() / "stack_calibration.json"
            with open(cal_path, "w", encoding="utf-8") as file:
                json.dump(meta.get("stackCalibration") or {}, file, ensure_ascii=False, indent=2)
    finally:
        seg_util.set_active_stack("default")


def get_stack_metadata(db: Session, user: Optional[dict], stack_id: str) -> Dict[str, Any]:
    """Get the stack physical calibration metadata"""
    stack = assert_stack_access(db, user, stack_id)
    uploaded_count = int(stack.slice_count or 0) or len(list_stack_images(db, stack_id))
    microscope_code = _resolve_stack_microscope_code(db, stack_id)
    return _stack_metadata_dict(stack, uploaded_count, microscope_code)


def update_stack_metadata(
    db: Session,
    user: Optional[dict],
    stack_id: str,
    *,
    pixel_um: Optional[float] = None,
    slice_z_um: Optional[float] = None,
    z_extent_um: Optional[float] = None,
    calibration_slice_count: Optional[int] = None,
    auto_z_from_extent: bool = True,
) -> Dict[str, Any]:
    """Update the stack physical calibration (supports direct voxel size and automatic inference from the total Z thickness)

    Args:
        db: Session
        user: current user
        stack_id: stack ID
        pixel_um: XY pixel size (μm/px)
        slice_z_um: Z spacing (μm/slice)
        z_extent_um: total physical Z thickness (μm)
        calibration_slice_count: layer count for physical calibration (may differ from the uploaded count)
        auto_z_from_extent: whether to recompute slice_z_um automatically when thickness and layer count are given

    Returns:
        Updated metadata dict
    """
    stack = assert_stack_access(db, user, stack_id, write=True)
    if pixel_um is not None:
        if pixel_um < 0:
            raise BizError(ERR_PARAM_INVALID, "XY voxel size cannot be negative")
        stack.pixel_um = float(pixel_um) if pixel_um > 0 else None
        if pixel_um > 0:
            stack.calibration_method = "manual"
            stack.calibration_user = _operator_id(user)
    if slice_z_um is not None:
        if slice_z_um < 0:
            raise BizError(ERR_PARAM_INVALID, "Z voxel size cannot be negative")
        stack.slice_z_um = float(slice_z_um) if slice_z_um > 0 else None
    if z_extent_um is not None:
        if z_extent_um < 0:
            raise BizError(ERR_PARAM_INVALID, "Total Z thickness cannot be negative")
        stack.z_extent_um = float(z_extent_um) if z_extent_um > 0 else None
    if calibration_slice_count is not None:
        if calibration_slice_count < 0:
            raise BizError(ERR_PARAM_INVALID, "Calibration layer count cannot be negative")
        stack.calibration_slice_count = (
            int(calibration_slice_count) if calibration_slice_count > 0 else None
        )
    uploaded_count = int(stack.slice_count or 0) or len(list_stack_images(db, stack_id))
    if auto_z_from_extent:
        _recalculate_z_spacing_from_extent(stack, uploaded_count)

    db.commit()
    db.refresh(stack)
    sync_stack_calibration_to_segmentation_meta(stack_id, stack)
    uploaded_count = int(stack.slice_count or 0) or len(list_stack_images(db, stack_id))
    microscope_code = _resolve_stack_microscope_code(db, stack_id)
    return _stack_metadata_dict(stack, uploaded_count, microscope_code)


def upload_scale_reference_image(
    db: Session,
    user: Optional[dict],
    stack_id: str,
    file_bytes: bytes,
    filename: str,
) -> Dict[str, Any]:
    """Upload the scale reference image to the stack directory

    Args:
        db: Session
        user: current user
        stack_id: stack ID
        file_bytes: image binary
        filename: original file name (for extension validation)

    Returns:
        Metadata dict containing scaleImageUrl
    """
    stack = assert_stack_access(db, user, stack_id, write=True)
    ext = os.path.splitext(filename or "")[1].lower()
    allowed = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
    if ext not in allowed:
        raise BizError(ERR_PARAM_INVALID, f"Unsupported reference image format: {ext or 'unknown'}")

    source_abs = sbfsem_paths.scale_source_abs_path(stack_id, ext or ".tif")
    with open(source_abs, "wb") as handle:
        handle.write(file_bytes)

    rel = normalize_media_rel_path(sbfsem_paths.scale_source_rel_path(stack_id, ext or ".tif"))
    stack.scale_image_path = rel
    db.commit()
    db.refresh(stack)

    preview_info = _write_scale_preview_jpeg(stack_id, source_abs)

    slice_count = int(stack.slice_count or 0) or len(list_stack_images(db, stack_id))
    result = _stack_metadata_dict(stack, slice_count)
    if preview_info.get("previewRel"):
        result["scaleImagePreviewUrl"] = to_media_url(preview_info["previewRel"])
        result["scaleImageUrl"] = result["scaleImagePreviewUrl"]
    return result


def apply_stack_scale_calibration(
    db: Session,
    user: Optional[dict],
    stack_id: str,
    *,
    scale_bar_pixel_length: float,
    scale_bar_real_length: float,
    scale_bar_unit: str = "μm",
    display_preview_width: Optional[int] = None,
    display_preview_height: Optional[int] = None,
) -> Dict[str, Any]:
    """Two-point calibration: compute the XY pixel size in the slice TIFF coordinate system from the reference image scale bar

    Args:
        db: Session
        user: current user
        stack_id: stack ID
        scale_bar_pixel_length: scale bar segment pixel length (in displayed preview coordinates)
        scale_bar_real_length: actual scale bar length
        scale_bar_unit: unit nm/μm/mm
        display_preview_width: front-end preview naturalWidth
        display_preview_height: front-end preview naturalHeight (reserved)

    Returns:
        Updated metadata dict
    """
    stack = assert_stack_access(db, user, stack_id)
    if scale_bar_pixel_length <= 0 or scale_bar_real_length <= 0:
        raise BizError(ERR_PARAM_INVALID, "Scale bar pixel length and real length must both be greater than 0")

    preview_info = _ensure_scale_reference_preview(stack_id, stack)
    ref_pixel_length = _scale_pixel_length_to_original(
        scale_bar_pixel_length,
        preview_info,
        display_preview_width,
    )

    ref_info = build_scale(
        ref_pixel_length,
        scale_bar_real_length,
        scale_bar_unit,
        method="endpoint",
    )
    if not ref_info.is_calibrated:
        raise BizError(ERR_PARAM_INVALID, "Cannot compute the pixel size from the scale bar parameters, please check the unit and values")

    ref_width = int((preview_info or {}).get("originalWidth") or 0)
    slice_w, slice_h = _get_stack_slice_native_size(stack_id)
    slice_pixel_um = _reference_pixel_um_to_slice_pixel_um(
        float(ref_info.pixel_size_um),
        ref_width,
        slice_w,
    )

    stack.scale_bar_pixel_length = float(ref_pixel_length)
    stack.scale_bar_real_length = float(scale_bar_real_length)
    stack.scale_bar_unit = normalize_length_unit(scale_bar_unit) or "μm"
    stack.pixel_um = float(slice_pixel_um)
    stack.calibration_method = "endpoint"
    stack.calibration_user = _operator_id(user)
    ensure_image_scales_from_stack_calibration(db, stack_id, stack)
    db.commit()
    db.refresh(stack)
    sync_stack_calibration_to_segmentation_meta(stack_id, stack)
    slice_count = int(stack.slice_count or 0) or len(list_stack_images(db, stack_id))
    return _stack_metadata_dict(stack, slice_count)


def get_stack_summary(db: Session, user: Optional[dict], stack_id: str) -> Dict[str, Any]:
    """Get the stack summary (file stack + DB metadata + alignment)"""
    stack = assert_stack_access(db, user, stack_id)
    stack_dir = get_slices_dir(stack_id)
    slice_count_file = len(list_tiff_files_safe(stack_dir))
    if stack.slice_count != slice_count_file:
        stack.slice_count = slice_count_file
        # Commit (not just flush) so the corrected layer count persists; stacks calibrated by total Z thickness also sync the segmentation meta
        db.commit()
        db.refresh(stack)
        if stack.z_extent_um and not stack.calibration_slice_count:
            sync_stack_calibration_to_segmentation_meta(stack_id, stack)
    microscope_code = _resolve_stack_microscope_code(db, stack_id)
    xy_um, xy_source = _resolve_xy_pixel_um(stack)
    z_um, z_source = _resolve_z_spacing_um(stack, slice_count_file)
    summary = build_stack_summary(
        stack_dir,
        stack_id=stack_id,
        name=stack.name or stack_id,
        xy_micron_per_pixel=xy_um,
        z_micron_per_slice=z_um,
    )
    # Non-platform roles do not see the server absolute path
    from services import research_group_service
    if not research_group_service.is_platform_operator(user):
        summary.pop("directory", None)
        summary["directory"] = sbfsem_paths.stack_rel_root(stack_id)
    summary["calibration"]["source"] = f"{xy_source}/{z_source}"
    summary["microscopeCode"] = microscope_code
    summary["metadata"] = _stack_metadata_dict(stack, slice_count_file, microscope_code)
    summary["alignment"] = load_alignment(stack_id)
    cache_info = get_stack_preview_cache_info(stack_id)
    summary["previewCache"] = {
        **cache_info,
        "mediaBaseUrl": to_media_url(f"{sbfsem_paths.stack_rel_root(stack_id)}/previews"),
    }
    summary["representativeImageId"] = stack.representative_image_id
    summary["projectId"] = stack.project_id
    images = list_stack_images(db, stack_id)
    image_ids = [row.image_id for row in images]
    versions_by_image: Dict[str, List[ImageVersion]] = {}
    if image_ids:
        version_rows = (
            db.query(ImageVersion)
            .filter(ImageVersion.image_id.in_(image_ids))
            .all()
        )
        for version in version_rows:
            versions_by_image.setdefault(version.image_id, []).append(version)
    from services.image_service import resolve_display_media
    image_rows = []
    for row in images:
        versions = versions_by_image.get(row.image_id, [])
        display_url, _display_source = resolve_display_media(row, versions)
        image_rows.append({
            "imageId": row.image_id,
            "sliceIndex": row.slice_index,
            "name": row.image_name,
            "isRepresentative": bool(row.is_stack_representative),
            "displayUrl": display_url,
        })
    summary["imageRows"] = image_rows
    pending = (
        db.query(Image.image_name)
        .filter(
            Image.project_id == stack_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
            Image.slice_index.is_(None),
        )
        .all()
    )
    summary["pendingSlices"] = [row[0] for row in pending]
    sync_stack_calibration_to_segmentation_meta(stack_id, stack)
    return summary


def list_tiff_files_safe(stack_dir: str) -> List[str]:
    """Safely list the stack directory TIFF files (empty list if the directory does not exist)"""
    from core.sbfsem.image_util import list_tiff_files

    path = stack_dir
    if not os.path.isdir(path):
        return []
    return [str(p) for p in list_tiff_files(path)]


def resolve_slice_tiff(stack_id: str, slice_index: int):
    """Resolve the slice TIFF path (slices directory preferred)"""
    stack_dir = get_slices_dir(stack_id)
    return get_slice_path(stack_dir, slice_index)


def build_slice_preview(
    stack_id: str,
    slice_index: int,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
) -> bytes:
    """Generate the slice JPEG preview (default parameters read the disk L1 cache first)"""
    shift_x, shift_y = get_slice_shift(stack_id, slice_index) if aligned else (0, 0)
    return build_slice_preview_cached(
        stack_id,
        slice_index,
        max_width,
        low,
        high,
        gamma,
        sharpen,
        mode,
        aligned,
        shift_x,
        shift_y,
    )


def build_roi_preview(
    stack_id: str,
    slice_index: int,
    x: int,
    y: int,
    width: int,
    height: int,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
) -> bytes:
    """Generate the ROI preview JPEG"""
    slice_path = resolve_slice_tiff(stack_id, slice_index)
    shift_x, shift_y = get_slice_shift(stack_id, slice_index) if aligned else (0, 0)
    return create_roi_preview_image(
        slice_path,
        max_width,
        low,
        high,
        gamma,
        sharpen,
        mode,
        x,
        y,
        width,
        height,
        shift_x,
        shift_y,
    )


def build_orthogonal_preview(
    stack_id: str,
    axis: str,
    position: int,
    x: int,
    y: int,
    width: int,
    height: int,
    max_width: int,
    low: float,
    high: float,
    gamma: float,
    sharpen: float,
    mode: str,
    aligned: bool,
    max_slices: int,
    z_scale: Optional[float] = None,
) -> bytes:
    """Generate the orthogonal view JPEG (z_scale = layer spacing / XY pixel size; None means an indicative stretch when uncalibrated)"""
    stack_dir = get_slices_dir(stack_id)
    return create_orthogonal_preview(
        stack_dir,
        axis,
        position,
        x,
        y,
        width,
        height,
        max_width,
        low,
        high,
        gamma,
        sharpen,
        mode,
        aligned,
        max_slices,
        stack_id=stack_id,
        z_scale=z_scale,
    )
