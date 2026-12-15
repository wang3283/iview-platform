"""compare_svc_tasks — split from compare_service (behavior unchanged)
"""
import base64
import csv
import os
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional
import numpy as np
from scipy import stats as sci_stats
from sqlalchemy.orm import Session
from models.mysql.compare import (
    ComparisonTask,
    FigureTemplate,
    RepresentativeImage,
    StatisticalTestResult,
    VisualizationResult,
)
from models.mysql.image import Image, ImageQuality, ImageScale
from models.mysql.statistics import (
    GroupStatistics,
    ImageStatistics,
    MeasurementObject,
    StatisticsTask,
)
from services.stats_service import _groups_dict_has_members, _resolve_groups_dict
from services.research_group_service import apply_comparison_task_scope, ensure_user_can_access_comparison_task
import config
from utils.chart_locale import ChartLocale
from utils.errors import BizError, ERR_STATS_NO_DATA
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url
from utils.log_util import get_logger

from services.compare_svc_common import _p_to_label, _resolve_group_config_for_stats, logger

def create_comparison_task(db: Session, *,
                           statistics_task_id: str,
                           group_config: Dict[str, List[str]],
                           metric_config: List[str],
                           statistical_method: str = "t_test",
                           data_level: str = "image",
                           adjust_method: str = "holm",
                           user_id: Optional[str] = None,
                           project_id: Optional[str] = None) -> str:
    """Create a comparison task and run it immediately

    Args:
        db: Session
        statistics_task_id: statistics task ID
        group_config: {group name: list of image_ids}
        metric_config: list of measures to compare
        statistical_method: test method
        data_level: data level image/object
        adjust_method: pairwise comparison correction method (stored in filter_config, shared by UI / export)
        user_id: user
        project_id: project

    Returns:
        comparison_task_id
    """
    resolved_groups = _resolve_group_config_for_stats(
        db, statistics_task_id, group_config
    )
    cid = f"CMP-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    db.add(ComparisonTask(
        comparison_task_id=cid,
        statistics_task_id=statistics_task_id,
        task_name=f"Comparison-{cid}",
        group_config=resolved_groups,
        metric_config=metric_config,
        statistical_method=statistical_method,
        data_level=data_level,
        filter_config={"adjust_method": adjust_method},
        status="running",
        created_by=user_id,
        project_id=project_id,
    ))
    db.commit()
    try:
        _run_comparison(db, cid)
    except Exception:
        db.rollback()
        row = db.query(ComparisonTask).filter(ComparisonTask.comparison_task_id == cid).first()
        if row:
            row.status = "failed"
            db.commit()
        raise
    return cid

def list_tasks(db: Session, filters: Dict[str, Any],
               page: int, page_size: int,
               user: Optional[dict] = None) -> Dict[str, Any]:
    """List comparison tasks with pagination"""
    q = db.query(ComparisonTask)
    q = apply_comparison_task_scope(q, db, user)
    if filters.get("status"):
        q = q.filter(ComparisonTask.status == filters["status"])
    if filters.get("statistics_task_id"):
        q = q.filter(ComparisonTask.statistics_task_id == filters["statistics_task_id"])
    if filters.get("project_id"):
        q = q.filter(ComparisonTask.project_id == filters["project_id"])
    if filters.get("comparison_task_id"):
        q = q.filter(ComparisonTask.comparison_task_id == filters["comparison_task_id"])
    total = q.count()
    items = (q.order_by(ComparisonTask.id.desc())
             .offset((page - 1) * page_size)
             .limit(page_size).all())
    # Actual statistical unit comes from the stored test results (replicate / image / object) and may differ from the requested data_level
    from services.compare_svc_export import _stored_unit_codes, _stored_unit_label
    units = {t.comparison_task_id: _stored_unit_label(db, t.comparison_task_id) or None
             for t in items}
    unit_codes = {t.comparison_task_id: _stored_unit_codes(db, t.comparison_task_id) for t in items}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "comparison_task_id": t.comparison_task_id,
                "statistics_task_id": t.statistics_task_id,
                "task_name": t.task_name,
                "statistical_method": t.statistical_method,
                "data_level": t.data_level,
                "stat_unit": units.get(t.comparison_task_id),
                "stat_unit_codes": unit_codes.get(t.comparison_task_id) or [],
                "status": t.status,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in items
        ],
    }

def batch_delete_comparison_tasks(db: Session,
                                  comparison_task_ids: List[str],
                                  user: Optional[dict] = None) -> Dict[str, Any]:
    """Bulk delete comparison tasks with their charts, tests and representative image records

    Args:
        db: Session
        comparison_task_ids: list of comparison task IDs
        user: current user (tasks without permission go to denied)

    Returns:
        affected: number of tasks deleted; denied: not permitted to delete
    """
    if not comparison_task_ids:
        return {"affected": 0, "denied": []}
    ids = list({str(t).strip() for t in comparison_task_ids if t and str(t).strip()})
    if not ids:
        return {"affected": 0, "denied": []}
    allowed: List[str] = []
    denied: List[str] = []
    for cid in ids:
        if user is not None:
            try:
                ensure_user_can_access_comparison_task(db, user, cid)
            except BizError:
                denied.append(cid)
                continue
        allowed.append(cid)
    if not allowed:
        return {"affected": 0, "denied": denied}
    db.query(VisualizationResult).filter(
        VisualizationResult.comparison_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    db.query(StatisticalTestResult).filter(
        StatisticalTestResult.comparison_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    db.query(RepresentativeImage).filter(
        RepresentativeImage.comparison_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    affected = (db.query(ComparisonTask)
                .filter(ComparisonTask.comparison_task_id.in_(allowed))
                .delete(synchronize_session=False))
    db.commit()
    logger.info("Bulk deleted comparison tasks affected=%d denied=%d", affected, len(denied))
    return {"affected": int(affected), "denied": denied}

# Comparison task test method -> stats_core method combination (omnibus test first for multiple groups, then post-hoc pairwise)
COMPARE_METHOD_PLAN = {
    "t_test": ["t_test"],
    "mann_whitney": ["mann_whitney"],
    "anova": ["anova", "tukey"],
    "multi_comparison": ["anova", "tukey"],
    "tukey": ["anova", "tukey"],
    "kruskal": ["kruskal", "dunn"],
    "dunn": ["kruskal", "dunn"],
}


def _compare_level(level: Optional[str]) -> str:
    """Comparison task data_level -> stratified statistical unit: object is the object level (descriptive only), others use biological replicate (falling back to image when the ID is missing)"""
    return "object" if (level or "") == "object" else "auto"


def _run_comparison(db: Session, comparison_task_id: str) -> None:
    """Run the comparison: generate chart configs + significance tests (one result set per measure x category)

    Args:
        db: Session
        comparison_task_id: comparison task ID
    """
    from services import stats_core
    from services.compare_svc_charts import _build_chart_config
    from services.stats_svc_tests import list_task_classes
    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        return
    metrics: List[str] = list(cmp_task.metric_config or [])
    method = cmp_task.statistical_method or "t_test"
    plan = COMPARE_METHOD_PLAN.get(method)
    if not plan:
        raise BizError(ERR_STATS_NO_DATA, f"Unsupported test method: {method}")
    adjust = (cmp_task.filter_config or {}).get("adjust_method") or "holm"
    classes = list_task_classes(db, cmp_task.statistics_task_id) or [None]

    for model in (VisualizationResult, StatisticalTestResult):
        (db.query(model).filter(model.comparison_task_id == comparison_task_id)
         .delete(synchronize_session=False))
    for metric in metrics:
        for cls in classes:
            agg = _unit_values_for_task(db, cmp_task, metric, cmp_task.data_level, target_code=cls)
            group_values = agg["groups"]
            if cls == classes[0]:
                # Pre-generate scatter-bar / scatter-violin / density charts (comparison result gallery, ECharts)
                for chart_type in ("scatter_bar", "scatter_violin", "density"):
                    chart_cfg = _build_chart_config(group_values, metric, chart_type=chart_type) or {}
                    db.add(VisualizationResult(
                        visualization_id=f"VIZ-{uuid.uuid4().hex[:8]}",
                        comparison_task_id=comparison_task_id,
                        chart_type=chart_type,
                        chart_engine="echarts",
                        metric_name=metric,
                        chart_config=chart_cfg,
                    ))
            res = stats_core.run_group_tests(
                group_values, methods=plan, adjust_method=adjust,
                unit=agg["unit"], summary_stat=agg["summary_stat"],
                metric_name=metric, class_name=agg["class_name"], warnings=agg["warnings"])
            for r in res["results"]:
                db.add(StatisticalTestResult(
                    test_id=f"ST-{uuid.uuid4().hex[:8]}",
                    comparison_task_id=comparison_task_id,
                    metric_name=metric,
                    class_name=agg["class_name"],
                    group_a=r["group_a"],
                    group_b=r["group_b"],
                    method=r["method"],
                    statistic=r["statistic"],
                    p_value=r["p_value"],
                    adjusted_p_value=r["p_adjusted"],
                    adjust_method=r["adjust_method"],
                    family_size=r["family_size"],
                    stat_unit=agg["unit"],
                    effect_size=r.get("effect_size"),
                    significance_label=r["label"],
                    sample_count_a=r.get("n_a"),
                    sample_count_b=r.get("n_b"),
                ))
    cmp_task.status = "completed"
    db.commit()


def _unit_values_for_task(db: Session, cmp_task: ComparisonTask, metric: str,
                          level: Optional[str], target_code: Optional[str] = None
                          ) -> Dict[str, Any]:
    """Stratified values of a comparison task (statistical unit, per-group values, hints), same rules as the statistics module"""
    from services.stats_svc_tests import gather_unit_values
    group_cfg = _resolve_group_config_for_stats(
        db, cmp_task.statistics_task_id, cmp_task.group_config or {})
    tc = target_code if target_code not in (None, "", "__all__", "all") else None
    return gather_unit_values(
        db, cmp_task.statistics_task_id, metric_name=metric, class_name=tc,
        level=_compare_level(level), group_filter=group_cfg)


def _collect_values(db: Session, stats_task_id: str, image_ids: List[str],
                    metric: str, level: str,
                    target_code: Optional[str] = None) -> List[float]:
    """Legacy call compatibility: values of a set of images at the statistical unit level"""
    from services.stats_svc_tests import gather_unit_values
    tc = target_code if target_code not in (None, "", "__all__", "all") else None
    agg = gather_unit_values(db, stats_task_id, metric_name=metric, class_name=tc,
                             level=_compare_level(level),
                             group_filter={"_": list(image_ids)})
    return agg["groups"].get("_", [])


def _run_test(a: List[float], b: List[float], method: str):
    """Legacy call compatibility: two-group test, returns (statistic, raw p); raises if the method is unsupported"""
    from services import stats_core
    m = method if method in ("t_test", "mann_whitney") else None
    if not m:
        raise BizError(ERR_STATS_NO_DATA, f"Two-group test does not support method: {method}")
    r = stats_core.run_group_tests({"a": a, "b": b}, methods=[m], adjust_method="none")
    if not r["results"]:
        raise BizError(ERR_STATS_NO_DATA, "At least 2 statistical units are required per group")
    return r["results"][0]["statistic"], r["results"][0]["p_value"]

def list_visualizations(db: Session, comparison_task_id: str) -> List[Dict[str, Any]]:
    """List chart configs of a comparison task

    Records with legacy chart_engine=plotly no longer get a Plotly-style config (the front end dropped Plotly);
    they return an empty echarts state plus a needs_regenerate hint, avoiding blank screens/errors.
    """
    rows = (db.query(VisualizationResult)
              .filter(VisualizationResult.comparison_task_id == comparison_task_id)
              .all())
    out: List[Dict[str, Any]] = []
    for r in rows:
        engine = (r.chart_engine or "echarts").strip().lower()
        cfg = r.chart_config
        needs_regen = False
        if engine == "plotly":
            needs_regen = True
            engine = "echarts"
            cfg = None
        elif isinstance(cfg, dict) and cfg.get("engine") == "plotly":
            needs_regen = True
            engine = "echarts"
            cfg = None
        out.append({
            "visualization_id": r.visualization_id,
            "metric_name": r.metric_name,
            "chart_type": r.chart_type,
            "chart_engine": engine,
            "chart_config": cfg,
            "needs_regenerate": needs_regen,
            "regenerate_hint": (
                "Legacy Plotly chart disabled; regenerate the chart set" if needs_regen else None
            ),
        })
    return out

def list_tests(db: Session, comparison_task_id: str) -> List[Dict[str, Any]]:
    """List significance test results (including the method display name method_label)"""
    from services import stats_core
    rows = (db.query(StatisticalTestResult)
              .filter(StatisticalTestResult.comparison_task_id == comparison_task_id)
              .all())
    return [
        {
            "metric_name": r.metric_name,
            "group_a": r.group_a,
            "group_b": r.group_b,
            "method": r.method,
            "method_label": stats_core.method_label(r.method),
            "class_name": r.class_name,
            "statistic": r.statistic,
            "p_value": r.p_value,
            "adjusted_p_value": r.adjusted_p_value,
            "adjust_method": r.adjust_method,
            "family_size": r.family_size,
            "stat_unit": r.stat_unit,
            "effect_size": r.effect_size,
            "significance": r.significance_label,
            "n_a": r.sample_count_a,
            "n_b": r.sample_count_b,
        }
        for r in rows
    ]

def list_task_targets(db: Session, comparison_task_id: str,
                      lang: str = "zh") -> List[Dict[str, str]]:
    """List detected target categories in the statistics task linked to the comparison task"""
    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task not found", http_status=404)
    stats_task_id = cmp_task.statistics_task_id
    level = cmp_task.data_level or "object"
    from services.stats_svc_tests import list_task_classes
    codes: set = set(list_task_classes(db, stats_task_id))
    if not codes and level == "image":
        rows = (db.query(ImageStatistics.target_code)
                .filter(ImageStatistics.statistics_task_id == stats_task_id)
                .distinct().all())
        codes = {r[0] for r in rows if r[0]}
    elif not codes:
        rows = (db.query(MeasurementObject.class_name)
                .filter(MeasurementObject.statistics_task_id == stats_task_id)
                .distinct().all())
        codes = {r[0] for r in rows if r[0]}
    expanded: set = set()
    for c in codes:
        for part in str(c).split(","):
            p = part.strip()
            if p:
                expanded.add(p)
    from utils.class_name_util import display_label_for_class
    return [
        {"code": c, "label": display_label_for_class(c, lang=lang)}
        for c in sorted(expanded)
    ]

def _gather_group_values_for_task(db: Session, cmp_task: ComparisonTask,
                                  metric: str, level: str,
                                  target_code: Optional[str] = None
                                  ) -> Dict[str, List[float]]:
    """Collect statistical-unit-level values from the comparison task group config"""
    return _unit_values_for_task(db, cmp_task, metric, level, target_code)["groups"]
