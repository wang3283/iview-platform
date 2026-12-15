# Model list / update / comparison / bulk delete (split from ai_service.py)
from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from sqlalchemy import or_
from sqlalchemy.orm import Session
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url
from services.research_group_service import apply_analysis_task_scope, is_platform_operator, user_group_ids
import os

from services.ai_svc_common import (  # noqa: F401
    _group_name_map,
    apply_model_scope,
    can_edit_model,
    logger,
)

def list_models(db: Session, filters: Dict[str, Any],
                user: Optional[dict] = None) -> List[Dict[str, Any]]:
    """List model versions

    Args:
        db: Session
        filters: published/target_code/microscope_code/model_type/keyword/sort
        user: current user (for visibility filtering)

    Returns:
        list of model cards
    """
    try:
        from services.emview_xal_catalog import ensure_emview_xal_model_versions
        ensure_emview_xal_model_versions(db)
    except Exception:
        logger.exception("Failed to sync XAL whole-image models to ModelHub")
    q = db.query(ModelVersion)
    q = apply_model_scope(q, db, user)
    q = q.filter(or_(ModelVersion.is_mock.is_(None), ModelVersion.is_mock.is_(False)))
    if filters.get("published") is not None:
        q = q.filter(ModelVersion.published == bool(filters["published"]))
    if filters.get("target_code"):
        q = q.filter(ModelVersion.target_code == filters["target_code"])
    if filters.get("microscope_code"):
        q = q.filter(ModelVersion.microscope_code == filters["microscope_code"])
    if filters.get("model_type"):
        q = q.filter(ModelVersion.model_type == filters["model_type"])
    vis_filter = (filters.get("visibility") or "").strip().lower()
    if vis_filter in ("private", "group", "public"):
        q = q.filter(ModelVersion.visibility == vis_filter)
    keyword = (filters.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        q = q.filter(
            (ModelVersion.model_name.like(like))
            | (ModelVersion.model_id.like(like))
            | (ModelVersion.description.like(like))
            | (ModelVersion.created_by.like(like))
        )
    sort = (filters.get("sort") or "newest").lower()
    if sort == "name":
        q = q.order_by(ModelVersion.model_name.asc(), ModelVersion.id.desc())
    elif sort == "dice":
        q = q.order_by(ModelVersion.metric_dice.desc(), ModelVersion.id.desc())
    elif sort == "precision":
        q = q.order_by(ModelVersion.metric_precision.desc(), ModelVersion.id.desc())
    elif sort == "recall":
        q = q.order_by(ModelVersion.metric_recall.desc(), ModelVersion.id.desc())
    elif sort == "iou":
        q = q.order_by(ModelVersion.metric_iou.desc(), ModelVersion.id.desc())
    else:
        q = q.order_by(ModelVersion.id.desc())
    items = q.all()
    group_ids = [m.research_group_id for m in items if m.research_group_id]
    gmap = _group_name_map(db, group_ids)
    return [
        {
            "model_id": m.model_id,
            "model_name": m.model_name,
            "version": m.version,
            "model_type": m.model_type,
            "target_code": m.target_code,
            "microscope_code": m.microscope_code,
            "sample_type_code": m.sample_type_code,
            "dice": m.metric_dice,
            "iou": m.metric_iou,
            "precision": m.metric_precision,
            "recall": m.metric_recall,
            "metric_entries": (m.metrics_json or {}).get("entries") or [],
            "train_image_count": m.train_image_count,
            "published": m.published,
            "visibility": m.visibility or "group",
            "research_group_id": m.research_group_id,
            "research_group_name": gmap.get(m.research_group_id or ""),
            "can_edit": can_edit_model(db, user, m),
            "created_by": m.created_by,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "updated_at": m.updated_at.isoformat() if m.updated_at else None,
            "description": m.description,
        }
        for m in items
    ]


def update_model(db: Session, model_id: str, user: Optional[dict],
                 payload: Dict[str, Any]) -> Dict[str, Any]:
    """Update model metadata (visibility, description, etc.)

    Args:
        db: Session
        model_id: model ID
        user: current user
        payload: description/visibility/published/research_group_id

    Returns:
        updated model summary
    """
    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise BizError(ERR_MODEL_NOT_FOUND, "Model not found", http_status=404)
    if not can_edit_model(db, user, model):
        raise BizError(ERR_UNAUTHORIZED, "No permission to edit this model", http_status=403)

    operator = is_platform_operator(user)
    if payload.get("description") is not None:
        model.description = (payload.get("description") or "").strip() or None
    vis = payload.get("visibility")
    if vis is not None:
        v = str(vis).strip().lower()
        if v not in ("private", "group", "public"):
            raise BizError(ERR_TASK_FAILED, "Visibility must be private/group/public", http_status=400)
        model.visibility = v
    if operator and payload.get("research_group_id") is not None:
        gid = (payload.get("research_group_id") or "").strip() or None
        model.research_group_id = gid
    if payload.get("published") is not None:
        if not operator:
            raise BizError(ERR_UNAUTHORIZED, "Publishing/unpublishing models requires administrator or engineer permission", http_status=403)
        pub = bool(payload["published"])
        if pub:
            desc = (model.description or "").strip()
            if len(desc) < 8:
                raise BizError(ERR_TASK_FAILED, "Publishing a model requires a description of at least 8 characters", http_status=400)
        model.published = pub
    db.commit()
    db.refresh(model)
    gmap = _group_name_map(db, [model.research_group_id] if model.research_group_id else [])
    return {
        "model_id": model.model_id,
        "published": model.published,
        "visibility": model.visibility,
        "research_group_id": model.research_group_id,
        "research_group_name": gmap.get(model.research_group_id or ""),
        "description": model.description,
        "can_edit": can_edit_model(db, user, model),
    }




# ====== Model version A/B comparison ======

def compare_models(db: Session, task_a_id: str,
                   task_b_id: str) -> Dict[str, Any]:
    """Compare metrics of two tasks that use different model versions (same image_id on both sides per image).

    Args:
        db: Session
        task_a_id: task A ID
        task_b_id: task B ID
    Returns:
        {summary, per_image[{image_id, a, b, delta}]}
    """
    task_a = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_a_id).first()
    task_b = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_b_id).first()
    if not task_a or not task_b:
        raise BizError(ERR_TASK_FAILED, "Comparison task not found", http_status=404)

    a_rows = {r.image_id: r for r in
              db.query(AnalysisResult).filter(AnalysisResult.task_id == task_a_id).all()}
    b_rows = {r.image_id: r for r in
              db.query(AnalysisResult).filter(AnalysisResult.task_id == task_b_id).all()}
    common = sorted(set(a_rows) & set(b_rows))
    per_image = []
    deltas: List[float] = []
    for image_id in common:
        a = a_rows[image_id]
        b = b_rows[image_id]
        delta = (a.object_count or 0) - (b.object_count or 0)
        deltas.append(delta)
        per_image.append({
            "image_id": image_id,
            "a": {
                "object_count": a.object_count,
                "avg_confidence": a.avg_confidence,
                "overlay_url": to_media_url(a.overlay_path) if a.overlay_path else None,
            },
            "b": {
                "object_count": b.object_count,
                "avg_confidence": b.avg_confidence,
                "overlay_url": to_media_url(b.overlay_path) if b.overlay_path else None,
            },
            "delta_object_count": delta,
        })
    summary = {
        "task_a": {"task_id": task_a_id, "model_id": task_a.model_id,
                   "image_count": task_a.image_count or 0},
        "task_b": {"task_id": task_b_id, "model_id": task_b.model_id,
                   "image_count": task_b.image_count or 0},
        "common_image_count": len(common),
        "avg_delta_object_count": (sum(deltas) / len(deltas)) if deltas else 0,
        "a_wins": sum(1 for d in deltas if d > 0),
        "b_wins": sum(1 for d in deltas if d < 0),
        "ties": sum(1 for d in deltas if d == 0),
    }
    return {"summary": summary, "per_image": per_image}


def batch_delete_models(db: Session, model_ids: List[str],
                        user: Optional[dict] = None) -> Dict[str, Any]:
    """Bulk delete model version registrations (training records still referenced by other modules are kept)

    Args:
        db: Session
        model_ids: list of model IDs

    Returns:
        affected: number of rows deleted
    """
    if not model_ids:
        return {"affected": 0}
    ids = list({str(m).strip() for m in model_ids if m and str(m).strip()})
    rows = db.query(ModelVersion).filter(ModelVersion.model_id.in_(ids)).all()
    allowed = []
    for row in rows:
        if user is not None and not can_edit_model(db, user, row):
            continue
        allowed.append(row)
    if not allowed:
        return {"affected": 0, "skipped": len(ids)}
    allowed_ids = [r.model_id for r in allowed]
    from utils.model_path_util import is_allowed_model_storage_path
    for row in allowed:
        fpath = (row.file_path or "").strip()
        if not fpath or not is_allowed_model_storage_path(fpath):
            continue
        try:
            abs_path = absolute_media_path(fpath)
            if os.path.isfile(abs_path):
                os.remove(abs_path)
        except (ValueError, OSError) as exc:
            logger.warning("Failed to delete model weights model_id=%s: %s", row.model_id, exc)
    affected = (db.query(ModelVersion)
                .filter(ModelVersion.model_id.in_(allowed_ids))
                .delete(synchronize_session=False))
    db.commit()
    logger.info("Bulk deleted models affected=%d", affected)
    return {"affected": int(affected), "skipped": len(ids) - len(allowed_ids)}
