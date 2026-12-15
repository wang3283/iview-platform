"""SBFSEM recon routes (split from routers/sbfsem.py)."""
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

# ============ 3D reconstruction ============


@router.get("/stacks/{stack_id}/reconstruction/spacing")
def get_reconstruction_spacing(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the physical voxel size of the masks"""
    try:
        return sbfsem_recon_service.get_spacing(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


def _update_reconstruction_roi(stack_id: str, payload: ReconstructionRoiUpdateModel, db: Session, user):
    """Save or clear the 3D reconstruction ROI (shared by GET/PUT/POST)"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        meta = seg_util.build_segmentation_summary()
        image_width = int(meta.get("imageWidth") or meta.get("maskWidth") or 0)
        image_height = int(meta.get("imageHeight") or meta.get("maskHeight") or 0)
        slice_count = int(meta.get("sliceCount") or 0)
        roi_dict = None
        if payload.roi is not None:
            try:
                normalized = seg_util._normalize_reconstruction_roi(
                    payload.roi.model_dump(by_alias=True, exclude_none=True)
                )
            except ValueError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error
            if not normalized:
                raise HTTPException(status_code=400, detail="Invalid ROI")
            roi_dict = normalized
            if image_width and image_height:
                if normalized["x"] >= image_width or normalized["y"] >= image_height:
                    raise HTTPException(status_code=400, detail="ROI exceeds the image bounds")
                if normalized["x"] + normalized["width"] > image_width:
                    raise HTTPException(status_code=400, detail="ROI width exceeds the image bounds")
                if normalized["y"] + normalized["height"] > image_height:
                    raise HTTPException(status_code=400, detail="ROI height exceeds the image bounds")
            if slice_count > 0:
                z_min = normalized.get("zMin")
                z_max = normalized.get("zMax")
                if z_min is not None and int(z_min) >= slice_count:
                    raise HTTPException(status_code=400, detail="zMin exceeds the slice range")
                if z_max is not None and int(z_max) >= slice_count:
                    raise HTTPException(status_code=400, detail="zMax exceeds the slice range")
        try:
            seg_util.set_reconstruction_roi(roi_dict)
            return {"roi": seg_util.get_reconstruction_roi()}
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/reconstruction/roi")
def get_reconstruction_roi_endpoint(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Read the saved 3D reconstruction ROI of the stack"""
    try:
        return sbfsem_recon_service.get_reconstruction_roi(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.put("/stacks/{stack_id}/reconstruction/roi")
def update_reconstruction_roi(
    stack_id: str,
    payload: ReconstructionRoiUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save or clear the 3D reconstruction ROI"""
    try:
        return _update_reconstruction_roi(stack_id, payload, db, user)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/reconstruction/roi")
def update_reconstruction_roi_post(
    stack_id: str,
    payload: ReconstructionRoiUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save or clear the 3D reconstruction ROI (POST for gateway compatibility)"""
    try:
        return _update_reconstruction_roi(stack_id, payload, db, user)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/reconstruction/jobs")
def get_reconstruction_jobs(
    stack_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    keyword: Optional[str] = Query(default=None, description="Search task name or label name"),
    label_id: Optional[int] = Query(default=None, ge=1, le=255, description="Filter by label ID"),
    include_preview: bool = Query(default=False, description="Whether to include the preview directory"),
    sort_by: str = Query(
        default="created_at",
        description="Sort field: created_at|volume_um3|slice_count|label_name|job_name",
    ),
    sort_order: str = Query(default="desc", description="asc or desc"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """List 3D reconstruction history (paging, filtering, sorting)"""
    try:
        return sbfsem_recon_service.list_jobs(
            db,
            user,
            stack_id,
            page=page,
            page_size=page_size,
            keyword=keyword,
            label_id=label_id,
            include_preview=include_preview,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    except BizError as error:
        _raise_biz(error)


@router.delete("/stacks/{stack_id}/reconstruction/jobs")
def delete_reconstruction_jobs(
    stack_id: str,
    request: ReconstructionDeleteJobsModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Batch delete 3D reconstruction history task directories (legacy DELETE + body compatibility)"""
    try:
        return sbfsem_recon_service.delete_jobs(db, user, stack_id, request.job_names)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/reconstruction/jobs/batch-delete")
def batch_delete_reconstruction_jobs(
    stack_id: str,
    request: ReconstructionDeleteJobsModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Batch delete 3D reconstruction history task directories (POST recommended)"""
    try:
        return sbfsem_recon_service.delete_jobs(db, user, stack_id, request.job_names)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/reconstruction/purge-3d")
def purge_stack_3d_results(
    stack_id: str,
    payload: dict = None,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """
    Fully clear 3D results: delete all surface meshes/_preview tasks and restore the volume.
    Unlike "restore original volume", which only rebuilds the volume data, the page would still auto-load the old meshes.
    """
    try:
        return sbfsem_recon_service.purge_stack_3d_results(db, user, stack_id, payload or {})
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/export")
def export_reconstruction_jobs(
    stack_id: str,
    request: ReconstructionDeleteJobsModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Batch export 3D reconstruction history tasks as a ZIP"""
    try:
        zip_path, filename = sbfsem_recon_service.export_jobs_zip(
            db, user, stack_id, request.job_names
        )
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=filename,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/{job_name}/export")
def export_reconstruction_job(
    stack_id: str,
    job_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Export a single 3D reconstruction task as a ZIP (including the _preview directory)"""
    try:
        zip_path, filename = sbfsem_recon_service.export_job_zip(
            db, user, stack_id, job_name
        )
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=filename,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/{job_name}/export-labels")
def export_reconstruction_job_labels(
    stack_id: str,
    job_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Backfill label.tif and labels.ome.zarr for an existing reconstruction task"""
    try:
        return sbfsem_recon_service.export_job_label_volumes(
            db, user, stack_id, job_name
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/{job_name}/export-external")
def export_reconstruction_job_external(
    stack_id: str,
    job_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Export a ZIP data package compatible with Fiji/ImageJ, Blender and Imaris"""
    try:
        zip_path, filename = sbfsem_recon_service.export_job_external_tools(
            db, user, stack_id, job_name
        )
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=filename,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/{job_name}/export-napari")
def export_reconstruction_job_napari(
    stack_id: str,
    job_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Export a napari data package ZIP (including open_in_napari.py and the label data)"""
    try:
        zip_path, filename = sbfsem_recon_service.export_job_napari_package(
            db, user, stack_id, job_name
        )
        return FileResponse(
            zip_path,
            media_type="application/zip",
            filename=filename,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs/compare")
def compare_reconstruction_jobs(
    stack_id: str,
    request: ReconstructionDeleteJobsModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Compare two 3D reconstruction history records"""
    try:
        return sbfsem_recon_service.compare_jobs(db, user, stack_id, request.job_names)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/reconstruction/jobs/{job_id}")
def get_reconstruction_job(
    stack_id: str,
    job_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the status of an asynchronous 3D reconstruction task"""
    try:
        assert_stack_access(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    job = sbfsem_recon_service.get_reconstruction_job(db, stack_id, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="3D reconstruction task does not exist")
    if job.get("stackId") and job.get("stackId") != stack_id:
        raise HTTPException(status_code=404, detail="3D reconstruction task does not exist")
    return job


@router.post("/stacks/{stack_id}/reconstruction/jobs/{job_id}/cancel")
def cancel_reconstruction_job(
    stack_id: str,
    job_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Cancel a 3D reconstruction task"""
    try:
        return sbfsem_recon_service.cancel_reconstruction_job(
            db, user, stack_id, job_id
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/reconstruction/jobs/{job_name}/manifest")
def get_reconstruction_job_manifest_endpoint(
    stack_id: str,
    job_name: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Read the manifest.json of the given reconstruction history task"""
    try:
        return sbfsem_recon_service.get_job_manifest(db, user, stack_id, job_name)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        if str(job_name or "").strip() == "_preview":
            return {
                "stackId": stack_id,
                "jobName": "_preview",
                "preview": True,
                "available": False,
                "meshes": [],
                "files": {},
            }
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/layer-stack")
def get_reconstruction_layer_stack(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the slice list and voxel spacing needed for the stacked animation preview"""
    try:
        return sbfsem_recon_service.get_layer_stack(db, user, stack_id, **_recon_meta_kwargs(request))
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/analyze-components")
def analyze_components(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Analyze the number and volume distribution of 3D connected components of the selected labels"""
    try:
        return sbfsem_recon_service.analyze_components(
            db, user, stack_id, **_recon_meta_kwargs(request)
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/save-preview")
def save_preview_reconstruction(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save the current preview result as a formal reconstruction task without rebuilding"""
    try:
        kwargs = _recon_kwargs(request)
        kwargs.pop("preview", None)
        return sbfsem_recon_service.save_preview_reconstruction(
            db,
            user,
            stack_id,
            _current_user_id(user),
            generate_mesh=kwargs.get("generate_mesh"),
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/preview")
def preview_reconstruction(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Quickly preview the 3D reconstruction result"""
    try:
        kwargs = _recon_kwargs(request)
        kwargs.pop("preview", None)
        return sbfsem_recon_service.preview_reconstruction(db, user, stack_id, **kwargs)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/jobs")
def start_reconstruction_job(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Start an asynchronous 3D reconstruction task"""
    try:
        kwargs = _recon_kwargs(request)
        return sbfsem_recon_service.start_reconstruction_job(
            db,
            user,
            stack_id,
            _current_user_id(user),
            **kwargs,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/reconstruction/build")
def build_reconstruction(
    stack_id: str,
    request: ReconstructionBuildModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Generate PLY/STL meshes and NPZ volume data from multi-slice annotations"""
    try:
        kwargs = _recon_kwargs(request)
        kwargs.pop("preview", None)
        return sbfsem_recon_service.build_reconstruction(
            db,
            user,
            stack_id,
            _current_user_id(user),
            **kwargs,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error



@router.get("/stacks/{stack_id}/reconstruction/volume-brick")
def get_volume_brick(
    stack_id: str,
    preview: bool = True,
    force_rebuild: bool = Query(default=False, description="Ignore the disk cache and force a brick rebuild"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Block-face volume brick metadata (the raw volume is served from a media URL)"""
    try:
        return sbfsem_recon_service.get_volume_brick(
            db,
            user,
            stack_id,
            preview=preview,
            force_rebuild=force_rebuild,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error
