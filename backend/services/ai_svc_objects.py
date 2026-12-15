from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from models.mysql.image import Image, ImageScale
from sqlalchemy.orm import Session
from utils.scale_util import pixel_area_to_um2, pixel_to_um, scale_info_from_row
from utils.class_name_util import AI_TARGET_ALL_CODE, normalize_class_name, resolve_detect_mode, sanitize_class_code, is_all_target_code
from sqlalchemy import or_
from sqlalchemy import case as sa_case
from sqlalchemy import func as sa_func
import uuid

from services.ai_svc_common import (  # noqa: F401
    CONTOUR_AUTHORITY_RULE,
    _annotator_fields,
    _collect_task_image_ids,
    _compute_polygon_metrics,
    apply_morphology,
    morphology_columns,
    _object_item_dict,
    _resolve_annotator_display_map,
    _task_review_object_summary,
    logger,
)
from services.ai_svc_annotation import get_annotation_link

# Contour source from the AI; becomes corrected after a manual edit, while manually drawn objects stay manual
AI_SOURCES = ("ai", "ai_prelabel")


def mark_edited_source(obj: DetectedObject) -> None:
    """Update source after an object is edited manually (origin_* unchanged)

    Args:
        obj: detected object
    """
    if (obj.source or "ai") in AI_SOURCES:
        obj.source = "corrected"

def list_objects(db: Session, task_id: str, image_id: Optional[str] = None,
                 page: int = 1, page_size: int = 100) -> Dict[str, Any]:
    """List detected objects of a task

    Args:
        db: Session
        task_id: task ID
        image_id: optional image ID
        page: page number
        page_size: items per page

    Returns:
        {total, items}; items include annotator / annotator_username / annotator_full_name
    """
    q = db.query(DetectedObject).filter(DetectedObject.task_id == task_id)
    if image_id:
        q = q.filter(DetectedObject.image_id == image_id)
    total = q.count()
    items = q.order_by(DetectedObject.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    image_ids = list({o.image_id for o in items if o.image_id})
    name_map: Dict[str, str] = {}
    if image_ids:
        for img in db.query(Image.image_id, Image.image_name).filter(
            Image.image_id.in_(image_ids)
        ).all():
            name_map[img.image_id] = img.image_name
    user_map = _resolve_annotator_display_map(
        db, [o.annotator for o in items if o.annotator])
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "object_id": o.object_id,
                "image_id": o.image_id,
                "image_name": name_map.get(o.image_id) or o.image_id,
                "class_name": o.class_name,
                "confidence": o.confidence,
                "bbox": o.bbox,
                "polygon": o.polygon,
                "area_pixel": o.area_pixel,
                "area_real_um2": o.area_real_um2,
                "perimeter_pixel": o.perimeter_pixel,
                "perimeter_um": o.perimeter_real_um,
                "major_axis_um": o.major_axis_real_um,
                "minor_axis_um": o.minor_axis_real_um,
                "roundness": o.roundness,
                "aspect_ratio": o.aspect_ratio,
                "circularity": o.circularity,
                "orientation_deg": o.orientation_deg,
                "holes": o.holes,
                "source": o.source,
                "origin_model_id": o.origin_model_id,
                "origin_task_id": o.origin_task_id,
                "review_status": o.review_status,
                "included": o.included,
                **_annotator_fields(o, user_map),
            }
            for o in items
        ],
    }


def review_object(db: Session, object_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Review a single object

    Args:
        db: Session
        object_id: object ID
        payload: {review_status, included, class_name}

    Returns:
        latest object data
    """
    obj = db.query(DetectedObject).filter(DetectedObject.object_id == object_id).first()
    if not obj:
        raise BizError(ERR_TASK_FAILED, "Object not found", http_status=404)
    from services.ai_svc_common import apply_review_status
    if "review_status" in payload:
        apply_review_status(obj, payload["review_status"], payload.get("included"))
    elif "included" in payload:
        obj.included = bool(payload["included"])
    if "class_name" in payload:
        obj.class_name = payload["class_name"]
        mark_edited_source(obj)
    db.commit()
    from services import research_group_service
    research_group_service.refresh_ai_review_status(db, obj.image_id)
    return {"object_id": obj.object_id, "review_status": obj.review_status,
            "included": obj.included, "class_name": obj.class_name}


def get_task_review_progress(db: Session, task_id: str) -> Dict[str, Any]:
    """Task review progress: step workflow + per-image pending counts (guides the review page)"""
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task not found", http_status=404)

    image_ids = _collect_task_image_ids(db, task)
    summary = _task_review_object_summary(db, task_id)

    pending_expr = sa_case(
        (
            or_(
                DetectedObject.review_status == "pending",
                DetectedObject.review_status.is_(None),
            ),
            1,
        ),
        else_=0,
    )
    per_img_rows = (
        db.query(
            DetectedObject.image_id,
            sa_func.count(DetectedObject.id).label("total"),
            sa_func.sum(pending_expr).label("pending"),
        )
        .filter(
            DetectedObject.task_id == task_id,
            DetectedObject.included.isnot(False),
        )
        .group_by(DetectedObject.image_id)
        .all()
    )
    per_img_map = {
        r[0]: {"total": int(r[1] or 0), "pending": int(r[2] or 0)}
        for r in per_img_rows if r[0]
    }

    scale_map: Dict[str, ImageScale] = {}
    name_map: Dict[str, str] = {}
    if image_ids:
        for s in db.query(ImageScale).filter(ImageScale.image_id.in_(image_ids)).all():
            scale_map[s.image_id] = s
        for img in db.query(Image.image_id, Image.image_name).filter(
            Image.image_id.in_(image_ids)
        ).all():
            name_map[img.image_id] = img.image_name

    scale_missing_count = 0
    scale_unverified_count = 0
    images: List[Dict[str, Any]] = []
    for iid in image_ids:
        sm = scale_map.get(iid)
        calibrated = bool(sm and sm.pixel_size_um and sm.pixel_size_um > 0)
        verified = bool(sm and sm.scale_verified)
        if not calibrated:
            scale_missing_count += 1
        elif not verified:
            scale_unverified_count += 1
        counts = per_img_map.get(iid) or {"total": 0, "pending": 0}
        images.append({
            "image_id": iid,
            "image_name": name_map.get(iid) or iid,
            "object_count": counts["total"],
            "pending_object_count": counts["pending"],
            "review_done": counts["pending"] == 0 and counts["total"] > 0,
            "scale_calibrated": calibrated,
            "scale_verified": verified,
            "needs_attention": (
                counts["pending"] > 0 or not calibrated or (calibrated and not verified)
            ),
        })

    link = get_annotation_link(db, task_id)
    pending_obj = summary["pending_object_count"]

    if scale_missing_count > 0 or scale_unverified_count > 0:
        current_step = "scale"
    elif pending_obj > 0:
        current_step = "review"
    else:
        current_step = "done"

    steps = [
        {
            "id": "scale",
            "done": scale_missing_count == 0 and scale_unverified_count == 0,
            "pending": scale_missing_count + scale_unverified_count,
        },
        {
            "id": "review",
            "done": pending_obj == 0 and summary["total_object_count"] > 0,
            "pending": pending_obj,
        },
    ]

    return {
        "task_id": task_id,
        "task_name": task.task_name,
        "status": task.status,
        "image_count": len(image_ids),
        **summary,
        "scale_missing_count": scale_missing_count,
        "scale_unverified_count": scale_unverified_count,
        "images": images,
        "annotation_link": link,
        "contour_authority_rule": CONTOUR_AUTHORITY_RULE,
        "workflow": {
            "current_step": current_step,
            "steps": steps,
        },
    }


def batch_review_objects(db: Session, task_id: str,
                         payload: Dict[str, Any]) -> Dict[str, Any]:
    """Batch review objects (keep/discard all pending in this image, or keep all pending in the task)

    payload:
        image_id: optional, limits to a single image
        action: accept | reject
        scope: pending (default, pending only)
    """
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task not found", http_status=404)

    image_id = (payload.get("image_id") or "").strip() or None
    action = (payload.get("action") or "accept").strip().lower()
    if action not in ("accept", "reject"):
        raise BizError(ERR_TASK_FAILED, "action must be accept or reject")

    q = db.query(DetectedObject).filter(
        DetectedObject.task_id == task_id,
        DetectedObject.included.isnot(False),
        or_(
            DetectedObject.review_status == "pending",
            DetectedObject.review_status.is_(None),
        ),
    )
    if image_id:
        q = q.filter(DetectedObject.image_id == image_id)

    rows = q.limit(5000).all()
    if not rows:
        return {"updated": 0, "image_ids": []}

    touched_images = set()
    for obj in rows:
        touched_images.add(obj.image_id)
        if action == "accept":
            obj.review_status = "accepted"
            obj.included = True
        else:
            obj.review_status = "rejected"
            obj.included = False
    db.commit()

    from services import research_group_service
    for iid in touched_images:
        if iid:
            research_group_service.refresh_ai_review_status(db, iid)

    return {
        "updated": len(rows),
        "image_ids": sorted(touched_images),
        "action": action,
    }


def create_manual_object(db: Session, task_id: str, image_id: str,
                         class_name: str, polygon: List[List[float]],
                         user_id: Optional[str] = None) -> Dict[str, Any]:
    """Manually add a missed target: writes detected_object and includes it in statistics (source=manual)"""
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task not found", http_status=404)

    cls = normalize_class_name(class_name) or (task.target_code or "").strip()
    if not cls or is_all_target_code(cls) or cls == "plant_organelle":
        raise BizError(ERR_TASK_FAILED, "Please specify a concrete target class (e.g. chloroplast, nucleus)")

    from services.dict_target_service import ensure_target_types
    owner = (user_id or task.user_id or "").strip()
    ensure_target_types(db, [cls], user_id=owner)

    metrics = _compute_polygon_metrics(db, image_id, polygon, cls, 1.0)
    result_row = (db.query(AnalysisResult)
                  .filter(AnalysisResult.task_id == task_id,
                          AnalysisResult.image_id == image_id)
                  .first())
    result_id = result_row.result_id if result_row else None

    object_id = f"OBJ-{uuid.uuid4().hex[:12]}"
    obj = DetectedObject(
        object_id=object_id,
        result_id=result_id,
        task_id=task_id,
        image_id=image_id,
        class_name=cls,
        confidence=1.0,
        **morphology_columns(metrics),
        source="manual",
        origin_task_id=task_id,
        review_status="accepted",
        included=True,
        annotator=user_id,
    )
    db.add(obj)
    if result_row is not None:
        result_row.object_count = int(result_row.object_count or 0) + 1
    db.commit()
    db.refresh(obj)
    return _object_item_dict(obj, db=db)


def update_object_geometry(db: Session, object_id: str,
                           polygon: List[List[float]],
                           user_id: Optional[str] = None,
                           holes: Optional[List[List[List[float]]]] = None) -> Dict[str, Any]:
    """Correct an object polygon and recompute pixel/physical shape measures

    Args:
        db: Session
        object_id: object ID
        polygon: [[x,y], ...] vertex list
        user_id: current operator (written to annotator)
        holes: None = keep existing holes if all their vertices are still present;
            [] = clear all holes (fill holes; a bridged polygon is first restored to its outer ring);
            non-empty = explicit inner holes, and polygon is treated as the outer ring

    Returns:
        updated object summary (including the operator)
    """
    if not polygon or len(polygon) < 3:
        raise BizError(ERR_TASK_FAILED, "A polygon needs at least 3 vertices")

    obj = db.query(DetectedObject).filter(DetectedObject.object_id == object_id).first()
    if not obj:
        raise BizError(ERR_TASK_FAILED, "Object not found", http_status=404)

    from ai_workers.postprocess.morphology import (
        holes_still_present, keyhole_merge, outer_from_keyhole, split_keyhole_rings)
    if holes is None:
        kept_holes = obj.holes if holes_still_present(polygon, obj.holes or []) else None
    elif len(holes) == 0:
        # Fill holes: restore the (possibly bridged) display polygon to its outer ring, then save without holes
        outer = outer_from_keyhole(polygon, obj.holes or []) if obj.holes else list(polygon)
        if len(outer) >= 3:
            outer, _ = split_keyhole_rings(outer)
        if len(outer) < 3:
            raise BizError(ERR_TASK_FAILED, "Not enough polygon vertices after filling holes")
        polygon = outer
        kept_holes = None
    else:
        clean_holes = [
            [[float(p[0]), float(p[1])] for p in ring]
            for ring in holes if ring and len(ring) >= 3
        ]
        kept_holes = clean_holes or None
        if kept_holes:
            polygon = keyhole_merge(polygon, kept_holes)
    metrics = _compute_polygon_metrics(
        db, obj.image_id, polygon, obj.class_name or "", float(obj.confidence or 0),
        holes=kept_holes)
    apply_morphology(obj, metrics)
    mark_edited_source(obj)
    if user_id:
        obj.annotator = str(user_id).strip()[:40] or obj.annotator
    if not obj.review_status or obj.review_status == "pending":
        obj.review_status = "accepted"
    obj.included = True
    db.commit()
    db.refresh(obj)

    result = _object_item_dict(obj, db=db)
    result.update({
        "polygon": obj.polygon,
        "holes": obj.holes,
        "bbox": obj.bbox,
        "area_pixel": obj.area_pixel,
        "area_real_um2": obj.area_real_um2,
        "perimeter_real_um": obj.perimeter_real_um,
        "major_axis_real_um": obj.major_axis_real_um,
        "minor_axis_real_um": obj.minor_axis_real_um,
        "roundness": obj.roundness,
        "circularity": obj.circularity,
        "source": obj.source,
    })
    return result


def recalc_task_image_metrics(db: Session, task_id: str,
                              image_id: str) -> Dict[str, Any]:
    """After a scale change, recompute physical sizes of all objects in the given images of the task"""
    from services.ingest_service import ensure_image_scale
    ensure_image_scale(db, image_id)
    objs = db.query(DetectedObject).filter(
        DetectedObject.task_id == task_id,
        DetectedObject.image_id == image_id,
    ).all()
    updated = 0
    for obj in objs:
        if not obj.polygon or len(obj.polygon) < 3:
            continue
        metrics = _compute_polygon_metrics(
            db, image_id, obj.polygon,
            obj.class_name or "", float(obj.confidence or 0),
            holes=obj.holes)
        apply_morphology(obj, metrics)
        updated += 1
    res = db.query(AnalysisResult).filter(
        AnalysisResult.task_id == task_id,
        AnalysisResult.image_id == image_id,
    ).first()
    if res:
        scale_row = db.query(ImageScale).filter(
            ImageScale.image_id == image_id).first()
        info = scale_info_from_row(scale_row)
        if info.is_calibrated and (res.object_count or 0) > 0:
            res.quality_flag = "ok"
        elif (res.object_count or 0) > 0:
            res.quality_flag = "missing_scale"
    db.commit()
    return {"task_id": task_id, "image_id": image_id, "updated_objects": updated}
