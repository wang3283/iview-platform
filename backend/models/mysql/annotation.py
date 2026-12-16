from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class AnnotationTask(Base):
    """Annotation task table (state machine)"""
    __tablename__ = "annotation_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String(40), unique=True, nullable=False)
    task_name = Column(String(200), nullable=False)
    project_id = Column(String(40), index=True)
    microscope_code = Column(String(40))
    sample_type_code = Column(String(40))
    target_codes = Column(String(255), comment="Target codes, comma separated")
    class_colors_json = Column(JSON, comment="Task-level class color override {code:#RRGGBB}")
    annotation_type = Column(String(40), comment="polygon/mask/point/line/classification")
    image_count = Column(Integer, default=0)
    image_ids_json = Column(JSON)
    creator_id = Column(String(40))
    annotator_id = Column(String(40), comment="Primary annotator")
    reviewer_id = Column(String(40), comment="Reviewer")
    status = Column(String(30), default="unassigned", index=True,
                    comment="unassigned/pending_label/labeling/pending_review/need_revision/done/in_training_set")
    deadline = Column(DateTime)
    enable_ai_prelabel = Column(Integer, default=1)
    pretrained_model_id = Column(String(80))
    description = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class Dataset(Base):
    """Training set version table"""
    __tablename__ = "dataset"
    # Prefix index: utf8mb4 VARCHAR(1000) exceeds the 3072-byte InnoDB key limit
    __table_args__ = (Index("idx_target", "target_code", mysql_length=191),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id = Column(String(40), unique=True, nullable=False)
    dataset_name = Column(String(200), nullable=False)
    # Can be long with automatic multi-class inference; aligned with DB VARCHAR(1000)
    target_code = Column(String(1000))
    annotation_mode = Column(String(20), default="segmentation",
                             comment="segmentation/classification")
    label_source = Column(String(60), default="segmentation",
                          comment="segmentation/classification_task/metadata:field")
    microscope_code = Column(String(40))
    sample_type_code = Column(String(40))
    image_count = Column(Integer, default=0)
    object_count = Column(Integer, default=0)
    train_count = Column(Integer, default=0)
    val_count = Column(Integer, default=0)
    test_count = Column(Integer, default=0)
    version = Column(String(20), default="v1.0")
    status = Column(String(20), default="draft", comment="draft/published/archived")
    description = Column(Text)
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    source_task_ids = Column(JSON, comment="List of source annotation task IDs for the labels (in priority order)")
    label_rule = Column(String(200), comment="Description of the rule for including objects")
    split_seed = Column(Integer, comment="Random seed for the split")
    split_by = Column(String(20), comment="image / replicate")
    snapshot_path = Column(String(500), comment="Relative path of the label snapshot COCO JSON")
    snapshot_md5 = Column(String(64), comment="Snapshot file MD5")
    content_md5 = Column(String(64), comment="Label content MD5 (excludes dataset ID, comparable across datasets)")
    snapshot_at = Column(DateTime, comment="Snapshot generation time")


class DatasetImage(Base):
    """Training set image-annotation association table"""
    __tablename__ = "dataset_image"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    dataset_id = Column(String(40), index=True, nullable=False)
    image_id = Column(String(40), index=True, nullable=False)
    split_type = Column(String(10), nullable=False, comment="train/val/test")
    class_name = Column(String(60), comment="Whole-image classification label")
    annotation_count = Column(Integer, default=0)

    __table_args__ = (
        Index("idx_dataset_image", "dataset_id", "image_id"),
    )


class ImageClassLabel(Base):
    """Whole-image classification label (per annotation task, one class per image)"""
    __tablename__ = "image_class_label"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(String(40), index=True, nullable=False)
    image_id = Column(String(40), index=True, nullable=False)
    class_name = Column(String(60), nullable=False)
    updated_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("uk_task_image", "task_id", "image_id", unique=True),
    )


class TrainingJob(Base):
    """Training job table"""
    __tablename__ = "training_job"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    training_id = Column(String(40), unique=True, nullable=False)
    dataset_id = Column(String(40), index=True)
    model_name = Column(String(120))
    model_type = Column(String(40))
    base_model = Column(String(120))
    parameter_config = Column(JSON)
    gpu_id = Column(String(20))
    status = Column(String(20), default="pending",
                    comment="pending_approval/pending/running/completed/failed/cancelled/rejected")
    celery_task_id = Column(String(100))
    started_time = Column(DateTime)
    finished_time = Column(DateTime)
    log_path = Column(String(500))
    output_model_path = Column(String(500))
    output_model_id = Column(String(80), comment="Written to model_version.model_id after successful training")
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
