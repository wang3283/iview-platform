"""SBFSEM segment routes (split from routers/sbfsem.py)."""
# Write endpoints also have POST aliases (.../update, .../delete) because some gateways only allow GET/POST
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

# ============ Segmentation annotation ============


@router.get("/stacks/{stack_id}/segmentation")
def get_segmentation(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the summary of the current segmentation session"""
    try:
        return sbfsem_segment_service.get_segmentation_summary(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/segmentation/status")
def get_segmentation_status(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Legacy front-end compatibility: get the summary of the current segmentation session"""
    return get_segmentation(stack_id, db, user)


@router.post("/stacks/{stack_id}/segmentation/init")
def initialize_segmentation(
    stack_id: str,
    slice_index: int = Query(default=0, ge=0, description="Slice index used to read the size"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Initialize the segmentation session with the full slice size"""
    try:
        return sbfsem_segment_service.init_segmentation(db, user, stack_id, slice_index)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/segmentation/labels")
def get_segment_labels(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the annotation type list and the active one"""
    try:
        assert_stack_access(db, user, stack_id)
        with stack_segmentation_context(stack_id):
            meta = seg_util.build_segmentation_summary()
            return {
                "labels": meta.get("labels") or seg_util.list_segment_labels(),
                "activeLabelId": meta.get("activeLabelId"),
            }
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/segmentation/labels")
def create_segment_label(
    stack_id: str,
    request: SegmentLabelCreateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Create an annotation type"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.add_segment_label,
            request.name,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.put("/stacks/{stack_id}/segmentation/labels/active")
def update_active_segment_label(
    stack_id: str,
    request: SegmentLabelActiveModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Set the current annotation type"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.set_active_segment_label,
            request.label_id,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/labels/active")
def update_active_segment_label_post(
    stack_id: str,
    request: SegmentLabelActiveModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """POST alias: some external gateways block HTTP PUT; use this endpoint to switch the current annotation type"""
    return update_active_segment_label(stack_id, request, db, user)


@router.put("/stacks/{stack_id}/segmentation/labels/{label_id}")
def update_segment_label_endpoint(
    stack_id: str,
    label_id: int,
    request: SegmentLabelUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Modify the name or color of an annotation type"""
    if request.name is None and request.color is None and request.display_mode is None:
        raise HTTPException(status_code=400, detail="Provide the name, color or display style to modify")
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.update_segment_label,
            label_id,
            name=request.name,
            color=request.color,
            display_mode=request.display_mode,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/labels/{label_id}/update")
def update_segment_label_post(
    stack_id: str,
    label_id: int,
    request: SegmentLabelUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """POST alias: some external gateways block HTTP PUT; use this endpoint to modify an annotation type"""
    return update_segment_label_endpoint(stack_id, label_id, request, db, user)


@router.post("/stacks/{stack_id}/segmentation/labels/{label_id}/delete")
@router.delete("/stacks/{stack_id}/segmentation/labels/{label_id}")
def delete_segment_label_endpoint(
    stack_id: str,
    label_id: int,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete an annotation type and clear its mask pixels on all layers"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.delete_segment_label,
            label_id,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask")
def get_slice_mask(
    stack_id: str,
    slice_index: int,
    aligned: bool = Query(default=False),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the mask PNG of a given slice"""
    try:
        assert_stack_access(db, user, stack_id)
        with stack_segmentation_context(stack_id):
            mask_path = seg_util.get_mask_path(slice_index)
            if not mask_path.exists():
                summary = seg_util.build_segmentation_summary()
                if not summary.get("initialized"):
                    raise HTTPException(status_code=400, detail="Segmentation session is not initialized")
                try:
                    content = seg_util.export_mask_png_bytes(slice_index, aligned)
                    return Response(content=content, media_type="image/png")
                except ValueError as error:
                    raise HTTPException(status_code=400, detail=str(error)) from error

            try:
                # Always export through export so the size matches meta.maskWidth/Height
                content = seg_util.export_mask_png_bytes(slice_index, aligned)
                return Response(content=content, media_type="image/png")
            except ValueError as error:
                raise HTTPException(status_code=400, detail=str(error)) from error
    except BizError as error:
        _raise_biz(error)


def _save_slice_mask_impl(
    db: Session,
    user,
    stack_id: str,
    slice_index: int,
    body: bytes,
    aligned: bool,
):
    """
    Shared implementation for saving the mask PNG of a given slice.

    Args:
        db: database session
        user: current user
        stack_id: stack ID
        slice_index: slice index
        body: PNG binary
        aligned: whether it comes from the aligned preview canvas
    """
    return sbfsem_segment_service.run_with_stack(
        db,
        user,
        stack_id,
        seg_util.save_mask_png,
        slice_index,
        body,
        aligned=aligned,
        sync_labels=True,
    )


@router.put("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask")
def save_slice_mask(
    stack_id: str,
    slice_index: int,
    body: bytes = Body(..., media_type="image/png"),
    aligned: bool = Query(default=False),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save the mask PNG of a given slice"""
    try:
        return _save_slice_mask_impl(db, user, stack_id, slice_index, body, aligned)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask/save")
def save_slice_mask_post(
    stack_id: str,
    slice_index: int,
    body: bytes = Body(..., media_type="image/png"),
    aligned: bool = Query(default=False),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save a mask PNG (POST alias, compatible with external gateways that block PUT)"""
    try:
        return _save_slice_mask_impl(db, user, stack_id, slice_index, body, aligned)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


def _clear_slice_mask(
    db: Session,
    user,
    stack_id: str,
    slice_index: int,
    label_id: Optional[int] = None,
):
    """
    Clear the mask of a given slice (all or a single annotation type).

    Args:
        db: database session
        user: current user
        stack_id: stack ID
        slice_index: slice index
        label_id: optional, clear only this annotation type
    """
    if label_id is None:
        fn = seg_util.clear_mask
        args = (slice_index,)
    else:
        fn = seg_util.clear_mask_label
        args = (slice_index, label_id)
    return sbfsem_segment_service.run_with_stack(
        db, user, stack_id, fn, *args, sync_labels=True
    )


@router.delete("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask")
def delete_slice_mask(
    stack_id: str,
    slice_index: int,
    label_id: Optional[int] = Query(default=None, ge=1, le=255, description="Clear only this annotation type"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete the mask of a given slice, or only one annotation type"""
    try:
        return _clear_slice_mask(db, user, stack_id, slice_index, label_id)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask/clear")
def clear_slice_mask_post(
    stack_id: str,
    slice_index: int,
    label_id: Optional[int] = Query(default=None, ge=1, le=255, description="Clear only this annotation type"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """POST alias: some external gateways block HTTP DELETE; use this endpoint to clear masks"""
    try:
        return _clear_slice_mask(db, user, stack_id, slice_index, label_id)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask/restore")
def restore_slice_mask_from_backup(
    stack_id: str,
    slice_index: int,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Restore the most recent mask of a given slice from the backups directory (recovery after accidental deletion)"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.restore_mask_from_latest_backup,
            slice_index,
            sync_labels=False,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/segmentation/slices/{slice_index}/overlay")
def get_slice_overlay(
    stack_id: str,
    slice_index: int,
    max_width: int = Query(default=1000, ge=256, le=2400),
    low: float = Query(default=0.5, ge=0, le=50),
    high: float = Query(default=99.5, ge=50, le=100),
    gamma: float = Query(default=0.95, ge=0.2, le=2.5),
    sharpen: float = Query(default=0.1, ge=0, le=2.5),
    mode: str = Query(default="local"),
    aligned: bool = Query(default=False),
    display_mode: str = Query(default="contour"),
    label_id: Optional[int] = Query(default=None, ge=1, le=255, description="Overlay only this label"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get a slice preview with the mask overlay"""
    _validate_preview_params(low, high, mode)
    if display_mode not in {"contour", "fill", "both"}:
        raise HTTPException(status_code=400, detail="Annotation display mode not supported")

    try:
        assert_stack_access(db, user, stack_id)
        stack_dir = get_slices_dir(stack_id)
        with stack_segmentation_context(stack_id):
            summary = seg_util.build_segmentation_summary()
            if not summary.get("initialized"):
                raise HTTPException(status_code=400, detail="Segmentation session is not initialized")
            image_bytes = seg_util.create_mask_overlay_preview(
                stack_dir,
                slice_index,
                {
                    "max_width": max_width,
                    "low": low,
                    "high": high,
                    "gamma": gamma,
                    "sharpen": sharpen,
                    "mode": mode,
                },
                aligned,
                display_mode=display_mode,
                label_id=label_id,
            )
        return Response(content=image_bytes, media_type="image/jpeg")
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask-stats")
def get_slice_mask_stats(
    stack_id: str,
    slice_index: int,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get mask coverage statistics of the current slice"""
    try:
        assert_stack_access(db, user, stack_id)
        with stack_segmentation_context(stack_id):
            return seg_util.get_mask_stats(slice_index)
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects")
def list_slice_mask_objects(
    stack_id: str,
    slice_index: int,
    coord_width: Optional[int] = Query(default=None, ge=1, le=20000),
    coord_height: Optional[int] = Query(default=None, ge=1, le=20000),
    max_objects_per_label: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Extract the object list from mask connected components (same structure as ordinary annotation objects, for the side panel)"""
    try:
        # Read-only endpoint: do not require write permission or commit (reviewer/public read-only accounts must see the object list)
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.list_slice_mask_objects,
            slice_index,
            coord_width=coord_width,
            coord_height=coord_height,
            max_objects_per_label=max_objects_per_label,
            sync_labels=False,
            write=False,
            commit=False,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects")
def add_slice_mask_object(
    stack_id: str,
    slice_index: int,
    payload: SegmentMaskObjectPolygonModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Rasterize a polygon outline into the mask (lightweight save, no need to upload a whole-layer PNG)"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.add_slice_mask_object_polygon,
            slice_index,
            payload.label_id,
            payload.polygon,
            payload.coord_width,
            payload.coord_height,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.delete("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects")
def delete_slice_mask_object(
    stack_id: str,
    slice_index: int,
    label_id: int = Query(..., ge=1, le=255, description="Annotation type ID"),
    component_id: int = Query(..., ge=1, description="Connected component number"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete a connected-component object on the mask"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.delete_slice_mask_object,
            slice_index,
            label_id,
            component_id,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects/delete")
def delete_slice_mask_object_post(
    stack_id: str,
    slice_index: int,
    label_id: int = Query(..., ge=1, le=255, description="Annotation type ID"),
    component_id: int = Query(..., ge=1, description="Connected component number"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete a mask object (POST alias, compatible with gateways that block DELETE)"""
    return delete_slice_mask_object(
        stack_id,
        slice_index,
        label_id,
        component_id,
        db,
        user,
    )


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects/batch-delete")
def batch_delete_slice_mask_objects(
    stack_id: str,
    slice_index: int,
    payload: SegmentMaskObjectBatchDeleteModel,
    aligned: bool = Query(default=False, description="Whether x,y are aligned preview canvas coordinates"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Delete mask connected-component objects in batch"""
    try:
        items = [item.model_dump() for item in payload.items]
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.delete_slice_mask_objects_batch,
            slice_index,
            items,
            aligned=aligned,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/objects/relabel")
def relabel_slice_mask_object(
    stack_id: str,
    slice_index: int,
    payload: SegmentMaskObjectRelabelModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Change the annotation type of a mask connected-component object"""
    try:
        return sbfsem_segment_service.run_with_stack(
            db,
            user,
            stack_id,
            seg_util.relabel_slice_mask_object,
            slice_index,
            payload.label_id,
            payload.component_id,
            payload.new_label_id,
            sync_labels=True,
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/segmentation/slices/{slice_index}/mask-preview")
def get_slice_mask_preview(
    stack_id: str,
    slice_index: int,
    max_width: int = Query(default=720, ge=128, le=1600),
    aligned: bool = Query(default=False),
    display_mode: str = Query(default="contour"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the whole-image comparison preview (original vs segmentation overlay)"""
    if display_mode not in {"contour", "fill", "both"}:
        raise HTTPException(status_code=400, detail="Annotation display mode not supported")

    try:
        assert_stack_access(db, user, stack_id)
        stack_dir = get_slices_dir(stack_id)
        with stack_segmentation_context(stack_id):
            image_bytes = seg_util.create_mask_only_preview(
                stack_dir,
                slice_index,
                max_width,
                aligned,
                display_mode=display_mode,
            )
        return Response(content=image_bytes, media_type="image/jpeg")
    except BizError as error:
        _raise_biz(error)


@router.get("/stacks/{stack_id}/segmentation/xal/status")
def get_xal_server_status(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the model service connection status"""
    try:
        assert_stack_access(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    from services import xal_server_client

    return xal_server_client.probe_status()


@router.get("/stacks/{stack_id}/segmentation/sam2/status")
def get_sam2_status_endpoint(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the availability status of SAM2 assisted segmentation"""
    try:
        assert_stack_access(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    return get_sam2_status()


@router.get("/stacks/{stack_id}/segmentation/sam3/status")
def get_sam3_status_endpoint(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Get the availability status of SAM3 exemplar-based expansion"""
    try:
        assert_stack_access(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    return get_sam3_status()


def _update_sam3_roi(stack_id: str, payload: Sam3RoiUpdateModel, db: Session, user):
    """Save or clear the SAM3 stack-wide workspace ROI (shared by PUT/POST)"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        meta = seg_util.build_segmentation_summary()
        image_width = int(meta.get("imageWidth") or 0)
        image_height = int(meta.get("imageHeight") or 0)
        roi_dict = None
        if payload.roi is not None:
            try:
                normalized = seg_util._normalize_sam3_roi(payload.roi.model_dump())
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
                for point in normalized.get("points") or []:
                    px = float(point[0])
                    py = float(point[1])
                    if px < 0 or py < 0 or px >= image_width or py >= image_height:
                        raise HTTPException(status_code=400, detail="Polygon vertices exceed the image bounds")
        try:
            return seg_util.set_sam3_roi(roi_dict)
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error


@router.put("/stacks/{stack_id}/segmentation/sam3-roi")
def update_sam3_roi(
    stack_id: str,
    payload: Sam3RoiUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Save or clear the SAM3 stack-wide workspace ROI"""
    try:
        return _update_sam3_roi(stack_id, payload, db, user)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/segmentation/sam3-roi")
def update_sam3_roi_post(
    stack_id: str,
    payload: Sam3RoiUpdateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """POST alias: some external gateways block HTTP PUT; use this endpoint to save the SAM3 workspace"""
    try:
        return _update_sam3_roi(stack_id, payload, db, user)
    except BizError as error:
        _raise_biz(error)


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/sam3-exemplar")
def apply_sam3_exemplar_segmentation(
    stack_id: str,
    slice_index: int,
    request: Sam3ExemplarRequestModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Expand to similar objects on the current slice using a SAM3 exemplar box"""
    status = get_sam3_status()
    if not status.get("available"):
        raise HTTPException(status_code=503, detail=status.get("reason", "SAM3 unavailable"))

    try:
        assert_stack_access(db, user, stack_id, write=True)
        stack_dir = get_slices_dir(stack_id)
        with stack_segmentation_context(stack_id):
            meta = seg_util.build_segmentation_summary()
            image_width = int(meta.get("imageWidth") or 0)
            image_height = int(meta.get("imageHeight") or 0)
            exemplar_shapes = []
            for shape in request.exemplar_shapes:
                points = [[float(p[0]), float(p[1])] for p in shape.points]
                if image_width and image_height:
                    for point in points:
                        if (
                            point[0] < 0
                            or point[1] < 0
                            or point[0] >= image_width
                            or point[1] >= image_height
                        ):
                            raise HTTPException(status_code=400, detail="Exemplar box exceeds the image bounds")
                exemplar_shapes.append({
                    "shape_type": shape.shape_type,
                    "points": points,
                })

            if request.label_id is None:
                raise HTTPException(status_code=400, detail="label_id of the annotation type to write must be specified")

            request_roi = request.roi.model_dump() if request.roi is not None else None
            result = seg_util.sam3_exemplar_segment_mask(
                stack_dir,
                slice_index,
                exemplar_shapes,
                request.aligned,
                request.merge,
                request.label_id,
                request.conf_threshold,
                roi=request_roi,
            )
            result["maskStats"] = seg_util.get_mask_stats(slice_index)
            return result
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/slices/{slice_index}/sam2")
def apply_sam2_segmentation(
    stack_id: str,
    slice_index: int,
    request: Sam2RequestModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Segment the whole current slice using SAM2 point prompts"""
    status = get_sam2_status()
    if not status.get("available"):
        raise HTTPException(status_code=503, detail=status.get("reason", "SAM2 unavailable"))

    if not request.points and not request.box and not request.rough_mask_png:
        raise HTTPException(
            status_code=400,
            detail="At least one of point prompts, a box or a coarse mask is required",
        )

    try:
        assert_stack_access(db, user, stack_id, write=True)
        stack_dir = get_slices_dir(stack_id)
        with stack_segmentation_context(stack_id):
            meta = seg_util.build_segmentation_summary()
            image_width = int(meta.get("imageWidth") or 0)
            image_height = int(meta.get("imageHeight") or 0)
            points = [point.model_dump() for point in request.points]
            if image_width and image_height:
                for point in points:
                    if point["x"] >= image_width or point["y"] >= image_height:
                        raise HTTPException(status_code=400, detail="Prompt point exceeds the image bounds")
                if request.box and len(request.box) >= 4:
                    x1, y1, x2, y2 = request.box
                    if max(x1, x2) > image_width or max(y1, y2) > image_height:
                        raise HTTPException(status_code=400, detail="Box exceeds the image bounds")

            result = seg_util.sam2_segment_mask(
                stack_dir,
                slice_index,
                points,
                request.aligned,
                request.merge,
                request.label_id,
                prompt_type=request.prompt_type,
                box=request.box,
                rough_mask_png=request.rough_mask_png,
                allow_existing_replace=request.allow_existing_replace,
            )
            result["maskStats"] = seg_util.get_mask_stats(slice_index)
            return result
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


# ============ Mask versions ============


@router.get("/stacks/{stack_id}/segmentation/versions")
def list_segmentation_mask_versions(
    stack_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """List mask version snapshots and the current live fingerprint"""
    try:
        return sbfsem_segment_service.list_mask_versions(db, user, stack_id)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/versions")
def create_segmentation_mask_version(
    stack_id: str,
    request: MaskVersionCreateModel,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Create a mask version snapshot (does not overwrite live masks/)"""
    try:
        return sbfsem_segment_service.create_mask_version_snapshot(
            db, user, stack_id, request.name, request.note or ""
        )
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/stacks/{stack_id}/segmentation/versions/{version_id}")
def get_segmentation_mask_version(
    stack_id: str,
    version_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Read the details of a single mask version"""
    try:
        return sbfsem_segment_service.get_mask_version(db, user, stack_id, version_id)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/stacks/{stack_id}/segmentation/versions/{version_id}/activate")
def activate_segmentation_mask_version(
    stack_id: str,
    version_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
):
    """Restore a snapshot as the live masks (automatically backed up first)"""
    try:
        return sbfsem_segment_service.activate_mask_version(db, user, stack_id, version_id)
    except BizError as error:
        _raise_biz(error)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
