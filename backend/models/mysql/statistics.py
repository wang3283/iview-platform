from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, Index, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class StatisticsTask(Base):
    """Statistics task table - records filters / config; can be re-run"""
    __tablename__ = "statistics_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    statistics_task_id = Column(String(40), unique=True, nullable=False)
    project_id = Column(String(40), index=True)
    analysis_task_id = Column(String(40), index=True)
    target_code = Column(String(1000), comment="Target classes, comma-separated (multiple allowed)")
    filter_config = Column(JSON, comment="Exclusion rules, confidence threshold, etc.")
    statistics_config = Column(JSON, comment="Measure selection, grouping rules")
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    status = Column(String(20), default="completed")
    result_path = Column(String(500))


class MeasurementObject(Base):
    """Object-level statistics snapshot (projected from detected_object)

    Stored redundantly to keep the measure snapshot of a given statistics task for reproduction and export
    """
    __tablename__ = "measurement_object"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    measurement_id = Column(String(40), unique=True, nullable=False)
    statistics_task_id = Column(String(40), index=True)
    object_id = Column(String(40), index=True)
    image_id = Column(String(40), index=True)
    class_name = Column(String(60))
    source_task_id = Column(String(40), comment="Analysis task the object came from")
    pixel_size_um = Column(Float, comment="Scale used for the statistics: um per pixel")
    calibration_method = Column(String(40), comment="Scale source (manual/ocr/metadata...); empty = not calibrated")
    area_pixel = Column(Float)
    area_real_um2 = Column(Float)
    perimeter_pixel = Column(Float)
    perimeter_real_um = Column(Float)
    major_axis_um = Column(Float)
    minor_axis_um = Column(Float)
    equivalent_diameter_pixel = Column(Float)
    equivalent_diameter_um = Column(Float)
    roundness = Column(Float)
    aspect_ratio = Column(Float)
    circularity = Column(Float, comment="4πA/P²")
    orientation_deg = Column(Float)
    confidence = Column(Float)
    review_status = Column(String(20))
    included = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())


class ImageStatistics(Base):
    """Image-level statistics"""
    __tablename__ = "image_statistics"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    stat_id = Column(String(40), unique=True, nullable=False)
    statistics_task_id = Column(String(40), index=True)
    image_id = Column(String(40), index=True)
    target_code = Column(String(1000))
    class_name = Column(String(100), comment="Class of this row (one row per class per image)")
    group_name = Column(String(200), comment="Experiment group")
    replicate_id = Column(String(80), comment="Biological replicate ID")
    object_count = Column(Integer, default=0)
    total_area_um2 = Column(Float)
    mean_area_um2 = Column(Float)
    median_area_um2 = Column(Float)
    area_ratio = Column(Float)
    mean_major_axis_um = Column(Float)
    mean_minor_axis_um = Column(Float)
    mean_roundness = Column(Float)
    mean_circularity = Column(Float)
    mean_aspect_ratio = Column(Float)
    object_density = Column(Float)
    quality_flag = Column(String(20))
    created_at = Column(DateTime, server_default=func.now())


class SampleStatistics(Base):
    """Sample-level statistics"""
    __tablename__ = "sample_statistics"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    sample_stat_id = Column(String(40), unique=True, nullable=False)
    statistics_task_id = Column(String(40), index=True)
    sample_id = Column(String(80), index=True, comment="Biological replicate ID (image ID when there is no replicate ID)")
    project_id = Column(String(40))
    target_code = Column(String(1000))
    group_name = Column(String(200), comment="Experiment group")
    class_name = Column(String(100), comment="Class")
    summary_stat = Column(String(10), comment="How image values are summarized: mean/median")
    image_count = Column(Integer)
    valid_image_count = Column(Integer)
    object_count = Column(Integer)
    mean_value = Column(Float)
    sd_value = Column(Float)
    se_value = Column(Float)
    median_value = Column(Float)
    cv_value = Column(Float)
    metric_name = Column(String(60), comment="Measure name for this sample")
    created_at = Column(DateTime, server_default=func.now())


class GroupStatistics(Base):
    """Group-level statistics - input of module 6 comparison"""
    __tablename__ = "group_statistics"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_stat_id = Column(String(40), unique=True, nullable=False)
    statistics_task_id = Column(String(40), index=True)
    project_id = Column(String(40))
    group_name = Column(String(200), index=True)
    target_code = Column(String(1000))
    class_name = Column(String(100), comment="Class")
    metric_name = Column(String(60))
    stat_unit = Column(String(20), comment="Statistical unit: replicate/image/object")
    unit_n = Column(Integer, comment="Number of statistical units n (basis of SD/SE)")
    summary_stat = Column(String(10), comment="Lower-level summary: mean/median")
    cv_value = Column(Float)
    sample_count = Column(Integer)
    image_count = Column(Integer)
    object_count = Column(Integer)
    mean_value = Column(Float)
    sd_value = Column(Float)
    se_value = Column(Float)
    median_value = Column(Float)
    min_value = Column(Float)
    max_value = Column(Float)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("idx_group_filter", "statistics_task_id", "metric_name"),
    )
