from typing import Any, Callable, Dict, List, Optional
from datetime import datetime
import csv
import os
import uuid

import numpy as np
from sqlalchemy import and_, func as sa_func, or_
from sqlalchemy.orm import Session

from models.mysql.analysis import AnalysisTask, DetectedObject
from utils.class_name_util import is_all_target_code
from models.mysql.image import Image, ImageScale
from models.mysql.statistics import (
    GroupStatistics,
    ImageStatistics,
    MeasurementObject,
    SampleStatistics,
    StatisticsTask,
)
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_SCALE_MISSING, ERR_STATS_NO_DATA, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, sync_media_to_minio
from services.research_group_service import apply_statistics_task_scope, ensure_user_can_access_statistics_task
from utils.scale_util import ScaleInfo, build_scale, pixel_area_to_um2, pixel_to_um

from services.stats_svc_common import (
    logger,
    _load_image_name_map,
    _resolve_image_group_map,
)

def get_object_table(db: Session, statistics_task_id: str,
                     page: int = 1, page_size: int = 100) -> Dict[str, Any]:
    """Paged query of object details

    Args:
        db: Session
        statistics_task_id: statistics task ID
        page: page number
        page_size: items per page
    """
    task = (db.query(StatisticsTask)
            .filter(StatisticsTask.statistics_task_id == statistics_task_id)
            .first())
    group_map = _resolve_image_group_map(db, task) if task else {}

    q = db.query(MeasurementObject).filter(
        MeasurementObject.statistics_task_id == statistics_task_id)
    total = q.count()
    items = q.order_by(MeasurementObject.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    image_ids = list({i.image_id for i in items if i.image_id})
    name_map = _load_image_name_map(db, image_ids)
    from utils.class_name_util import display_label_for_class

    return {
        "total": total,
        "items": [
            {
                "object_id": i.object_id,
                "image_id": i.image_id,
                "image_name": name_map.get(i.image_id, i.image_id),
                "group_name": group_map.get(i.image_id, ""),
                "class_name": i.class_name,
                "class_label": display_label_for_class(i.class_name) if i.class_name else "",
                "area_pixel": i.area_pixel,
                "area_real_um2": i.area_real_um2,
                "perimeter_pixel": i.perimeter_pixel,
                "perimeter_um": i.perimeter_real_um,
                "major_axis_um": i.major_axis_um,
                "minor_axis_um": i.minor_axis_um,
                "equivalent_diameter_um": i.equivalent_diameter_um,
                "source_task_id": i.source_task_id,
                "pixel_size_um": i.pixel_size_um,
                "calibration_method": i.calibration_method,
                "roundness": i.roundness,
                "aspect_ratio": i.aspect_ratio,
                "circularity": i.circularity,
                "orientation_deg": i.orientation_deg,
                "confidence": i.confidence,
                "review_status": i.review_status,
                "included": i.included,
            }
            for i in items
        ],
    }

def get_image_summary(db: Session, statistics_task_id: str) -> List[Dict[str, Any]]:
    """Image-level summary list"""
    task = (db.query(StatisticsTask)
            .filter(StatisticsTask.statistics_task_id == statistics_task_id)
            .first())
    group_map = _resolve_image_group_map(db, task) if task else {}

    rows = (db.query(ImageStatistics)
             .filter(ImageStatistics.statistics_task_id == statistics_task_id)
             .all())
    image_ids = [r.image_id for r in rows if r.image_id]
    name_map = _load_image_name_map(db, image_ids)
    return [
        {
            "image_id": r.image_id,
            "image_name": name_map.get(r.image_id, r.image_id),
            "group_name": r.group_name or group_map.get(r.image_id, ""),
            "class_name": r.class_name or r.target_code,
            "replicate_id": r.replicate_id,
            "object_count": r.object_count,
            "total_area_um2": r.total_area_um2,
            "object_density": r.object_density,
            "area_ratio": r.area_ratio,
            "mean_area_um2": r.mean_area_um2,
            "mean_major_axis_um": r.mean_major_axis_um,
            "mean_roundness": r.mean_roundness,
            "mean_circularity": r.mean_circularity,
            "mean_aspect_ratio": r.mean_aspect_ratio,
            "quality_flag": r.quality_flag,
        }
        for r in rows
    ]

def get_sample_summary(db: Session, statistics_task_id: str) -> List[Dict[str, Any]]:
    """Sample-level summary"""
    rows = (db.query(SampleStatistics)
             .filter(SampleStatistics.statistics_task_id == statistics_task_id)
             .all())
    return [
        {
            "sample_id": r.sample_id,
            "group_name": r.group_name,
            "class_name": r.class_name or r.target_code,
            "summary_stat": r.summary_stat,
            "metric_name": r.metric_name,
            "image_count": r.image_count,
            "object_count": r.object_count,
            "mean": r.mean_value,
            "sd": r.sd_value,
            "se": r.se_value,
            "median": r.median_value,
            "cv": r.cv_value,
        }
        for r in rows
    ]

def get_group_summary(db: Session, statistics_task_id: str) -> List[Dict[str, Any]]:
    """Group-level summary"""
    rows = (db.query(GroupStatistics)
             .filter(GroupStatistics.statistics_task_id == statistics_task_id)
             .all())
    return [
        {
            "group_name": r.group_name,
            "class_name": r.class_name or r.target_code,
            "metric_name": r.metric_name,
            "stat_unit": r.stat_unit,
            "unit_n": r.unit_n,
            "summary_stat": r.summary_stat,
            "cv": r.cv_value,
            "sample_count": r.sample_count,
            "image_count": r.image_count,
            "object_count": r.object_count,
            "mean": r.mean_value,
            "sd": r.sd_value,
            "se": r.se_value,
            "median": r.median_value,
            "min": r.min_value,
            "max": r.max_value,
        }
        for r in rows
    ]

def detect_outliers(db: Session, statistics_task_id: str,
                    z_threshold: float = 3.5,
                    metric_name: str = "area_real_um2") -> List[Dict[str, Any]]:
    """Flag outlier objects (robust z computed per group per class; flagged only, not removed)

    robust_z = 0.6745 * (x - median) / MAD; |z| > threshold (default 3.5) is flagged as an outlier.

    Args:
        db: Session
        statistics_task_id: statistics task ID
        z_threshold: |robust z| threshold
        metric_name: object-level measure (see stats_svc_tests.OBJECT_METRIC_FIELDS)
    """
    from services import stats_core
    from services.stats_svc_tests import OBJECT_METRIC_FIELDS
    field = OBJECT_METRIC_FIELDS.get(metric_name)
    if not field:
        raise BizError(ERR_STATS_NO_DATA, f"Outlier detection does not support measure: {metric_name}")
    task = (db.query(StatisticsTask)
            .filter(StatisticsTask.statistics_task_id == statistics_task_id)
            .first())
    group_map = _resolve_image_group_map(db, task) if task else {}
    rows = (db.query(MeasurementObject)
             .filter(MeasurementObject.statistics_task_id == statistics_task_id)
             .all())
    items = [{
        "object_id": r.object_id,
        "image_id": r.image_id,
        "group": group_map.get(r.image_id, ""),
        "class_name": r.class_name,
        "metric_name": metric_name,
        "value": getattr(r, field, None),
    } for r in rows]
    out = stats_core.robust_outliers(items, threshold=float(z_threshold))
    for o in out:
        o["group_name"] = o.pop("group")
        o["z_score"] = round(o["z_score"], 3)
        o["robust_z"] = round(o["robust_z"], 3)
        o["flag_only"] = True
    return out
