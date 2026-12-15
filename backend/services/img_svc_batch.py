from typing import Any, Dict, List, Optional, Tuple
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_UNAUTHORIZED
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from sqlalchemy.orm import Session
from datetime import datetime

from services.img_svc_common import (
    STATUS_TRANSITIONS,
    _can_recommend_teaching_exemplar,
    _merge_tags,
    logger,
)

def batch_update_tags(db: Session, image_ids: List[str],
                      add_tags: List[str], remove_tags: List[str],
                      user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch add/remove tags

    Args:
        db: Session
        image_ids: list of image IDs
        add_tags: tags to add
        remove_tags: tags to remove
        user: current user (permission check)
    Returns:
        {affected: n, items: [...], skipped: [...]}
    """
    from services import research_group_service

    if not image_ids:
        return {"affected": 0, "items": [], "skipped": []}
    items = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
    affected = 0
    skipped: List[str] = []
    result_items = []
    for it in items:
        try:
            research_group_service.ensure_user_can_access_image(db, user, it.image_id)
        except BizError:
            skipped.append(it.image_id)
            continue
        new_tags = _merge_tags(it.tags, add_tags or [], remove_tags or [])
        if new_tags != it.tags:
            it.tags = new_tags
            affected += 1
        result_items.append({"image_id": it.image_id, "tags": it.tags})
    db.commit()
    logger.info("Batch tag update: %d/%d images affected skipped=%d",
                affected, len(items), len(skipped))
    return {
        "affected": affected,
        "items": result_items,
        "skipped": skipped,
    }


def batch_assign_project(db: Session, image_ids: List[str],
                         project_id: Optional[str],
                         user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch assign/unassign project membership (syncs research group; checks permissions)

    Args:
        db: Session
        image_ids: list of image IDs
        project_id: target project ID; None or an empty string unassigns
        user: current user (non-platform roles can only operate on images/projects of their own group)
    Returns:
        {affected: n, skipped: [...]}
    """
    from models.mysql.project import Project
    from services import research_group_service

    if not image_ids:
        return {"affected": 0, "skipped": []}
    new_pid = project_id or None
    proj_group_id = None
    if new_pid:
        proj = db.query(Project).filter(Project.project_id == new_pid).first()
        if not proj:
            raise BizError(10001, "Project not found", http_status=400)
        proj_group_id = proj.research_group_id
        if not research_group_service.is_platform_operator(user) and user:
            gids = research_group_service.user_group_ids(
                db, user.get("user_id") or "")
            if proj_group_id not in gids:
                raise BizError(ERR_UNAUTHORIZED, "No permission to assign this project", http_status=403)
    affected = 0
    skipped: List[Dict[str, str]] = []
    items = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
    for it in items:
        try:
            research_group_service.ensure_user_can_access_image(db, user, it.image_id)
        except BizError as exc:
            skipped.append({"image_id": it.image_id, "reason": exc.message})
            continue
        it.project_id = new_pid
        if new_pid and proj_group_id:
            it.research_group_id = proj_group_id
        affected += 1
    db.commit()
    logger.info("Batch project assignment %s, affected=%d skipped=%d", new_pid, affected, len(skipped))
    return {"affected": affected, "skipped": skipped}


def batch_transition_status(db: Session, image_ids: List[str],
                            new_status: str, force: bool = False,
                            user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch change status

    Args:
        db: Session
        image_ids: list of image IDs
        new_status: target status
        force: whether to skip the state-machine check (administrator)
        user: current user (permission check)
    Returns:
        {affected: n, skipped: [...]}
    """
    from services import research_group_service

    if not image_ids:
        return {"affected": 0, "skipped": []}
    items = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
    affected = 0
    skipped: List[Dict[str, Any]] = []
    for it in items:
        try:
            research_group_service.ensure_user_can_access_image(db, user, it.image_id)
        except BizError:
            skipped.append({"image_id": it.image_id, "reason": "forbidden"})
            continue
        if not force:
            allowed = STATUS_TRANSITIONS.get(it.status, set())
            if new_status not in allowed and new_status != it.status:
                skipped.append({"image_id": it.image_id, "from": it.status,
                                "to": new_status})
                continue
        it.status = new_status
        affected += 1
    db.commit()
    logger.info("Batch status transition -> %s, affected=%d skipped=%d",
                new_status, affected, len(skipped))
    return {"affected": affected, "skipped": skipped}


def batch_delete(db: Session, image_ids: List[str],
                 user: Optional[dict] = None,
                 reason: Optional[str] = None) -> Dict[str, Any]:
    """Batch delete images (moved to archive backup)

    Args:
        db: Session
        image_ids: list of image IDs
        user: current user
        reason: archive reason
    Returns:
        {affected, skipped}
    """
    from services import permission_service, research_group_service

    if not image_ids:
        return {"affected": 0, "skipped": []}
    operator_id = (user or {}).get("user_id") or "system"
    affected = 0
    skipped: List[Dict[str, str]] = []
    for iid in image_ids:
        if not iid:
            continue
        try:
            permission_service.require_image_edit_permission(db, user, iid)
            result = research_group_service.archive_image(
                db, iid, operator_id, reason or "Batch deleted by user")
            if result.get("archive_id"):
                affected += 1
            else:
                skipped.append({"image_id": iid, "reason": "Image not found"})
        except BizError as exc:
            skipped.append({"image_id": iid, "reason": exc.message})
    logger.info("Batch archive affected=%d skipped=%d", affected, len(skipped))
    return {"affected": affected, "skipped": skipped}

