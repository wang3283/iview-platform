from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from sqlalchemy.orm import Session

from services.ai_svc_common import (  # noqa: F401
    _task_image_ids,
    logger,
)

def get_task_group_context(db: Session, task_id: str,
                           user: Optional[dict] = None,
                           lang: str = "zh",
                           create: bool = False) -> Dict[str, Any]:
    """Get the experiment group context of a task (read-only by default, no empty group set is created automatically; only created when create=True)

    Args:
        db: Session
        task_id: task ID (the caller must have verified task access permission)
        user: current user (optional, used for logging only)
        lang: default group name language zh / en

    Returns:
        set_id, set_name, groups, image_groups
    """
    from services import image_group_service

    task = db.query(AnalysisTask).filter(
        AnalysisTask.task_id == task_id
    ).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task does not exist")
    image_ids = _task_image_ids(db, task)
    params = task.params_json or {}
    preferred = params.get("group_set_id")
    ctx = image_group_service.ensure_set_for_task(
        db,
        task_id=task_id,
        task_name=task.task_name or task_id,
        image_ids=image_ids,
        project_id=task.project_id,
        preferred_set_id=preferred,
        lang=lang,
        create=create,  # pass through whether creating a new group set is allowed
    )
    ctx["group_set_id"] = ctx.get("set_id")
    ctx["task_id"] = task_id
    return ctx


def assign_task_image_group(db: Session, task_id: str, image_id: str,
                            group_name: Optional[str],
                            user: Optional[dict] = None,
                            lang: str = "zh") -> Dict[str, Any]:
    """Assign an experiment group to an image within a task

    Args:
        db: Session
        task_id: task ID
        image_id: image ID
        group_name: group name
        user: current user
        lang: default group name language

    Returns:
        updated group context summary
    """
    from services import image_group_service

    ctx = get_task_group_context(db, task_id, user=user, lang=lang, create=True)  # the group set is created only when an image is assigned
    set_id = ctx.get("set_id")
    if not set_id:
        raise BizError(ERR_TASK_FAILED, "Unable to create the group set")
    image_group_service.assign_image_to_group(
        db, set_id, image_id, group_name)
    task = db.query(AnalysisTask).filter(
        AnalysisTask.task_id == task_id
    ).first()
    image_ids = _task_image_ids(db, task) if task else [image_id]
    refreshed = image_group_service.resolve_for_images(db, image_ids, set_id)
    refreshed["group_set_id"] = set_id
    refreshed["task_id"] = task_id
    return refreshed


def save_task_group_set(db: Session, task_id: str,
                        groups: List[Dict[str, Any]],
                        set_name: Optional[str] = None,
                        set_id: Optional[str] = None,
                        user: Optional[dict] = None,
                        lang: str = "zh") -> Dict[str, Any]:
    """Save the complete group set linked to a task (full-table update by ExperimentGroupEditor)

    Args:
        db: Session
        task_id: task ID (the caller must have verified task access permission)
        groups: [{ group_name, image_ids }]
        set_name: optional group set name
        set_id: optional group set ID (shared with group sets saved in the image library; the current user's permission on it is checked)
        user: current user; when given, permissions on the images in the groups are checked
        lang: default group name language

    Returns:
        group set details
    """
    from services import image_group_service

    task = db.query(AnalysisTask).filter(
        AnalysisTask.task_id == task_id
    ).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task does not exist")

    preferred = (set_id or "").strip() or None
    bound = (task.params_json or {}).get("group_set_id")
    if preferred:
        # Externally specified existing group set: if not linked to the task, the current user must have permission
        image_group_service.get_set(
            db, preferred, user=user,
            skip_access_check=(user is None or preferred == bound),
        )
        params = dict(task.params_json or {})
        params["group_set_id"] = preferred
        task.params_json = params
        db.commit()
        target_set_id = preferred
    else:
        ctx = get_task_group_context(db, task_id, user=user, lang=lang, create=True)  # the group set is created only when groups are saved
        target_set_id = ctx.get("set_id")
    if not target_set_id:
        raise BizError(ERR_TASK_FAILED, "Group set does not exist")

    payload_groups = []
    for g in groups or []:
        payload_groups.append({
            "group_name": g.get("group_name") or g.get("name"),
            "image_ids": g.get("image_ids") or [
                img.get("image_id") if isinstance(img, dict) else img
                for img in (g.get("images") or [])
            ],
        })

    detail = image_group_service.update_set(
        db, target_set_id,
        set_name=set_name,
        groups=payload_groups,
        project_id=task.project_id,
        user=user,
        skip_access_check=True,
    )
    params = dict(task.params_json or {})
    params["group_set_id"] = target_set_id
    task.params_json = params
    db.commit()
    return detail
