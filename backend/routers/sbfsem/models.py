"""SBFSEM API Pydantic models (split from routers/sbfsem.py)."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator

class Sam2PointModel(BaseModel):
    """SAM2 prompt point model"""

    x: int = Field(..., ge=0, description="Full-image X coordinate")
    y: int = Field(..., ge=0, description="Full-image Y coordinate")
    label: int = Field(default=1, ge=0, le=1, description="1 foreground, 0 background")


class Sam2RequestModel(BaseModel):
    """SAM2 segmentation request model"""

    points: List[Sam2PointModel] = Field(default_factory=list, description="List of point prompts")
    prompt_type: Literal["point", "box", "mask"] = Field(
        default="point",
        description="Prompt type: point / box / scribbled coarse region",
    )
    box: Optional[List[int]] = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="Full-image box [x1, y1, x2, y2]",
    )
    rough_mask_png: Optional[str] = Field(
        default=None,
        description="Coarse-region mask PNG Base64 (scribble / circle, etc.)",
    )
    aligned: bool = False
    merge: Literal["union", "replace"] = "union"
    label_id: Optional[int] = Field(default=None, ge=1, le=255, description="Annotation type ID")
    allow_existing_replace: bool = Field(
        default=True,
        description="Whether to overwrite existing annotations of the same type",
    )


class Sam3ExemplarShapeModel(BaseModel):
    """SAM3 exemplar shape"""

    shape_type: str = Field(default="rectangle", description="rectangle or polygon")
    points: List[List[float]] = Field(..., min_length=2, description="Two rectangle points or polygon vertices")


class Sam3RoiModel(BaseModel):
    """Workspace ROI shared by the whole SAM3 stack"""

    shape_type: str = Field(
        default="rectangle",
        description="Workspace shape: rectangle | ellipse | polygon",
    )
    x: int = Field(..., ge=0, description="Top-left X of the bounding rectangle")
    y: int = Field(..., ge=0, description="Top-left Y of the bounding rectangle")
    width: int = Field(..., ge=1, description="Bounding rectangle width")
    height: int = Field(..., ge=1, description="Bounding rectangle height")
    points: Optional[List[List[float]]] = Field(
        default=None,
        description="polygon vertices [[x,y], ...]; may be omitted for rectangle / ellipse",
    )


class Sam3RoiUpdateModel(BaseModel):
    """Update the SAM3 workspace"""

    roi: Optional[Sam3RoiModel] = Field(default=None, description="null clears the workspace")


class Sam3ExemplarRequestModel(BaseModel):
    """SAM3 exemplar-based expansion request for the same class"""

    exemplar_shapes: List[Sam3ExemplarShapeModel] = Field(
        ...,
        min_length=1,
        max_length=5,
        description="1-5 exemplar boxes (full-image pixel coordinates)",
    )
    roi: Optional[Sam3RoiModel] = Field(
        default=None,
        description="SAM3 workspace; if omitted, the ROI saved in meta.json is used",
    )
    aligned: bool = False
    merge: Literal["union", "replace"] = "union"
    label_id: Optional[int] = Field(default=None, ge=1, le=255, description="Annotation type ID")
    conf_threshold: float = Field(default=0.25, ge=0.05, le=0.95, description="SAM3 confidence")


class SegmentLabelCreateModel(BaseModel):
    """New annotation type request"""

    name: str = Field(..., min_length=1, max_length=80, description="Structure / type name")


class SegmentLabelActiveModel(BaseModel):
    """Switch the current annotation type"""

    label_id: int = Field(..., ge=1, le=255, description="Annotation type ID")


class SegmentLabelUpdateModel(BaseModel):
    """Modify an annotation type"""

    name: Optional[str] = Field(default=None, min_length=1, max_length=80, description="Structure / type name")
    color: Optional[str] = Field(default=None, max_length=32, description="Display color")
    display_mode: Optional[str] = Field(
        default=None,
        description="Display style: contour / fill / both (fill + contour)",
    )


class SegmentMaskObjectPolygonModel(BaseModel):
    """Write a contour object into the mask (rasterized and merged; like the brush, only blank pixels are filled)"""

    label_id: int = Field(..., ge=1, le=255, description="Annotation type ID")
    polygon: List[List[float]] = Field(..., min_length=3, description="Polygon vertices [[x,y],...]")
    coord_width: int = Field(..., ge=1, description="Polygon coordinate system width (usually the mask width)")
    coord_height: int = Field(..., ge=1, description="Polygon coordinate system height (usually the mask height)")


class SegmentMaskObjectRelabelModel(BaseModel):
    """Change the annotation type of a mask connected-component object"""

    label_id: int = Field(..., ge=1, le=255, description="Current annotation type ID")
    component_id: int = Field(..., ge=1, description="Connected component number")
    new_label_id: int = Field(..., ge=1, le=255, description="New annotation type ID")


class SegmentMaskObjectDeleteItemModel(BaseModel):
    """Batch delete mask object entries (either component_id or canvas coordinates x,y)"""

    label_id: int = Field(..., ge=1, le=255)
    component_id: Optional[int] = Field(default=None, ge=1)
    x: Optional[int] = Field(default=None, ge=0)
    y: Optional[int] = Field(default=None, ge=0)

    @model_validator(mode="after")
    def require_delete_target(self):
        if self.component_id:
            return self
        if self.x is not None and self.y is not None:
            return self
        raise ValueError("Provide component_id or x,y coordinates")


class SegmentMaskObjectBatchDeleteModel(BaseModel):
    """Batch delete mask connected components"""

    items: List[SegmentMaskObjectDeleteItemModel] = Field(..., min_length=1)


class ReconstructionRoiModel(BaseModel):
    """3D reconstruction ROI (image pixel coordinates + slice indices)"""

    shape_type: str = Field(default="rectangle", alias="shapeType", description="ROI shape: rectangle | ellipse | polygon")
    x: int = Field(..., ge=0, description="Top-left X (pixels)")
    y: int = Field(..., ge=0, description="Top-left Y (pixels)")
    width: int = Field(..., ge=1, description="Width (pixels)")
    height: int = Field(..., ge=1, description="Height (pixels)")
    points: Optional[List[List[float]]] = Field(default=None, description="polygon vertices [[x,y], ...]")
    z_min: Optional[int] = Field(default=None, ge=0, alias="zMin", description="Minimum slice index (0-based)")
    z_max: Optional[int] = Field(default=None, ge=0, alias="zMax", description="Maximum slice index (0-based)")

    model_config = {"populate_by_name": True}


class ReconstructionRoiUpdateModel(BaseModel):
    """Update the 3D reconstruction ROI"""

    roi: Optional[ReconstructionRoiModel] = Field(default=None, description="null clears the ROI")


class ReconstructionBuildModel(BaseModel):
    """3D reconstruction request"""

    label_id: Optional[int] = Field(default=None, ge=1, le=255, description="Single annotation type ID (legacy compatibility)")
    label_ids: Optional[List[int]] = Field(default=None, description="List of annotation type IDs to reconstruct")
    slice_indices: Optional[List[int]] = Field(default=None, description="Slice indices to reconstruct")
    roi: Optional[ReconstructionRoiModel] = Field(
        default=None,
        description="Reconstruction ROI; if omitted, the ROI saved in meta is used",
    )
    crop_to_foreground: bool = Field(default=True, description="Whether to crop to the foreground bounding box")
    crop_padding: int = Field(default=16, ge=0, le=128, description="Crop padding (voxels)")
    component_min_fraction: float = Field(
        default=0.0,
        ge=0,
        le=1,
        description="Component retention threshold as a fraction of the largest component volume (0 = no filtering)",
    )
    component_keep_count: Optional[int] = Field(
        default=None,
        ge=0,
        le=999,
        description="Keep the N largest components by volume; takes precedence over component_min_fraction when set",
    )
    solidify_volume: bool = Field(default=True, description="Whether to fill internal holes of annotations slice by slice")
    bridge_z_gaps: bool = Field(default=True, description="Whether to bridge breaks between adjacent slices along Z")
    component_min_slices: int = Field(
        default=3,
        ge=0,
        le=999,
        description="Minimum number of Z slices a component spans; 0 or 1 means no filtering",
    )
    mesh_engine: Literal["skimage", "surface_nets"] = Field(
        default="surface_nets",
        description="Mesh generation engine: surface_nets suits label volumes better; skimage is the legacy marching cubes",
    )
    generate_mesh: bool = Field(default=True, description="Whether to generate and export PLY/STL meshes")
    largest_component_only: Optional[bool] = Field(
        default=None,
        description="Legacy compatibility; component_keep_count takes precedence",
    )
    preview: bool = Field(default=False, description="Whether this is preview mode (written to a temporary directory)")
    mask_version_id: Optional[str] = Field(
        default=None,
        description="ID of the mask version snapshot to use; if omitted, the live or active version is used",
    )


class MaskVersionCreateModel(BaseModel):
    """Create a mask version snapshot"""

    name: str = Field(..., min_length=1, max_length=120, description="Version name")
    note: Optional[str] = Field(default="", max_length=500, description="Note")


class ReconstructionDeleteJobsModel(BaseModel):
    """Batch delete 3D reconstruction history jobs"""

    job_names: List[str] = Field(default_factory=list, description="List of job directory names")


class StackMetadataUpdateModel(BaseModel):
    """Update physical calibration metadata of the stack"""

    pixel_um: Optional[float] = Field(default=None, ge=0, description="XY voxel size / pixel size (um/px)")
    slice_z_um: Optional[float] = Field(default=None, ge=0, description="Z voxel size / slice spacing (um/slice)")
    z_extent_um: Optional[float] = Field(default=None, ge=0, description="Total physical Z thickness (um)")
    calibration_slice_count: Optional[int] = Field(
        default=None, ge=0, description="Number of slices used for physical calibration (may differ from the number uploaded)"
    )
    auto_z_from_extent: bool = Field(default=True, description="Derive slice spacing automatically from the total Z thickness and calibration slice count")


class StackScaleCalibrationModel(BaseModel):
    """Two-point scale bar calibration request for the stack"""

    scale_bar_pixel_length: float = Field(..., gt=0, description="Scale bar segment length in pixels (display preview coordinates)")
    scale_bar_real_length: float = Field(..., gt=0, description="Actual scale bar length value")
    scale_bar_unit: str = Field(default="μm", description="Unit nm/μm/mm")
    display_preview_width: Optional[int] = Field(
        default=None, gt=0, description="Front-end preview naturalWidth, used to convert preview to reference original image"
    )
    display_preview_height: Optional[int] = Field(
        default=None, gt=0, description="Front-end preview naturalHeight"
    )

