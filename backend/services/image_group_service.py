import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, func as sa_func, or_
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject
from models.mysql.image import Image
from models.mysql.image_group import (
    ImageExperimentGroup,
    ImageExperimentGroupMember,
    ImageExperimentSet,
)
from utils.errors import BizError, ERR_PARAM_INVALID
from utils.log_util import get_logger
from services import research_group_service


logger = get_logger("image_group_service")


def _new_set_id() -> str:
    return f"EGS-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"


def _new_group_id() -> str:
    return f"EG-{uuid.uuid4().hex[:10]}"


def _normalize_groups(groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Validate and normalize groups: [{ group_name, image_ids[] }]"""
    if not groups:
        raise BizError(ERR_PARAM_INVALID, "Define at least one experiment group")
    out = []
    names = set()
    for idx, g in enumerate(groups):
        name = (g.get("group_name") or "").strip()
        if not name:
            raise BizError(ERR_PARAM_INVALID, f"Group {idx + 1} has no name")
        if name in names:
            raise BizError(ERR_PARAM_INVALID, f"Duplicate group name: {name}")
        names.add(name)
        ids = g.get("image_ids") or []
        image_ids = list(dict.fromkeys(
            str(i).strip() for i in ids if i and str(i).strip()
        ))
        out.append({
            "group_name": name,
            "image_ids": image_ids,
            "sort_order": g.get("sort_order", idx),
        })
    return out


def _group_config_from_set(db: Session, set_id: str) -> Dict[str, List[str]]:
    """Convert to the { group_name: [image_id] } mapping used by statistics / compare"""
    rows = (db.query(ImageExperimentGroup)
            .filter(ImageExperimentGroup.set_id == set_id)
            .order_by(ImageExperimentGroup.sort_order.asc(),
                      ImageExperimentGroup.id.asc())
            .all())
    cfg: Dict[str, List[str]] = {}
    for row in rows:
        members = (db.query(ImageExperimentGroupMember.image_id)
                   .filter(ImageExperimentGroupMember.group_id == row.group_id)
                   .all())
        cfg[row.group_name] = [m[0] for m in members]
    return cfg


def _primary_task_for_image(db: Session, image_id: str) -> Optional[str]:
    """ID of the task with the most objects on a single image (used for cross-task recommendation of group sets)"""
    iid = (image_id or "").strip()
    if not iid:
        return None
    row = (
        db.query(
            DetectedObject.task_id,
            sa_func.count(DetectedObject.id).label("cnt"),
        )
        .filter(
            DetectedObject.image_id == iid,
            DetectedObject.included.isnot(False),
            DetectedObject.review_status != "rejected",
        )
        .group_by(DetectedObject.task_id)
        .order_by(sa_func.count(DetectedObject.id).desc())
        .first()
    )
    if not row or not row[0]:
        return None
    return str(row[0]).strip()


def _suggest_source_task_for_images(
    db: Session, image_ids: List[str],
) -> tuple:
    """Infer the recommended source task from the images in the set (split by route, never mixed)

    If any image has manual annotations (manual / corrected / approved objects in an annotation task), recommend an annotation task:
        take the annotation task covering the most of these images; statistics then take each image's manual annotations from its own annotation task, not model results.
    If no image has manual annotations, recommend an AI task: take the AI task covering the most images.

    Returns:
        (recommended_task_id | None,
         candidates[{task_id, object_count, human_object_count, task_kind, route, covers_images}],
         groups_span_multiple_tasks: bool)
    """
    ids = list(dict.fromkeys(
        str(i).strip() for i in (image_ids or []) if i and str(i).strip()
    ))
    if not ids:
        return None, [], False
    human = or_(
        DetectedObject.source.in_(("manual", "corrected")),
        DetectedObject.review_status == "accepted",
    )
    base = [
        DetectedObject.image_id.in_(ids),
        DetectedObject.included.isnot(False),
        DetectedObject.review_status != "rejected",
    ]
    all_rows = (
        db.query(DetectedObject.image_id, DetectedObject.task_id,
                 sa_func.count(DetectedObject.id))
        .filter(*base)
        .group_by(DetectedObject.image_id, DetectedObject.task_id)
        .all()
    )
    human_rows = (
        db.query(DetectedObject.image_id, DetectedObject.task_id,
                 sa_func.count(DetectedObject.id))
        .filter(*base, human)
        .group_by(DetectedObject.image_id, DetectedObject.task_id)
        .all()
    )
    obj_cnt: Dict[str, int] = {}
    human_cnt: Dict[str, int] = {}
    ai_cover: Dict[str, set] = {}
    ann_cover: Dict[str, set] = {}
    for iid, tid, n in all_rows:
        tid = (tid or "").strip()
        if not tid or tid.startswith("ST-"):
            continue
        obj_cnt[tid] = obj_cnt.get(tid, 0) + int(n or 0)
        if not tid.startswith("AN-"):
            ai_cover.setdefault(tid, set()).add(iid)
    for iid, tid, n in human_rows:
        tid = (tid or "").strip()
        if tid.startswith("AN-") and n:
            human_cnt[tid] = human_cnt.get(tid, 0) + int(n)
            ann_cover.setdefault(tid, set()).add(iid)
    candidates: List[Dict[str, Any]] = []
    for tid, cnt in sorted(obj_cnt.items(), key=lambda kv: -kv[1]):
        is_ann = tid.startswith("AN-")
        cover = ann_cover.get(tid, set()) if is_ann else ai_cover.get(tid, set())
        candidates.append({
            "task_id": tid,
            "object_count": cnt,
            "human_object_count": human_cnt.get(tid, 0),
            "task_kind": "annotation" if is_ann else "ai",
            "route": "annotation" if is_ann else "model",
            "covers_images": len(cover),
        })
    if ann_cover:
        best = max(ann_cover, key=lambda t: (len(ann_cover[t]), human_cnt.get(t, 0), t))
        annotated = set().union(*ann_cover.values())
        return best, candidates, not annotated.issubset(ann_cover[best])
    if ai_cover:
        best = max(ai_cover, key=lambda t: (len(ai_cover[t]), obj_cnt.get(t, 0), t))
        covered = set().union(*ai_cover.values())
        return best, candidates, not covered.issubset(ai_cover[best])
    return None, candidates, False


def _set_detail(db: Session, set_row: ImageExperimentSet) -> Dict[str, Any]:
    """Assemble the set details"""
    groups = (db.query(ImageExperimentGroup)
              .filter(ImageExperimentGroup.set_id == set_row.set_id)
              .order_by(ImageExperimentGroup.sort_order.asc(),
                        ImageExperimentGroup.id.asc())
              .all())
    group_items = []
    for g in groups:
        image_ids = [
            m[0] for m in db.query(ImageExperimentGroupMember.image_id)
            .filter(ImageExperimentGroupMember.group_id == g.group_id)
            .all()
        ]
        name_map = {}
        if image_ids:
            imgs = db.query(Image.image_id, Image.image_name).filter(
                Image.image_id.in_(image_ids)
            ).all()
            name_map = {i.image_id: i.image_name for i in imgs}
        group_items.append({
            "group_id": g.group_id,
            "group_name": g.group_name,
            "sort_order": g.sort_order or 0,
            "image_ids": image_ids,
            "images": [
                {"image_id": iid, "image_name": name_map.get(iid, iid)}
                for iid in image_ids
            ],
        })
    all_image_ids = list(dict.fromkeys(
        iid for g in group_items for iid in g["image_ids"]
    ))
    suggested_tid, source_candidates, span_multi = _suggest_source_task_for_images(
        db, all_image_ids)
    annotated_count = 0
    if all_image_ids:
        from services.image_service import image_has_structure_annotation
        for iid in all_image_ids:
            if image_has_structure_annotation(db, iid):
                annotated_count += 1
    # When created_by is empty, fall back to the project / research group ownership for display, without fabricating a stored value
    created_by = set_row.created_by
    created_by_source = "recorded"
    if not created_by:
        try:
            from models.mysql.project import Project
            from models.mysql.research_group import ResearchGroup
            if set_row.project_id:
                proj = db.query(Project).filter(Project.project_id == set_row.project_id).first()
                if proj and getattr(proj, "created_by", None):
                    created_by = proj.created_by
                    created_by_source = "project"
                elif proj and getattr(proj, "research_group_id", None):
                    grp = db.query(ResearchGroup).filter(
                        ResearchGroup.group_id == proj.research_group_id).first()
                    if grp and getattr(grp, "created_by", None):
                        created_by = grp.created_by
                        created_by_source = "group"
        except Exception:
            pass
    return {
        "set_id": set_row.set_id,
        "set_name": set_row.set_name,
        "project_id": set_row.project_id,
        "description": set_row.description,
        "created_by": created_by,
        "created_by_source": created_by_source,
        "created_at": set_row.created_at.isoformat() if set_row.created_at else None,
        "updated_at": set_row.updated_at.isoformat() if set_row.updated_at else None,
        "groups": group_items,
        "group_config": _group_config_from_set(db, set_row.set_id),
        "image_count": len(all_image_ids),
        "annotated_image_count": annotated_count,
        "suggested_source_task_id": suggested_tid,
        "source_task_candidates": source_candidates,
        "groups_span_multiple_tasks": span_multi,
    }


def _purge_within_set(db: Session, image_ids: List[str], set_id: str) -> None:
    """Remove the group membership of images within the same set only (the same image may appear in other sets)"""
    ids = list(dict.fromkeys(
        str(i).strip() for i in (image_ids or []) if i and str(i).strip()
    ))
    if not ids or not set_id:
        return
    gids = [r[0] for r in db.query(ImageExperimentGroup.group_id)
            .filter(ImageExperimentGroup.set_id == set_id).all()]
    if not gids:
        return
    db.execute(
        delete(ImageExperimentGroupMember).where(
            ImageExperimentGroupMember.image_id.in_(ids),
            ImageExperimentGroupMember.group_id.in_(gids),
        )
    )


def _dedupe_across_groups(norm: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Within one set an image goes into only one group (the group that appears first wins)"""
    seen = set()
    for g in norm:
        kept = []
        for iid in g["image_ids"]:
            if iid in seen:
                continue
            seen.add(iid)
            kept.append(iid)
        g["image_ids"] = kept
    return norm


def _purge_image_memberships(db: Session, image_ids: List[str],
                             except_set_id: Optional[str] = None) -> None:
    """(No longer called: kept for reference only; the old rule that an image keeps a single group set globally has been dropped)"""
    """Remove image memberships from experiment groups; an image keeps its membership in only one group set globally

    Args:
        db: Session
        image_ids: list of image IDs to clean up
        except_set_id: keep the memberships in this set (used when updating a set)
    """
    ids = list(dict.fromkeys(
        str(i).strip() for i in (image_ids or []) if i and str(i).strip()
    ))
    if not ids:
        return
    group_q = db.query(ImageExperimentGroup.group_id)
    if except_set_id:
        group_q = group_q.filter(ImageExperimentGroup.set_id != except_set_id)
    group_ids = [r[0] for r in group_q.all()]
    if not group_ids:
        return
    db.execute(
        delete(ImageExperimentGroupMember).where(
            ImageExperimentGroupMember.image_id.in_(ids),
            ImageExperimentGroupMember.group_id.in_(group_ids),
        )
    )


def create_set(db: Session, *,
               set_name: str,
               groups: List[Dict[str, Any]],
               project_id: Optional[str] = None,
               description: Optional[str] = None,
               created_by: Optional[str] = None,
               user: Optional[dict] = None,
               skip_access_check: bool = False) -> Dict[str, Any]:
    """Create a group set and its groups

    skip_access_check: skip the project check for internal task calls (the caller has already checked task/project permissions);
        when user is passed, image permissions are still checked
    """
    name = (set_name or "").strip()
    if not name:
        raise BizError(ERR_PARAM_INVALID, "Please enter a group set name")
    norm = _dedupe_across_groups(_normalize_groups(groups))
    all_iids = [iid for g in norm for iid in g["image_ids"]]
    if project_id and not skip_access_check:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    if all_iids and (user is not None or not skip_access_check):
        research_group_service.ensure_user_can_access_images(db, user, all_iids)
    # Do not remove these images from other sets
    set_id = _new_set_id()
    db.add(ImageExperimentSet(
        set_id=set_id,
        set_name=name,
        project_id=project_id or None,
        description=description or None,
        created_by=created_by or None,
    ))
    for g in norm:
        gid = _new_group_id()
        db.add(ImageExperimentGroup(
            group_id=gid,
            set_id=set_id,
            group_name=g["group_name"],
            sort_order=g["sort_order"],
        ))
        for iid in g["image_ids"]:
            db.add(ImageExperimentGroupMember(group_id=gid, image_id=iid))
    db.commit()
    row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    logger.info("Created experiment group set set_id=%s groups=%d", set_id, len(norm))
    return _set_detail(db, row)


def update_set(db: Session, set_id: str, *,
               set_name: Optional[str] = None,
               groups: Optional[List[Dict[str, Any]]] = None,
               project_id: Optional[str] = None,
               description: Optional[str] = None,
               user: Optional[dict] = None,
               skip_access_check: bool = False) -> Dict[str, Any]:
    """Update a set; when groups is passed, all groups are replaced

    skip_access_check: skip the set/project check for internal task calls; when user is passed, image permissions are still checked
    """
    if not skip_access_check:
        research_group_service.ensure_user_can_access_group_set(db, user, set_id)
    row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    if not row:
        raise BizError(ERR_PARAM_INVALID, "Group set does not exist")
    if project_id is not None and project_id and not skip_access_check:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    if set_name is not None:
        row.set_name = set_name.strip() or row.set_name
    if project_id is not None:
        row.project_id = project_id or None
    if description is not None:
        row.description = description
    if groups is not None:
        norm = _dedupe_across_groups(_normalize_groups(groups))
        all_iids = [iid for g in norm for iid in g["image_ids"]]
        if all_iids and (user is not None or not skip_access_check):
            research_group_service.ensure_user_can_access_images(db, user, all_iids)
        # Do not remove these images from other sets (the old members of this set are replaced as a whole below)
        old_groups = db.query(ImageExperimentGroup).filter(
            ImageExperimentGroup.set_id == set_id
        ).all()
        old_gids = [g.group_id for g in old_groups]
        if old_gids:
            db.execute(
                delete(ImageExperimentGroupMember).where(
                    ImageExperimentGroupMember.group_id.in_(old_gids)
                )
            )
            db.execute(
                delete(ImageExperimentGroup).where(
                    ImageExperimentGroup.set_id == set_id
                )
            )
        for g in norm:
            gid = _new_group_id()
            db.add(ImageExperimentGroup(
                group_id=gid,
                set_id=set_id,
                group_name=g["group_name"],
                sort_order=g["sort_order"],
            ))
            for iid in g["image_ids"]:
                db.add(ImageExperimentGroupMember(group_id=gid, image_id=iid))
    db.commit()
    db.refresh(row)
    return _set_detail(db, row)


def delete_set(db: Session, set_id: str,
               user: Optional[dict] = None) -> Dict[str, Any]:
    """Delete a group set and remove its references in analysis tasks"""
    research_group_service.ensure_user_can_access_group_set(db, user, set_id)
    row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    if not row:
        return {"affected": 0}
    _clear_task_refs_to_set(db, set_id)
    gids = [
        g.group_id for g in db.query(ImageExperimentGroup).filter(
            ImageExperimentGroup.set_id == set_id
        ).all()
    ]
    if gids:
        db.execute(
            delete(ImageExperimentGroupMember).where(
                ImageExperimentGroupMember.group_id.in_(gids)
            )
        )
        db.execute(
            delete(ImageExperimentGroup).where(
                ImageExperimentGroup.set_id == set_id
            )
        )
    db.execute(
        delete(ImageExperimentSet).where(
            ImageExperimentSet.set_id == set_id
        )
    )
    db.commit()
    logger.info("Deleted experiment group set set_id=%s", set_id)
    return {"affected": 1}


def _clear_task_refs_to_set(db: Session, set_id: str) -> int:
    """Remove references to deleted sets from the analysis task params"""
    from models.mysql.analysis import AnalysisTask

    sid = (set_id or "").strip()
    if not sid:
        return 0
    cleared = 0
    tasks = db.query(AnalysisTask).filter(
        AnalysisTask.params_json.isnot(None)
    ).all()
    for task in tasks:
        params = dict(task.params_json or {})
        if params.get("group_set_id") != sid:
            continue
        params.pop("group_set_id", None)
        task.params_json = params
        cleared += 1
    if cleared:
        db.flush()
    return cleared


def batch_delete_sets(db: Session, set_ids: List[str],
                      user: Optional[dict] = None) -> Dict[str, Any]:
    """Delete group sets in batch"""
    ids = list(dict.fromkeys(
        str(i).strip() for i in (set_ids or []) if i and str(i).strip()
    ))
    deleted = 0
    not_found = 0
    for sid in ids:
        row = db.query(ImageExperimentSet).filter(
            ImageExperimentSet.set_id == sid
        ).first()
        if not row:
            not_found += 1
            continue
        result = delete_set(db, sid, user=user)
        deleted += int(result.get("affected") or 0)
    return {
        "deleted": deleted,
        "not_found": not_found,
        "requested": len(ids),
    }


def list_sets(db: Session, *,
              project_id: Optional[str] = None,
              keyword: Optional[str] = None,
              page: int = 1,
              page_size: int = 50,
              user: Optional[dict] = None) -> Dict[str, Any]:
    """List group sets with pagination"""
    q = db.query(ImageExperimentSet)
    q = research_group_service.apply_group_set_scope(q, db, user)
    if project_id:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
        # Including generic sets not bound to a project (an image library save may have no project selected)
        q = q.filter(or_(
            ImageExperimentSet.project_id == project_id,
            ImageExperimentSet.project_id.is_(None),
        ))
    if keyword:
        like = f"%{keyword.strip()}%"
        q = q.filter(ImageExperimentSet.set_name.like(like))
    total = q.count()
    items = (q.order_by(ImageExperimentSet.id.desc())
             .offset((page - 1) * page_size)
             .limit(page_size).all())
    rows = []
    for s in items:
        group_count = db.query(ImageExperimentGroup).filter(
            ImageExperimentGroup.set_id == s.set_id
        ).count()
        member_count = 0
        gids = [g.group_id for g in db.query(ImageExperimentGroup).filter(
            ImageExperimentGroup.set_id == s.set_id
        ).all()]
        if gids:
            member_count = db.query(ImageExperimentGroupMember).filter(
                ImageExperimentGroupMember.group_id.in_(gids)
            ).count()
        rows.append({
            "set_id": s.set_id,
            "set_name": s.set_name,
            "project_id": s.project_id,
            "description": s.description,
            "group_count": group_count,
            "image_count": member_count,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
        })
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": rows,
    }


def get_set(db: Session, set_id: str,
            user: Optional[dict] = None,
            skip_access_check: bool = False) -> Dict[str, Any]:
    """Get the set details"""
    if not skip_access_check:
        research_group_service.ensure_user_can_access_group_set(db, user, set_id)
    row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    if not row:
        raise BizError(ERR_PARAM_INVALID, "Group set does not exist")
    return _set_detail(db, row)


def append_images_to_group(db: Session, group_id: str,
                           image_ids: List[str],
                           user: Optional[dict] = None) -> Dict[str, Any]:
    """Append images to an existing group (deduplicated)"""
    grp = db.query(ImageExperimentGroup).filter(
        ImageExperimentGroup.group_id == group_id
    ).first()
    if not grp:
        raise BizError(ERR_PARAM_INVALID, "Experiment group does not exist")
    research_group_service.ensure_user_can_access_group_set(db, user, grp.set_id)
    clean_ids = [
        str(i).strip() for i in (image_ids or []) if i and str(i).strip()
    ]
    if clean_ids:
        research_group_service.ensure_user_can_access_images(db, user, clean_ids)
    added = 0
    for iid in image_ids:
        sid = (iid or "").strip()
        if not sid:
            continue
        exists = db.query(ImageExperimentGroupMember).filter(
            ImageExperimentGroupMember.group_id == group_id,
            ImageExperimentGroupMember.image_id == sid,
        ).first()
        if exists:
            continue
        _purge_within_set(db, [sid], grp.set_id)
        db.add(ImageExperimentGroupMember(group_id=group_id, image_id=sid))
        added += 1
    db.commit()
    return {"added": added, "group_id": group_id}


def _groups_in_set(db: Session, set_id: str) -> List[ImageExperimentGroup]:
    """List all experiment groups in a set"""
    return (
        db.query(ImageExperimentGroup)
        .filter(ImageExperimentGroup.set_id == set_id)
        .order_by(ImageExperimentGroup.sort_order.asc(),
                  ImageExperimentGroup.id.asc())
        .all()
    )


def resolve_for_images(db: Session, image_ids: List[str],
                       preferred_set_id: Optional[str] = None) -> Dict[str, Any]:
    """Resolve the group membership of a batch of images in the current/best group set

    Args:
        db: Session
        image_ids: list of image IDs
        preferred_set_id: set ID to use first (e.g. the one saved in the task params)

    Returns:
        set_id, set_name, groups[], image_groups{ image_id: {group_id, group_name}|None }
    """
    ids = list(dict.fromkeys(
        str(i).strip() for i in (image_ids or []) if i and str(i).strip()
    ))
    empty: Dict[str, Any] = {
        "set_id": None,
        "set_name": None,
        "groups": [],
        "image_groups": {i: None for i in ids},
    }
    if not ids:
        return empty

    set_id = (preferred_set_id or "").strip() or None
    if not set_id:
        return empty

    set_row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    if not set_row:
        return empty

    groups = _groups_in_set(db, set_id)
    group_opts = [
        {"group_id": g.group_id, "group_name": g.group_name}
        for g in groups
    ]
    image_groups: Dict[str, Optional[Dict[str, str]]] = {i: None for i in ids}

    if groups:
        gids = [g.group_id for g in groups]
        rows = (
            db.query(ImageExperimentGroupMember, ImageExperimentGroup)
            .join(
                ImageExperimentGroup,
                ImageExperimentGroup.group_id == ImageExperimentGroupMember.group_id,
            )
            .filter(
                ImageExperimentGroupMember.group_id.in_(gids),
                ImageExperimentGroupMember.image_id.in_(ids),
            )
            .all()
        )
        for member, grp in rows:
            image_groups[member.image_id] = {
                "group_id": grp.group_id,
                "group_name": grp.group_name,
            }

    return {
        "set_id": set_id,
        "set_name": set_row.set_name,
        "groups": group_opts,
        "image_groups": image_groups,
    }


def assign_image_to_group(db: Session, set_id: str, image_id: str,
                          group_name: Optional[str]) -> Dict[str, Any]:
    """Assign an image to a group within a set (an image keeps only one membership within the set, without affecting other sets)

    Args:
        db: Session
        set_id: group set ID
        image_id: image ID
        group_name: group name; empty or "ungrouped" removes the image from groups in this set

    Returns:
        assignment result
    """
    iid = (image_id or "").strip()
    if not iid:
        raise BizError(ERR_PARAM_INVALID, "Missing image_id")
    set_row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == set_id
    ).first()
    if not set_row:
        raise BizError(ERR_PARAM_INVALID, "Group set does not exist")

    name = (group_name or "").strip()
    if not name or name in ("ungrouped", "—", "-"):
        _purge_within_set(db, [iid], set_id)
        db.commit()
        return {"image_id": iid, "group_id": None, "group_name": None}

    _purge_within_set(db, [iid], set_id)

    groups = _groups_in_set(db, set_id)
    grp = db.query(ImageExperimentGroup).filter(
        ImageExperimentGroup.set_id == set_id,
        ImageExperimentGroup.group_name == name,
    ).first()
    if not grp:
        max_sort = max((g.sort_order or 0 for g in groups), default=-1)
        grp = ImageExperimentGroup(
            group_id=_new_group_id(),
            set_id=set_id,
            group_name=name,
            sort_order=max_sort + 1,
        )
        db.add(grp)
        db.flush()

    db.add(ImageExperimentGroupMember(group_id=grp.group_id, image_id=iid))
    db.commit()
    return {
        "image_id": iid,
        "group_id": grp.group_id,
        "group_name": grp.group_name,
    }


def ensure_set_for_task(db: Session, *,
                        task_id: str,
                        task_name: str,
                        image_ids: List[str],
                        project_id: Optional[str] = None,
                        preferred_set_id: Optional[str] = None,
                        lang: str = "zh",
                        create: bool = True) -> Dict[str, Any]:
    """Ensure the task has an associated group set; if none is bound, create a dedicated set for the task (never auto-match historical sets)

    create: when False (read only, e.g. opening the task page or fetching groups for statistics) no set is created,
    and only the default group names are returned for the dropdown; a set is created only when images are actually assigned or groups saved, avoiding many empty sets

    Args:
        db: Session
        task_id: analysis task ID
        task_name: task name
        image_ids: image IDs in the task
        project_id: project ID
        preferred_set_id: specified set ID
        lang: language of default group/set names zh / en (the caller has already checked task access permissions)

    Returns:
        resolve_for_images structure
    """
    from models.mysql.analysis import AnalysisTask

    task = db.query(AnalysisTask).filter(
        AnalysisTask.task_id == task_id
    ).first()
    params = dict(task.params_json or {}) if task else {}
    sid = (preferred_set_id or params.get("group_set_id") or "").strip() or None

    if sid:
        resolved = resolve_for_images(db, image_ids, sid)
        if resolved.get("set_id"):
            if task and params.get("group_set_id") != resolved["set_id"]:
                params["group_set_id"] = resolved["set_id"]
                task.params_json = params
                db.commit()
            return resolved
        if task and params.get("group_set_id"):
            params.pop("group_set_id", None)
            task.params_json = params
            db.commit()

    en = str(lang or "").lower().startswith("en")
    if not create:
        # Read-only: do not create a set; default group names are only dropdown options (group_id is a placeholder)
        ids = list(dict.fromkeys(str(i).strip() for i in (image_ids or []) if i and str(i).strip()))
        return {
            "set_id": None,
            "set_name": None,
            "groups": [
                {"group_id": "default-1", "group_name": "Control" if en else "Control"},
                {"group_id": "default-2", "group_name": "Treatment" if en else "Treatment"},
            ],
            "image_groups": {i: None for i in ids},
        }
    default_groups = [
        {"group_name": "Control" if en else "Control", "image_ids": []},
        {"group_name": "Treatment" if en else "Treatment", "image_ids": []},
    ]
    base_name = (task_name or task_id).strip()
    detail = create_set(
        db,
        set_name=f"{base_name} groups" if en else f"{base_name} groups",
        groups=default_groups,
        project_id=project_id,
        skip_access_check=True,
    )
    new_sid = detail["set_id"]
    if task:
        params["group_set_id"] = new_sid
        task.params_json = params
        db.commit()
    return resolve_for_images(db, image_ids, new_sid)
