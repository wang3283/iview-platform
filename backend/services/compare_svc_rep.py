"""compare_svc_rep — split from compare_service (behavior unchanged)"""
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

from services.compare_svc_common import _resolve_group_config_for_stats

def recommend_representative(db: Session, comparison_task_id: str, *,
                             top_k: int = 2,
                             min_quality: float = 0.5) -> Dict[str, Any]:
    """Strategy: close to the group mean + high confidence + QC passed;
    recommend top_k representative images for each group.

    Args:
        db: Session
        comparison_task_id: comparison task ID
        top_k: number returned per group
        min_quality: minimum IQA / heuristic quality score threshold
    Returns:
        {group_name: [{image_id, mean_distance_score, quality_score, reason}]}
    """
    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task not found", http_status=404)
    groups: Dict[str, List[str]] = _resolve_group_config_for_stats(
        db, cmp_task.statistics_task_id, cmp_task.group_config or {}
    )
    metric = (cmp_task.metric_config or ["area_real_um2"])[0]
    stats_task_id = cmp_task.statistics_task_id

    # Clear old recommendations
    (db.query(RepresentativeImage)
       .filter(RepresentativeImage.comparison_task_id == comparison_task_id)
       .delete(synchronize_session=False))

    result: Dict[str, List[Dict[str, Any]]] = {}
    metric_col_map = {
        "area_real_um2": ImageStatistics.mean_area_um2,
        "object_count": ImageStatistics.object_count,
        "major_axis_um": ImageStatistics.mean_major_axis_um,
        "roundness": ImageStatistics.mean_roundness,
        "circularity": ImageStatistics.mean_circularity,
        "aspect_ratio": ImageStatistics.mean_aspect_ratio,
    }
    target_col = metric_col_map.get(metric, ImageStatistics.mean_area_um2)
    from services.stats_svc_tests import list_task_classes
    task_classes = list_task_classes(db, stats_task_id)

    for group_name, image_ids in groups.items():
        if not image_ids:
            continue
        rows = (db.query(ImageStatistics)
                .filter(ImageStatistics.statistics_task_id == stats_task_id,
                        ImageStatistics.image_id.in_(image_ids))
                .all())
        if len(task_classes) > 1:
            rows = [r for r in rows if (r.class_name or r.target_code) == task_classes[0]]
        valid = [(r.image_id, float(getattr(r, target_col.key)))
                 for r in rows if getattr(r, target_col.key) is not None]
        if not valid:
            continue
        mean_val = float(np.mean([v for _, v in valid]))

        # Fetch quality / scale
        qs = {q.image_id: q for q in
              db.query(ImageQuality)
                .filter(ImageQuality.image_id.in_([x for x, _ in valid]))
                .all()}
        scales = {s.image_id: s for s in
                  db.query(ImageScale)
                    .filter(ImageScale.image_id.in_([x for x, _ in valid]))
                    .all()}

        scored: List[Dict[str, Any]] = []
        for image_id, value in valid:
            distance = abs(value - mean_val) / (abs(mean_val) + 1e-9)
            q = qs.get(image_id)
            quality_score = float(q.iqa_score) if q and q.iqa_score is not None else (
                _empirical_quality_score(q) if q else 0.5)
            calibrated = bool(scales.get(image_id) and scales[image_id].pixel_size_um)
            quality_pass = (q.quality_status == "pass") if q else False
            if quality_score < min_quality:
                continue
            # Composite score: low distance + high quality + calibrated + QC pass
            composite = (1.0 - min(distance, 1.0)) * 0.6 + quality_score * 0.3 + \
                        (0.05 if calibrated else 0) + (0.05 if quality_pass else 0)
            reason = f"distance to mean {distance:.3f}, quality {quality_score:.2f}, " \
                     f"calibrated={calibrated}, QC={quality_pass}"
            scored.append({
                "image_id": image_id,
                "mean_distance_score": distance,
                "quality_score": quality_score,
                "composite": composite,
                "reason": reason,
            })
        scored.sort(key=lambda x: -x["composite"])
        top = scored[:top_k]
        for item in top:
            db.add(RepresentativeImage(
                representative_id=f"RP-{uuid.uuid4().hex[:8]}",
                comparison_task_id=comparison_task_id,
                group_name=group_name,
                image_id=item["image_id"],
                reason=item["reason"],
                mean_distance_score=item["mean_distance_score"],
                quality_score=item["quality_score"],
                review_status="auto",
            ))
        # Add thumbnail URLs for the front end
        thumbs = {im.image_id: im.thumbnail_path for im in
                  db.query(Image)
                    .filter(Image.image_id.in_([x["image_id"] for x in top]))
                    .all()}
        for item in top:
            item["thumbnail_url"] = (
                to_media_url(thumbs[item["image_id"]])
                if thumbs.get(item["image_id"]) else None)
        result[group_name] = top
    db.commit()
    return result

def _empirical_quality_score(q: ImageQuality) -> float:
    """Aggregate four heuristic measures into a 0-1 quality score (fallback)."""
    parts = []
    for v in (q.sharpness_score, q.contrast_score,
              q.brightness_score, q.noise_score):
        if v is None:
            continue
        parts.append(min(1.0, max(0.0, float(v))))
    return float(sum(parts) / len(parts)) if parts else 0.5

def upsert_figure_template(db: Session, *, template_name: str,
                           chart_config: Dict[str, Any],
                           layout_config: Optional[Dict[str, Any]] = None,
                           target_code: Optional[str] = None,
                           microscope_code: Optional[str] = None,
                           description: Optional[str] = None,
                           created_by: str = "system") -> str:
    """Add / overwrite a visualization template."""
    template_id = f"FT-{uuid.uuid4().hex[:8]}"
    db.add(FigureTemplate(
        template_id=template_id,
        template_name=template_name,
        target_code=target_code,
        microscope_code=microscope_code,
        chart_config=chart_config,
        layout_config=layout_config or {},
        description=description,
        created_by=created_by,
    ))
    db.commit()
    return template_id

def list_figure_templates(db: Session,
                          target_code: Optional[str] = None,
                          microscope_code: Optional[str] = None,
                          user: Optional[dict] = None,
                          ) -> List[Dict[str, Any]]:
    """List visualization templates, filterable by target / microscope."""
    from services.research_group_service import is_platform_operator, related_user_ids

    q = db.query(FigureTemplate)
    if target_code:
        q = q.filter(FigureTemplate.target_code == target_code)
    if microscope_code:
        q = q.filter(FigureTemplate.microscope_code == microscope_code)
    if user is not None and not is_platform_operator(user):
        uids = related_user_ids(db, user) or []
        if not uids:
            return []
        q = q.filter(FigureTemplate.created_by.in_(uids))
    rows = q.order_by(FigureTemplate.id.desc()).all()
    return [
        {
            "template_id": r.template_id,
            "template_name": r.template_name,
            "target_code": r.target_code,
            "microscope_code": r.microscope_code,
            "chart_config": r.chart_config,
            "layout_config": r.layout_config,
            "description": r.description,
        }
        for r in rows
    ]

def list_representative(db: Session, comparison_task_id: str
                        ) -> Dict[str, List[Dict[str, Any]]]:
    """Read the saved representative-image recommendations."""
    rows = (db.query(RepresentativeImage)
            .filter(RepresentativeImage.comparison_task_id == comparison_task_id)
            .all())
    if not rows:
        return {}
    image_ids = [r.image_id for r in rows]
    thumbs = {im.image_id: im.thumbnail_path for im in
              db.query(Image).filter(Image.image_id.in_(image_ids)).all()}
    result: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        result.setdefault(r.group_name or "", []).append({
            "image_id": r.image_id,
            "thumbnail_url": (to_media_url(thumbs[r.image_id])
                              if thumbs.get(r.image_id) else None),
            "reason": r.reason,
            "mean_distance_score": r.mean_distance_score,
            "quality_score": r.quality_score,
            "review_status": r.review_status,
        })
    return result

