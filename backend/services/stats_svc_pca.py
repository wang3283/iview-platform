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
    _image_field_area_um2,
    _load_scale_map,
    _resolve_groups_dict,
)

_PCA_FEATURE_FIELDS = (
    "object_count",
    "total_area_um2",
    "mean_area_um2",
    "median_area_um2",
    "mean_major_axis_um",
    "mean_roundness",
    "object_density",
)

_PCA_FEATURE_LABELS = {
    "object_count": "Object count",
    "total_area_um2": "Total area",
    "mean_area_um2": "Mean area",
    "median_area_um2": "Median area",
    "mean_major_axis_um": "Mean major axis",
    "mean_roundness": "Mean roundness",
    "object_density": "Object density",
}

def _pca_feature_value(row: ImageStatistics, field: str,
                       field_area_um2: Optional[float]) -> Optional[float]:
    """Read PCA features; object_density / area_ratio are computed from the field-of-view area when missing"""
    val = getattr(row, field, None)
    if val is not None:
        return float(val)
    if not field_area_um2 or field_area_um2 <= 0:
        return None
    if field == "object_density" and row.object_count is not None:
        return float(row.object_count) / field_area_um2
    if field == "area_ratio" and row.total_area_um2 is not None:
        return float(row.total_area_um2) / field_area_um2
    return None

def _load_image_field_area_map(db: Session,
                              image_ids: List[str]) -> Dict[str, Optional[float]]:
    """Batch-compute image_id -> field-of-view area (um^2)"""
    if not image_ids:
        return {}
    imgs = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
    scale_map = _load_scale_map(db, image_ids)
    out: Dict[str, Optional[float]] = {}
    for img in imgs:
        out[img.image_id] = _image_field_area_um2(
            img.width, img.height, scale_map.get(img.image_id))
    return out

def _build_pca_matrix(db: Session, rows: List[ImageStatistics]
                      ) -> tuple[List[List[float]], List[Dict[str, Any]], List[str]]:
    """Build the PCA feature matrix; auto-fills object_density and drops dimensions with too few valid samples"""
    min_samples = 3
    field_area_map = _load_image_field_area_map(
        db, [r.image_id for r in rows if r.image_id])

    candidates = list(_PCA_FEATURE_FIELDS)
    active_fields = candidates[:]
    while active_fields:
        matrix: List[List[float]] = []
        meta: List[Dict[str, Any]] = []
        for row in rows:
            values = []
            valid = True
            for field in active_fields:
                area = field_area_map.get(row.image_id)
                val = _pca_feature_value(row, field, area)
                if val is None:
                    valid = False
                    break
                values.append(val)
            if not valid:
                continue
            matrix.append(values)
            meta.append({
                "image_id": row.image_id,
                "object_count": row.object_count,
                "mean_area_um2": row.mean_area_um2,
                "mean_roundness": row.mean_roundness,
            })
        if len(matrix) >= min_samples:
            return matrix, meta, active_fields
        if len(active_fields) <= 2:
            break
        # Drop object_density first (often not stored for older tasks)
        drop = "object_density" if "object_density" in active_fields else active_fields[-1]
        active_fields = [f for f in active_fields if f != drop]

    return [], [], active_fields

def compute_pca_clustering(db: Session, statistics_task_id: str, *,
                           n_clusters: Optional[int] = None,
                           n_components: int = 2,
                           label_mode: str = "cluster",
                           locale: Optional[str] = None,
                           ) -> Dict[str, Any]:
    """Run PCA + KMeans clustering on the image-level measures of a statistics task; returns an ECharts scatter option (points are kept too)

    Args:
        db: Session
        statistics_task_id: statistics task ID
        n_clusters: number of KMeans clusters; defaults to config
        n_components: number of PCA components (the front end scatter uses PC1/PC2)
    Returns:
        {statistics_task_id, n_samples, features, explained_variance, points, chart_config}
    """
    import config
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.preprocessing import StandardScaler

    from utils.chart_locale import ChartLocale

    L = ChartLocale(locale)
    task = (db.query(StatisticsTask)
            .filter(StatisticsTask.statistics_task_id == statistics_task_id)
            .first())
    if not task:
        raise BizError(ERR_TASK_FAILED, "Statistics task not found", http_status=404)

    rows = (db.query(ImageStatistics)
            .filter(ImageStatistics.statistics_task_id == statistics_task_id)
            .all())
    from services.stats_svc_tests import list_task_classes
    task_classes = list_task_classes(db, statistics_task_id)
    if len(task_classes) > 1:
        rows = [r for r in rows if (r.class_name or r.target_code) == task_classes[0]]
    max_samples = int(getattr(config, "PCA_CLUSTER_MAX_SAMPLES", 500))
    if len(rows) > max_samples:
        rows = rows[:max_samples]

    if len(rows) < 3:
        return {
            "statistics_task_id": statistics_task_id,
            "n_samples": len(rows),
            "n_clusters": 0,
            "status": "insufficient_data",
            "message": L.pca_insufficient_message(),
            "features": list(_PCA_FEATURE_FIELDS),
            "explained_variance": [],
            "points": [],
            "chart_type": "echarts",
            "chart_config": None,
        }

    matrix, meta, feature_fields = _build_pca_matrix(db, rows)
    if len(matrix) < 3:
        return {
            "statistics_task_id": statistics_task_id,
            "n_samples": len(matrix),
            "n_clusters": 0,
            "status": "insufficient_data",
            "message": L.pca_matrix_insufficient(),
            "features": feature_fields or list(_PCA_FEATURE_FIELDS),
            "explained_variance": [],
            "points": [],
            "chart_type": "echarts",
            "chart_config": None,
        }

    x = np.array(matrix, dtype=float)
    scaler = StandardScaler()
    x_scaled = scaler.fit_transform(x)
    n_comp = min(max(n_components, 2), x_scaled.shape[0], x_scaled.shape[1])
    pca = PCA(n_components=n_comp)
    coords = pca.fit_transform(x_scaled)

    points: List[Dict[str, Any]] = []
    for idx, item in enumerate(meta):
        point = {
            **item,
            "pc1": round(float(coords[idx, 0]), 6),
            "pc2": round(float(coords[idx, 1]), 6) if n_comp > 1 else 0.0,
        }
        if n_comp > 2:
            point["pc3"] = round(float(coords[idx, 2]), 6)
        points.append(point)

    palette = [
        "#0072B2", "#E69F00", "#009E73", "#CC79A7",
        "#56B4E9", "#D55E00", "#F0E442", "#999999",
    ]
    series: List[Dict[str, Any]] = []
    use_group = (label_mode or "cluster").strip().lower() == "group"
    k = 0

    if use_group:
        groups_def = _resolve_groups_dict(db, task) or {}
        image_to_group: Dict[str, str] = {}
        for gname, ids in groups_def.items():
            for iid in (ids or []):
                if iid:
                    image_to_group[str(iid)] = str(gname)
        for pt in points:
            pt["group"] = image_to_group.get(pt["image_id"])
        group_names = sorted(
            {pt["group"] for pt in points if pt.get("group")},
            key=lambda x: str(x),
        )
        if not group_names:
            use_group = False
        else:
            for gi, gname in enumerate(group_names):
                subset = [pt for pt in points if pt.get("group") == gname]
                if not subset:
                    continue
                color = palette[gi % len(palette)]
                series.append({
                    "name": gname,
                    "type": "scatter",
                    "symbolSize": 10,
                    "itemStyle": {"color": color, "opacity": 0.85},
                    "data": [
                        {
                            "value": [pt["pc1"], pt["pc2"]],
                            "image_id": pt["image_id"],
                            "group": pt.get("group"),
                        }
                        for pt in subset
                    ],
                })
            k = len(group_names)

    if not use_group:
        k_default = int(getattr(config, "PCA_CLUSTER_DEFAULT_K", 3))
        k = n_clusters or k_default
        k = max(2, min(k, len(matrix)))
        km = KMeans(n_clusters=k, random_state=42, n_init=10)
        labels = km.fit_predict(x_scaled)
        for idx, pt in enumerate(points):
            pt["cluster"] = int(labels[idx])
        for cluster_id in range(k):
            subset = [pt for pt in points if pt.get("cluster") == cluster_id]
            if not subset:
                continue
            color = palette[cluster_id % len(palette)]
            series.append({
                "name": f"Cluster {cluster_id + 1}",
                "type": "scatter",
                "symbolSize": 10,
                "itemStyle": {"color": color, "opacity": 0.85},
                "data": [
                    {
                        "value": [pt["pc1"], pt["pc2"]],
                        "image_id": pt["image_id"],
                        "cluster": pt.get("cluster"),
                    }
                    for pt in subset
                ],
            })

    ev = [round(float(v), 4) for v in pca.explained_variance_ratio_.tolist()]
    pc1 = f"PC1 ({ev[0] * 100:.1f}%)" if ev else "PC1"
    pc2 = f"PC2 ({ev[1] * 100:.1f}%)" if len(ev) > 1 else "PC2"
    legend = [s["name"] for s in series]
    chart_config = {
        "engine": "echarts",
        "title": {
            "text": L.pca_title(by_group=use_group, k=k, n=len(points)),
            "left": "center",
            "textStyle": {"fontSize": 13},
        },
        "tooltip": {"trigger": "item"},
        "legend": {"data": legend, "top": 28, "type": "scroll"},
        "grid": {"left": 56, "right": 28, "top": 72, "bottom": 48},
        "xAxis": {
            "type": "value",
            "name": pc1,
            "nameLocation": "middle",
            "nameGap": 28,
            "scale": True,
        },
        "yAxis": {
            "type": "value",
            "name": pc2,
            "nameLocation": "middle",
            "nameGap": 40,
            "scale": True,
        },
        "series": series,
    }

    return {
        "statistics_task_id": statistics_task_id,
        "n_samples": len(points),
        "n_clusters": k,
        "label_mode": "group" if use_group else "cluster",
        "n_components": n_comp,
        "features": feature_fields,
        "feature_labels": [_PCA_FEATURE_LABELS.get(f, f) for f in feature_fields],
        "explained_variance": ev,
        "points": points,
        "chart_type": "echarts",
        "chart_config": chart_config,
    }
