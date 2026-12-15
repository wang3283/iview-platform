# Split from stats_service: Excel / CSV / PPT export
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
from utils.scale_util import ScaleInfo, pixel_area_to_um2, pixel_to_um, scale_info_from_row

from services.stats_svc_common import logger
from services.stats_svc_results import get_group_summary, get_image_summary

def statistics_method_lines(db: Session, statistics_task_id: str,
                            cmp_task: Any = None) -> List[List[Any]]:
    """Method notes (statistical unit, n, summary method, test and correction, inclusion rules, scale bar source of each image)

    Returns: [[item, content], ...], shared by the Excel methods sheet / CSV tail / PPT
    """
    import json
    from services.stats_core import METHOD_LABELS_ZH, UNIT_LABELS_ZH
    task = (db.query(StatisticsTask)
            .filter(StatisticsTask.statistics_task_id == statistics_task_id).first())
    info = ((task.statistics_config or {}).get("run_info") or {}) if task else {}
    lines: List[List[Any]] = [
        ["Statistics task", statistics_task_id],
        ["Source tasks", ", ".join((info.get("inclusion_rules") or {}).get("source_task_ids") or [])
         or (task.analysis_task_id if task else "")],
        ["Statistical unit", UNIT_LABELS_ZH.get(info.get("stat_unit"), info.get("stat_unit") or "not recorded (rerun the statistics)")],
        ["Summary method", "object -> image ({0} per class per image) -> biological replicate ({0}) -> group; SD / SE computed over the number n of statistical units".format(
            info.get("summary_stat") or "mean")],
        ["Measure", info.get("metric") or ""],
        ["Class", ", ".join(info.get("classes") or [])],
    ]
    for g in db.query(GroupStatistics).filter(
            GroupStatistics.statistics_task_id == statistics_task_id).all():
        lines.append([f"n · {g.group_name} · {g.class_name or g.target_code or ''}",
                      f"{UNIT_LABELS_ZH.get(g.stat_unit, g.stat_unit or '')} {g.unit_n if g.unit_n is not None else ''}; "
                      f"Replicates {g.sample_count or 0}, images {g.image_count or 0}, objects {g.object_count or 0}"])
    if cmp_task is not None:
        from services.compare_svc_export import _actual_level_label
        lines.append(["Comparison test statistical unit", _actual_level_label(db, cmp_task)])
        lines.append(["Test method", METHOD_LABELS_ZH.get(cmp_task.statistical_method, cmp_task.statistical_method or "")])
        lines.append(["Multiple comparison correction", ((cmp_task.filter_config or {}).get("adjust_method") or "holm")
                      + "; correction family = all pairwise comparisons of the same measure and method; Tukey HSD has built-in correction"])
    for w in info.get("warnings") or []:
        lines.append(["Note", w])
    lines.append(["Morphology measure definitions", "Major/minor axis = 4*sqrt(lambda) of the region's second-order central moment eigenvalues (as in regionprops); "
                  "Aspect ratio = major/minor axis (>=1); roundness = 4A/(pi*major^2); circularity = 4*pi*A/P^2; "
                  "Area of objects with holes = outer ring - holes; perimeter = outer ring + holes"])
    rules = info.get("inclusion_rules") or {}
    if rules:
        lines.append(["Inclusion rules", json.dumps(rules, ensure_ascii=False)])
    image_ids = [r[0] for r in db.query(ImageStatistics.image_id).filter(
        ImageStatistics.statistics_task_id == statistics_task_id).distinct().all()]
    scales = {s.image_id: s for s in db.query(ImageScale).filter(
        ImageScale.image_id.in_(image_ids)).all()} if image_ids else {}
    for iid in image_ids:
        sc = scales.get(iid)
        if sc and sc.scale_bar_pixel_length and sc.scale_bar_real_length:
            info_sc = scale_info_from_row(sc)
            lines.append([f"Scale bar · {iid}",
                          f"{sc.calibration_method or 'not specified'}; {sc.scale_bar_real_length} {sc.scale_bar_unit or ''}"
                          f" = {sc.scale_bar_pixel_length} px; {info_sc.pixel_size_um} μm/px"
                          f"; reading source {sc.reading_source or 'not specified'}"
                          + (f"; to be checked: {sc.review_reason}" if sc.review_status == "needs_review" else "")])
        else:
            lines.append([f"Scale bar · {iid}", "not calibrated (physical values empty)"])
    return lines


def export_statistics_excel(statistics_task_id: str, level: str = "all") -> str:
    """Export Excel

    Args:
        statistics_task_id: statistics task ID
        level: object/image/sample/group/all

    Returns:
        file path relative to data/
    """
    from openpyxl import Workbook
    db = SessionLocal()
    try:
        wb = Workbook()
        ws_default = wb.active
        wb.remove(ws_default)

        if level in ("object", "all"):
            ws = wb.create_sheet("Objects")
            ws.append(["Object ID", "Image ID", "Class", "Source task", "Area (px)", "Area (μm²)",
                       "Major axis (μm)", "Minor axis (μm)", "Equivalent diameter (μm)", "Roundness", "Aspect ratio", "Confidence",
                       "Review", "Included", "μm/px", "Scale source", "Circularity", "Orientation (°)",
                       "Perimeter (px)", "Perimeter (μm)"])
            for r in db.query(MeasurementObject).filter(
                    MeasurementObject.statistics_task_id == statistics_task_id):
                ws.append([r.object_id, r.image_id, r.class_name, r.source_task_id, r.area_pixel,
                           r.area_real_um2, r.major_axis_um, r.minor_axis_um,
                           r.equivalent_diameter_um, r.roundness, r.aspect_ratio, r.confidence,
                           r.review_status, r.included, r.pixel_size_um, r.calibration_method,
                           r.circularity, r.orientation_deg,
                           r.perimeter_pixel, r.perimeter_real_um])

        if level in ("image", "all"):
            ws = wb.create_sheet("Image summary")
            ws.append(["Image ID", "Group", "Biological replicate", "Class", "Object count", "Total area (μm²)",
                       "Mean area (μm²)", "Median area (μm²)", "Mean major axis (μm)", "Mean roundness",
                       "Density (/μm²)", "Area fraction", "Quality", "Mean circularity", "Mean aspect ratio"])
            for r in db.query(ImageStatistics).filter(
                    ImageStatistics.statistics_task_id == statistics_task_id):
                ws.append([r.image_id, r.group_name, r.replicate_id, r.class_name or r.target_code,
                           r.object_count, r.total_area_um2, r.mean_area_um2, r.median_area_um2,
                           r.mean_major_axis_um, r.mean_roundness, r.object_density,
                           r.area_ratio, r.quality_flag, r.mean_circularity,
                           r.mean_aspect_ratio])

        if level in ("sample", "all"):
            ws = wb.create_sheet("Biological replicate summary")
            ws.append(["Replicate/unit", "Group", "Class", "Measure", "Summary method", "Image count", "Object count",
                       "Unit value", "Between-image SD", "Between-image SE", "Image median", "CV"])
            for r in db.query(SampleStatistics).filter(
                    SampleStatistics.statistics_task_id == statistics_task_id):
                ws.append([r.sample_id, r.group_name, r.class_name or r.target_code,
                           r.metric_name, r.summary_stat, r.image_count, r.object_count,
                           r.mean_value, r.sd_value, r.se_value, r.median_value, r.cv_value])

        if level in ("group", "all"):
            ws = wb.create_sheet("Group summary")
            ws.append(["Group", "Class", "Measure", "Statistical unit", "n", "Replicates", "Images", "Objects",
                       "Mean", "SD", "SE", "Median", "Min", "Max", "CV"])
            for r in db.query(GroupStatistics).filter(
                    GroupStatistics.statistics_task_id == statistics_task_id):
                ws.append([r.group_name, r.class_name or r.target_code, r.metric_name,
                           r.stat_unit, r.unit_n, r.sample_count, r.image_count,
                           r.object_count, r.mean_value, r.sd_value, r.se_value,
                           r.median_value, r.min_value, r.max_value, r.cv_value])

        ws = wb.create_sheet("Methods")
        ws.append(["Item", "Content"])
        for line in statistics_method_lines(db, statistics_task_id):
            ws.append(line)

        rel = os.path.join("exports", statistics_task_id,
                           f"stats_{statistics_task_id}.xlsx")
        abs_ = absolute_media_path(rel)
        os.makedirs(os.path.dirname(abs_), exist_ok=True)
        wb.save(abs_)
        sync_media_to_minio(rel)
        return rel
    finally:
        db.close()

def export_statistics_csv(statistics_task_id: str, level: str = "all") -> str:
    """Export CSV data tables.

    In all mode, object, image, replicate and group data are written into one CSV,
    distinguished by the section field; the trailing method section states the statistical unit, n, inclusion rules and scale bar sources.
    """
    db = SessionLocal()
    try:
        rel = os.path.join("exports", statistics_task_id,
                           f"stats_{statistics_task_id}_{level}.csv")
        abs_ = absolute_media_path(rel)
        os.makedirs(os.path.dirname(abs_), exist_ok=True)
        with open(abs_, "w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow([
                "section", "id", "image_id", "group_name", "class_name",
                "metric_name", "value", "area_um2", "major_axis_um",
                "roundness", "confidence", "object_count", "image_count",
                "mean", "sd", "median", "cv", "stat_unit", "n",
                "circularity", "aspect_ratio", "perimeter_um",
            ])
            if level in ("object", "all"):
                from services.stats_svc_common import _resolve_image_group_map
                task = (db.query(StatisticsTask)
                        .filter(StatisticsTask.statistics_task_id == statistics_task_id).first())
                gmap = _resolve_image_group_map(db, task) if task else {}
                for r in db.query(MeasurementObject).filter(
                        MeasurementObject.statistics_task_id == statistics_task_id):
                    writer.writerow([
                        "object", r.object_id, r.image_id, gmap.get(r.image_id, ""),
                        r.class_name, "area_real_um2", r.area_real_um2,
                        r.area_real_um2, r.major_axis_um, r.roundness,
                        r.confidence, "", "", "", "", "", "", "object", "",
                        r.circularity, r.aspect_ratio, r.perimeter_real_um,
                    ])
            if level in ("image", "all"):
                for r in db.query(ImageStatistics).filter(
                        ImageStatistics.statistics_task_id == statistics_task_id):
                    writer.writerow([
                        "image", r.image_id, r.image_id, r.group_name or "",
                        r.class_name or r.target_code or "", "mean_area_um2",
                        r.mean_area_um2, r.mean_area_um2, r.mean_major_axis_um,
                        r.mean_roundness, "", r.object_count, "",
                        r.mean_area_um2, "", r.median_area_um2, "", "image", "",
                        r.mean_circularity, r.mean_aspect_ratio,
                    ])
            if level in ("sample", "all"):
                for r in db.query(SampleStatistics).filter(
                        SampleStatistics.statistics_task_id == statistics_task_id):
                    writer.writerow([
                        "replicate", r.sample_id, "", r.group_name or "",
                        r.class_name or r.target_code or "", r.metric_name,
                        r.mean_value, "", "", "", "", r.object_count,
                        r.image_count, r.mean_value, r.sd_value,
                        r.median_value, r.cv_value, "", "",
                    ])
            if level in ("group", "all"):
                for r in db.query(GroupStatistics).filter(
                        GroupStatistics.statistics_task_id == statistics_task_id):
                    writer.writerow([
                        "group", r.group_name, "", r.group_name,
                        r.class_name or r.target_code or "", r.metric_name,
                        r.mean_value, "", "", "", "", r.object_count,
                        r.image_count, r.mean_value, r.sd_value,
                        r.median_value, r.cv_value, r.stat_unit or "", r.unit_n,
                    ])
            for k, v in statistics_method_lines(db, statistics_task_id):
                writer.writerow(["method", k, "", "", "", "", v])
        sync_media_to_minio(rel)
        return rel
    finally:
        db.close()

def export_statistics_ppt(statistics_task_id: str) -> str:
    """Export statistics results as PPT slides

    Args:
        statistics_task_id: statistics task ID
    Returns:
        file path relative to data/
    """
    from utils.class_name_util import display_label_for_class
    from utils.ppt_export import render_pptx

    db = SessionLocal()
    try:
        task = (db.query(StatisticsTask)
                .filter(StatisticsTask.statistics_task_id == statistics_task_id)
                .first())
        if not task:
            raise BizError(ERR_TASK_FAILED, "Statistics task does not exist", http_status=404)
        images = get_image_summary(db, statistics_task_id)
        groups = get_group_summary(db, statistics_task_id)
        slides: List[Dict[str, Any]] = []
        if images:
            bullets = []
            for row in images[:15]:
                cls = row.get("class_name") or ""
                cls_label = display_label_for_class(cls) if cls else "object"
                bullets.append(
                    f"{row['image_id']}: {cls_label} {row.get('object_count', 0)} objects, "
                    f"mean area {row.get('mean_area_um2')} μm²")
            slides.append({"title": "Image-level summary", "bullets": bullets})
        if groups:
            bullets = [
                (f"{row['group_name']} / {row.get('class_name') or ''} / {row['metric_name']}: "
                 f"mean={row.get('mean')}, SD={row.get('sd')}, "
                 f"n={row.get('unit_n')}({row.get('stat_unit') or ''})")
                for row in groups[:15]
            ]
            slides.append({"title": "Group statistics", "bullets": bullets})
        method = [f"{k}: {v}" for k, v in statistics_method_lines(db, statistics_task_id)
                  if not str(k).startswith(("Scale bar · ", "n · "))]
        if method:
            slides.append({"title": "Statistical methods", "bullets": method[:12]})
        if not slides:
            slides.append({"title": "Statistics results", "body": "No statistics data available"})
        rel = os.path.join(
            "exports", statistics_task_id,
            f"stats_{statistics_task_id}.pptx",
        )
        subtitle = task.target_code or task.analysis_task_id or "Quantitative statistics"
        render_pptx(
            absolute_media_path(rel),
            f"Statistics task {statistics_task_id}",
            slides,
            subtitle=subtitle,
        )
        sync_media_to_minio(rel)
        return rel
    finally:
        db.close()
