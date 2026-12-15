from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class Image(Base):
    """Image main table - image_id is the reference key for all downstream modules"""
    __tablename__ = "image"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    image_id = Column(String(40), unique=True, nullable=False, comment="Business unique ID")
    image_name = Column(String(255), nullable=False, comment="Original file name")
    file_path = Column(String(500), nullable=False, comment="Path of the raw version")
    thumbnail_path = Column(String(500), comment="Thumbnail path")
    width = Column(Integer)
    height = Column(Integer)
    file_md5 = Column(String(64), index=True, comment="File MD5, used for deduplication")

    modality = Column(String(10), nullable=False, default="em",
                      comment="Imaging modality em/lm")
    channel_count = Column(Integer, comment="Number of fluorescence channels, filled for multi-channel LM")

    slice_index = Column(Integer, comment="Slice index within the SBFSEM stack")
    is_stack_representative = Column(Boolean, default=False,
                                     comment="Whether this is the stack representative slice (the image library shows one per stack)")
    slice_total = Column(Integer, comment="Total number of slices in the SBFSEM stack")

    microscope_code = Column(String(40), index=True, comment="Microscope type code")
    sample_type_code = Column(String(40), index=True, comment="Sample type code")
    species = Column(String(100), comment="Species / material name")
    tissue = Column(String(100), comment="Tissue / region")
    cell_level = Column(String(100), comment="Cell level (cell / organelle, etc.)")
    organ = Column(String(100), comment="Organ")
    treatment = Column(String(255), comment="Treatment condition")
    replicate_id = Column(String(80), index=True,
                          comment="Biological replicate ID (images of the same individual / sample within a group share the same value)")
    magnification = Column(Float, comment="Magnification")
    target_codes = Column(String(255), comment="Target structure codes, comma-separated")
    tags = Column(String(500), index=True, comment="Business tags, comma-separated")

    project_id = Column(String(40), index=True, comment="Owning project")
    research_group_id = Column(String(40), index=True, comment="Owning research group; empty means unassigned")
    operator = Column(String(100), comment="Operator")
    instrument_model = Column(String(100), comment="Instrument model")
    stain_method = Column(String(255))
    fixation_method = Column(String(255))
    remark = Column(Text)

    upload_user = Column(String(40), index=True)
    upload_time = Column(DateTime, server_default=func.now())
    upload_batch_id = Column(String(48), index=True, comment="Owning upload batch ID")
    captured_at = Column(DateTime, comment="Capture time")

    status = Column(String(30), default="archived", index=True,
                    comment="unorganized/archived/pending_label/annotated/qc_passed/used_in_training/ai_analyzed/report_generated")
    is_shared = Column(Boolean, default=False, comment="Whether shared externally")
    is_teaching = Column(Boolean, default=False, comment="Whether in the teaching library")
    teaching_exemplar = Column(Boolean, default=False, index=True,
                               comment="Whether recommended as a teaching case (high-quality representative image)")
    teaching_exemplar_by = Column(String(40), comment="Recommender of the teaching case")
    teaching_exemplar_at = Column(DateTime, comment="Time the teaching case was recommended")
    teaching_exemplar_reason = Column(String(500), comment="Reason for recommending the teaching case")
    training_used = Column(Boolean, default=False, comment="Whether already used for model training")
    ai_review_status = Column(String(20), default="none", index=True,
                              comment="Image review: none/pending/passed/rejected/needs_annotation")
    admin_partition = Column(String(80), index=True, comment="Administrator-defined partition")
    removed_at = Column(DateTime, index=True, comment="Archive (soft delete) time, NULL = normal")
    removed_by = Column(String(40), comment="User who archived it")

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("idx_image_filter", "microscope_code", "sample_type_code", "status"),
    )


class ImageVersion(Base):
    """Image version table (original / normalized copy / thumbnail / analysis copy)"""
    __tablename__ = "image_version"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    version_id = Column(String(40), unique=True, nullable=False)
    image_id = Column(String(40), index=True, nullable=False)
    version_type = Column(String(20), nullable=False,
                          comment="original/normalized/thumbnail/analysis_copy")
    file_path = Column(String(500), nullable=False)
    processing_method = Column(String(255), comment="Processing method description")
    file_size = Column(BigInteger)
    created_at = Column(DateTime, server_default=func.now())


class ImageScale(Base):
    """Image scale bar calibration table - the only source for quantitative analysis"""
    __tablename__ = "image_scale"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    image_id = Column(String(40), unique=True, nullable=False, index=True)
    scale_bar_pixel_length = Column(Float, comment="Scale bar segment length in pixels")
    scale_bar_real_length = Column(Float, comment="Actual scale bar length")
    scale_bar_unit = Column(String(8), comment="nm/μm/mm")
    pixel_size_um = Column(Float, comment="Actual size of 1 pixel in um")
    calibration_method = Column(String(20), comment="auto/manual")
    calibration_user = Column(String(40))
    scale_verified = Column(Boolean, default=False, comment="Whether the scale bar has been manually reviewed")
    scale_verified_by = Column(String(40), comment="Scale bar reviewer")
    scale_verified_at = Column(DateTime, comment="Scale bar review time")
    calibration_time = Column(DateTime, server_default=func.now())
    reading_source = Column(String(20), comment="Reading source ocr/preset/endpoint/manual/header/stack")
    ocr_raw_text = Column(String(500), comment="OCR raw text")
    detect_strategy = Column(String(40), comment="Strategy that matched in scale bar detection")
    bar_box = Column(JSON, comment="Scale bar line coordinates {x,y,w,h} or two points")
    header_pixel_size_um = Column(Float, comment="Pixel size recorded in the file header (um/px)")
    review_status = Column(String(20), comment="ok / needs_review")
    review_reason = Column(String(500), comment="Reason it needs checking")


class ImageQuality(Base):
    """Image quality control table"""
    __tablename__ = "image_quality"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    image_id = Column(String(40), unique=True, nullable=False, index=True)
    sharpness_score = Column(Float, comment="Sharpness (normalized Laplacian variance)")
    contrast_score = Column(Float)
    noise_score = Column(Float)
    brightness_score = Column(Float)
    has_scale_bar = Column(Boolean, default=False)
    scale_bar_detected = Column(Boolean, default=False)
    metadata_complete = Column(Boolean, default=False)
    duplicate_check = Column(Boolean, default=False, comment="Whether it duplicates an existing image")
    phash = Column(String(32), index=True, comment="pHash perceptual hash")
    duplicate_of = Column(String(40), comment="If duplicate, image_id of the counterpart")
    iqa_score = Column(Float, comment="Deep-learning IQA score 0-1")
    iqa_model_id = Column(String(80), comment="IQA model version ID")
    quality_status = Column(String(20), index=True,
                            comment="pass/need_check/not_recommended")
    quality_comment = Column(Text)
    metrics_json = Column(JSON, comment="Raw metrics JSON")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
