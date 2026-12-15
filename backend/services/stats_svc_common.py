import csv
import re
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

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
from utils.errors import BizError, ERR_PARAM_INVALID, ERR_SCALE_MISSING, ERR_STATS_NO_DATA, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, sync_media_to_minio
from utils.log_util import get_logger
from services.research_group_service import apply_statistics_task_scope, ensure_user_can_access_statistics_task
from utils.scale_util import ScaleInfo, pixel_area_to_um2, pixel_to_um, scale_info_from_row


logger = get_logger("stats_service")

def _detect_source_task(db: Session, task_id: str):
    """Resolve source tasks: AI analysis task or annotation task (objects all store detected_object.task_id)"""
    from models.mysql.annotation import AnnotationTask
    if not task_id:
        return None, None
    ai = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if ai:
        return "ai", ai
    ann = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if ann:
        return "annotation", ann
    return None, None

def _source_task_meta(db: Session, task_id: str) -> Dict[str, Any]:
    """Display name and type of a source task"""
    kind, obj = _detect_source_task(db, task_id)
    if not obj:
        return {"task_type": "unknown", "task_name": task_id or ""}
    return {
        "task_type": kind,
        "task_name": getattr(obj, "task_name", None) or task_id,
    }

def _image_ids_for_source_task(db: Session, task_id: str) -> List[str]:
    """All image_ids associated with the source task"""
    kind, obj = _detect_source_task(db, task_id)
    if not obj:
        return []
    raw = getattr(obj, "image_ids_json", None) or []
    if isinstance(raw, str):
        return [s.strip() for s in raw.split(",") if s.strip()]
    return [str(i).strip() for i in raw if str(i).strip()]

def get_source_task_hints(db: Session, task_id: str) -> Dict[str, Any]:
    """Unified read of AI / annotation task classes, object counts and scale bar state for the statistics page"""
    kind, obj = _detect_source_task(db, task_id)
    if not obj:
        raise BizError(ERR_TASK_FAILED, "Source task does not exist", http_status=404)

    from utils.scale_guard import check_images_scale_status

    image_ids = _image_ids_for_source_task(db, task_id)
    scale_status = check_images_scale_status(db, image_ids)

    q = db.query(DetectedObject).filter(
        DetectedObject.task_id == task_id,
        DetectedObject.included.is_(True),
        DetectedObject.review_status != "rejected",
    )
    objs = q.all()
    classes = sorted({
        (o.class_name or "").strip()
        for o in objs
        if (o.class_name or "").strip()
    })

    meta = _source_task_meta(db, task_id)
    return {
        "task_id": task_id,
        "task_type": meta["task_type"],
        "task_name": meta["task_name"],
        "detected_classes": classes,
        "object_count": len(objs),
        "image_count": len({o.image_id for o in objs if o.image_id}),
        "scale_status": scale_status,
    }

def _apply_detected_object_filters(q, flt: Dict[str, Any],
                                   target_codes: List[str]):
    """Apply class, confidence, review and inclusion filters to a DetectedObject query"""
    from utils.class_name_util import class_names_for_targets
    variants = class_names_for_targets(target_codes)
    if variants:
        if len(variants) == 1:
            q = q.filter(DetectedObject.class_name == variants[0])
        else:
            q = q.filter(DetectedObject.class_name.in_(variants))
    if flt.get("min_confidence") is not None:
        q = q.filter(DetectedObject.confidence >= float(flt["min_confidence"]))
    if flt.get("only_reviewed"):
        # Manual annotations / manual corrections, or approved AI; excludes AI predictions never edited by a person
        q = q.filter(or_(
            DetectedObject.source.in_(("manual", "corrected")),
            DetectedObject.review_status == "accepted",
        ))
    if flt.get("only_included", True):
        q = q.filter(DetectedObject.included.is_(True))
    q = q.filter(DetectedObject.review_status != "rejected")
    return q

def _source_task_ids(task: StatisticsTask) -> List[str]:
    """Source task list of the statistics (statistics_config.source_task_ids explicit multi-select, else analysis_task_id)"""
    cfg = task.statistics_config or {}
    raw = cfg.get("source_task_ids")
    ids: List[str] = []
    if isinstance(raw, list):
        ids = [str(t).strip() for t in raw if str(t or "").strip()]
    if not ids and (task.analysis_task_id or "").strip():
        ids = [task.analysis_task_id.strip()]
    return list(dict.fromkeys(ids))


# ====== Two statistics routes ======
def _source_task_ids_from_cfg(analysis_task_id: str,
                              statistics_config: Optional[Dict[str, Any]]) -> List[str]:
    """Source task list when creating a task: main source + statistics_config.source_task_ids (deduplicated, order kept)"""
    ids = [str(analysis_task_id or "").strip()]
    for t in (statistics_config or {}).get("source_task_ids") or []:
        ids.append(str(t or "").strip())
    return list(dict.fromkeys(i for i in ids if i))


ROUTE_ANNOTATION = "annotation"   # Annotated images: only manual annotations from annotation tasks, no model predictions
ROUTE_MODEL = "model"             # Model segmentation: only results of the selected AI tasks, no manual annotation tasks


def _statistics_route(task: StatisticsTask) -> Optional[str]:
    """Statistics route; tasks created before routes existed have none, return None and run under the original rules"""
    r = str((task.statistics_config or {}).get("route") or "").strip()
    return r if r in (ROUTE_ANNOTATION, ROUTE_MODEL) else None


def _human_object_clause():
    """Objects that are manual annotations / manual corrections / approved (same definition as only_reviewed)"""
    return or_(
        DetectedObject.source.in_(("manual", "corrected")),
        DetectedObject.review_status == "accepted",
    )


def _route_for_sources(db: Session, source_ids: List[str]) -> str:
    """Determine the route from source task types; error when annotation and AI tasks are mixed"""
    kinds = set()
    for tid in source_ids:
        kind, obj = _detect_source_task(db, tid)
        if not obj:
            raise BizError(ERR_TASK_FAILED, f"Source task does not exist: {tid} (AI analysis tasks and annotation tasks are supported)")
        kinds.add(kind)
    if kinds == {"annotation"}:
        return ROUTE_ANNOTATION
    if kinds == {"ai"}:
        return ROUTE_MODEL
    raise BizError(
        ERR_PARAM_INVALID,
        "Manual annotations (annotation tasks) and model results (AI tasks) cannot be in the same statistics; create separate statistics",
    )


def _group_image_ids(groups_def: Optional[Dict[str, List[str]]]) -> List[str]:
    """All image_ids in the groups (order kept, deduplicated)"""
    return list(dict.fromkeys(
        str(i).strip()
        for ids in (groups_def or {}).values()
        for i in (ids or [])
        if i and str(i).strip()
    ))


def _route_candidate_image_ids(db: Session, source_ids: List[str],
                               groups_def: Optional[Dict[str, List[str]]]) -> List[str]:
    """Candidate images for statistics: images in the groups when groups exist, otherwise images of each source task"""
    if _groups_dict_has_members(groups_def):
        return _group_image_ids(groups_def)
    ids: List[str] = []
    for tid in source_ids:
        ids.extend(_image_ids_for_source_task(db, tid))
    return list(dict.fromkeys(ids))


def _annotation_tasks_by_image(db: Session, image_ids: List[str]) -> Dict[str, Dict[str, int]]:
    """Number of manual objects per image in each annotation task (ignoring class): { image_id: { annotation_task_id: n } }"""
    from models.mysql.annotation import AnnotationTask
    if not image_ids:
        return {}
    rows = (
        db.query(DetectedObject.image_id, DetectedObject.task_id,
                 sa_func.count(DetectedObject.id))
        .filter(
            DetectedObject.image_id.in_(image_ids),
            DetectedObject.included.isnot(False),
            DetectedObject.review_status != "rejected",
            _human_object_clause(),
        )
        .group_by(DetectedObject.image_id, DetectedObject.task_id)
        .all()
    )
    task_ids = {r[1] for r in rows if r[1]}
    ann_ids = {
        r[0] for r in db.query(AnnotationTask.task_id)
        .filter(AnnotationTask.task_id.in_(task_ids)).all()
    } if task_ids else set()
    out: Dict[str, Dict[str, int]] = {}
    for iid, tid, n in rows:
        if tid in ann_ids and n:
            out.setdefault(iid, {})[tid] = int(n)
    return out


def _annotation_task_classes(db: Session, task_ids, target_codes: List[str]) -> Dict[str, set]:
    """Which classes each annotation task has annotated: the task target classes (target_codes) + classes actually used by manual objects in the task

    Returns a set of normalized class names for statistics { annotation_task_id: {class} }.
    """
    from models.mysql.annotation import AnnotationTask
    ids = [t for t in dict.fromkeys(task_ids or []) if t]
    out: Dict[str, set] = {t: set() for t in ids}
    if not ids:
        return out
    for tid, codes in (db.query(AnnotationTask.task_id, AnnotationTask.target_codes)
                       .filter(AnnotationTask.task_id.in_(ids)).all()):
        for c in re.split(r"[,;]", str(codes or "")):
            c = c.strip()
            if c and not is_all_target_code(c):
                out.setdefault(tid, set()).add(_canonical_class(c, target_codes))
    rows = (db.query(DetectedObject.task_id, DetectedObject.class_name)
            .filter(DetectedObject.task_id.in_(ids),
                    DetectedObject.included.isnot(False),
                    DetectedObject.review_status != "rejected",
                    _human_object_clause())
            .distinct().all())
    for tid, cname in rows:
        out.setdefault(tid, set()).add(_canonical_class(cname, target_codes))
    return out


def _pick_annotation_task(counts: Dict[str, int], preferred: List[str]) -> Optional[str]:
    """When an image has several annotation tasks: take the selected source tasks first (in order), otherwise the task with the most manual objects (the newer one on ties)"""
    for tid in preferred:
        if counts.get(tid):
            return tid
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]


def _collect_route_objects(db: Session, task: StatisticsTask) -> Dict[str, Any]:
    """Get objects and images by route (statistics tasks created with routes)

    annotation: only manual objects from annotation tasks (manual / corrected / approved), no model predictions;
        one annotation task per image (selected source tasks first); images without manual annotation are excluded, not counted as 0;
        the confidence threshold and "reviewed only" have no effect on manual objects.
    model: only objects of the selected AI tasks; images outside those tasks are excluded;
        images with no detections inside the tasks count as 0 (the model really found nothing).
    Both routes exclude images whose scale bar is not calibrated.
    annotation also returns image_classes: per image, the classes that may count as 0 (classes of its annotation task); other classes are not counted for that image.
    """
    route = _statistics_route(task)
    source_ids = _source_task_ids(task)
    flt = task.filter_config or {}
    target_codes = _resolve_target_codes(task.target_code, flt)
    groups_def = _resolve_groups_dict(db, task) or {}
    candidate_ids = _route_candidate_image_ids(db, source_ids, groups_def)
    excluded: Dict[str, List[str]] = {"not_annotated": [], "not_in_source": [], "uncalibrated": []}
    image_source: Dict[str, str] = {}
    multi_annotation: Dict[str, List[str]] = {}
    objs: List[DetectedObject] = []
    image_classes: Optional[Dict[str, List[str]]] = None

    if route == ROUTE_ANNOTATION:
        per_image = _annotation_tasks_by_image(db, candidate_ids)
        for iid in candidate_ids:
            counts = per_image.get(iid) or {}
            tid = _pick_annotation_task(counts, source_ids)
            if not tid:
                excluded["not_annotated"].append(iid)
                continue
            image_source[iid] = tid
            if len(counts) > 1:
                multi_annotation[iid] = sorted(counts.keys())
        flt_human = {k: v for k, v in flt.items() if k not in ("min_confidence", "only_reviewed")}
        by_task: Dict[str, List[str]] = {}
        for iid, tid in image_source.items():
            by_task.setdefault(tid, []).append(iid)
        for tid, iids in by_task.items():
            q = db.query(DetectedObject).filter(
                DetectedObject.task_id == tid,
                DetectedObject.image_id.in_(iids),
                _human_object_clause(),
            )
            objs.extend(_apply_detected_object_filters(q, flt_human, target_codes).all())
        image_ids = [i for i in candidate_ids if i in image_source]
        task_cls = _annotation_task_classes(db, image_source.values(), target_codes)
        image_classes = {i: sorted(task_cls.get(t) or ()) for i, t in image_source.items()}
    else:
        src_images = set()
        for tid in source_ids:
            src_images.update(_image_ids_for_source_task(db, tid))
        q = db.query(DetectedObject).filter(DetectedObject.task_id.in_(source_ids))
        if candidate_ids:
            q = q.filter(DetectedObject.image_id.in_(candidate_ids))
        objs = _apply_detected_object_filters(q, flt, target_codes).all()
        if len(source_ids) > 1:
            rank = {tid: i for i, tid in enumerate(source_ids)}
            owner: Dict[str, int] = {}
            for o in objs:
                r = rank.get(o.task_id, len(rank))
                if o.image_id not in owner or r < owner[o.image_id]:
                    owner[o.image_id] = r
            objs = [o for o in objs if rank.get(o.task_id, len(rank)) == owner.get(o.image_id)]
        for o in objs:
            image_source.setdefault(o.image_id, o.task_id)
        obj_images = {o.image_id for o in objs}
        image_ids = []
        for iid in candidate_ids:
            if iid in src_images or iid in obj_images:
                image_ids.append(iid)
            else:
                excluded["not_in_source"].append(iid)

    scale_map = _load_scale_map(db, image_ids)
    calibrated = [i for i in image_ids if scale_map.get(i) and scale_map[i].is_calibrated]
    keep = set(calibrated)
    excluded["uncalibrated"] = [i for i in image_ids if i not in keep]
    objs = [o for o in objs if o.image_id in keep]
    image_ids = calibrated

    name_map = _load_image_name_map(db, candidate_ids)

    def _names(ids: List[str]) -> str:
        names = [name_map.get(i, i) for i in ids]
        return ", ".join(names[:10]) + (" etc." if len(names) > 10 else "")

    warnings: List[str] = []
    if excluded["not_annotated"]:
        warnings.append(f"{len(excluded['not_annotated'])} images have no manual annotation and were excluded (not counted as 0): "
                        + _names(excluded["not_annotated"]))
    if excluded["not_in_source"]:
        warnings.append(f"{len(excluded['not_in_source'])} images are not in the selected AI tasks and were excluded (not counted as 0): "
                        + _names(excluded["not_in_source"]))
    if excluded["uncalibrated"]:
        warnings.append(f"{len(excluded['uncalibrated'])} images have an uncalibrated scale bar and were excluded: "
                        + _names(excluded["uncalibrated"]))
    if route == ROUTE_ANNOTATION:
        others = sorted({t for i, t in image_source.items() if i in keep and t not in source_ids})
        if others:
            n_img = sum(1 for i, t in image_source.items() if i in keep and t not in source_ids)
            warnings.append(f"{n_img} images have manual annotations outside the selected annotation tasks; taken per image from: " + ", ".join(others))
        if multi_annotation:
            warnings.append(f"{len(multi_annotation)} images have manual annotations in several annotation tasks; only one task is used per image"
                            "(selected tasks first, otherwise the task with the most objects): " + _names(list(multi_annotation.keys())))

    if not image_ids:
        if route == ROUTE_ANNOTATION and not image_source:
            raise BizError(ERR_STATS_NO_DATA, "No images to analyze: none of the selected images has manual annotation")
        raise BizError(ERR_SCALE_MISSING, "No images to analyze: the scale bar of every participating image is uncalibrated. "
                       + (f"Uncalibrated: {_names(excluded['uncalibrated'])}" if excluded["uncalibrated"] else ""))

    return {
        "route": route,
        "objs": objs,
        "image_ids": image_ids,
        "excluded": excluded,
        "image_source": {i: t for i, t in image_source.items() if i in keep},
        "multi_annotation": multi_annotation,
        "image_classes": ({i: c for i, c in image_classes.items() if i in keep}
                          if image_classes is not None else None),
        "warnings": warnings,
    }


def _check_route_sources(db: Session, source_ids: List[str],
                         groups_def: Optional[Dict[str, List[str]]]) -> str:
    """Validate before creating a statistics task: source tasks exist, routes are not mixed, at least one participating image has a calibrated scale bar

    Returns the route annotation / model. Uncalibrated images are excluded and listed at execution time instead of failing the whole task.
    """
    from utils.scale_guard import check_images_scale_status
    route = _route_for_sources(db, source_ids)
    image_ids = _route_candidate_image_ids(db, source_ids, groups_def)
    if image_ids:
        st = check_images_scale_status(db, image_ids)
        if not st.get("calibrated_count"):
            raise BizError(ERR_SCALE_MISSING, "The scale bar of every participating image is uncalibrated; physical statistics cannot be generated")
        if route == ROUTE_ANNOTATION and not _annotation_tasks_by_image(db, image_ids):
            raise BizError(ERR_STATS_NO_DATA,
                           "None of the selected images has manual annotation; segment unannotated images in batch with recognition analysis (model) before running statistics")
        if route == ROUTE_MODEL and _groups_dict_has_members(groups_def):
            src_images = set()
            for tid in source_ids:
                src_images.update(_image_ids_for_source_task(db, tid))
            if not any(i in src_images for i in image_ids):
                raise BizError(ERR_STATS_NO_DATA, "None of the images in the groups is in the selected AI tasks")
    return route


def get_image_object_summary(db: Session, image_id: str,
                             task_id: Optional[str] = None) -> Dict[str, Any]:
    """Object summary of a single image: count, total area and mean area per class

    When task_id is an annotation or AI task only that task's objects are used; when omitted, follows the annotation route rules
    and takes the annotation task with the most manual objects for this image. Manual objects and model predictions are counted separately.
    """
    iid = (image_id or "").strip()
    img = db.query(Image).filter(Image.image_id == iid).first()
    if not img:
        raise BizError(ERR_PARAM_INVALID, "Image does not exist")
    tid = (task_id or "").strip()
    kind = None
    if tid:
        kind, obj = _detect_source_task(db, tid)
        if not obj:
            raise BizError(ERR_TASK_FAILED, "Task does not exist")
    else:
        counts = _annotation_tasks_by_image(db, [iid]).get(iid) or {}
        tid = _pick_annotation_task(counts, []) or ""
        kind = "annotation" if tid else None
    objs: List[DetectedObject] = []
    if tid:
        objs = (db.query(DetectedObject)
                .filter(DetectedObject.task_id == tid,
                        DetectedObject.image_id == iid,
                        DetectedObject.included.isnot(False),
                        DetectedObject.review_status != "rejected")
                .all())
    scale = _load_scale_map(db, [iid]).get(iid)
    calibrated = bool(scale and scale.is_calibrated)
    by_cls: Dict[str, Dict[str, Any]] = {}
    for o in objs:
        cls = _canonical_class(o.class_name, [])
        row = by_cls.setdefault(cls, {"class_name": cls, "count": 0, "human_count": 0,
                                      "model_count": 0, "areas": []})
        row["count"] += 1
        human = (o.source or "") in ("manual", "corrected") or (o.review_status or "") == "accepted"
        row["human_count" if human else "model_count"] += 1
        a = _resolve_object_metrics(o, scale).get("area_real_um2")
        if a is not None:
            row["areas"].append(float(a))
    classes = []
    for cls, row in sorted(by_cls.items()):
        areas = row.pop("areas")
        row["total_area_um2"] = float(np.sum(areas)) if areas else None
        row["mean_area_um2"] = float(np.mean(areas)) if areas else None
        row["median_area_um2"] = float(np.median(areas)) if areas else None
        classes.append(row)
    return {
        "image_id": iid,
        "image_name": img.image_name or iid,
        "task_id": tid or None,
        "task_type": kind,
        "scale_calibrated": calibrated,
        "pixel_size_um": scale.pixel_size_um if calibrated else None,
        "object_count": len(objs),
        "classes": classes,
        "note": None if calibrated else "Scale bar not calibrated; counts only, no areas",
    }


def _fetch_detected_objects_for_statistics(
    db: Session, task: StatisticsTask,
) -> List[DetectedObject]:
    """Fetch detected objects for the summary (only the selected source tasks, no fallback to other tasks)

    Inclusion rules:
      - the object task_id must belong to the selected source tasks (_source_task_ids);
      - when experiment groups are configured, only images in the groups are used;
      - when an image appears in several source tasks, only objects of the earlier source task are used, to avoid double counting;
      - filtered by class / confidence / review / inclusion status; rejected objects are not counted.
    The source task of each object is its task_id, written to measurement_object.source_task_id.
    """
    source_ids = _source_task_ids(task)
    if not source_ids:
        return []
    flt = task.filter_config or {}
    target_codes = _resolve_target_codes(task.target_code, flt)
    groups_def = _resolve_groups_dict(db, task) or {}

    q = db.query(DetectedObject).filter(DetectedObject.task_id.in_(source_ids))
    if _groups_dict_has_members(groups_def):
        image_ids = list(dict.fromkeys(
            str(iid).strip()
            for ids in groups_def.values()
            for iid in (ids or [])
            if iid and str(iid).strip()
        ))
        q = q.filter(DetectedObject.image_id.in_(image_ids))
    objs = _apply_detected_object_filters(q, flt, target_codes).all()

    if len(source_ids) > 1:
        rank = {tid: i for i, tid in enumerate(source_ids)}
        owner: Dict[str, int] = {}
        for o in objs:
            r = rank.get(o.task_id, len(rank))
            if o.image_id not in owner or r < owner[o.image_id]:
                owner[o.image_id] = r
        objs = [o for o in objs if rank.get(o.task_id, len(rank)) == owner.get(o.image_id)]
    logger.info("Summary %s fetched objects: source tasks %s -> %d objects",
                task.statistics_task_id, ",".join(source_ids), len(objs))
    return objs


def _statistics_image_ids(db: Session, task: StatisticsTask,
                          objs: List[DetectedObject]) -> List[str]:
    """All images participating in the statistics (including images without objects)

    With experiment groups: images in the groups; otherwise images linked to the source tasks + images that actually have objects.
    """
    groups_def = _resolve_groups_dict(db, task) or {}
    if _groups_dict_has_members(groups_def):
        ids = [str(i).strip() for v in groups_def.values() for i in (v or []) if str(i or "").strip()]
    else:
        ids = []
        for tid in _source_task_ids(task):
            ids.extend(_image_ids_for_source_task(db, tid))
        ids.extend(o.image_id for o in objs if o.image_id)
    return list(dict.fromkeys(ids))


def _inclusion_rules_text(task: StatisticsTask) -> Dict[str, Any]:
    """Inclusion rules (recorded with the result and export); written per route"""
    flt = task.filter_config or {}
    route = _statistics_route(task)
    if route == ROUTE_ANNOTATION:
        return {
            "route": route,
            "route_label": "Annotated images (manual annotation)",
            "source_task_ids": _source_task_ids(task),
            "object_rule": "Only manual annotations / manual corrections / approved objects from annotation tasks; no model predictions",
            "multi_source_rule": "One annotation task per image: the selected tasks first, otherwise the annotation task with the most manual objects for that image",
            "target_codes": _resolve_target_codes(task.target_code, flt) or ["All classes"],
            "only_included": bool(flt.get("only_included", True)),
            "exclude_rejected": True,
            "no_object_images": "Images without manual annotation are excluded, not counted as 0; for annotated images, no objects of a class counts as 0 only when "
                                "its annotation task includes that class, otherwise the class is not counted for that image",
            "uncalibrated_images": "Excluded and listed",
        }
    if route == ROUTE_MODEL:
        return {
            "route": route,
            "route_label": "Model segmentation results",
            "source_task_ids": _source_task_ids(task),
            "object_rule": "Only objects of the selected AI tasks; no manual annotations from annotation tasks",
            "multi_source_rule": "When an image appears in several AI tasks, only objects of the earlier task are used",
            "target_codes": _resolve_target_codes(task.target_code, flt) or ["All classes"],
            "min_confidence": flt.get("min_confidence"),
            "only_reviewed": bool(flt.get("only_reviewed")),
            "only_included": bool(flt.get("only_included", True)),
            "exclude_rejected": True,
            "no_object_images": "Images not in the selected AI tasks are excluded; images with no detections inside the tasks count as 0",
            "uncalibrated_images": "Excluded and listed",
        }
    return {
        "source_task_ids": _source_task_ids(task),
        "multi_source_rule": "When an image appears in several source tasks, only objects of the earlier source task are used",
        "target_codes": _resolve_target_codes(task.target_code, flt) or ["All classes"],
        "min_confidence": flt.get("min_confidence"),
        "only_reviewed": bool(flt.get("only_reviewed")),
        "only_included": bool(flt.get("only_included", True)),
        "exclude_rejected": True,
        "no_object_images": "Included: object count / density recorded as 0, mean size empty",
    }


def _canonical_class(class_name: Optional[str], target_codes: List[str]) -> str:
    """Object class name -> statistics class (preferably mapped to the selected target code, otherwise the platform canonical code)"""
    from utils.class_name_util import normalize_class_name, object_matches_target
    for code in target_codes or []:
        if not is_all_target_code(code) and object_matches_target(class_name, code):
            return code
    return normalize_class_name(class_name) or (class_name or "").strip() or "Unclassified"

def _groups_dict_has_members(groups: Any) -> bool:
    """Whether { group name: [image_id] } has at least one group with members"""
    if not isinstance(groups, dict):
        return False
    for ids in groups.values():
        if ids:
            return True
    return False

def _invert_image_group_map(image_group_map: Dict[str, str]) -> Dict[str, List[str]]:
    """Convert image_id -> group name into the group dict used by the compare / list APIs"""
    out: Dict[str, List[str]] = {}
    for image_id, group_name in (image_group_map or {}).items():
        gname = str(group_name or "").strip()
        iid = str(image_id or "").strip()
        if not gname or not iid:
            continue
        out.setdefault(gname, []).append(iid)
    return out

def _groups_from_ai_task(db: Session, analysis_task_id: str) -> Dict[str, List[str]]:
    """Read { group name: [image_id] } from the experiment group set linked to the AI task"""
    if not analysis_task_id:
        return {}
    try:
        from services import ai_service
        ctx = ai_service.get_task_group_context(db, analysis_task_id)
    except Exception as exc:
        logger.warning("Failed to read AI task groups task=%s: %s", analysis_task_id, exc)
        return {}
    image_groups = ctx.get("image_groups") or {}
    inv: Dict[str, str] = {}
    for image_id, info in image_groups.items():
        if info and info.get("group_name"):
            inv[str(image_id)] = str(info["group_name"])
    return _invert_image_group_map(inv)

def _resolve_groups_dict(db: Session, task: StatisticsTask) -> Optional[Dict[str, List[str]]]:
    """Resolve the groups available to a summary task (statistics_config first, otherwise the AI group set)"""
    cfg_groups = (task.statistics_config or {}).get("groups")
    if _groups_dict_has_members(cfg_groups):
        return {
            str(k): [str(i) for i in (v or []) if i]
            for k, v in cfg_groups.items()
            if v
        }
    inv = _resolve_image_group_map(db, task)
    resolved = _invert_image_group_map(inv)
    return resolved if _groups_dict_has_members(resolved) else None

def _ensure_statistics_config_groups(db: Session, analysis_task_id: str,
                                     statistics_config: Dict[str, Any]) -> Dict[str, Any]:
    """Complete statistics_config.groups when creating a summary task (avoid writing empty groups to the database)"""
    cfg = dict(statistics_config or {})
    if _groups_dict_has_members(cfg.get("groups")):
        return cfg
    groups = _groups_from_ai_task(db, analysis_task_id)
    if groups:
        cfg["groups"] = groups
    return cfg

def _resolve_image_group_map(db: Session, task: StatisticsTask) -> Dict[str, str]:
    """Resolve image_id -> experiment group name: statistics_config.groups first, otherwise the AI task group set"""
    cfg = task.statistics_config or {}
    groups_def = cfg.get("groups")
    if isinstance(groups_def, dict) and groups_def:
        inv: Dict[str, str] = {}
        for group_name, ids in groups_def.items():
            gname = str(group_name or "").strip()
            if not gname:
                continue
            for image_id in (ids or []):
                if image_id:
                    inv[str(image_id)] = gname
        if inv:
            return inv
    aid = task.analysis_task_id
    if not aid:
        return {}
    try:
        from services import ai_service
        ctx = ai_service.get_task_group_context(db, aid)
    except Exception as exc:
        logger.warning("Failed to read AI task groups task=%s: %s", aid, exc)
        return {}
    image_groups = ctx.get("image_groups") or {}
    inv = {}
    for image_id, info in image_groups.items():
        if info and info.get("group_name"):
            inv[str(image_id)] = str(info["group_name"])
    return inv

def _load_image_name_map(db: Session, image_ids: List[str]) -> Dict[str, str]:
    """Batch query image display names"""
    if not image_ids:
        return {}
    rows = (
        db.query(Image.image_id, Image.image_name)
        .filter(Image.image_id.in_(image_ids))
        .all()
    )
    return {r[0]: (r[1] or r[0]) for r in rows}

def _target_display_label(target_code: Optional[str]) -> str:
    """Convert the summary task target_code into a readable label"""
    if not target_code:
        return ""
    if is_all_target_code(target_code):
        return "All targets"
    from utils.class_name_util import display_label_for_class
    parts = [p.strip() for p in str(target_code).split(",") if p.strip()]
    if not parts:
        return str(target_code)
    return ", ".join(display_label_for_class(p) for p in parts)

def _resolve_target_codes(target_code: Optional[str],
                          filter_config: Optional[Dict[str, Any]]) -> List[str]:
    """Resolve the target class list from filter_config.target_codes or the single target_code"""
    flt = filter_config or {}
    raw = flt.get("target_codes")
    if isinstance(raw, list):
        codes = [str(c).strip() for c in raw if c]
        if codes:
            return codes
    if target_code:
        return [p.strip() for p in str(target_code).split(",") if p.strip()]
    return []

def _load_scale_map(db: Session, image_ids: List[str]) -> Dict[str, ScaleInfo]:
    """Batch load image scale bars (including ImageScale written by auto_detect_scale at upload)"""
    if not image_ids:
        return {}
    rows = db.query(ImageScale).filter(ImageScale.image_id.in_(image_ids)).all()
    out: Dict[str, ScaleInfo] = {}
    for s in rows:
        out[s.image_id] = scale_info_from_row(s)
    return out

def _resolve_object_metrics(obj: DetectedObject,
                            scale_info: Optional[ScaleInfo]) -> Dict[str, Optional[float]]:
    """Object physical measures: always recomputed from pixel values x the current scale bar; stored physical values are no longer used

    Physical values are empty when the scale bar is uncalibrated; a missing equivalent diameter in pixels is derived from the pixel area as sqrt(4A/pi).
    """
    import math
    area_real = perim_real = major_um = minor_um = eq_diam = None
    eq_px = getattr(obj, "equivalent_diameter_pixel", None)
    if eq_px is None and obj.area_pixel is not None and obj.area_pixel >= 0:
        eq_px = math.sqrt(4.0 * float(obj.area_pixel) / math.pi)
    if scale_info and scale_info.is_calibrated:
        if obj.area_pixel is not None:
            area_real = pixel_area_to_um2(obj.area_pixel, scale_info)
        if obj.perimeter_pixel is not None:
            perim_real = pixel_to_um(obj.perimeter_pixel, scale_info)
        if obj.major_axis_pixel is not None:
            major_um = pixel_to_um(obj.major_axis_pixel, scale_info)
        if obj.minor_axis_pixel is not None:
            minor_um = pixel_to_um(obj.minor_axis_pixel, scale_info)
        if eq_px is not None:
            eq_diam = pixel_to_um(eq_px, scale_info)
    return {
        "equivalent_diameter_pixel": eq_px,
        "area_real_um2": area_real,
        "perimeter_real_um": perim_real,
        "major_axis_um": major_um,
        "minor_axis_um": minor_um,
        "equivalent_diameter_um": eq_diam,
    }

def _image_field_area_um2(width: Optional[int], height: Optional[int],
                          scale: Optional[ScaleInfo]) -> Optional[float]:
    """Field-of-view area of the whole image (um^2); requires pixel size and a calibrated scale bar"""
    if not width or not height or not scale or not scale.is_calibrated:
        return None
    return float(width * height) * (scale.pixel_size_um ** 2)

def _derive_image_coverage_metrics(object_count: int,
                                 total_area_um2: Optional[float],
                                 field_area_um2: Optional[float]
                                 ) -> Dict[str, Optional[float]]:
    """Derive area_ratio and object_density from the object count and field-of-view area"""
    area_ratio = None
    object_density = None
    if field_area_um2 and field_area_um2 > 0:
        if total_area_um2 is not None:
            area_ratio = float(total_area_um2) / field_area_um2
        if object_count is not None:
            object_density = float(object_count) / field_area_um2
    return {"area_ratio": area_ratio, "object_density": object_density}

def _metric_value(obj: DetectedObject,
                  resolved: Dict[str, Optional[float]],
                  metric_name: str) -> Optional[float]:
    """Get a value by statistics measure name (pixels and physical units supported)"""
    if metric_name == "area_real_um2":
        return resolved.get("area_real_um2")
    if metric_name == "major_axis_real_um":
        return resolved.get("major_axis_um")
    if metric_name == "minor_axis_real_um":
        return resolved.get("minor_axis_um")
    if metric_name == "perimeter_real_um":
        return resolved.get("perimeter_real_um")
    if metric_name == "equivalent_diameter_um":
        return resolved.get("equivalent_diameter_um")
    return getattr(obj, metric_name, None)

def _validate_statistics_source(db: Session, source_task_id: str) -> None:
    """Before creating statistics, check that source tasks exist and all linked images have calibrated scale bars"""
    from utils.scale_guard import check_images_scale_status

    source_kind, source_obj = _detect_source_task(db, source_task_id)
    if not source_obj:
        raise BizError(ERR_TASK_FAILED, "Source task does not exist (AI analysis tasks and annotation tasks are supported)")

    image_ids = _image_ids_for_source_task(db, source_task_id)
    scale_st = check_images_scale_status(db, image_ids)
    if image_ids and not scale_st["all_ready"]:
        missing = scale_st["missing_image_ids"][:5]
        raise BizError(
            ERR_SCALE_MISSING,
            "The scale bar of the following images is uncalibrated; reliable physical statistics cannot be generated. "
            + (f"Uncalibrated: {', '.join(missing)}" if missing else ""),
        )
