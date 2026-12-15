"""SBFSEM router helpers (split from routers/sbfsem.py)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from routers.sbfsem.models import (
    ReconstructionBuildModel,
    ReconstructionRoiModel,
)
from utils.errors import BizError
from utils.jwt_util import current_user


# ============ Helper functions ============


def _raise_biz(error: BizError) -> None:
    """Convert a BizError to HTTPException"""
    raise HTTPException(status_code=error.http_status or 400, detail=error.message)


def _validate_preview_params(low: float, high: float, mode: str) -> None:
    """
    Validate the common preview parameters.

    Args:
        low (float): low percentile of the contrast stretch
        high (float): high percentile of the contrast stretch
        mode (str): enhancement mode
    """
    if high <= low:
        raise HTTPException(status_code=400, detail="High percentile must be greater than low percentile")
    if mode not in {"linear", "local"}:
        raise HTTPException(status_code=400, detail="Enhancement mode not supported")


def _validate_alignment_method(method: str) -> None:
    """
    Validate the alignment strategy parameter.

    Args:
        method (str): alignment strategy
    """
    allowed = {"smart", "reference-gradient", "pairwise-gradient", "pairwise"}
    if method not in allowed:
        raise HTTPException(status_code=400, detail="Alignment strategy not supported")


def _resolve_alignment_roi(
    x: Optional[int],
    y: Optional[int],
    width: Optional[int],
    height: Optional[int],
) -> Optional[dict]:
    """Parse the alignment ROI from query parameters"""
    if None in {x, y, width, height}:
        return None
    return {"x": x, "y": y, "width": width, "height": height}


def _resolve_component_params(request: ReconstructionBuildModel):
    """
    Parse the connected-component filter parameters, staying compatible with the legacy boolean field.

    Args:
        request (ReconstructionBuildModel): request body

    Returns:
        tuple: (component_min_fraction, component_keep_count)
    """
    component_min_fraction = float(request.component_min_fraction)
    component_keep_count = request.component_keep_count
    if request.largest_component_only is not None:
        if request.largest_component_only:
            component_keep_count = 1
            component_min_fraction = 0.0
        else:
            component_keep_count = 0
            component_min_fraction = 0.0
    if component_keep_count is not None and int(component_keep_count) <= 0:
        component_keep_count = None
    return component_min_fraction, component_keep_count


def _reconstruction_roi_from_request(request: ReconstructionBuildModel) -> Optional[dict]:
    """Parse the reconstruction ROI dict from the request body"""
    if request.roi is None:
        return None
    return request.roi.model_dump(by_alias=True, exclude_none=True)


def _recon_meta_kwargs(request: ReconstructionBuildModel) -> dict:
    """Label and slice range only, for connected-component analysis and stacked preview"""
    kwargs = {
        "label_id": request.label_id,
        "label_ids": request.label_ids,
        "slice_indices": request.slice_indices,
        "mask_version_id": request.mask_version_id,
    }
    roi_dict = _reconstruction_roi_from_request(request)
    if roi_dict is not None:
        kwargs["roi"] = roi_dict
    return kwargs


def _recon_kwargs(request: ReconstructionBuildModel) -> dict:
    """Extract the reconstruction parameter dict from the request body"""
    component_min_fraction, component_keep_count = _resolve_component_params(request)
    kwargs = {
        "label_id": request.label_id,
        "label_ids": request.label_ids,
        "slice_indices": request.slice_indices,
        "crop_to_foreground": request.crop_to_foreground,
        "crop_padding": request.crop_padding,
        "component_min_fraction": component_min_fraction,
        "component_keep_count": component_keep_count,
        "component_min_slices": int(request.component_min_slices or 0),
        "solidify_volume": request.solidify_volume,
        "bridge_z_gaps": request.bridge_z_gaps,
        "mesh_engine": request.mesh_engine,
        "generate_mesh": request.generate_mesh,
        "preview": request.preview,
        "mask_version_id": request.mask_version_id,
    }
    for field in (
    ):
        value = getattr(request, field, None)
        if value is not None:
            kwargs[field] = value
    roi_dict = _reconstruction_roi_from_request(request)
    if roi_dict is not None:
        kwargs["roi"] = roi_dict
    return kwargs


def _current_user_id(user) -> str:
    """Extract the current user ID"""
    return user.get("user_id") if isinstance(user, dict) else "unknown"

# Star-import consumers rely on __all__ listing public names and _-prefixed helpers, otherwise NameError
__all__ = [
    "HTTPException",
    "ReconstructionBuildModel",
    "ReconstructionRoiModel",
    "BizError",
    "current_user",
    "_raise_biz",
    "_validate_preview_params",
    "_validate_alignment_method",
    "_resolve_alignment_roi",
    "_resolve_component_params",
    "_reconstruction_roi_from_request",
    "_recon_meta_kwargs",
    "_recon_kwargs",
    "_current_user_id",
]
