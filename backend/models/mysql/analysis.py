# AI analysis task, result, detected object and model version tables
from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, Index, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class ModelVersion(Base):
    """Model version table - one row per publish of each object type"""
    __tablename__ = "model_version"
    # Prefix index: utf8mb4 VARCHAR(1000) exceeds the 3072-byte InnoDB key limit
    __table_args__ = (Index("idx_target", "target_code", mysql_length=191),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    model_id = Column(String(80), unique=True, nullable=False, comment="model_code+version")
    model_name = Column(String(120), nullable=False, comment="e.g. chloroplast_seg")
    version = Column(String(20), nullable=False, comment="v1.0/v1.1")
    model_type = Column(String(40), comment="yolo_seg/mask_rcnn/sam/cellpose/unet")
    target_code = Column(String(1000), comment="target structure code (may be multi-class)")
    microscope_code = Column(String(40))
    sample_type_code = Column(String(40))
    file_path = Column(String(500), comment="model weight path")
    xal_server_model_id = Column(String(80), comment="model service model ID")
    xal_config_path = Column(String(500), comment="relative path of the auto_labeling yaml")
    dataset_id = Column(String(40), comment="dataset ID used for training")
    metric_dice = Column(Float)
    metric_iou = Column(Float)
    metric_precision = Column(Float)
    metric_recall = Column(Float)
    metrics_json = Column(JSON, comment="metric provenance list: name/value/source/eval set/image count/object count/date")
    is_mock = Column(Boolean, default=False, comment="simulated training output; excluded from model list and inference")
    train_image_count = Column(Integer)
    published = Column(Boolean, default=False, index=True, comment="whether published to module 3")
    research_group_id = Column(String(40), index=True, comment="research group")
    visibility = Column(String(20), default="group",
                        index=True, comment="private/group/public")
    description = Column(Text)
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class AnalysisTask(Base):
    """AI analysis task table"""
    __tablename__ = "analysis_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String(40), unique=True, nullable=False)
    task_name = Column(String(200), nullable=False)
    project_id = Column(String(40), index=True)
    user_id = Column(String(40), index=True)
    microscope_code = Column(String(40))
    target_code = Column(String(60), index=True)
    model_id = Column(String(80))
    image_count = Column(Integer, default=0)
    finished_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    image_ids_json = Column(JSON, comment="list of image_id in this task")
    params_json = Column(JSON, comment="inference parameters such as thresholds")
    status = Column(String(20), default="pending", index=True,
                    comment="pending/running/completed/failed/cancelled")
    celery_task_id = Column(String(100))
    started_time = Column(DateTime)
    finished_time = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())
    remark = Column(Text)


class AnalysisResult(Base):
    """Per-image analysis result (output paths and status)"""
    __tablename__ = "analysis_result"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    result_id = Column(String(40), unique=True, nullable=False)
    task_id = Column(String(40), index=True, nullable=False)
    image_id = Column(String(40), index=True, nullable=False)
    model_id = Column(String(80))
    overlay_path = Column(String(500), comment="overlay image path")
    mask_path = Column(String(500), comment="mask PNG path")
    result_json_path = Column(String(500), comment="result JSON path")
    object_count = Column(Integer, default=0)
    avg_confidence = Column(Float)
    quality_flag = Column(String(20), default="ok",
                          comment="ok/low_conf/missing_scale/no_object")
    review_status = Column(String(20), default="pending",
                           comment="pending/reviewed/needs_fix")
    created_at = Column(DateTime, server_default=func.now())


class DetectedObject(Base):
    """Detected object table - the single data source for statistics/comparison/reports

    source=ai is raw AI output; manual is purely manual; corrected is AI output corrected manually
    """
    __tablename__ = "detected_object"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    object_id = Column(String(40), unique=True, nullable=False)
    result_id = Column(String(40), index=True)
    task_id = Column(String(40), index=True)
    image_id = Column(String(40), index=True, nullable=False)
    class_name = Column(String(60), index=True)
    confidence = Column(Float)

    bbox = Column(JSON, comment="[x,y,w,h]")
    polygon = Column(JSON, comment="[[x,y],...]")
    mask_path = Column(String(500))

    area_pixel = Column(Float)
    area_real_um2 = Column(Float)
    perimeter_pixel = Column(Float)
    perimeter_real_um = Column(Float)
    major_axis_pixel = Column(Float)
    major_axis_real_um = Column(Float)
    minor_axis_pixel = Column(Float)
    minor_axis_real_um = Column(Float)
    equivalent_diameter_um = Column(Float)
    equivalent_diameter_pixel = Column(Float, comment="equivalent diameter (pixels), basis for physical-unit conversion")
    roundness = Column(Float, comment="4A/(π·major²)")
    aspect_ratio = Column(Float, comment="major/minor (>=1)")
    circularity = Column(Float, comment="4πA/P²")
    orientation_deg = Column(Float, comment="angle between major axis and x axis (degrees)")
    holes = Column(JSON, comment="hole rings [[[x,y],...],...]; polygon is the bridged display polygon")

    source = Column(String(20), default="ai", comment="ai/manual/corrected/ai_prelabel")
    origin_model_id = Column(String(80), comment="model that first produced this contour (empty if drawn manually); never changed after creation")
    origin_task_id = Column(String(40), comment="task in which the object was first created; never changed after creation")
    origin_object_id = Column(String(40), index=True, comment="original object ID when copied/imported from another task")
    review_status = Column(String(20), default="pending",
                           comment="pending/accepted/rejected/uncertain")
    included = Column(Boolean, default=True, comment="whether included in statistics")
    annotator = Column(String(40))
    reviewer = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("idx_object_filter", "task_id", "image_id", "class_name"),
        Index("idx_task_image_source", "task_id", "image_id", "source"),
    )
