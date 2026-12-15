from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from core.sbfsem import segmentation_util as seg_util
from core.sbfsem.segmentation_util import load_segmentation_meta
from core.sbfsem.label_volume_export_util import export_reconstruction_job_label_volumes
from core.sbfsem.volume_reconstruction_util import (
    analyze_reconstruction_components,
    build_reconstruction_package,
    compare_reconstruction_jobs,
    delete_reconstruction_jobs,
    export_reconstruction_job_zip,
    export_reconstruction_jobs_zip,
    get_layer_stack_info,
    get_mask_voxel_spacing_um,
    get_reconstruction_job_manifest,
    list_reconstruction_jobs,
    preview_reconstruction_package,
    save_preview_reconstruction_package,
)
from models.mysql.sbfsem import SbfsemReconJob
from services.sbfsem_segment_service import stack_segmentation_context
from services.sbfsem_service import assert_stack_access

RECONSTRUCTION_JOBS: Dict[str, dict] = {}
RECONSTRUCTION_JOBS_LOCK = threading.Lock()


def _mask_version_from_kwargs_and_result(kwargs: dict, result: dict) -> Optional[str]:
    """Extract the mask version ID from request parameters or the manifest."""
    explicit = kwargs.get("mask_version_id") or kwargs.get("maskVersionId")
    if explicit:
        return str(explicit)
    manifest = result if isinstance(result, dict) else {}
    return manifest.get("maskVersionId") or manifest.get("maskVersion")


def _job_type_from_kwargs(kwargs: dict, preview: bool = False) -> str:
    """Parse the reconstruction job type."""
    if kwargs.get("job_type"):
        return str(kwargs["job_type"])
    if preview or kwargs.get("preview"):
        return "preview_reconstruction"
    return "formal_reconstruction"


def _add_recon_job_row(
    db: Session,
    *,
    job_id: str,
    stack_id: str,
    user_id: str,
    kwargs: dict,
    result: dict,
    status: str = "completed",
    progress: int = 100,
    preview: bool = False,
    parent_job_id: Optional[str] = None,
) -> SbfsemReconJob:
    """Create the reconstruction job database row and write the mask version tracing fields."""
    mask_version_id = _mask_version_from_kwargs_and_result(kwargs, result)
    row = SbfsemReconJob(
        job_id=job_id,
        stack_id=stack_id,
        job_type=_job_type_from_kwargs(kwargs, preview=preview),
        mask_version_id=mask_version_id,
        parent_job_id=parent_job_id or kwargs.get("parent_job_id"),
        params_json=kwargs,
        status=status,
        progress=progress,
        manifest_path=_manifest_path_from_result(result),
        created_by=user_id,
        completed_at=datetime.utcnow() if status == "completed" else None,
    )
    db.add(row)
    return row


def _manifest_path_from_result(result: dict) -> Optional[str]:
    """Return the manifest path emitted by reconstruction utilities."""
    if not isinstance(result, dict):
        return None
    manifest = result.get("manifest") if isinstance(result.get("manifest"), dict) else result
    return (
        manifest.get("localManifestPath")
        or manifest.get("path")
        or manifest.get("manifestPath")
    )


def _mask_version_from_kwargs_and_result(kwargs: dict, result: dict) -> Optional[str]:
    """Extract the mask version ID from request parameters or the manifest."""
    if not isinstance(result, dict):
        result = {}
    return (
        kwargs.get("mask_version_id")
        or result.get("maskVersionId")
        or result.get("maskVersion")
    )


def _create_recon_job_row(
    db: Session,
    *,
    job_id: str,
    stack_id: str,
    user_id: str,
    kwargs: dict,
    result: dict,
    preview: bool = False,
    parent_job_id: Optional[str] = None,
    status: str = "completed",
    progress: int = 100,
) -> None:
    """Write the reconstruction job row, including mask version tracing fields."""
    params = dict(kwargs or {})
    mask_version_id = _mask_version_from_kwargs_and_result(params, result)
    job_type = "preview_reconstruction" if preview else "formal_reconstruction"
    db.add(SbfsemReconJob(
        job_id=job_id,
        stack_id=stack_id,
        job_type=job_type,
        mask_version_id=mask_version_id,
        parent_job_id=parent_job_id,
        params_json=params,
        status=status,
        progress=progress,
        manifest_path=_manifest_path_from_result(result),
        created_by=user_id,
        completed_at=datetime.utcnow() if status == "completed" else None,
    ))


def _read_manifest_result(path_value: Optional[str]) -> Optional[dict]:
    if not path_value:
        return None
    manifest_path = Path(path_value)
    if not manifest_path.exists() or not manifest_path.is_file():
        return None
    try:
        with open(manifest_path, "r", encoding="utf-8") as file:
            result = json.load(file)
        result["localManifestPath"] = str(manifest_path)
        result.setdefault("outputDir", str(manifest_path.parent))
        return result
    except Exception:
        return None


def _job_from_db_row(row: SbfsemReconJob) -> dict:
    percent = int(row.progress or 0)
    if row.status == "running":
        percent = min(98, percent)
    params = row.params_json or {}
    stage_key = params.get("progressStage")
    message = params.get("progressMessage")
    if not message:
        if row.status == "completed":
            message = "3D reconstruction completed"
        elif row.status == "failed":
            message = "3D reconstruction failed"
        elif row.status == "canceled":
            message = "3D reconstruction cancelled"
        else:
            message = "Reconstructing"
    result = _read_manifest_result(row.manifest_path) if row.status == "completed" else None
    return {
        "jobId": row.job_id,
        "stackId": row.stack_id,
        "jobType": row.job_type,
        "status": row.status,
        "current": percent,
        "total": 100,
        "percent": percent,
        "stageKey": stage_key,
        "message": message,
        "result": result,
        "error": row.error_message,
        "celeryTaskId": params.get("celeryTaskId"),
    }


def get_spacing(db: Session, user: dict, stack_id: str) -> dict:
    """Get the physical voxel size of the mask"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        meta = load_segmentation_meta()
    z_um, y_um, x_um = get_mask_voxel_spacing_um(meta)
    from core.sbfsem.volume_reconstruction_util import spacing_calibration
    return {
        "spacingUm": {"z": z_um, "y": y_um, "x": x_um},
        "calibration": spacing_calibration(meta),
        "anisotropyRatioZOverXY": round(z_um / y_um, 2) if y_um else 0,
        "maskWidth": meta.get("maskWidth"),
        "maskHeight": meta.get("maskHeight"),
        "maskedSliceCount": len(meta.get("maskedSlices") or []),
    }


def get_reconstruction_roi(db: Session, user: dict, stack_id: str) -> dict:
    """Read the saved 3D reconstruction ROI of the stack"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        from core.sbfsem.segmentation_util import get_reconstruction_roi as _get_roi
        return {"roi": _get_roi()}


def _kwargs_with_saved_reconstruction_roi(kwargs: dict) -> dict:
    """When the request carries no ROI, use the saved 3D reconstruction ROI of the current stack."""
    params = dict(kwargs or {})
    if params.get("roi"):
        return params
    saved_roi = seg_util.get_reconstruction_roi()
    if saved_roi:
        params["roi"] = saved_roi
    return params


def analyze_components(db: Session, user: dict, stack_id: str, **kwargs) -> dict:
    """Connected component analysis"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        params = _kwargs_with_saved_reconstruction_roi(kwargs)
        return analyze_reconstruction_components(**params)


def _user_can_write_stack(db: Session, user: dict, stack_id: str) -> bool:
    """Whether the user has write permission on the stack (public/shared read-only does not count)"""
    try:
        assert_stack_access(db, user, stack_id, write=True)
        return True
    except Exception:
        return False


def _ephemeral_preview_dir(user: dict, stack_id: str) -> Path:
    """Isolated preview directory for users without write permission (does not touch the shared reconstruction/_preview of the stack)"""
    import os
    import re

    import config
    from core.sbfsem.paths import safe_stack_id

    uid = re.sub(r"[^A-Za-z0-9_.\-]", "_", str((user or {}).get("user_id") or "anon"))
    sid = safe_stack_id(stack_id)
    root = Path(os.path.abspath(config.DATA_DIR)) / "tmp" / "recon_preview" / uid / sid / "_preview"
    root.mkdir(parents=True, exist_ok=True)
    return root


def preview_reconstruction(db: Session, user: dict, stack_id: str, **kwargs) -> dict:
    """Quick preview reconstruction.

    With write permission: write to the stack-shared reconstruction/_preview (can be saved later via "Save preview").
    Without write permission (reviewer/public read-only): write to a per-user isolated temporary directory, leaving the shared _preview untouched.
    """
    assert_stack_access(db, user, stack_id)
    can_write = _user_can_write_stack(db, user, stack_id)
    output_dir = None if can_write else _ephemeral_preview_dir(user, stack_id)
    with stack_segmentation_context(stack_id):
        params = _kwargs_with_saved_reconstruction_roi(kwargs)
        return preview_reconstruction_package(
            stack_id=stack_id, output_dir=output_dir, **params,
        )


def save_preview_reconstruction(db: Session, user: dict, stack_id: str, user_id: str, **kwargs) -> dict:
    """Promote the current preview directory to a formal reconstruction job"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        result = save_preview_reconstruction_package(stack_id=stack_id, **kwargs)
    job_id = str(uuid.uuid4())
    _add_recon_job_row(
        db,
        job_id=job_id,
        stack_id=stack_id,
        user_id=user_id,
        kwargs=kwargs,
        result=result,
    )
    db.commit()
    return result


def build_reconstruction(db: Session, user: dict, stack_id: str, user_id: str, **kwargs) -> dict:
    """Build the reconstruction package synchronously"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        params = _kwargs_with_saved_reconstruction_roi(kwargs)
        result = build_reconstruction_package(stack_id=stack_id, **params)
    job_id = str(uuid.uuid4())
    _add_recon_job_row(
        db,
        job_id=job_id,
        stack_id=stack_id,
        user_id=user_id,
        kwargs=params,
        result=result,
    )
    db.commit()
    return result


def get_layer_stack(db: Session, user: dict, stack_id: str, **kwargs) -> dict:
    """Stacked animation metadata"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        params = _kwargs_with_saved_reconstruction_roi(kwargs)
        return get_layer_stack_info(**params)


def list_jobs(
    db: Session,
    user: dict,
    stack_id: str,
    page: int = 1,
    page_size: int = 10,
    keyword: str = None,
    label_id: int = None,
    include_preview: bool = False,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> dict:
    """List reconstruction jobs (file directories + paginated filtering)"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        result = list_reconstruction_jobs(
            stack_id,
            page=page,
            page_size=page_size,
            keyword=keyword,
            label_id=label_id,
            include_preview=include_preview,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    return result


def delete_jobs(db: Session, user: dict, stack_id: str, job_names: list) -> dict:
    """Delete reconstruction job directories in batch"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return delete_reconstruction_jobs(stack_id, job_names=job_names)


def purge_stack_3d_results(db: Session, user: dict, stack_id: str, payload: dict = None) -> dict:
    """Fully clear the 3D mesh jobs of this stack and (optionally) restore volume bricks."""
    assert_stack_access(db, user, stack_id, write=True)
    from core.sbfsem.volume_reconstruction_util import purge_stack_3d_results as _purge

    payload = payload or {}
    restore_volume = payload.get("restore_volume", payload.get("restoreVolume", True)) is not False
    with stack_segmentation_context(stack_id):
        return _purge(
            stack_id,
            restore_volume=restore_volume,
            preview_mode=bool(payload.get("preview", True)),
        )


def get_job_manifest(db: Session, user: dict, stack_id: str, job_name: str) -> dict:
    """Read manifest.json of the given reconstruction job directory"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return get_reconstruction_job_manifest(stack_id, job_name)


def export_jobs_zip(db: Session, user: dict, stack_id: str, job_names: list) -> tuple:
    """Export reconstruction jobs as a ZIP in batch (the preview directory is included when _preview is selected)"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        allow_preview = "_preview" in [str(item).strip() for item in (job_names or [])]
        return export_reconstruction_jobs_zip(
            stack_id,
            job_names=job_names,
            allow_preview=allow_preview,
        )


def export_job_zip(db: Session, user: dict, stack_id: str, job_name: str) -> tuple:
    """Export a single reconstruction job ZIP (including _preview)"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return export_reconstruction_job_zip(stack_id, job_name=job_name)


def export_job_label_volumes(db: Session, user: dict, stack_id: str, job_name: str) -> dict:
    """Write label.tif and labels.ome.zarr for an existing reconstruction job"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return export_reconstruction_job_label_volumes(stack_id, job_name=job_name)


def export_job_napari_package(db: Session, user: dict, stack_id: str, job_name: str) -> tuple:
    """Export the napari data package ZIP"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        from core.sbfsem.napari_export_util import export_napari_package_zip
        return export_napari_package_zip(stack_id, job_name=job_name)


def export_job_napari_script(db: Session, user: dict, stack_id: str, job_name: str) -> dict:
    """Generate open_in_napari.py for an existing reconstruction job"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        from core.sbfsem.napari_export_util import export_reconstruction_job_napari_package
        return export_reconstruction_job_napari_package(stack_id, job_name=job_name)


def export_job_external_tools(db: Session, user: dict, stack_id: str, job_name: str) -> tuple:
    """Export a Fiji/Blender/Imaris compatible data package ZIP"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        from core.sbfsem.external_export_util import export_external_tools_package
        return export_external_tools_package(stack_id, job_name=job_name)


def compare_jobs(db: Session, user: dict, stack_id: str, job_names: list) -> dict:
    """Compare two reconstruction history records"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return compare_reconstruction_jobs(stack_id, job_names=job_names)


def _normalize_volume_brick_roi(roi):
    """When zMin and zMax are both 0, use the full stack Z range."""
    if not isinstance(roi, dict):
        return roi
    normalized = dict(roi)
    if int(normalized.get("zMin") or 0) == 0 and int(normalized.get("zMax") or 0) == 0:
        normalized.pop("zMin", None)
        normalized.pop("zMax", None)
    return normalized


def get_volume_brick(
    db: Session,
    user: dict,
    stack_id: str,
    preview: bool = True,
    force_rebuild: bool = False,
) -> dict:
    """
    Get block-face volume brick metadata (the raw volume is fetched from its media URL).

    For large stacks without a cache, return status=building + jobId; Celery builds the brick asynchronously to avoid synchronous timeouts.
    """
    stack = assert_stack_access(db, user, stack_id)
    from core.sbfsem import volume_brick
    from core.sbfsem.segmentation_util import get_reconstruction_roi, resolve_reconstruction_roi
    from services.sbfsem_stack_service import _resolve_xy_pixel_um, _resolve_z_spacing_um

    uploaded = int(stack.slice_count or 0)
    xy_um, _ = _resolve_xy_pixel_um(stack)
    z_um, _ = _resolve_z_spacing_um(stack, uploaded)
    stack_calibration = {"pixelUm": xy_um, "sliceZUm": z_um}
    user_id = str((user or {}).get("user_id") or (user or {}).get("username") or "")

    with stack_segmentation_context(stack_id):
        roi = _normalize_volume_brick_roi(resolve_reconstruction_roi(get_reconstruction_roi()))
        need_async = volume_brick.should_build_volume_brick_async(
            stack_id,
            force_rebuild=force_rebuild,
            preview_mode=preview,
            roi=roi,
        )
        if need_async:
            return _ensure_volume_brick_job(
                db,
                stack_id=stack_id,
                user_id=user_id,
                preview=preview,
                force_rebuild=force_rebuild,
                roi=roi,
                stack_calibration=stack_calibration,
            )
        return volume_brick.get_volume_brick_meta(
            stack_id,
            roi=roi,
            preview_mode=preview,
            force_rebuild=force_rebuild,
            stack_calibration=stack_calibration,
        )


def _volume_brick_job_payload(row: SbfsemReconJob) -> dict:
    """Convert a volume_brick job row into the structure the front end polls."""
    params = row.params_json or {}
    percent = int(row.progress or 0)
    if row.status == "running":
        percent = min(98, max(0, percent))
    message = params.get("progressMessage") or ""
    if not message:
        if row.status == "completed":
            message = "Block-face data ready"
        elif row.status == "failed":
            message = row.error_message or "Block-face data build failed"
        else:
            message = "Building block-face data..."
    return {
        "status": "building" if row.status in ("running", "pending") else row.status,
        "jobId": row.job_id,
        "jobType": "volume_brick",
        "stackId": row.stack_id,
        "percent": percent,
        "current": percent,
        "total": 100,
        "message": message,
        "error": row.error_message,
        "cacheHit": False,
    }


def _ensure_volume_brick_job(
    db: Session,
    *,
    stack_id: str,
    user_id: str,
    preview: bool,
    force_rebuild: bool,
    roi: Optional[dict],
    stack_calibration: dict,
) -> dict:
    """
    Large stack without cache: reuse a running volume_brick job or start a new Celery job.
    If the brick is already cached, return its meta directly.
    """
    from core.sbfsem import volume_brick
    from tasks.sbfsem_recon_tasks import run_volume_brick_task

    # Finished and cached: return the meta directly (saves the front end one round trip)
    if (not force_rebuild) and volume_brick.volume_brick_cache_ready(
        stack_id, roi=roi, preview_mode=preview
    ):
        return volume_brick.get_volume_brick_meta(
            stack_id,
            roi=roi,
            preview_mode=preview,
            force_rebuild=False,
            stack_calibration=stack_calibration,
        )

    running = (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type == "volume_brick",
            SbfsemReconJob.status.in_(("running", "pending")),
        )
        .order_by(SbfsemReconJob.id.desc())
        .first()
    )
    if running:
        return _volume_brick_job_payload(running)

    latest = (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type == "volume_brick",
        )
        .order_by(SbfsemReconJob.id.desc())
        .first()
    )
    if latest and latest.status == "completed" and (not force_rebuild):
        if volume_brick.volume_brick_cache_ready(stack_id, roi=roi, preview_mode=preview):
            return volume_brick.get_volume_brick_meta(
                stack_id,
                roi=roi,
                preview_mode=preview,
                force_rebuild=False,
                stack_calibration=stack_calibration,
            )

    job_id = str(uuid.uuid4())
    params = {
        "preview": bool(preview),
        "force_rebuild": bool(force_rebuild),
        "roi": roi,
        "stack_calibration": stack_calibration,
        "progressStage": "read_slices",
        "progressMessage": "Preparing block-face data (large stack, built asynchronously; please wait)...",
    }
    row = SbfsemReconJob(
        job_id=job_id,
        stack_id=stack_id,
        job_type="volume_brick",
        params_json=params,
        status="running",
        progress=0,
        created_by=user_id or None,
    )
    db.add(row)
    db.commit()

    async_result = run_volume_brick_task.delay(
        job_id,
        stack_id,
        bool(preview),
        bool(force_rebuild),
        roi,
        stack_calibration,
    )
    stored = dict(row.params_json or {})
    stored["celeryTaskId"] = async_result.id
    row.params_json = stored
    db.commit()
    return _volume_brick_job_payload(row)


def start_reconstruction_job(
    db: Session,
    user: dict,
    stack_id: str,
    user_id: str,
    **kwargs,
) -> dict:
    """Start an asynchronous 3D reconstruction"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        kwargs = _kwargs_with_saved_reconstruction_roi(kwargs)
        meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized yet")
    if len(meta.get("maskedSlices") or []) < 3:
        raise ValueError("At least 3 annotated slices are required for 3D reconstruction")

    job_id = str(uuid.uuid4())
    job = {
        "jobId": job_id,
        "stackId": stack_id,
        "status": "running",
        "current": 0,
        "total": 1,
        "percent": 0,
        "message": "Preparing reconstruction",
        "result": None,
        "error": None,
    }
    with RECONSTRUCTION_JOBS_LOCK:
        RECONSTRUCTION_JOBS[job_id] = job

    preview_mode = bool(kwargs.get("preview", False))

    db_row = SbfsemReconJob(
        job_id=job_id,
        stack_id=stack_id,
        job_type=_job_type_from_kwargs(kwargs, preview=preview_mode),
        mask_version_id=_mask_version_from_kwargs_and_result(kwargs, {}),
        parent_job_id=kwargs.get("parent_job_id"),
        params_json={
            **kwargs,
            "progressStage": "read_slices",
            "progressMessage": "Preparing reconstruction",
        },
        status="running",
        progress=0,
        created_by=user_id,
    )
    db.add(db_row)
    db.commit()

    from tasks.sbfsem_recon_tasks import run_reconstruction_task

    async_result = run_reconstruction_task.delay(
        job_id,
        stack_id,
        preview_mode,
        kwargs,
    )
    stored_params = dict(db_row.params_json or {})
    stored_params["celeryTaskId"] = async_result.id
    db_row.params_json = stored_params
    db.commit()

    job["celeryTaskId"] = async_result.id
    job["stageKey"] = "read_slices"
    job["jobType"] = db_row.job_type
    return job


def cancel_reconstruction_job(
    db: Session,
    user: dict,
    stack_id: str,
    job_id: str,
) -> dict:
    """
    Cancel a running 3D reconstruction job.

    Args:
        db: database session
        user: current user
        stack_id: stack ID
        job_id: job ID

    Returns:
        dict: job status after cancellation
    """
    assert_stack_access(db, user, stack_id, write=True)
    row = (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.job_id == job_id,
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type.in_(("preview_reconstruction", "formal_reconstruction")),
        )
        .first()
    )
    if not row:
        raise ValueError("Job not found")
    if row.status in ("completed", "failed", "canceled"):
        return _job_from_db_row(row)

    preview_mode = row.job_type == "preview_reconstruction"
    celery_task_id = (row.params_json or {}).get("celeryTaskId")
    if celery_task_id:
        try:
            from celery.result import AsyncResult
            AsyncResult(celery_task_id).revoke(terminate=True)
        except Exception:
            pass

    stored = dict(row.params_json or {})
    stored["progressStage"] = "canceled"
    stored["progressMessage"] = "3D reconstruction cancelled"
    row.params_json = stored
    row.status = "canceled"
    row.error_message = "Cancelled by user"
    row.completed_at = datetime.utcnow()
    db.commit()

    from core.sbfsem.sbfsem_job_cleanup_util import cleanup_canceled_reconstruction_job
    with stack_segmentation_context(stack_id):
        cleanup_canceled_reconstruction_job(
            stack_id,
            row.params_json,
            preview_mode=preview_mode,
        )

    payload = _job_from_db_row(row)
    with RECONSTRUCTION_JOBS_LOCK:
        RECONSTRUCTION_JOBS[job_id] = payload
    return payload


def get_reconstruction_job(db: Session, stack_id: str, job_id: str) -> Optional[dict]:
    """Query the status of an asynchronous reconstruction job; recover from the database across workers."""
    row = (
        db.query(SbfsemReconJob)
        .filter(SbfsemReconJob.job_id == job_id, SbfsemReconJob.stack_id == stack_id)
        .first()
    )
    if row:
        payload = _job_from_db_row(row)
        with RECONSTRUCTION_JOBS_LOCK:
            RECONSTRUCTION_JOBS[job_id] = payload
        return payload
    with RECONSTRUCTION_JOBS_LOCK:
        return RECONSTRUCTION_JOBS.get(job_id)
