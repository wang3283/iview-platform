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
    _canonical_class,
    _derive_image_coverage_metrics,
    _fetch_detected_objects_for_statistics,
    _inclusion_rules_text,
    _resolve_target_codes,
    _source_task_ids,
    _statistics_image_ids,
    _image_field_area_um2,
    _load_scale_map,
    _metric_value,
    _resolve_groups_dict,
    _resolve_object_metrics,
    _collect_route_objects,
    _statistics_route,
)

def _image_class_row(items: List[DetectedObject],
                     metrics_map: Dict[str, Dict[str, Optional[float]]],
                     img: Optional[Image],
                     scale: Optional[ScaleInfo]) -> Dict[str, Any]:
    """Image-level measures for one image and one class; with no objects, object count / density are 0 and mean size is empty"""
    def _vals(key: str) -> List[float]:
        return [float(metrics_map[i.object_id][key]) for i in items
                if metrics_map[i.object_id].get(key) is not None]
    areas = _vals("area_real_um2")
    major = _vals("major_axis_um")
    minor = _vals("minor_axis_um")
    round_ = [float(i.roundness) for i in items if i.roundness is not None]
    circ = [float(i.circularity) for i in items if getattr(i, "circularity", None) is not None]
    aspect = [float(i.aspect_ratio) for i in items if i.aspect_ratio is not None]
    calibrated = bool(scale and scale.is_calibrated)
    total_area = float(np.sum(areas)) if areas else (0.0 if (calibrated and not items) else None)
    field_area = _image_field_area_um2(
        getattr(img, "width", None) if img else None,
        getattr(img, "height", None) if img else None,
        scale,
    )
    derived = _derive_image_coverage_metrics(len(items), total_area, field_area)
    return {
        "object_count": len(items),
        "total_area_um2": total_area,
        "mean_area_um2": float(np.mean(areas)) if areas else None,
        "median_area_um2": float(np.median(areas)) if areas else None,
        "area_ratio": derived["area_ratio"],
        "mean_major_axis_um": float(np.mean(major)) if major else None,
        "mean_minor_axis_um": float(np.mean(minor)) if minor else None,
        "mean_roundness": float(np.mean(round_)) if round_ else None,
        "mean_circularity": float(np.mean(circ)) if circ else None,
        "mean_aspect_ratio": float(np.mean(aspect)) if aspect else None,
        "object_density": derived["object_density"],
        "quality_flag": "ok" if calibrated else "uncalibrated",
    }


def execute_statistics(statistics_task_id: str,
                       progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """Run hierarchical summary: object snapshot -> image (per image per class) -> biological replicate -> group

    Args:
        statistics_task_id: statistics task ID
        progress_cb: progress callback

    Returns:
        {object_count, image_count, sample_count, group_count, stat_unit, warnings}
    """
    from collections import defaultdict
    from services import stats_core

    db = SessionLocal()
    try:
        task = db.query(StatisticsTask).filter(
            StatisticsTask.statistics_task_id == statistics_task_id).first()
        if not task:
            raise BizError(ERR_TASK_FAILED, "Statistics task does not exist")
        if task.status == "pending":
            task.status = "running"
            db.commit()
        cfg = dict(task.statistics_config or {})
        metric_name = cfg.get("metric", "area_real_um2")
        summary = cfg.get("summary_stat") if cfg.get("summary_stat") in ("mean", "median") else "mean"
        level = cfg.get("stat_level") or "auto"
        target_codes = [c for c in _resolve_target_codes(task.target_code, task.filter_config)
                        if not is_all_target_code(c)]

        route = _statistics_route(task)
        route_info = None
        if route:
            route_info = _collect_route_objects(db, task)
            objs = route_info["objs"]
            image_ids = route_info["image_ids"]
        else:
            objs = _fetch_detected_objects_for_statistics(db, task)
            image_ids = _statistics_image_ids(db, task, objs)
        img_map = {im.image_id: im for im in
                   (db.query(Image).filter(Image.image_id.in_(image_ids)).all() if image_ids else [])}
        image_ids = [i for i in image_ids if i in img_map]
        scale_map = _load_scale_map(db, image_ids)
        metrics_map: Dict[str, Dict[str, Optional[float]]] = {
            o.object_id: _resolve_object_metrics(o, scale_map.get(o.image_id)) for o in objs
        }
        obj_class = {o.object_id: _canonical_class(o.class_name, target_codes) for o in objs}
        classes = list(target_codes) or sorted(set(obj_class.values()))
        if not classes:
            classes = ["Unclassified"]

        # image -> experiment group (when there is no group set: species | tissue | treatment)
        groups_def = _resolve_groups_dict(db, task) or {}
        if not groups_def:
            groups_def = defaultdict(list)
            for iid in image_ids:
                im = img_map[iid]
                groups_def[f"{im.species or ''}|{im.tissue or ''}|{im.treatment or ''}"].append(iid)
            groups_def = dict(groups_def)
        pairs = [(g, iid) for g, ids in groups_def.items() for iid in ids if iid in img_map]

        # ====== Object-level snapshot (records scale bar and source task) ======
        (db.query(MeasurementObject)
           .filter(MeasurementObject.statistics_task_id == statistics_task_id)
           .delete(synchronize_session=False))
        for o in objs:
            m = metrics_map[o.object_id]
            sc = scale_map.get(o.image_id)
            db.add(MeasurementObject(
                measurement_id=f"MO-{uuid.uuid4().hex[:10]}",
                statistics_task_id=statistics_task_id,
                object_id=o.object_id,
                image_id=o.image_id,
                class_name=obj_class[o.object_id],
                source_task_id=o.task_id,
                pixel_size_um=sc.pixel_size_um if (sc and sc.is_calibrated) else None,
                calibration_method=sc.calibration_method if (sc and sc.is_calibrated) else None,
                area_pixel=o.area_pixel,
                area_real_um2=m.get("area_real_um2"),
                perimeter_pixel=o.perimeter_pixel,
                perimeter_real_um=m.get("perimeter_real_um"),
                major_axis_um=m.get("major_axis_um"),
                minor_axis_um=m.get("minor_axis_um"),
                equivalent_diameter_pixel=m.get("equivalent_diameter_pixel"),
                equivalent_diameter_um=m.get("equivalent_diameter_um"),
                roundness=o.roundness,
                aspect_ratio=o.aspect_ratio,
                circularity=o.circularity,
                orientation_deg=o.orientation_deg,
                confidence=o.confidence,
                review_status=o.review_status,
                included=o.included,
            ))

        # ====== Image level: one row per image per class ======
        for model in (ImageStatistics, SampleStatistics, GroupStatistics):
            (db.query(model)
               .filter(model.statistics_task_id == statistics_task_id)
               .delete(synchronize_session=False))
        by_img_cls: Dict[tuple, List[DetectedObject]] = defaultdict(list)
        for o in objs:
            by_img_cls[(o.image_id, obj_class[o.object_id])].append(o)
        group_of: Dict[str, str] = {}
        for g, iid in pairs:
            group_of.setdefault(iid, g)
        img_cls_rows: Dict[tuple, Dict[str, Any]] = {}
        image_classes = (route_info or {}).get("image_classes")
        class_skipped: Dict[str, List[str]] = defaultdict(list)
        for iid in image_ids:
            im = img_map[iid]
            for cls in classes:
                if image_classes is not None and cls not in (image_classes.get(iid) or ()):
                    class_skipped[cls].append(iid)
                    continue
                row = _image_class_row(by_img_cls.get((iid, cls), []), metrics_map,
                                       im, scale_map.get(iid))
                img_cls_rows[(iid, cls)] = row
                db.add(ImageStatistics(
                    stat_id=f"IS-{uuid.uuid4().hex[:10]}",
                    statistics_task_id=statistics_task_id,
                    image_id=iid,
                    target_code=cls,
                    class_name=cls,
                    group_name=group_of.get(iid),
                    replicate_id=(im.replicate_id or None),
                    **row,
                ))

        # ====== Biological replicate level / group level ======
        warnings: List[str] = list(route_info["warnings"]) if route_info else []
        for cls, iids in class_skipped.items():
            names = [img_map[i].image_name or i for i in iids]
            warnings.append(f"[{cls}] {len(iids)} images belong to annotation tasks without this class; not counted for this class (not counted as 0): "
                            + ", ".join(names[:10]) + (" etc." if len(names) > 10 else ""))
        from utils.scale_guard import scale_review_pending
        review_ids = scale_review_pending(db, image_ids)
        if review_ids:
            names = [img_map[i].image_name or i for i in review_ids if i in img_map]
            warnings.append(
                f"{len(review_ids)} images have a scale bar pending verification; physical measures may be inaccurate: "
                + ", ".join(names[:10]) + (" etc." if len(names) > 10 else "")
            )
        if not (task.filter_config or {}).get("only_reviewed"):
            unreviewed_ai = sum(1 for o in objs
                                if (o.source or "ai") in ("ai", "ai_prelabel")
                                and (o.review_status or "pending") != "accepted")
            if unreviewed_ai:
                warnings.append(
                    f"Included {unreviewed_ai} / {len(objs)} AI predicted objects never edited by a person; "
                    "to use only manual annotations / corrections or approved objects, check \"Reviewed objects only\" and summarize again")
        stat_unit = None
        sample_count = 0
        for cls in classes:
            unit_rows = []
            for g, iid in pairs:
                if (iid, cls) not in img_cls_rows:
                    continue
                items = by_img_cls.get((iid, cls), [])
                obj_vals = [v for v in (_metric_value(o, metrics_map[o.object_id], metric_name)
                                        for o in items) if v is not None]
                irow = img_cls_rows[(iid, cls)]
                unit_rows.append({
                    "image_id": iid, "group": g,
                    "replicate_id": img_map[iid].replicate_id,
                    "value": stats_core.image_metric_value(
                        metric_name, obj_vals, irow.get(metric_name), summary),
                    "object_values": obj_vals,
                    "object_count": len(items),
                })
            agg = stats_core.build_unit_values(
                unit_rows, level="image" if level == "image" else "auto", summary=summary)
            stat_unit = agg["unit"]
            for w in agg["warnings"]:
                msg = f"[{cls}] {w}" if len(classes) > 1 else w
                if msg not in warnings:
                    warnings.append(msg)
            for g, units in agg["units"].items():
                g_rows = [r for r in unit_rows if r["group"] == g]
                for u in units:
                    if agg["unit"] == stats_core.UNIT_REPLICATE:
                        members = [r for r in g_rows
                                   if str(r["replicate_id"] or "").strip() == u["unit_id"]]
                    else:
                        members = [r for r in g_rows if r["image_id"] == u["unit_id"]]
                    member_vals = [r["value"] for r in members if r["value"] is not None]
                    d = stats_core.describe(member_vals)
                    db.add(SampleStatistics(
                        sample_stat_id=f"SS-{uuid.uuid4().hex[:10]}",
                        statistics_task_id=statistics_task_id,
                        sample_id=u["unit_id"],
                        group_name=g,
                        class_name=cls,
                        target_code=cls,
                        metric_name=metric_name,
                        summary_stat=summary,
                        image_count=len(members),
                        valid_image_count=len(member_vals),
                        object_count=sum(r["object_count"] for r in members),
                        mean_value=u["value"],
                        sd_value=d["sd"],
                        se_value=d["se"],
                        median_value=d["median"],
                        cv_value=d["cv"],
                    ))
                    sample_count += 1
                d = stats_core.describe(agg["groups"].get(g) or [])
                reps = {str(r["replicate_id"]).strip() for r in g_rows
                        if str(r["replicate_id"] or "").strip()}
                db.add(GroupStatistics(
                    group_stat_id=f"GS-{uuid.uuid4().hex[:10]}",
                    statistics_task_id=statistics_task_id,
                    group_name=g,
                    class_name=cls,
                    target_code=cls,
                    metric_name=metric_name,
                    stat_unit=agg["unit"],
                    unit_n=d["n"],
                    summary_stat=summary,
                    sample_count=len(reps),
                    image_count=len(g_rows),
                    object_count=sum(r["object_count"] for r in g_rows),
                    mean_value=d["mean"],
                    sd_value=d["sd"],
                    se_value=d["se"],
                    median_value=d["median"],
                    min_value=d["min"],
                    max_value=d["max"],
                    cv_value=d["cv"],
                ))

        cfg["run_info"] = {
            "stat_unit": stat_unit,
            "summary_stat": summary,
            "metric": metric_name,
            "classes": classes,
            "warnings": warnings,
            "scale_review_image_ids": review_ids,
            "inclusion_rules": _inclusion_rules_text(task),
            "route": route or "legacy",
            "excluded_images": route_info["excluded"] if route_info else None,
            "image_source_task": route_info["image_source"] if route_info else None,
            "class_excluded_images": dict(class_skipped) if route_info else None,
            "image_count": len(image_ids),
            "object_count": len(objs),
            "executed_at": datetime.now().isoformat(timespec="seconds"),
        }
        task.statistics_config = cfg
        task.status = "completed"
        db.commit()
        return {
            "object_count": len(objs),
            "image_count": len(image_ids),
            "sample_count": sample_count,
            "group_count": len(groups_def),
            "stat_unit": stat_unit,
            "warnings": warnings,
        }
    finally:
        db.close()
