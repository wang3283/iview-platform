from sqlalchemy import BigInteger, Column, DateTime, Float, Index, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class ComparisonTask(Base):
    """Comparison task table"""
    __tablename__ = "comparison_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    comparison_task_id = Column(String(40), unique=True, nullable=False)
    project_id = Column(String(40), index=True)
    statistics_task_id = Column(String(40), index=True)
    task_name = Column(String(200))
    group_config = Column(JSON, comment="Group definition")
    metric_config = Column(JSON, comment="List of metrics to compare")
    statistical_method = Column(String(40), comment="t_test/mann_whitney/anova/kruskal")
    data_level = Column(String(20), default="image",
                        comment="object/image/sample/group")
    filter_config = Column(JSON)
    status = Column(String(20), default="completed")
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())


class VisualizationResult(Base):
    """Chart configuration and rendering result"""
    __tablename__ = "visualization_result"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    visualization_id = Column(String(40), unique=True, nullable=False)
    comparison_task_id = Column(String(40), index=True)
    chart_type = Column(String(40), comment="bar/box/scatter/hist/violin/heatmap")
    chart_engine = Column(String(20), default="echarts", comment="echarts/plotly")
    metric_name = Column(String(80))
    group_name = Column(String(200))
    chart_config = Column(JSON, comment="Rendering configuration for the front end")
    figure_path = Column(String(500))
    data_path = Column(String(500))
    description = Column(Text)
    created_at = Column(DateTime, server_default=func.now())


class StatisticalTestResult(Base):
    """Significance test results"""
    __tablename__ = "statistical_test_result"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    test_id = Column(String(40), unique=True, nullable=False)
    comparison_task_id = Column(String(40), index=True)
    metric_name = Column(String(80))
    group_a = Column(String(200))
    group_b = Column(String(200))
    method = Column(String(40))
    statistic = Column(Float)
    p_value = Column(Float)
    adjusted_p_value = Column(Float)
    adjust_method = Column(String(20), comment="Multiple-comparison adjustment method")
    family_size = Column(Integer, comment="Adjustment family size (number of comparisons of the same metric and method)")
    stat_unit = Column(String(20), comment="Stat unit replicate/image/object")
    class_name = Column(String(100), comment="Class")
    effect_size = Column(Float)
    significance_label = Column(String(20), comment="ns / * / ** / ***")
    sample_count_a = Column(Integer)
    sample_count_b = Column(Integer)
    created_at = Column(DateTime, server_default=func.now())


class RepresentativeImage(Base):
    """Representative image recommendations"""
    __tablename__ = "representative_image"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    representative_id = Column(String(40), unique=True, nullable=False)
    comparison_task_id = Column(String(40), index=True)
    group_name = Column(String(200))
    image_id = Column(String(40))
    reason = Column(Text)
    mean_distance_score = Column(Float)
    quality_score = Column(Float)
    review_status = Column(String(20), default="auto")
    created_at = Column(DateTime, server_default=func.now())


class FigureTemplate(Base):
    """Visualization template table"""
    __tablename__ = "figure_template"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_id = Column(String(40), unique=True, nullable=False)
    template_name = Column(String(200))
    target_code = Column(String(60))
    microscope_code = Column(String(40))
    chart_config = Column(JSON)
    layout_config = Column(JSON)
    description = Column(Text)
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
