from sqlalchemy import (BigInteger, Column, DateTime, Double, Integer, JSON,
                        String, Text, UniqueConstraint, Index)
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class SbfsemStack(Base):
    """SBFSEM slice stack registry - stack_id defaults to project_id (one stack per project)"""
    __tablename__ = "sbfsem_stack"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stack_id = Column(String(48), unique=True, nullable=False, comment="Stack business ID, defaults to project_id")
    name = Column(String(255), comment="Stack name")
    project_id = Column(String(40), index=True, comment="Owning project")
    research_group_id = Column(String(40), index=True, comment="Owning research group")
    slice_count = Column(Integer, nullable=False, default=0, comment="Number of slices")
    representative_image_id = Column(String(40), comment="Representative slice image_id")
    pixel_um = Column(Double, comment="Physical size per pixel in μm (XY)")
    slice_z_um = Column(Double, comment="Slice spacing in μm (Z)")
    z_extent_um = Column(Double, comment="Total physical Z thickness in μm (used to compute slice spacing)")
    calibration_slice_count = Column(Integer, comment="Number of slices used for physical calibration (may differ from the uploaded count)")
    scale_image_path = Column(String(500), comment="Scale bar reference image path relative to data/")
    scale_bar_pixel_length = Column(Double, comment="Pixel length of the two-point calibration on the scale bar reference image")
    scale_bar_real_length = Column(Double, comment="Real length value of the scale bar")
    scale_bar_unit = Column(String(16), default="μm", comment="Scale bar unit nm/μm/mm")
    calibration_method = Column(String(32), comment="XY calibration method endpoint/manual/preset/default")
    calibration_user = Column(String(40), comment="XY calibration operator (taken as slice image_scale.calibration_user)")
    alignment_json = Column(Text, comment="Alignment result JSON")
    created_by = Column(String(40), comment="Creator")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class SbfsemLabel(Base):
    """SBFSEM stack label type - mask pixel value = label ID"""
    __tablename__ = "sbfsem_label"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stack_id = Column(String(48), nullable=False, index=True, comment="Owning stack ID")
    label_id = Column(Integer, nullable=False, comment="Label index within the stack (= mask pixel value)")
    name = Column(String(120), nullable=False, comment="Label name")
    color = Column(String(16), comment="Display color #RRGGBB")
    display_mode = Column(String(16), default="both", comment="contour/fill/both")
    sort_order = Column(Integer, nullable=False, default=0, comment="Sort order")
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("stack_id", "label_id", name="uk_sbfsem_label"),
    )


class SbfsemSliceMask(Base):
    """SBFSEM slice mask registry - mask PNGs follow the iView masks/ convention"""
    __tablename__ = "sbfsem_slice_mask"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stack_id = Column(String(48), nullable=False, comment="Owning stack ID")
    image_id = Column(String(40), nullable=False, index=True, comment="Slice image_id")
    slice_index = Column(Integer, nullable=False, comment="Slice index within the stack")
    mask_path = Column(String(500), comment="Mask PNG path relative to data/")
    coverage_percent = Column(Double, comment="Foreground coverage %")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        UniqueConstraint("stack_id", "slice_index", name="uk_sbfsem_slice_mask"),
    )


class SbfsemReconJob(Base):
    """SBFSEM 3D reconstruction job"""
    __tablename__ = "sbfsem_recon_job"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    job_id = Column(String(64), unique=True, nullable=False, comment="Reconstruction job business ID")
    stack_id = Column(String(48), nullable=False, index=True, comment="Owning stack ID")
    job_type = Column(
        String(32),
        nullable=False,
        default="formal_reconstruction",
        comment="formal_reconstruction/preview_reconstruction, etc.",
    )
    mask_version_id = Column(String(64), comment="Linked mask version snapshot ID")
    parent_job_id = Column(String(64), comment="Parent reconstruction job ID (traces derived/re-run jobs)")
    params_json = Column(JSON, comment="Reconstruction parameters")
    status = Column(String(20), nullable=False, default="pending",
                    comment="pending/running/completed/failed")
    progress = Column(Integer, nullable=False, default=0, comment="Progress percent")
    manifest_path = Column(String(500), comment="Result manifest path relative to data/")
    error_message = Column(Text, comment="Failure message")
    created_by = Column(String(40), comment="Creator")
    created_at = Column(DateTime, server_default=func.now())
    completed_at = Column(DateTime, comment="Completion time")
