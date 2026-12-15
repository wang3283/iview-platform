"""SBFSEM stack routes (split from routers/sbfsem.py)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

import config
from core.sbfsem import segmentation_util as seg_util
from core.sbfsem.image_util import clear_preview_cache, get_safe_stack_file
from core.sbfsem.preview_cache import (
    clear_stack_preview_cache,
    generate_stack_preview_cache,
    preview_cache_file_exists,
    preview_cache_path,
    preview_params_match_defaults,
    read_preview_cache,
)
from core.sbfsem.sam2_util import get_sam2_status, get_sam3_status
from services import sbfsem_align_service, sbfsem_recon_service, sbfsem_segment_service, sbfsem_stack_service
from services.sbfsem_segment_service import stack_segmentation_context
from services.sbfsem_service import assert_stack_access
from services.sbfsem_stack_service import get_slices_dir
from utils.database.mysql_db import get_db
from utils.errors import BizError
from utils.jwt_util import current_user

from routers.sbfsem import helpers as _helpers
from routers.sbfsem.helpers import *  # noqa: F403
from routers.sbfsem.models import *  # noqa: F403

router = APIRouter()

# ============ Image stack ============


@router.get("/stacks/{stack_id}")
def get_stack(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Get the summary of the given SBFSEM slice stack.

    Args:
        stack_id (str): stack ID (usually equal to project_id)
    """
    try:
        return sbfsem_stack_service.get_stack_summary(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/metadata")
def get_stack_metadata(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get stack physical calibration metadata (XY/Z scale, scale bar reference image, etc.)"""
    try:
        return sbfsem_stack_service.get_stack_metadata(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.put("/stacks/{stack_id}/metadata")
def update_stack_metadata(
    stack_id: str,
    payload: StackMetadataUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Update stack physical calibration (supports deriving slice spacing from total Z thickness)"""
    try:
        return sbfsem_stack_service.update_stack_metadata(
            db,
            user,
            stack_id,
            pixel_um=payload.pixel_um,
            slice_z_um=payload.slice_z_um,
            z_extent_um=payload.z_extent_um,
            calibration_slice_count=payload.calibration_slice_count,
            auto_z_from_extent=payload.auto_z_from_extent,
        )
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/metadata")
def update_stack_metadata_post(
    stack_id: str,
    payload: StackMetadataUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """POST alias: some gateways block PUT"""
    return update_stack_metadata(stack_id, payload, db, user)


@router.post("/stacks/{stack_id}/scale-image")
def upload_stack_scale_image(
    stack_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Upload a scale bar reference image (for two-point calibration)"""
    try:
        assert_stack_access(db, user, stack_id, write=True)
    except BizError as error:
        _raise_biz(error)
    content = file.file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    max_size = getattr(config, "RESOURCE_LIMITS", {}).get("max_upload_size", 100 * 1024 * 1024)
    if len(content) > max_size:
        raise HTTPException(status_code=400, detail="Reference image file is too large")
    try:
        return sbfsem_stack_service.upload_scale_reference_image(
            db, user, stack_id, content, file.filename or "scale.png"
        )
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/scale-image/preview")
def get_stack_scale_image_preview(
    stack_id: str,
    max_width: int = Query(default=1200, ge=256, le=2400),
    low: float = Query(default=0.5, ge=0, le=50),
    high: float = Query(default=99.5, ge=50, le=100),
    gamma: float = Query(default=0.95, ge=0.2, le=2.5),
    sharpen: float = Query(default=0.1, ge=0, le=2.5),
    mode: str = Query(default="local"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Scale bar reference image preview (16-bit TIFF percentile stretch; same parameters as slice browsing)"""
    _validate_preview_params(low, high, mode)
    try:
        stack = assert_stack_access(db, user, stack_id)
        image_bytes = sbfsem_stack_service.build_scale_reference_preview_bytes(
            stack_id,
            stack,
            {
                "max_width": max_width,
                "low": low,
                "high": high,
                "gamma": gamma,
                "sharpen": sharpen,
                "mode": mode,
            },
        )
        return Response(content=image_bytes, media_type="image/jpeg")
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/scale-calibration")
def apply_stack_scale_calibration(
    stack_id: str,
    payload: StackScaleCalibrationModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Compute the XY pixel size from a two-point calibration on the scale bar reference image"""
    try:
        return sbfsem_stack_service.apply_stack_scale_calibration(
            db,
            user,
            stack_id,
            scale_bar_pixel_length=payload.scale_bar_pixel_length,
            scale_bar_real_length=payload.scale_bar_real_length,
            scale_bar_unit=payload.scale_bar_unit,
            display_preview_width=payload.display_preview_width,
            display_preview_height=payload.display_preview_height,
        )
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/slices/{slice_index}/preview")
def get_slice_preview(
    stack_id: str,
    slice_index: int,
    max_width: int = Query(default=1800, ge=256, le=config.SBFSEM_PREVIEW_MAX_WIDTH),
    low: float = Query(default=0.5, ge=0, le=50),
    high: float = Query(default=99.5, ge=50, le=100),
    gamma: float = Query(default=0.95, ge=0.2, le=2.5),
    sharpen: float = Query(default=0.1, ge=0, le=2.5),
    mode: str = Query(default="local"),
    aligned: bool = Query(default=False),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Get the JPEG preview of the given slice.

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
    """
    _validate_preview_params(low, high, mode)
    try:
        assert_stack_access(db, user, stack_id)
        cache_hit = preview_params_match_defaults(
            max_width, low, high, gamma, sharpen, mode, aligned
        ) and preview_cache_file_exists(stack_id, slice_index, aligned=aligned)
        if cache_hit:
            cache_path = preview_cache_path(stack_id, slice_index, aligned=aligned)
            return FileResponse(
                str(cache_path),
                media_type="image/jpeg",
                headers={
                    "Cache-Control": "public, max-age=86400, immutable",
                    "X-SBFSEM-Preview-Source": "disk-cache",
                },
            )
        image_bytes = sbfsem_stack_service.build_slice_preview(
            stack_id, slice_index, max_width, low, high, gamma, sharpen, mode, aligned
        )
        headers = {"Cache-Control": "private, max-age=60"}
        if read_preview_cache(
            stack_id, slice_index, max_width, low, high, gamma, sharpen, mode, aligned
        ) is not None:
            headers["X-SBFSEM-Preview-Source"] = "disk-cache"
        return Response(content=image_bytes, media_type="image/jpeg", headers=headers)
    except BizError as error:
        _raise_biz(error)
    except IndexError as error:
        raise HTTPException(status_code=404, detail="Slice not found") from error


@router.post("/stacks/{stack_id}/previews/build")
def build_stack_previews(
    stack_id: str,
    max_width: int = Query(default=config.SBFSEM_PREVIEW_CACHE_WIDTH, ge=256, le=config.SBFSEM_PREVIEW_MAX_WIDTH),
    slice_index: Optional[int] = Query(default=None, ge=0, description="Generate only the given slice; omit for the whole stack"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Pre-generate default browsing preview JPEGs in batch (L1 pyramid cache).

    Args:
        stack_id (str): stack ID
        max_width (int): cache width, default SBFSEM_PREVIEW_CACHE_WIDTH
        slice_index (int | None): optional, generate a single slice only
    """
    try:
        assert_stack_access(db, user, stack_id, write=True)
        indices = [slice_index] if slice_index is not None else None
        return generate_stack_preview_cache(stack_id, max_width=max_width, slice_indices=indices)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/previews/aligned-cache")
def get_aligned_preview_cache_status(
    stack_id: str,
    auto_schedule: bool = Query(default=True, description="Queue background generation automatically when the cache is incomplete"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Query the aligned-preview L1 cache and background build progress; a Celery task can be queued automatically when incomplete.
    """
    try:
        assert_stack_access(db, user, stack_id)
        from services.sbfsem_preview_service import (
            ensure_aligned_preview_cache_scheduled,
            get_aligned_preview_cache_status as _get_status,
        )

        status = _get_status(stack_id)
        scheduled = None
        if auto_schedule and not status.get("complete") and not status.get("building"):
            if status.get("buildStatus") in ("idle", "interrupted", "failed", "skipped"):
                scheduled = ensure_aligned_preview_cache_scheduled(stack_id)
            status = _get_status(stack_id)
        return {"status": status, "scheduled": scheduled}
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/previews/build-aligned")
def build_aligned_stack_previews(
    stack_id: str,
    force: bool = Query(default=False, description="Rebuild even if already complete"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Manually trigger batch generation of the aligned-preview L1 cache (Celery background by default)."""
    try:
        assert_stack_access(db, user, stack_id, write=True)
        from services.sbfsem_preview_service import schedule_aligned_stack_preview_cache

        return schedule_aligned_stack_preview_cache(stack_id, force=force)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/slices/{slice_index}/roi-preview")
def get_roi_preview(
    stack_id: str,
    slice_index: int,
    x: int = Query(default=0, ge=0),
    y: int = Query(default=0, ge=0),
    width: int = Query(default=2000, ge=1),
    height: int = Query(default=2000, ge=1),
    max_width: int = Query(default=2200, ge=256, le=config.SBFSEM_PREVIEW_MAX_WIDTH),
    low: float = Query(default=0.5, ge=0, le=50),
    high: float = Query(default=99.5, ge=50, le=100),
    gamma: float = Query(default=0.95, ge=0.2, le=2.5),
    sharpen: float = Query(default=0.1, ge=0, le=2.5),
    mode: str = Query(default="local"),
    aligned: bool = Query(default=False),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Get the high-resolution preview of the given slice ROI.

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
    """
    _validate_preview_params(low, high, mode)
    try:
        assert_stack_access(db, user, stack_id)
        image_bytes = sbfsem_stack_service.build_roi_preview(
            stack_id,
            slice_index,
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
        )
        return Response(content=image_bytes, media_type="image/jpeg")
    except BizError as error:
        _raise_biz(error)
    except IndexError as error:
        raise HTTPException(status_code=404, detail="Slice not found") from error


@router.get("/stacks/{stack_id}/orthogonal-preview")
def get_orthogonal_view(
    stack_id: str,
    axis: str = Query(default="xz"),
    position: int = Query(default=1000, ge=0),
    x: int = Query(default=0, ge=0),
    y: int = Query(default=0, ge=0),
    width: int = Query(default=2000, ge=1),
    height: int = Query(default=2000, ge=1),
    max_width: int = Query(default=2200, ge=256, le=config.SBFSEM_PREVIEW_MAX_WIDTH),
    low: float = Query(default=0.5, ge=0, le=50),
    high: float = Query(default=99.5, ge=50, le=100),
    gamma: float = Query(default=0.95, ge=0.2, le=2.5),
    sharpen: float = Query(default=0.1, ge=0, le=2.5),
    mode: str = Query(default="local"),
    aligned: bool = Query(default=False),
    max_slices: int = Query(default=36, ge=6, le=300),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Get the XZ or YZ orthogonal view of an ROI.

    Args:
        stack_id (str): stack ID
        axis (str): orthogonal direction, xz or yz
    """
    if axis not in {"xz", "yz"}:
        raise HTTPException(status_code=400, detail="Unsupported orthogonal direction")
    _validate_preview_params(low, high, mode)
    try:
        stack = assert_stack_access(db, user, stack_id)
        z_scale = sbfsem_stack_service.orthogonal_z_scale(stack)
        image_bytes = sbfsem_stack_service.build_orthogonal_preview(
            stack_id,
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
            z_scale=z_scale,
        )
        return Response(
            content=image_bytes,
            media_type="image/jpeg",
            headers={"X-Z-To-Scale": "1" if z_scale else "0"},
        )
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/alignment")
def get_alignment(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the current stack alignment parameters"""
    try:
        return sbfsem_align_service.get_alignment(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/alignment/compute")
def compute_alignment(
    stack_id: str,
    target_width: int = Query(default=512, ge=256, le=1600),
    method: str = Query(default="smart"),
    x: Optional[int] = Query(default=None, ge=0),
    y: Optional[int] = Query(default=None, ge=0),
    width: Optional[int] = Query(default=None, ge=1),
    height: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Compute and save the stack translation alignment parameters"""
    _validate_alignment_method(method)
    roi = _resolve_alignment_roi(x, y, width, height)
    try:
        return sbfsem_align_service.compute_alignment(
            db, user, stack_id, target_width, roi, method
        )
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/alignment/jobs")
def list_alignment_jobs(
    stack_id: str,
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """List alignment jobs of the stack (including the running activeJob so the front end can restore state after a refresh)"""
    try:
        assert_stack_access(db, user, stack_id)
        jobs = sbfsem_align_service.list_alignment_jobs(db, stack_id, limit=limit)
        active_job = next(
            (job for job in jobs if job.get("status") in ("running", "pending")),
            None,
        )
        return {
            "jobs": jobs,
            "activeJob": active_job,
        }
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/alignment/jobs")
def start_alignment_job(
    stack_id: str,
    target_width: int = Query(default=512, ge=256, le=1600),
    method: str = Query(default="smart"),
    x: Optional[int] = Query(default=None, ge=0),
    y: Optional[int] = Query(default=None, ge=0),
    width: Optional[int] = Query(default=None, ge=1),
    height: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Start an asynchronous alignment job (Celery background; state persisted to the database)"""
    _validate_alignment_method(method)
    roi = _resolve_alignment_roi(x, y, width, height)
    try:
        return sbfsem_align_service.start_alignment_job(
            db, user, stack_id, target_width, roi, method
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/alignment/jobs/{job_id}")
def get_alignment_job(
    stack_id: str,
    job_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the status of an asynchronous alignment job"""
    try:
        assert_stack_access(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    job = sbfsem_align_service.get_alignment_job(db, stack_id, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Alignment job not found")
    if job.get("stackId") and job.get("stackId") != stack_id:
        raise HTTPException(status_code=404, detail="Alignment job not found")
    return job


@router.post("/stacks/{stack_id}/alignment/enabled")
def update_alignment_enabled(
    stack_id: str,
    enabled: bool = Query(default=True),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Enable or disable stack alignment"""
    try:
        return sbfsem_align_service.set_enabled(db, user, stack_id, enabled)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/alignment/delete")
@router.delete("/stacks/{stack_id}/alignment")
def clear_alignment(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Reset stack alignment parameters"""
    try:
        return sbfsem_align_service.clear_alignment(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/alignment/transforms/{slice_index}/update")
@router.put("/stacks/{stack_id}/alignment/transforms/{slice_index}")
def update_alignment_transform(
    stack_id: str,
    slice_index: int,
    shift_x: int = Query(default=0),
    shift_y: int = Query(default=0),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Manually update the translation alignment parameters of the given slice"""
    try:
        return sbfsem_align_service.update_shift(
            db, user, stack_id, slice_index, shift_x, shift_y
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/alignment/transforms/offset")
def offset_alignment_transforms(
    stack_id: str,
    offset_x: int = Query(default=0),
    offset_y: int = Query(default=0),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Add a uniform translation offset to all slices"""
    try:
        return sbfsem_align_service.apply_offset(db, user, stack_id, offset_x, offset_y)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _prepare_slice_upload_target(db: Session, user, stack_id: str, raw_name: str) -> Path:
    """Pre-upload slice checks: stack write permission, safe file name, no duplicate name, no disturbing referenced slice indexes

    Args:
        raw_name: client file name (basename only)
    Returns:
        Path: target file path
    """
    try:
        assert_stack_access(db, user, stack_id, write=True)
    except BizError as error:
        _raise_biz(error)

    file_name = Path(raw_name or "").name
    stack_dir = get_slices_dir(stack_id)
    try:
        target_path = get_safe_stack_file(stack_dir, file_name)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if target_path.exists():
        raise HTTPException(status_code=409, detail="A file with the same name already exists")
    try:
        from services.sbfsem_service import assert_slice_file_change_keeps_indices

        assert_slice_file_change_keeps_indices(stack_id, target_path.name, "add")
    except BizError as error:
        _raise_biz(error)
    return target_path


@router.post("/stacks/{stack_id}/slices/chunk")
def upload_slice_chunk(
    stack_id: str,
    session_id: Optional[str] = Form(None),
    file_key: str = Form(...),
    filename: str = Form(...),
    chunk_index: int = Form(...),
    chunk_total: int = Form(...),
    chunk: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Chunked slice upload: receive one chunk (a single request must stay below the gateway limit of about 1m, otherwise 413)"""
    from services.ingest_svc_chunk import (
        new_upload_chunk_session,
        purge_stale_chunk_sessions,
        save_upload_chunk,
    )

    try:
        assert_stack_access(db, user, stack_id, write=True)
        if int(chunk_index) == 0:
            try:
                purge_stale_chunk_sessions()
            except Exception:
                pass
        sid = (session_id or "").strip() or new_upload_chunk_session()
        return save_upload_chunk(
            session_id=sid,
            file_key=file_key,
            filename=filename,
            chunk_index=int(chunk_index),
            chunk_total=int(chunk_total),
            content=chunk.file.read(),
        )
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/slices/finish")
def finish_slice_chunks(
    stack_id: str,
    session_id: str = Form(...),
    file_key: str = Form(...),
    filename: str = Form(...),
    chunk_total: int = Form(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """After all chunks arrive, assemble and write them into the stack directory; afterwards identical to a single-request upload"""
    from services.ingest_svc_chunk import cleanup_chunk_session, write_chunked_file

    target_path = _prepare_slice_upload_target(db, user, stack_id, filename)
    try:
        write_chunked_file(session_id, file_key, int(chunk_total), str(target_path))
    except BizError as error:
        _raise_biz(error)
    finally:
        cleanup_chunk_session(session_id)
    return _after_slice_uploaded(db, user, stack_id, target_path.name)


@router.post("/stacks/{stack_id}/slices")
def upload_slice(
    stack_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Upload a TIFF file into the given stack directory (small files in one request; large files go through /slices/chunk + /slices/finish on the front end)"""
    target_path = _prepare_slice_upload_target(db, user, stack_id, file.filename)

    with open(target_path, "wb") as target_file:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            target_file.write(chunk)
    return _after_slice_uploaded(db, user, stack_id, target_path.name)


def _after_slice_uploaded(db: Session, user, stack_id: str, file_name: str):
    """After a slice is written: clear the preview cache, queue the slice preview, and return the stack summary"""
    clear_preview_cache()
    try:
        from services.sbfsem_preview_service import schedule_slice_preview_for_file

        schedule_slice_preview_for_file(stack_id, file_name)
    except Exception as exc:
        from utils.log_util import get_logger

        get_logger("sbfsem_router").warning(
            "Failed to queue slice preview cache stack=%s file=%s: %s", stack_id, file_name, exc
        )
    try:
        return sbfsem_stack_service.get_stack_summary(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/slices/{file_name}/delete")
@router.delete("/stacks/{stack_id}/slices/{file_name}")
def delete_slice(
    stack_id: str,
    file_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete a TIFF file from the given stack directory"""
    try:
        assert_stack_access(db, user, stack_id, write=True)
    except BizError as error:
        _raise_biz(error)

    stack_dir = get_slices_dir(stack_id)
    try:
        target_path = get_safe_stack_file(stack_dir, file_name)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    if not target_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    try:
        from services.sbfsem_service import assert_slice_file_change_keeps_indices

        assert_slice_file_change_keeps_indices(stack_id, target_path.name, "delete")
    except BizError as error:
        _raise_biz(error)

    target_path.unlink()
    clear_preview_cache()
    clear_stack_preview_cache(stack_id)
    try:
        from services.sbfsem_preview_service import schedule_stack_preview_cache

        schedule_stack_preview_cache(stack_id, slice_indices=None, clear_first=False)
    except Exception as exc:
        from utils.log_util import get_logger

        get_logger("sbfsem_router").warning(
            "Failed to queue preview cache after slice deletion stack=%s: %s", stack_id, exc
        )
    try:
        return sbfsem_stack_service.get_stack_summary(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


