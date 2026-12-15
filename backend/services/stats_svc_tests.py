# Split from stats_service: significance tests
# Tests use the biological replicate as the unit by default (falls back to images with a notice when replicate IDs are missing; object level must be chosen explicitly);
# classes are separated; true Dunn test; no between-group correlation; each method forms its own correction family;
# all calls go through stats_core.run_group_tests (shared by statistics / comparison / export)
# Testable measures include circularity / mean_circularity / mean_aspect_ratio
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
    _resolve_groups_dict,
)

# Mapping between object-level field names (measurement_object) and requested metric names
OBJECT_METRIC_FIELDS = {
    "area_real_um2": "area_real_um2",
    "area_um2": "area_real_um2",
    "area_pixel": "area_pixel",
    "perimeter_real_um": "perimeter_real_um",
    "major_axis_real_um": "major_axis_um",
    "major_axis_um": "major_axis_um",
    "minor_axis_real_um": "minor_axis_um",
    "minor_axis_um": "minor_axis_um",
    "equivalent_diameter_um": "equivalent_diameter_um",
    "roundness": "roundness",
    "aspect_ratio": "aspect_ratio",
    "circularity": "circularity",
    "confidence": "confidence",
}
# Image-level summary column -> (object-level metric, summary method); image-level metric names of the comparison module
IMAGE_SUMMARY_ALIASES = {
    "mean_area_um2": ("area_real_um2", "mean"),
    "median_area_um2": ("area_real_um2", "median"),
    "mean_major_axis_um": ("major_axis_real_um", "mean"),
    "mean_minor_axis_um": ("minor_axis_real_um", "mean"),
    "mean_roundness": ("roundness", "mean"),
    "mean_circularity": ("circularity", "mean"),
    "mean_aspect_ratio": ("aspect_ratio", "mean"),
}
SUPPORTED_METRICS = tuple(OBJECT_METRIC_FIELDS) + tuple(IMAGE_SUMMARY_ALIASES) + tuple(
    ("object_count", "object_density", "total_area_um2", "area_ratio"))


def list_task_classes(db: Session, statistics_task_id: str) -> List[str]:
    """Classes present in the statistics task (from the image-level table)"""
    rows = (db.query(ImageStatistics.class_name, ImageStatistics.target_code)
            .filter(ImageStatistics.statistics_task_id == statistics_task_id)
            .distinct().all())
    out: List[str] = []
    for cls, tc in rows:
        c = (cls or tc or "").strip()
        if c and c not in out:
            out.append(c)
    return out


def gather_unit_values(db: Session, statistics_task_id: str, *,
                       metric_name: str = "area_real_um2",
                       class_name: Optional[str] = None,
                       level: str = "auto",
                       summary_stat: Optional[str] = None,
                       group_filter: Optional[Dict[str, List[str]]] = None,
                       ) -> Dict[str, Any]:
    """Get the values used for testing by the tiering rules (shared by the statistics and comparison modules)

    Args:
        metric_name: object-level metric / image-level count metric / image-level summary column name (see SUPPORTED_METRICS)
        class_name: class; if empty, the first class of the task is used (noted in warnings when there are several classes)
        level: auto (biological replicate, falls back to image when IDs are missing) / image / object
        summary_stat: how to summarize object values within an image and image values within a replicate: mean / median (defaults to task config)
        group_filter: { group name: [image_id] }; if empty, the task groups are used

    Returns:
        Result of stats_core.build_unit_values, plus class_name / classes / metric_name / summary_stat
    """
    from collections import defaultdict
    from services import stats_core

    if metric_name not in SUPPORTED_METRICS:
        raise BizError(ERR_STATS_NO_DATA, f"Unsupported statistics measure: {metric_name}")
    task = db.query(StatisticsTask).filter(
        StatisticsTask.statistics_task_id == statistics_task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Statistics task not found")
    cfg = task.statistics_config or {}
    summary = summary_stat or cfg.get("summary_stat") or "mean"
    obj_metric = metric_name
    if metric_name in IMAGE_SUMMARY_ALIASES:
        obj_metric, summary = IMAGE_SUMMARY_ALIASES[metric_name]

    classes = list_task_classes(db, statistics_task_id)
    warnings: List[str] = []
    cls = class_name if class_name else (classes[0] if classes else None)
    if not class_name and len(classes) > 1:
        warnings.append(f"The task has several classes; this run uses class '{cls}'. Select the other classes separately.")
    # For summaries built by route, carry the notes about images excluded when building the summary (unannotated / not in the source task / uncalibrated / not counted for the class) into the test result so they are visible on the page
    if cfg.get("route"):
        for w in ((cfg.get("run_info") or {}).get("warnings") or []):
            w = str(w)
            if not w.startswith("[") or (cls and w.startswith(f"[{cls}]") and "not counted for this class" in w):
                warnings.append(w)

    img_rows = (db.query(ImageStatistics)
                .filter(ImageStatistics.statistics_task_id == statistics_task_id).all())
    if cls:
        img_rows = [r for r in img_rows if (r.class_name or r.target_code or cls) == cls]
    if not img_rows:
        raise BizError(ERR_STATS_NO_DATA, "The statistics task has no image-level results; run the statistics first")
    image_ids = list(dict.fromkeys(r.image_id for r in img_rows))
    rep_map = {im.image_id: im.replicate_id for im in
               db.query(Image.image_id, Image.replicate_id, Image.species, Image.tissue,
                        Image.treatment).filter(Image.image_id.in_(image_ids)).all()}

    if not group_filter:
        group_filter = _resolve_groups_dict(db, task)
    if not group_filter:
        gf: Dict[str, List[str]] = defaultdict(list)
        for r in img_rows:
            if r.group_name:
                gf[r.group_name].append(r.image_id)
        group_filter = dict(gf)
    if not group_filter:
        raise BizError(ERR_STATS_NO_DATA, "No experiment groups available")

    obj_vals: Dict[str, List[float]] = defaultdict(list)
    if obj_metric not in stats_core.COUNT_METRICS:
        field = OBJECT_METRIC_FIELDS.get(obj_metric, obj_metric)
        q = (db.query(MeasurementObject)
             .filter(MeasurementObject.statistics_task_id == statistics_task_id))
        for o in q.all():
            if cls and (o.class_name or cls) != cls:
                continue
            v = getattr(o, field, None)
            if v is not None:
                obj_vals[o.image_id].append(float(v))
    img_by_id = {r.image_id: r for r in img_rows}

    unit_rows = []
    for g, ids in group_filter.items():
        for iid in ids:
            r = img_by_id.get(iid)
            if r is None:
                continue
            vals = obj_vals.get(iid, [])
            unit_rows.append({
                "image_id": iid, "group": g, "replicate_id": rep_map.get(iid),
                "value": stats_core.image_metric_value(
                    obj_metric, vals, getattr(r, obj_metric, None), summary),
                "object_values": vals,
            })
    agg = stats_core.build_unit_values(unit_rows, level=level or "auto", summary=summary)
    agg["warnings"] = warnings + agg["warnings"]
    agg.update({"class_name": cls, "classes": classes,
                "metric_name": metric_name, "summary_stat": summary})
    return agg


def _significance_label(p: float) -> str:
    """Legacy call: p value -> asterisks"""
    from services.stats_core import p_to_label
    return p_to_label(p)


def _gather_group_values(db: Session, statistics_task_id: str,
                        metric_name: str = "area_real_um2",
                        group_filter: Optional[Dict[str, List[str]]] = None,
                        ) -> Dict[str, List[float]]:
    """Legacy call: return { group name: [values] } at the statistical unit level"""
    return gather_unit_values(db, statistics_task_id, metric_name=metric_name,
                              group_filter=group_filter)["groups"]


def run_statistical_tests(db: Session, statistics_task_id: str, *,
                          metric_name: str = "area_real_um2",
                          methods: Optional[List[str]] = None,
                          group_filter: Optional[Dict[str, List[str]]] = None,
                          adjust_method: str = "holm",
                          class_name: Optional[str] = None,
                          level: str = "auto",
                          summary_stat: Optional[str] = None,
                          ) -> Dict[str, Any]:
    """Significance tests between groups (all go through stats_core.run_group_tests)

    Supported methods: t_test (Welch), mann_whitney, anova, kruskal, tukey, dunn;
    between-group "correlation" has been removed (values of different groups are not paired, so it is meaningless).
    Args:
        metric_name: measure name
        methods: list of methods to run
        group_filter: custom groups { group name: [image_id] }
        adjust_method: pairwise comparison correction bonferroni / holm / fdr_bh / none; each method forms its own family
        class_name: class
        level: auto / image / object
        summary_stat: mean / median
    Returns:
        Result of stats_core.run_group_tests, plus units (per-group details of the statistical units)
    """
    from services import stats_core
    methods = [m for m in (methods or ["t_test", "anova"]) if m in stats_core.ALL_METHODS]
    agg = gather_unit_values(db, statistics_task_id, metric_name=metric_name,
                             class_name=class_name, level=level,
                             summary_stat=summary_stat, group_filter=group_filter)
    out = stats_core.run_group_tests(
        agg["groups"], methods=methods, adjust_method=adjust_method,
        unit=agg["unit"], summary_stat=agg["summary_stat"],
        metric_name=metric_name, class_name=agg["class_name"],
        warnings=agg["warnings"])
    out["classes"] = agg["classes"]
    out["units"] = agg["units"]
    return out
