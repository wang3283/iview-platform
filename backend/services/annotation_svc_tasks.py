"""annotation_svc_tasks — split from annotation_service (behavior unchanged)"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject, ModelVersion
from models.mysql.annotation import (
    AnnotationTask,
    Dataset,
    DatasetImage,
    ImageClassLabel,
    TrainingJob,
)
from models.mysql.dict_data import DictSampleType
from models.mysql.image import Image
from models.mysql.user import User
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, ensure_dir
from utils.log_util import get_logger
from services.research_group_service import (
    apply_annotation_task_scope,
    apply_dataset_scope,
    apply_training_job_scope,
    ensure_user_can_access_annotation_task,
    ensure_user_can_access_dataset,
    ensure_user_can_access_training_job,
    is_admin,
)
from utils.class_name_util import parse_target_codes

from services.annotation_svc_common import *  # noqa: F403
from services.annotation_svc_common import _resolve_user_display_map
from services.annotation_svc_metadata import _is_classification_task

def ensure_task_annotator(db: Session,
                          task_id: Optional[str],
                          user_id: Optional[str],
                          *,
                          commit: bool = True) -> bool:
    """Backfill annotator_id when the task has no annotator yet, avoiding "annotated but no annotator"

    Args:
        db: Session
        task_id: annotation task ID
        user_id: current operator (user_id); strings that are not user IDs are ignored
        commit: whether to commit immediately

    Returns:
        whether a write occurred
    """
    tid = (task_id or "").strip()
    uid = (user_id or "").strip()
    if not tid or not uid or uid in ("unknown", "xal-server", "emview"):
        return False
    # Accept real user IDs only (U-...)
    if not uid.startswith("U-"):
        return False
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == tid).first()
    if not task:
        return False
    changed = False
    if not (task.annotator_id or "").strip():
        task.annotator_id = uid
        changed = True
    if (task.status or "").strip() == "unassigned":
        task.status = "labeling"
        changed = True
    if changed and commit:
        db.commit()
    return changed
def create_annotation_task(db: Session, *,
                           task_name: str,
                           image_ids: List[str],
                           target_codes: Optional[str] = "",
                           annotation_type: str,
                           creator_id: str,
                           project_id: Optional[str] = None,
                           reviewer_id: Optional[str] = None,
                           annotator_id: Optional[str] = None,
                           enable_ai_prelabel: bool = True,
                           pretrained_model_id: Optional[str] = None,
                           description: Optional[str] = None) -> str:
    """Create an annotation task

    Args:
        db: Session
        task_name: task name
        image_ids: list of image IDs
        target_codes: comma-separated target codes (optional; supplemented by class_name during annotation)
        annotation_type: polygon / classification
        creator_id: creator
        project_id: project ID
        reviewer_id: reviewer
        annotator_id: annotator
        enable_ai_prelabel: whether to enable AI pre-labeling
        pretrained_model_id: model used for pre-labeling
        description: description

    Returns:
        task_id
    """
    ann_type = (annotation_type or "polygon").strip().lower()
    if ann_type not in SUPPORTED_ANNOTATION_TYPES:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Unsupported annotation type: {annotation_type}; use polygon or classification",
            http_status=400,
        )
    # Default the annotator to the creator when none is given, so tasks do not stay "unassigned" with a blank operator column
    resolved_annotator = (annotator_id or "").strip() or (creator_id or "").strip() or None
    task_id = f"AN-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
    task = AnnotationTask(
        task_id=task_id,
        task_name=task_name,
        project_id=project_id,
        target_codes=target_codes or "",
        annotation_type=ann_type,
        image_count=len(image_ids),
        image_ids_json=image_ids,
        creator_id=creator_id,
        annotator_id=resolved_annotator,
        reviewer_id=reviewer_id,
        status="pending_label" if resolved_annotator else "unassigned",
        enable_ai_prelabel=int(enable_ai_prelabel),
        pretrained_model_id=pretrained_model_id,
        description=description,
    )
    db.add(task)
    db.commit()
    from services.dict_target_service import ensure_target_types, sanitize_target_codes_string
    safe_codes = sanitize_target_codes_string(target_codes)
    if safe_codes != (task.target_codes or ""):
        task.target_codes = safe_codes
        db.commit()
    ensure_target_types(db, parse_target_codes(safe_codes), user_id=creator_id)
    return task_id
# Transitions allowed for manual status changes; "in_training_set" can only be written when creating a dataset and cannot be changed back
STATUS_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "unassigned": ("pending_label", "labeling"),
    "pending_label": ("unassigned", "labeling"),
    "labeling": ("pending_label", "pending_review", "done"),
    "pending_review": ("labeling", "need_revision", "done"),
    "need_revision": ("labeling", "pending_review"),
    "done": ("pending_review", "need_revision"),
    "in_training_set": (),
}


def update_task_status(db: Session, task_id: str, new_status: str) -> str:
    """Update annotation task status

    Args:
        db: Session
        task_id: task ID
        new_status: new status

    Returns:
        actual status
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    if new_status not in STATUS_FLOW:
        raise BizError(ERR_ANNOTATION_INVALID, f"Unknown status {new_status}")
    current = (task.status or "").strip()
    if new_status == current:
        return new_status
    allowed = STATUS_TRANSITIONS.get(current)
    if allowed is not None and new_status not in allowed:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Annotation task status cannot change directly from '{current}' to '{new_status}'"
            f"(allowed: {', '.join(allowed) or 'none'})",
            http_status=400,
        )
    task.status = new_status
    db.commit()
    return new_status
def admin_approve_training_task(db: Session, task_id: str,
                                reviewer_id: str, role: str,
                                approved: bool = True) -> Dict[str, Any]:
    """Administrator reviews an AI-to-training annotation task: approval marks it done and accepts all pending objects"""
    if role != "admin":
        raise BizError(ERR_ANNOTATION_INVALID, "Only administrators can review training annotations", http_status=403)

    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)

    if approved:
        task.status = "done"
        objs = db.query(DetectedObject).filter(DetectedObject.task_id == task_id).all()
        accepted = 0
        for o in objs:
            if o.included is False or (o.review_status or "") == "rejected":
                continue
            # AI contours (ai/ai_prelabel) must be reviewed one by one; approving the whole task does not accept them
            if (o.source or "ai") in ("ai", "ai_prelabel"):
                continue
            if (o.review_status or "") == "pending":
                o.review_status = "accepted"
                o.reviewer = reviewer_id
                accepted += 1
        image_ids = list(task.image_ids_json or [])
        from models.mysql.image import Image
        from services.image_service import sync_image_status_from_annotation
        from services import research_group_service

        for iid in image_ids:
            img = db.query(Image).filter(Image.image_id == iid).first()
            if img:
                img.training_used = True
            research_group_service.refresh_ai_review_status(db, iid)
            sync_image_status_from_annotation(db, iid, commit=False)
        db.commit()
        return {
            "task_id": task_id,
            "status": task.status,
            "accepted_count": accepted,
            "image_ids": image_ids,
            "target_codes": task.target_codes or "",
            "task_name": task.task_name or "",
        }

    task.status = "need_revision"
    db.commit()
    return {"task_id": task_id, "status": task.status}
def get_annotation_task_detail(db: Session, task_id: str) -> Dict[str, Any]:
    """Get annotation task details (including the image ID list, to prefill dataset creation)"""
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    image_ids = list(task.image_ids_json or [])
    from utils.annotation_class_color import resolve_task_class_colors
    color_bundle = resolve_task_class_colors(db, task)
    return {
        "task_id": task.task_id,
        "task_name": task.task_name,
        "status": task.status,
        "target_codes": task.target_codes or "",
        "image_ids": image_ids,
        "image_count": len(image_ids),
        "annotation_type": task.annotation_type,
        "class_colors": color_bundle["overrides"],
        "class_color_map": color_bundle["resolved"],
        "dict_class_colors": color_bundle["dict_defaults"],
    }
def update_annotation_task_class_color(
    db: Session,
    task_id: str,
    class_name: str,
    color: str,
) -> Dict[str, Any]:
    """Update the display color of a class within an annotation task (overrides the global dictionary default)"""
    from utils.annotation_class_color import update_task_class_color
    return update_task_class_color(db, task_id, class_name, color)
def list_tasks(db: Session, filters: Dict[str, Any], page: int, page_size: int,
               user: Optional[dict] = None) -> Dict[str, Any]:
    """List annotation tasks (supports scope grouping, keyword, sorting)

    Optional keys of filters:
        status: exact status
        scope: active (in_progress) | history | all
        keyword: fuzzy search on task ID / name / target category
        sort_by: created_at | updated_at | task_name | image_count | status
        sort_order: asc | desc
        annotator_id, project_id, image_id
    """
    q = db.query(AnnotationTask)
    q = apply_annotation_task_scope(q, db, user)
    scope = (filters.get("scope") or "active").strip().lower()
    if scope == "active":
        q = q.filter(~AnnotationTask.status.in_(HISTORY_TASK_STATUSES))
    elif scope == "history":
        q = q.filter(AnnotationTask.status.in_(HISTORY_TASK_STATUSES))
    if filters.get("status"):
        q = q.filter(AnnotationTask.status == filters["status"])
    if filters.get("annotator_id"):
        q = q.filter(AnnotationTask.annotator_id == filters["annotator_id"])
    if filters.get("project_id"):
        q = q.filter(AnnotationTask.project_id == filters["project_id"])
    keyword = (filters.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        creator_ids = [
            r[0] for r in db.query(User.user_id).filter(or_(
                User.username.like(like),
                User.full_name.like(like),
            )).all()
        ]
        keyword_filters = [
            AnnotationTask.task_id.like(like),
            AnnotationTask.task_name.like(like),
            AnnotationTask.target_codes.like(like),
        ]
        if creator_ids:
            keyword_filters.append(AnnotationTask.creator_id.in_(creator_ids))
        q = q.filter(or_(*keyword_filters))
    image_id = (filters.get("image_id") or "").strip()
    if image_id:
        q = q.filter(
            func.json_contains(
                AnnotationTask.image_ids_json,
                func.json_quote(image_id),
            )
        )
    sort_by = (filters.get("sort_by") or "created_at").strip()
    sort_order = (filters.get("sort_order") or "desc").strip().lower()
    sort_cols = {
        "created_at": AnnotationTask.created_at,
        "updated_at": AnnotationTask.updated_at,
        "task_name": AnnotationTask.task_name,
        "image_count": AnnotationTask.image_count,
        "status": AnnotationTask.status,
    }
    sort_col = sort_cols.get(sort_by, AnnotationTask.created_at)
    if sort_order == "asc":
        q = q.order_by(sort_col.asc(), AnnotationTask.id.asc())
    else:
        q = q.order_by(sort_col.desc(), AnnotationTask.id.desc())
    total = q.count()
    items = (q.offset((page - 1) * page_size)
              .limit(page_size).all())
    task_ids = [t.task_id for t in items]
    contrib_map = _batch_task_annotation_contributors(
        db, task_ids, image_id=image_id or None,
    )
    user_ids = []
    for t in items:
        if t.creator_id:
            user_ids.append(t.creator_id)
        if t.annotator_id:
            user_ids.append(t.annotator_id)
        for c in (contrib_map.get(t.task_id) or {}).get("contributors") or []:
            if c.get("user_id"):
                user_ids.append(c["user_id"])
    user_map = _resolve_user_display_map(db, user_ids)
    out_items = []
    for t in items:
        stats = contrib_map.get(t.task_id) or {
            "object_count": 0,
            "contributor_ids": [],
            "contributors": [],
        }
        contributors = []
        for c in stats.get("contributors") or []:
            uid = c.get("user_id") or ""
            info = user_map.get(uid) or {}
            contributors.append({
                "user_id": uid,
                "username": info.get("username"),
                "full_name": info.get("full_name"),
                "object_count": int(c.get("object_count") or 0),
            })
        can_del, del_reason = _annotation_task_delete_decision(
            user, t, stats.get("contributor_ids") or [],
        )
        out_items.append({
            "task_id": t.task_id,
            "task_name": t.task_name,
            "target_codes": t.target_codes,
            "image_count": t.image_count,
            "annotation_type": t.annotation_type,
            "status": t.status,
            "creator_id": t.creator_id,
            "creator_username": (user_map.get(t.creator_id) or {}).get("username"),
            "creator_full_name": (user_map.get(t.creator_id) or {}).get("full_name"),
            "annotator_id": t.annotator_id,
            "annotator_username": (user_map.get(t.annotator_id) or {}).get("username"),
            "annotator_full_name": (user_map.get(t.annotator_id) or {}).get("full_name"),
            "reviewer_id": t.reviewer_id,
            "object_count": int(stats.get("object_count") or 0),
            "contributors": contributors,
            "multi_annotator": len(stats.get("contributor_ids") or []) > 1,
            "can_delete": can_del,
            "delete_block_reason": None if can_del else del_reason,
            "deadline": t.deadline.isoformat() if t.deadline else None,
            "created_at": t.created_at.isoformat() if t.created_at else None,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        })
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "scope": scope,
        "items": out_items,
    }
def _batch_task_annotation_contributors(
    db: Session,
    task_ids: List[str],
    *,
    image_id: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Count annotated objects and contributors per task (detected_object.annotator)

    Args:
        db: Session
        task_ids: list of task IDs
        image_id: if given, count only objects on that image (image library continue-annotation dialog)

    Returns:
        task_id → {object_count, contributor_ids, contributors:[{user_id, object_count}]}
    """
    ids = [str(t).strip() for t in (task_ids or []) if t and str(t).strip()]
    out: Dict[str, Dict[str, Any]] = {
        tid: {"object_count": 0, "contributor_ids": [], "contributors": []}
        for tid in ids
    }
    if not ids:
        return out
    q = (
        db.query(
            DetectedObject.task_id,
            DetectedObject.annotator,
            func.count(DetectedObject.id),
        )
        .filter(
            DetectedObject.task_id.in_(ids),
            DetectedObject.included.is_(True),
            DetectedObject.review_status != "rejected",
            DetectedObject.class_name.isnot(None),
        )
    )
    iid = (image_id or "").strip()
    if iid:
        q = q.filter(DetectedObject.image_id == iid)
    rows = q.group_by(DetectedObject.task_id, DetectedObject.annotator).all()
    bucket: Dict[str, Dict[str, int]] = {tid: {} for tid in ids}
    totals: Dict[str, int] = {tid: 0 for tid in ids}
    for tid, annotator, cnt in rows:
        if tid not in bucket:
            continue
        n = int(cnt or 0)
        totals[tid] = totals.get(tid, 0) + n
        aid = (annotator or "").strip()
        if not aid:
            continue
        bucket[tid][aid] = bucket[tid].get(aid, 0) + n
    for tid in ids:
        contribs = [
            {"user_id": uid, "object_count": n}
            for uid, n in sorted(
                bucket.get(tid, {}).items(),
                key=lambda x: (-x[1], x[0]),
            )
        ]
        out[tid] = {
            "object_count": int(totals.get(tid) or 0),
            "contributor_ids": [c["user_id"] for c in contribs],
            "contributors": contribs,
        }
    return out
def _annotation_task_delete_decision(
    user: Optional[dict],
    task: AnnotationTask,
    contributor_ids: List[str],
) -> Tuple[bool, str]:
    """Decide whether the current user may delete the annotation task

    Rules:
    - in_training_set: cannot be deleted
    - administrator: may delete
    - 2 or more object contributors: administrator only
    - no objects: creator or task annotator may delete
    - exactly 1 contributor: that contributor (or the same person as creator/task annotator) may delete
    """
    if not task:
        return False, "not_found"
    if (task.status or "") == "in_training_set":
        return False, "frozen"
    if is_admin(user):
        return True, ""
    uid = ((user or {}).get("user_id") or "").strip()
    if not uid:
        return False, "denied"
    contribs = [str(c).strip() for c in (contributor_ids or []) if c and str(c).strip()]
    uniq = list(dict.fromkeys(contribs))
    if len(uniq) >= 2:
        return False, "multi_annotator"
    owner_ids = {
        (task.creator_id or "").strip(),
        (task.annotator_id or "").strip(),
    }
    owner_ids.discard("")
    if not uniq:
        if uid in owner_ids:
            return True, ""
        return False, "denied"
    # Only one contributor: that contributor may delete their own task
    if uniq[0] == uid:
        return True, ""
    return False, "not_owner"
def batch_delete_annotation_tasks(db: Session, task_ids: List[str],
                                  user: Optional[dict] = None) -> Dict[str, Any]:
    """Bulk delete annotation task records (images and saved annotation objects are kept)

    Args:
        db: Session
        task_ids: list of annotation task IDs
        user: current user (tasks without permission go to denied)

    Returns:
        affected / skipped / denied; denied_reasons maps task_id -> reason
    """
    if not task_ids:
        return {
            "affected": 0,
            "skipped": [],
            "denied": [],
            "denied_reasons": {},
        }
    ids = list({str(t).strip() for t in task_ids if t and str(t).strip()})
    skipped: List[str] = []
    denied: List[str] = []
    denied_reasons: Dict[str, str] = {}
    to_delete: List[str] = []
    contrib_map = _batch_task_annotation_contributors(db, ids, image_id=None)
    for tid in ids:
        task = db.query(AnnotationTask).filter(AnnotationTask.task_id == tid).first()
        if not task:
            continue
        if user is not None:
            try:
                ensure_user_can_access_annotation_task(db, user, tid)
            except BizError:
                denied.append(tid)
                denied_reasons[tid] = "denied"
                continue
        stats = contrib_map.get(tid) or {}
        can_del, reason = _annotation_task_delete_decision(
            user, task, stats.get("contributor_ids") or [],
        )
        if not can_del:
            if reason == "frozen":
                skipped.append(tid)
            else:
                denied.append(tid)
                denied_reasons[tid] = reason or "denied"
            continue
        to_delete.append(tid)
    if to_delete:
        db.query(ImageClassLabel).filter(
            ImageClassLabel.task_id.in_(to_delete)
        ).delete(synchronize_session=False)
        # The "task where annotations were imported" on upload batch records is cleared too; a later import creates a new task
        from models.mysql.upload_batch import UploadBatch
        db.query(UploadBatch).filter(
            UploadBatch.label_task_id.in_(to_delete)
        ).update({UploadBatch.label_task_id: None}, synchronize_session=False)
        affected = (db.query(AnnotationTask)
                    .filter(AnnotationTask.task_id.in_(to_delete))
                    .delete(synchronize_session=False))
        db.commit()
        logger.info("Bulk deleted annotation task records affected=%d skipped=%d denied=%d (images and annotation objects kept)",
                    affected, len(skipped), len(denied))
        return {
            "affected": int(affected),
            "skipped": skipped,
            "denied": denied,
            "denied_reasons": denied_reasons,
        }
    return {
        "affected": 0,
        "skipped": skipped,
        "denied": denied,
        "denied_reasons": denied_reasons,
    }
def get_task_labeling_stats(db: Session, task_id: str) -> Dict[str, Any]:
    """Count images with completed annotation in the task (segmentation = has contours; classification = has a whole-image label)"""
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    image_ids = list(task.image_ids_json or [])
    labeled_ids: List[str] = []
    if _is_classification_task(task):
        rows = (db.query(ImageClassLabel.image_id)
                .filter(ImageClassLabel.task_id == task_id,
                        ImageClassLabel.image_id.in_(image_ids))
                .all())
        labeled_ids = [r[0] for r in rows if r and r[0]]
    else:
        for img_id in image_ids:
            cnt = (db.query(DetectedObject)
                   .filter(DetectedObject.task_id == task_id,
                           DetectedObject.image_id == img_id,
                           DetectedObject.source.in_(("manual", "corrected")),
                           DetectedObject.included.is_(True))
                   .count())
            if cnt > 0:
                labeled_ids.append(img_id)
    total = len(image_ids)
    labeled = len(labeled_ids)
    return {
        "task_id": task_id,
        "annotation_type": task.annotation_type,
        "mode": "classification" if _is_classification_task(task) else "segmentation",
        "total": total,
        "labeled": labeled,
        "unlabeled": max(total - labeled, 0),
        "labeled_image_ids": labeled_ids,
    }
def sync_task_progress(db: Session, task_id: str, *, auto_status: bool = True) -> Dict[str, Any]:
    """Sync task status from annotation progress (called after XAL import / manual save)

    Args:
        db: Session
        task_id: task ID
        auto_status: whether to advance the full state machine automatically (including all annotated -> done);
            with False only "has annotations -> labeling" is advanced, and completion is still submitted by the user
    Returns:
        {total, labeled, unlabeled, status, previous_status}
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    stats = get_task_labeling_stats(db, task_id)
    previous_status = task.status
    new_status = previous_status
    frozen = {"done", "in_training_set", "need_revision"}
    if previous_status not in frozen:
        if auto_status:
            if stats["labeled"] == 0:
                if previous_status not in ("unassigned", "pending_label"):
                    new_status = "pending_label"
            elif stats["labeled"] < stats["total"]:
                new_status = "labeling"
            else:
                new_status = "done"
        elif stats["labeled"] > 0 and previous_status in ("unassigned", "pending_label"):
            new_status = "labeling"
        if new_status != previous_status:
            task.status = new_status
            db.commit()
            logger.info("Annotation task %s status %s -> %s", task_id, previous_status, new_status)
    return {
        **stats,
        "status": task.status,
        "previous_status": previous_status,
        "status_changed": task.status != previous_status,
    }
def get_task_image_class_labels(db: Session, task_id: str) -> Dict[str, Any]:
    """Get all whole-image labels under a classification annotation task

    Args:
        db: Session
        task_id: annotation task ID

    Returns:
        labels: {image_id: class_name}
        class_distribution: {class_name: count}
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    if not _is_classification_task(task):
        raise BizError(ERR_ANNOTATION_INVALID, "This task is not a whole-image classification task")
    image_ids = list(task.image_ids_json or [])
    rows = (db.query(ImageClassLabel)
            .filter(ImageClassLabel.task_id == task_id)
            .all())
    labels = {r.image_id: r.class_name for r in rows if r.image_id and r.class_name}
    distribution: Dict[str, int] = {}
    for iid in image_ids:
        cn = labels.get(iid)
        if cn:
            distribution[cn] = distribution.get(cn, 0) + 1
    return {
        "task_id": task_id,
        "target_codes": task.target_codes or "",
        "image_ids": image_ids,
        "labels": labels,
        "class_distribution": distribution,
    }
def save_image_class_label(db: Session, *,
                           task_id: str,
                           image_id: str,
                           class_name: str,
                           updated_by: str) -> Dict[str, Any]:
    """Save the whole-image classification label of a single image

    Args:
        db: Session
        task_id: annotation task ID
        image_id: image ID
        class_name: class code
        updated_by: operator user_id

    Returns:
        task_id, image_id, class_name
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    if not _is_classification_task(task):
        raise BizError(ERR_ANNOTATION_INVALID, "This task is not a whole-image classification task")
    image_ids = list(task.image_ids_json or [])
    if image_id not in image_ids:
        raise BizError(ERR_ANNOTATION_INVALID, "Image is not in this annotation task")
    cls = (class_name or "").strip()
    if not cls:
        raise BizError(ERR_ANNOTATION_INVALID, "Class cannot be empty")
    row = (db.query(ImageClassLabel)
           .filter(ImageClassLabel.task_id == task_id,
                   ImageClassLabel.image_id == image_id)
           .first())
    if row:
        row.class_name = cls
        row.updated_by = updated_by
    else:
        db.add(ImageClassLabel(
            task_id=task_id,
            image_id=image_id,
            class_name=cls,
            updated_by=updated_by,
        ))
    db.commit()
    sync_task_progress(db, task_id, auto_status=True)
    return {"task_id": task_id, "image_id": image_id, "class_name": cls}
def clear_image_class_label(db: Session, *,
                            task_id: str,
                            image_id: str) -> Dict[str, Any]:
    """Clear the whole-image classification label of a single image"""
    deleted = (db.query(ImageClassLabel)
               .filter(ImageClassLabel.task_id == task_id,
                       ImageClassLabel.image_id == image_id)
               .delete(synchronize_session=False))
    db.commit()
    sync_task_progress(db, task_id, auto_status=True)
    return {"task_id": task_id, "image_id": image_id, "deleted": int(deleted)}
def suggest_active_learning(db: Session, task_id: str,
                            limit: Optional[int] = None) -> Dict[str, Any]:
    """Active-learning sample recommendation: unannotated first, low-confidence AI pre-labels, uncertain review items

    Args:
        db: Session
        task_id: annotation task ID
        limit: maximum number of items returned
    Returns:
        {items, total_candidates}
    """
    import config

    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    max_items = limit or getattr(config, "ACTIVE_LEARNING_DEFAULT_LIMIT", 10)
    min_conf = float(getattr(config, "ACTIVE_LEARNING_MIN_CONF", 0.6))
    image_ids = list(task.image_ids_json or [])
    candidates: List[Dict[str, Any]] = []

    for img_id in image_ids:
        human_cnt = (db.query(DetectedObject)
                     .filter(DetectedObject.task_id == task_id,
                             DetectedObject.image_id == img_id,
                             DetectedObject.source.in_(("manual", "corrected")),
                             DetectedObject.included.is_(True))
                     .count())
        if human_cnt > 0:
            continue

        ai_objs = (db.query(DetectedObject)
                   .filter(DetectedObject.task_id == task_id,
                           DetectedObject.image_id == img_id,
                           DetectedObject.source.in_(("ai_prelabel", "ai")),
                           DetectedObject.included.is_(True))
                   .all())
        if not ai_objs:
            candidates.append({
                "image_id": img_id,
                "score": 1.0,
                "reason": "unlabeled",
                "avg_confidence": None,
                "object_count": 0,
            })
            continue

        confs = [float(o.confidence) for o in ai_objs if o.confidence is not None]
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        uncertain = any(o.review_status == "uncertain" for o in ai_objs)
        if avg_conf < min_conf or uncertain:
            reason = "uncertain" if uncertain else "low_confidence"
            candidates.append({
                "image_id": img_id,
                "score": round(1.0 - avg_conf, 4),
                "reason": reason,
                "avg_confidence": round(avg_conf, 4),
                "object_count": len(ai_objs),
            })

    candidates.sort(key=lambda x: (-x["score"], x["image_id"]))
    items = candidates[:max_items]
    return {
        "task_id": task_id,
        "items": items,
        "total_candidates": len(candidates),
        "min_confidence_threshold": min_conf,
    }
def _infer_conflict_image_size(db: Session, image_id: str,
                               polygons: List[List[List[float]]]) -> tuple:
    """Infer the render size (height, width) from image metadata or polygon coordinates

    Args:
        db: Session
        image_id: image ID
        polygons: list of polygons
    Returns:
        (height, width)
    """
    from models.mysql.image import Image

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if img and img.width and img.height:
        return (int(img.height), int(img.width))
    max_x = 1024
    max_y = 1024
    for poly in polygons:
        for pt in poly or []:
            if pt and len(pt) >= 2:
                max_x = max(max_x, int(float(pt[0])) + 1)
                max_y = max(max_y, int(float(pt[1])) + 1)
    return (max_y, max_x)
def _make_conflict_id(object_ids: List[str]) -> str:
    """Generate a stable conflict ID from the object_ids in the conflict"""
    import hashlib

    key = "-".join(sorted(object_ids))
    return f"CF-{hashlib.md5(key.encode()).hexdigest()[:10]}"
def detect_annotation_conflicts(db: Session, task_id: str,
                                iou_threshold: Optional[float] = None) -> Dict[str, Any]:
    """Detect multi-annotator conflicts: polygon pairs on the same image and class, from different annotators, with IoU above the threshold

    Args:
        db: Session
        task_id: annotation task ID
        iou_threshold: IoU threshold; defaults to config
    Returns:
        {task_id, total, iou_threshold, conflicts}
    """
    import config

    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    threshold = float(iou_threshold if iou_threshold is not None
                      else getattr(config, "ANNOTATION_CONFLICT_IOU_THRESHOLD", 0.5))

    objs = (db.query(DetectedObject)
            .filter(DetectedObject.task_id == task_id,
                    DetectedObject.source.in_(("manual", "corrected")),
                    DetectedObject.included.is_(True))
            .all())
    by_image: Dict[str, List[DetectedObject]] = {}
    for obj in objs:
        if not obj.polygon or len(obj.polygon) < 3:
            continue
        by_image.setdefault(obj.image_id, []).append(obj)

    conflicts: List[Dict[str, Any]] = []
    seen_pairs: set = set()

    for image_id, group in by_image.items():
        polygons = [o.polygon for o in group]
        image_size = _infer_conflict_image_size(db, image_id, polygons)
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                annot_a = (a.annotator or "").strip() or "unknown"
                annot_b = (b.annotator or "").strip() or "unknown"
                if annot_a == annot_b:
                    continue
                if (a.class_name or "") != (b.class_name or ""):
                    continue
                pair_key = tuple(sorted([a.object_id, b.object_id]))
                if pair_key in seen_pairs:
                    continue
                metrics = evaluate(a.polygon, b.polygon, image_size=image_size)
                if metrics["iou"] < threshold:
                    continue
                seen_pairs.add(pair_key)
                conflicts.append({
                    "conflict_id": _make_conflict_id([a.object_id, b.object_id]),
                    "image_id": image_id,
                    "class_name": a.class_name,
                    "iou": metrics["iou"],
                    "dice": metrics["dice"],
                    "objects": [
                        {
                            "object_id": a.object_id,
                            "annotator": annot_a,
                            "source": a.source,
                            "confidence": a.confidence,
                            "updated_at": a.updated_at.isoformat() if a.updated_at else None,
                        },
                        {
                            "object_id": b.object_id,
                            "annotator": annot_b,
                            "source": b.source,
                            "confidence": b.confidence,
                            "updated_at": b.updated_at.isoformat() if b.updated_at else None,
                        },
                    ],
                })

    # Fill in operator display names for the conflict list (login name / full name)
    annotator_ids = []
    for c in conflicts:
        for o in c.get("objects") or []:
            if o.get("annotator"):
                annotator_ids.append(o["annotator"])
    user_map = _resolve_user_display_map(db, annotator_ids)

    def _annotator_label(aid: str) -> str:
        info = user_map.get(aid) or {}
        username = (info.get("username") or "").strip()
        full_name = (info.get("full_name") or "").strip()
        if username:
            if full_name and full_name != username:
                return f"{username} ({full_name})"
            return username
        return aid or "unknown"

    for c in conflicts:
        for o in c.get("objects") or []:
            aid = o.get("annotator") or ""
            info = user_map.get(aid) or {}
            o["annotator_username"] = info.get("username")
            o["annotator_full_name"] = info.get("full_name")
            o["annotator_display"] = _annotator_label(aid)

    conflicts.sort(key=lambda x: (-x["iou"], x["image_id"]))
    return {
        "task_id": task_id,
        "total": len(conflicts),
        "iou_threshold": threshold,
        "conflicts": conflicts,
    }
def merge_annotation_conflicts(db: Session, task_id: str, *,
                               strategy: str,
                               conflict_ids: Optional[List[str]] = None,
                               winner_object_id: Optional[str] = None,
                               winner_annotator: Optional[str] = None,
                               reviewer: Optional[str] = None) -> Dict[str, Any]:
    """Merge multi-annotator conflicts

    Args:
        db: Session
        task_id: task ID
        strategy: keep_latest / keep_first / keep_higher_conf / keep_annotator / manual
        conflict_ids: conflict IDs to handle; all if empty
        winner_object_id: object_id kept with the manual strategy
        winner_annotator: annotator kept with the keep_annotator strategy
        reviewer: operator (written to the reviewer field)
    Returns:
        {merged, excluded_object_ids, remaining_conflicts}
    """
    allowed = {"keep_latest", "keep_first", "keep_higher_conf", "keep_annotator", "manual"}
    if strategy not in allowed:
        raise BizError(ERR_ANNOTATION_INVALID, f"Unsupported merge strategy: {strategy}")

    snapshot = detect_annotation_conflicts(db, task_id)
    targets = snapshot.get("conflicts") or []
    if conflict_ids:
        cid_set = set(conflict_ids)
        targets = [c for c in targets if c.get("conflict_id") in cid_set]
    if not targets:
        return {
            "merged": 0,
            "excluded_object_ids": [],
            "remaining_conflicts": snapshot.get("total", 0),
        }

    excluded: List[str] = []
    merged = 0

    for conflict in targets:
        obj_ids = [o["object_id"] for o in conflict.get("objects") or []]
        rows = (db.query(DetectedObject)
                .filter(DetectedObject.object_id.in_(obj_ids),
                        DetectedObject.included.is_(True))
                .all())
        if len(rows) < 2:
            continue

        winner = None
        if strategy == "manual":
            if not winner_object_id or winner_object_id not in obj_ids:
                raise BizError(ERR_ANNOTATION_INVALID, "The manual strategy requires a valid winner_object_id")
            winner = next((r for r in rows if r.object_id == winner_object_id), None)
        elif strategy == "keep_annotator":
            if not winner_annotator:
                raise BizError(ERR_ANNOTATION_INVALID, "The keep_annotator strategy requires winner_annotator")
            for row in rows:
                if (row.annotator or "").strip() == winner_annotator.strip():
                    winner = row
                    break
            if not winner:
                raise BizError(ERR_ANNOTATION_INVALID,
                               f"Annotator {winner_annotator} has no object in the conflict")
        elif strategy == "keep_latest":
            winner = max(rows, key=lambda r: r.updated_at or r.created_at)
        elif strategy == "keep_first":
            winner = min(rows, key=lambda r: r.created_at)
        else:
            winner = max(rows, key=lambda r: float(r.confidence or 0))

        if not winner:
            continue
        for row in rows:
            if row.object_id == winner.object_id:
                continue
            row.included = False
            row.review_status = "rejected"
            if reviewer:
                row.reviewer = reviewer
            excluded.append(row.object_id)
        merged += 1

    db.commit()
    remaining = detect_annotation_conflicts(db, task_id)
    return {
        "merged": merged,
        "excluded_object_ids": excluded,
        "remaining_conflicts": remaining.get("total", 0),
    }
