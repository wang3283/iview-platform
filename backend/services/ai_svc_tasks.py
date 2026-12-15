from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from models.mysql.image import Image, ImageScale
from sqlalchemy.orm import Session
from models.mysql.user import User
from services.research_group_service import apply_analysis_task_scope, is_platform_operator, user_group_ids
from utils.scale_util import pixel_area_to_um2, pixel_to_um, scale_info_from_row
from utils.class_name_util import AI_TARGET_ALL_CODE, normalize_class_name, resolve_detect_mode, sanitize_class_code, is_all_target_code
from sqlalchemy import or_
from sqlalchemy import func as sa_func
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url

from services.ai_svc_common import (  # noqa: F401
    logger,
)

def list_tasks(db: Session, filters: Dict[str, Any],
               page: int, page_size: int,
               user: Optional[dict] = None) -> Dict[str, Any]:
    """List AI analysis tasks with pagination

    Args:
        db: Session
        filters: status / project_id / target_code / keyword / created_by / sort_by / sort_order
        page: page number
        page_size: items per page
        user: current user (filtered by research group/project scope)
    """
    from models.mysql.user import User

    q = db.query(AnalysisTask)
    q = apply_analysis_task_scope(q, db, user)
    if filters.get("status"):
        q = q.filter(AnalysisTask.status == filters["status"])
    if filters.get("project_id"):
        q = q.filter(AnalysisTask.project_id == filters["project_id"])
    if filters.get("target_code"):
        q = q.filter(AnalysisTask.target_code == filters["target_code"])
    if filters.get("created_by"):
        q = q.filter(AnalysisTask.user_id == filters["created_by"])
    keyword = (filters.get("keyword") or "").strip()
    if keyword:
        like_kw = f"%{keyword}%"
        q = q.filter(or_(
            AnalysisTask.task_name.like(like_kw),
            AnalysisTask.task_id.like(like_kw),
        ))
    total = q.count()
    sort_by = (filters.get("sort_by") or "created_at").strip()
    sort_order = (filters.get("sort_order") or "desc").strip().lower()
    sort_col = {
        "created_at": AnalysisTask.created_at,
        "status": AnalysisTask.status,
        "image_count": AnalysisTask.image_count,
        "finished_time": AnalysisTask.finished_time,
        "task_name": AnalysisTask.task_name,
    }.get(sort_by, AnalysisTask.created_at)
    if sort_order == "asc":
        q = q.order_by(sort_col.asc(), AnalysisTask.id.asc())
    else:
        q = q.order_by(sort_col.desc(), AnalysisTask.id.desc())
    items = q.offset((page - 1) * page_size).limit(page_size).all()
    user_ids = [t.user_id for t in items if t.user_id]
    user_map: Dict[str, Dict[str, Any]] = {}
    if user_ids:
        for row in db.query(User.user_id, User.username, User.full_name).filter(
            User.user_id.in_(list(set(user_ids)))
        ).all():
            user_map[row.user_id] = {
                "username": row.username,
                "full_name": row.full_name,
            }
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "task_id": t.task_id,
                "task_name": t.task_name,
                "model_id": t.model_id,
                "target_code": t.target_code,
                "project_id": t.project_id,
                "image_count": t.image_count,
                "finished_count": t.finished_count,
                "failed_count": t.failed_count,
                "status": t.status,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "finished_time": t.finished_time.isoformat() if t.finished_time else None,
                "created_by": t.user_id,
                "creator_username": (user_map.get(t.user_id) or {}).get("username"),
                "creator_full_name": (user_map.get(t.user_id) or {}).get("full_name"),
            }
            for t in items
        ],
    }


def get_task_progress(db: Session, task_id: str) -> Dict[str, Any]:
    """Query analysis task progress

    Args:
        db: Session
        task_id: task ID

    Returns:
        task status summary
    """
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task does not exist")
    return {
        "task_id": task_id,
        "task_name": task.task_name,
        "target_code": task.target_code,
        "status": task.status,
        "image_count": task.image_count,
        "finished_count": task.finished_count,
        "failed_count": task.failed_count,
        "started_time": task.started_time.isoformat() if task.started_time else None,
        "finished_time": task.finished_time.isoformat() if task.finished_time else None,
    }


def list_task_results(db: Session, task_id: str,
                      page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    """List per-image results of a task

    Args:
        db: Session
        task_id: task ID
        page: page number
        page_size: items per page

    Returns:
        paginated result
    """
    q = db.query(AnalysisResult).filter(AnalysisResult.task_id == task_id)
    total = q.count()
    items = q.order_by(AnalysisResult.id.asc()).offset((page - 1) * page_size).limit(page_size).all()
    image_ids = [r.image_id for r in items]
    scale_map: Dict[str, Any] = {}
    name_map: Dict[str, str] = {}
    if image_ids:
        for s in db.query(ImageScale).filter(ImageScale.image_id.in_(image_ids)).all():
            scale_map[s.image_id] = s
        for img in db.query(Image.image_id, Image.image_name).filter(
            Image.image_id.in_(image_ids)
        ).all():
            name_map[img.image_id] = img.image_name
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "result_id": r.result_id,
                "image_id": r.image_id,
                "image_name": name_map.get(r.image_id) or r.image_id,
                "overlay_url": to_media_url(r.overlay_path) if r.overlay_path else None,
                "mask_url": to_media_url(r.mask_path) if r.mask_path else None,
                "object_count": r.object_count,
                "avg_confidence": r.avg_confidence,
                "quality_flag": r.quality_flag,
                "review_status": r.review_status,
                "scale_calibrated": bool(
                    scale_map.get(r.image_id)
                    and scale_map[r.image_id].pixel_size_um
                    and scale_map[r.image_id].pixel_size_um > 0
                ),
                "scale_bar_pixel_length": (
                    scale_map[r.image_id].scale_bar_pixel_length
                    if scale_map.get(r.image_id) else None
                ),
                "scale_bar_real_length": (
                    scale_map[r.image_id].scale_bar_real_length
                    if scale_map.get(r.image_id) else None
                ),
                "scale_bar_unit": (
                    scale_map[r.image_id].scale_bar_unit
                    if scale_map.get(r.image_id) else None
                ),
                "calibration_method": (
                    scale_map[r.image_id].calibration_method
                    if scale_map.get(r.image_id) else None
                ),
                "pixel_size_um": (
                    scale_map[r.image_id].pixel_size_um
                    if scale_map.get(r.image_id) else None
                ),
            }
            for r in items
        ],
    }


def refresh_task_real_metrics(db: Session, task_id: str) -> Dict[str, Any]:
    """For a completed AI task: re-detect the scale bar and write back the physical sizes of detected_object

    Args:
        db: Session
        task_id: AI task ID

    Returns:
        {images, calibrated_count, updated_objects}
    """
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task does not exist")

    from services.ingest_service import ensure_image_scale

    image_ids = [
        r[0] for r in db.query(DetectedObject.image_id)
        .filter(DetectedObject.task_id == task_id)
        .distinct().all()
    ]
    calibrated = 0
    for iid in image_ids:
        res = ensure_image_scale(db, iid)
        if res.get("is_calibrated"):
            calibrated += 1
    db.expire_all()

    objs = db.query(DetectedObject).filter(DetectedObject.task_id == task_id).all()
    scale_cache: Dict[str, Any] = {}
    updated = 0
    missing_scale_images: List[str] = []
    for o in objs:
        if o.image_id not in scale_cache:
            row = db.query(ImageScale).filter(ImageScale.image_id == o.image_id).first()
            scale_cache[o.image_id] = scale_info_from_row(row)
        scale_info = scale_cache[o.image_id]
        if not scale_info.is_calibrated:
            if o.image_id not in missing_scale_images:
                missing_scale_images.append(o.image_id)
            continue
        o.area_real_um2 = pixel_area_to_um2(o.area_pixel or 0.0, scale_info)
        o.perimeter_real_um = pixel_to_um(o.perimeter_pixel or 0.0, scale_info)
        o.major_axis_real_um = pixel_to_um(o.major_axis_pixel or 0.0, scale_info)
        o.minor_axis_real_um = pixel_to_um(o.minor_axis_pixel or 0.0, scale_info)
        updated += 1

    # Sync per-image result quality_flag
    for res in db.query(AnalysisResult).filter(AnalysisResult.task_id == task_id).all():
        row = db.query(ImageScale).filter(ImageScale.image_id == res.image_id).first()
        info = scale_info_from_row(row)
        if not info.is_calibrated and (res.object_count or 0) > 0:
            res.quality_flag = "missing_scale"
        elif (res.object_count or 0) == 0:
            res.quality_flag = "no_object"
        else:
            res.quality_flag = "ok"

    db.commit()
    return {
        "task_id": task_id,
        "image_count": len(image_ids),
        "calibrated_count": calibrated,
        "updated_objects": updated,
        "missing_scale_images": missing_scale_images,
    }


def get_task_result_summary(db: Session, task_id: str) -> Dict[str, Any]:
    """Task detection result summary: per-image results + detected class statistics (for the detail page / statistics page)"""
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task does not exist")
    results_page = list_task_results(db, task_id, page=1, page_size=200)
    rows = db.query(
        DetectedObject.class_name,
        sa_func.count(DetectedObject.id),
    ).filter(
        DetectedObject.task_id == task_id,
        DetectedObject.included.is_(True),
    ).group_by(DetectedObject.class_name).all()
    classes = [
        {
            "class_name": name,
            "dict_code": normalize_class_name(name),
            "count": int(cnt),
        }
        for name, cnt in rows if name
    ]
    return {
        "task_id": task_id,
        "task_name": task.task_name,
        "status": task.status,
        "target_code": task.target_code,
        "model_id": task.model_id,
        "image_count": task.image_count,
        "finished_count": task.finished_count,
        "results": results_page.get("items") or [],
        "detected_classes": classes,
        "detect_mode": resolve_detect_mode(task.params_json, task.target_code),
        "hint": (
            "All-target mode outputs every class supported by the model; filter by class on the detail page. "
            "On the statistics page, choose a dict_code from detected_classes for 'Target class'."
        ),
    }


def batch_delete_tasks(db: Session, task_ids: List[str],
                       user: Optional[dict] = None) -> Dict[str, Any]:
    """Delete AI analysis task records in batch (images and annotations/detected objects are kept)

    Args:
        db: Session
        task_ids: list of task IDs
        user: current user (tasks without permission are skipped and recorded in denied)

    Returns:
        affected: number deleted; skipped: running and cannot be deleted; denied: no permission to delete
    """
    if not task_ids:
        return {"affected": 0, "skipped": [], "denied": []}
    from services.research_group_service import ensure_user_can_access_analysis_task

    ids = list({str(t).strip() for t in task_ids if t and str(t).strip()})
    skipped: List[str] = []
    denied: List[str] = []
    to_delete: List[str] = []
    for tid in ids:
        task = db.query(AnalysisTask).filter(AnalysisTask.task_id == tid).first()
        if not task:
            continue
        if user is not None:
            try:
                ensure_user_can_access_analysis_task(db, user, tid)
            except BizError:
                denied.append(tid)
                continue
        if task.status == "running":
            skipped.append(tid)
            continue
        to_delete.append(tid)
        if task.celery_task_id:
            try:
                from celery.result import AsyncResult
                AsyncResult(task.celery_task_id).revoke(terminate=True)
            except Exception as exc:
                logger.warning("Failed to revoke Celery task task_id=%s: %s", tid, exc)
    if to_delete:
        db.query(AnalysisResult).filter(
            AnalysisResult.task_id.in_(to_delete)
        ).delete(synchronize_session=False)
        db.query(AnalysisTask).filter(
            AnalysisTask.task_id.in_(to_delete)
        ).delete(synchronize_session=False)
        db.commit()
        logger.info("Batch deleted AI task records affected=%d skipped=%d (images and annotation objects kept)",
                    len(to_delete), len(skipped))
    return {"affected": len(to_delete), "skipped": skipped, "denied": denied}
