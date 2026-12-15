import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import or_
from sqlalchemy.orm import Session

from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject
from models.mysql.annotation import AnnotationTask, Dataset, TrainingJob
from models.mysql.compare import ComparisonTask
from models.mysql.image import Image
from models.mysql.image_group import (
    ImageExperimentGroup,
    ImageExperimentGroupMember,
    ImageExperimentSet,
)
from models.mysql.project import Project
from models.mysql.statistics import StatisticsTask
from models.mysql.research_group import (
    ImageArchiveBackup,
    ImageMetadataEdit,
    ResearchGroup,
    ResearchGroupMember,
    UserNotification,
)
from models.mysql.user import User
from services import microscope_scope_service
from utils.errors import (
    BizError,
    ERR_IMAGE_NOT_FOUND,
    ERR_NOT_FOUND,
    ERR_PARAM_INVALID,
    ERR_UNAUTHORIZED,
)


def _gid() -> str:
    return f"RG-{uuid.uuid4().hex[:8]}"


def _eid() -> str:
    return f"ME-{uuid.uuid4().hex[:8]}"


def _aid() -> str:
    return f"AR-{uuid.uuid4().hex[:8]}"


def _nid() -> str:
    return f"NT-{uuid.uuid4().hex[:8]}"


def is_admin(user: Optional[dict]) -> bool:
    return bool(user and user.get("role") == "admin")


def is_platform_operator(user: Optional[dict]) -> bool:
    """Administrator, engineer, technician: may operate on images across the whole library (upload, assign, review, archive)"""
    return bool(user and user.get("role") in ("admin", "engineer", "tech"))


# Public project visibility: only public is readable site-wide; private/lab still follow the research group
PUBLIC_PROJECT_VISIBILITIES = frozenset({"public"})


def project_is_public_readable(proj: Optional[Project]) -> bool:
    """Whether the project is publicly readable"""
    if not proj:
        return False
    return str(proj.visibility or "").strip().lower() in PUBLIC_PROJECT_VISIBILITIES


def public_project_ids(db: Session) -> List[str]:
    """List of project IDs with visibility=public"""
    rows = db.query(Project.project_id).filter(
        Project.visibility.in_(tuple(PUBLIC_PROJECT_VISIBILITIES))
    ).all()
    return [r[0] for r in rows if r and r[0]]


def image_is_public_readable(db: Session, img: Optional[Image]) -> bool:
    """Whether the image is readable by logged-in users via the shared flag or a public project"""
    if not img:
        return False
    if bool(getattr(img, "is_shared", False)):
        return True
    pid = (img.project_id or "").strip()
    if not pid:
        return False
    proj = db.query(Project).filter(Project.project_id == pid).first()
    return project_is_public_readable(proj)


def user_in_image_research_group(db: Session, user: Optional[dict], img: Image) -> bool:
    """Whether the user belongs to the image's research group (or the group of the image's project); excludes the public-sharing shortcut"""
    if not user or not img:
        return False
    if is_platform_operator(user):
        return True
    gids = user_group_ids(db, user.get("user_id") or "")
    if not gids:
        return False
    if img.research_group_id and img.research_group_id in gids:
        return True
    if img.project_id:
        proj = db.query(Project).filter(Project.project_id == img.project_id).first()
        if proj and proj.research_group_id and proj.research_group_id in gids:
            return True
    return False


def user_group_ids(db: Session, user_id: str) -> List[str]:
    """List of research group IDs the user belongs to"""
    if not user_id:
        return []
    rows = db.query(ResearchGroupMember.group_id).filter(
        ResearchGroupMember.user_id == user_id
    ).all()
    return [r[0] for r in rows]


def list_user_groups(db: Session, user_id: str) -> List[Dict[str, Any]]:
    """Research groups the user has joined"""
    rows = db.query(ResearchGroupMember, ResearchGroup).join(
        ResearchGroup, ResearchGroup.group_id == ResearchGroupMember.group_id
    ).filter(ResearchGroupMember.user_id == user_id).all()
    return [
        {
            "group_id": m.group_id,
            "group_name": g.group_name,
            "member_role": m.member_role,
        }
        for m, g in rows
    ]


def set_user_groups(db: Session, user_id: str, group_ids: List[str],
                    default_role: str = "member") -> Dict[str, Any]:
    """Overwrite the research groups a user belongs to (administrator operation)"""
    group_ids = [g.strip() for g in (group_ids or []) if g and str(g).strip()]
    db.query(ResearchGroupMember).filter(
        ResearchGroupMember.user_id == user_id
    ).delete()
    for gid in group_ids:
        if not db.query(ResearchGroup).filter(ResearchGroup.group_id == gid).first():
            continue
        db.add(ResearchGroupMember(
            group_id=gid, user_id=user_id, member_role=default_role))
    db.commit()
    return {"user_id": user_id, "group_ids": group_ids}


def visible_group_ids(db: Session, user: Optional[dict]) -> Optional[List[str]]:
    """None means no restriction (administrator/engineer/technician); otherwise the list of visible research groups"""
    if not user:
        return []
    if is_platform_operator(user):
        return None
    return user_group_ids(db, user.get("user_id") or "")


def apply_group_scope(q, db: Session, user: Optional[dict], *,
                      include_public: bool = True):
    """Visibility scope for non-platform operators.

    - Default (include_public=True, list/read-only): images of own research group
      + is_shared=1 images + images under visibility=public projects
    - include_public=False (write operations): own research group only; public sharing does not count as writable
    Engineers are additionally filtered by SEM/TEM microscope scope.
    """
    if not user:
        return q.filter(Image.image_id == "__none__")
    gids = visible_group_ids(db, user)
    if gids is None:
        return microscope_scope_service.apply_microscope_scope(q, db, user)

    clauses = []
    if gids:
        clauses.append(Image.research_group_id.in_(gids))
        project_ids = [
            p[0] for p in db.query(Project.project_id).filter(
                Project.research_group_id.in_(gids)
            ).all()
        ]
        if project_ids:
            clauses.append(Image.project_id.in_(project_ids))

    if include_public:
        clauses.append(Image.is_shared.is_(True))
        pub_pids = public_project_ids(db)
        if pub_pids:
            clauses.append(Image.project_id.in_(pub_pids))

    if not clauses:
        return q.filter(Image.image_id == "__none__")
    q = q.filter(or_(*clauses))
    return microscope_scope_service.apply_microscope_scope(q, db, user)


def list_groups(db: Session, user: Optional[dict] = None,
                page: int = 1, page_size: int = 100) -> Dict[str, Any]:
    q = db.query(ResearchGroup)
    gids = visible_group_ids(db, user)
    if gids is not None:
        if not gids:
            return {"total": 0, "page": page, "page_size": page_size, "items": []}
        q = q.filter(ResearchGroup.group_id.in_(gids))
    total = q.count()
    items = q.order_by(ResearchGroup.id.desc()).offset(
        (page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "group_id": g.group_id,
                "group_name": g.group_name,
                "description": g.description,
                "created_by": g.created_by,
                "created_at": g.created_at.isoformat() if g.created_at else None,
            }
            for g in items
        ],
    }


def create_group(db: Session, *, group_name: str, description: Optional[str],
                 created_by: Optional[str],
                 initial_member_role: str = "leader") -> Dict[str, Any]:
    gid = _gid()
    row = ResearchGroup(
        group_id=gid,
        group_name=group_name.strip(),
        description=description,
        created_by=created_by,
    )
    db.add(row)
    if created_by:
        db.add(ResearchGroupMember(
            group_id=gid, user_id=created_by, member_role=initial_member_role))
    db.commit()
    return {"group_id": gid, "group_name": group_name}


def update_group(db: Session, group_id: str, *,
                 group_name: Optional[str] = None,
                 description: Optional[str] = None,
                 has_description: bool = False) -> Dict[str, Any]:
    """Update research group name/description; the name must not duplicate another group."""
    from utils.errors import BizError, ERR_NOT_FOUND, ERR_PARAM_INVALID

    row = db.query(ResearchGroup).filter(ResearchGroup.group_id == group_id).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, f"Research group {group_id} not found", http_status=404)
    if group_name is not None:
        name = group_name.strip()
        if not name:
            raise BizError(ERR_PARAM_INVALID, "Research group name cannot be empty", http_status=400)
        dup = (
            db.query(ResearchGroup)
            .filter(
                ResearchGroup.group_name == name,
                ResearchGroup.group_id != group_id,
            )
            .first()
        )
        if dup:
            raise BizError(ERR_PARAM_INVALID, f"Research group name \"{name}\" already exists", http_status=400)
        row.group_name = name
    if has_description:
        row.description = description
    db.commit()
    return {
        "group_id": row.group_id,
        "group_name": row.group_name,
        "description": row.description,
    }


def _normalize_person_name(name: Optional[str]) -> str:
    """Name comparison: strip leading/trailing whitespace and ignore inner spaces"""
    if not name:
        return ""
    return "".join(str(name).strip().split())


def registrant_is_group_leader(registrant_name: Optional[str],
                               leader_name: Optional[str]) -> bool:
    """Treat the registrant as the research group leader if the registrant name matches the leader name"""
    a = _normalize_person_name(registrant_name)
    b = _normalize_person_name(leader_name)
    if not a or not b:
        return False
    return a == b


def delete_group(db: Session, group_id: str) -> Dict[str, Any]:
    db.query(ResearchGroupMember).filter(
        ResearchGroupMember.group_id == group_id).delete()
    n = db.query(ResearchGroup).filter(
        ResearchGroup.group_id == group_id).delete()
    db.commit()
    return {"deleted": n}


def add_member(db: Session, group_id: str, user_id: str,
               member_role: str = "member") -> Dict[str, Any]:
    exists = db.query(ResearchGroupMember).filter(
        ResearchGroupMember.group_id == group_id,
        ResearchGroupMember.user_id == user_id,
    ).first()
    if exists:
        return {"group_id": group_id, "user_id": user_id, "exists": True}
    db.add(ResearchGroupMember(
        group_id=group_id, user_id=user_id, member_role=member_role))
    db.commit()
    return {"group_id": group_id, "user_id": user_id}


def find_group_by_name(db: Session, group_name: str) -> Optional[ResearchGroup]:
    """Exact match of a research group by name (leading/trailing whitespace stripped)"""
    name = (group_name or "").strip()
    if not name:
        return None
    return db.query(ResearchGroup).filter(
        ResearchGroup.group_name == name
    ).first()


def provision_registration_group_project(
    db: Session,
    *,
    user_id: str,
    group_name: str,
    project_name: str,
    full_name: Optional[str] = None,
    group_leader_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Registration approved: create the research group/project automatically if missing, and link the user

    Args:
        db: Session
        user_id: user ID
        group_name: requested research group name
        project_name: requested project name
        full_name: registrant name
        group_leader_name: research group leader name (leader if same as registrant, otherwise member)
    Returns:
        link result (including whether newly created)
    """
    gname = (group_name or "").strip()
    pname = (project_name or "").strip()
    leader_name = (group_leader_name or "").strip()
    if not gname or not pname:
        raise BizError(ERR_UNAUTHORIZED, "Registration info is missing the research group or project name", http_status=400)
    if not leader_name:
        raise BizError(ERR_UNAUTHORIZED, "Registration info is missing the research group leader name", http_status=400)

    member_role = (
        "leader" if registrant_is_group_leader(full_name, leader_name) else "member"
    )

    grp = find_group_by_name(db, gname)
    created_group = False
    if grp:
        group_id = grp.group_id
        add_member(db, group_id, user_id, member_role)
    else:
        created = create_group(
            db,
            group_name=gname,
            description="Created automatically on registration approval",
            created_by=user_id,
            initial_member_role=member_role,
        )
        group_id = created["group_id"]
        created_group = True

    proj = (
        db.query(Project)
        .filter(
            Project.project_name == pname,
            Project.research_group_id == group_id,
        )
        .first()
    )
    created_project = False
    if proj:
        project_id = proj.project_id
    else:
        project_id = f"P-{uuid.uuid4().hex[:8]}"
        db.add(Project(
            project_id=project_id,
            project_name=pname,
            research_group_id=group_id,
            principal_investigator=leader_name,
            created_by=user_id,
            visibility="private",
            description="Created automatically on registration approval",
        ))
        db.commit()
        created_project = True

    return {
        "research_group_id": group_id,
        "research_group_name": gname,
        "project_id": project_id,
        "project_name": pname,
        "member_role": member_role,
        "group_leader_name": leader_name,
        "created_group": created_group,
        "created_project": created_project,
    }


def list_members(db: Session, group_id: str) -> List[Dict[str, Any]]:
    rows = db.query(ResearchGroupMember).filter(
        ResearchGroupMember.group_id == group_id).all()
    if not rows:
        return []
    user_ids = {r.user_id for r in rows if r.user_id}
    umap: Dict[str, Any] = {}
    if user_ids:
        from models.mysql.user import User
        users = db.query(User).filter(User.user_id.in_(list(user_ids))).all()
        umap = {u.user_id: u for u in users}
    out: List[Dict[str, Any]] = []
    for r in rows:
        u = umap.get(r.user_id)
        username = (u.username if u else None) or ""
        full_name = (u.full_name if u else None) or ""
        display_name = full_name.strip() or username.strip() or r.user_id
        out.append({
            "user_id": r.user_id,
            "username": username or None,
            "full_name": full_name or None,
            "display_name": display_name,
            "member_role": r.member_role,
            "joined_at": r.joined_at.isoformat() if r.joined_at else None,
        })
    return out


def project_name_map(db: Session, project_ids: Set[str]) -> Dict[str, str]:
    """Resolve project_id -> project name in bulk"""
    if not project_ids:
        return {}
    from models.mysql.project import Project
    rows = db.query(Project).filter(
        Project.project_id.in_(list(project_ids))).all()
    return {r.project_id: r.project_name for r in rows}


def group_name_map(db: Session, group_ids: Set[str]) -> Dict[str, str]:
    if not group_ids:
        return {}
    rows = db.query(ResearchGroup).filter(
        ResearchGroup.group_id.in_(list(group_ids))).all()
    return {r.group_id: r.group_name for r in rows}


def refresh_ai_review_status(db: Session, image_id: str) -> str:
    """Refresh the image AI review fields from analysis results and detected objects (manual final decisions are not overwritten)

    Manual decisions passed / rejected / needs_annotation are written by the review center and not changed here.
    Automatic state: stays pending while AI results or objects are waiting, for the per-image review queue.
    """
    from models.mysql.analysis import DetectedObject

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        return "none"

    terminal = ("passed", "rejected", "needs_annotation")
    if (img.ai_review_status or "") in terminal:
        db.commit()
        return img.ai_review_status

    results = db.query(AnalysisResult).filter(
        AnalysisResult.image_id == image_id).all()
    objs = db.query(DetectedObject).filter(
        DetectedObject.image_id == image_id).all()

    if not results and not objs:
        img.ai_review_status = "none"
    else:
        pending_obj = any(
            not (o.review_status or "").strip()
            or (o.review_status or "").lower() == "pending"
            for o in objs
            if o.included is not False
        )
        if pending_obj or results or objs:
            img.ai_review_status = "pending"
        else:
            img.ai_review_status = "none"
    db.commit()
    return img.ai_review_status


def submit_metadata_edit(db: Session, image_id: str, user_id: str,
                         payload: Dict[str, Any]) -> Dict[str, Any]:
    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found", http_status=404)
    eid = _eid()
    db.add(ImageMetadataEdit(
        edit_id=eid,
        image_id=image_id,
        user_id=user_id,
        payload_json=payload,
        status="pending",
    ))
    db.commit()
    return {"edit_id": eid, "status": "pending",
            "message": "Edit submitted; takes effect after administrator approval"}


def review_metadata_edit(db: Session, edit_id: str, reviewer_id: str,
                         approve: bool, comment: Optional[str] = None) -> Dict[str, Any]:
    row = db.query(ImageMetadataEdit).filter(
        ImageMetadataEdit.edit_id == edit_id).first()
    if not row:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Edit request not found", http_status=404)
    row.status = "approved" if approve else "rejected"
    row.reviewer_id = reviewer_id
    row.review_comment = comment
    row.reviewed_at = datetime.utcnow()
    if approve:
        img = db.query(Image).filter(Image.image_id == row.image_id).first()
        if img and isinstance(row.payload_json, dict):
            for k, v in row.payload_json.items():
                if hasattr(img, k):
                    setattr(img, k, v)
    elif not approve:
        # Rejection only changes the request status and notifies the submitter; image and metadata are untouched
        db.add(UserNotification(
            notification_id=_nid(),
            user_id=row.user_id,
            title="Metadata edit request rejected",
            content=(
                f"Image {row.image_id} metadata edit request was rejected by an administrator. "
                f"{(' Reason: ' + comment) if comment else ''}"
            ),
            related_type="metadata_edit",
            related_id=row.edit_id,
            read_flag=False,
        ))
    db.commit()
    return {"edit_id": edit_id, "status": row.status}


def list_notifications(db: Session, user_id: str, page: int = 1,
                       page_size: int = 50) -> Dict[str, Any]:
    """List in-site notifications of a user"""
    q = db.query(UserNotification).filter(UserNotification.user_id == user_id)
    total = q.count()
    items = q.order_by(UserNotification.id.desc()).offset(
        (page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "items": [
            {
                "notification_id": r.notification_id,
                "title": r.title,
                "content": r.content,
                "related_type": r.related_type,
                "related_id": r.related_id,
                "read_flag": bool(r.read_flag),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in items
        ],
    }


def list_pending_edits(db: Session, page: int = 1,
                       page_size: int = 50) -> Dict[str, Any]:
    q = db.query(ImageMetadataEdit).filter(ImageMetadataEdit.status == "pending")
    total = q.count()
    items = q.order_by(ImageMetadataEdit.id.desc()).offset(
        (page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "items": [
            {
                "edit_id": r.edit_id,
                "image_id": r.image_id,
                "user_id": r.user_id,
                "payload_json": r.payload_json,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in items
        ],
    }


def _image_full_snapshot(img: Image) -> Dict[str, Any]:
    """JSON snapshot of all columns of an image row (dates as ISO strings), for archive retention and checking

    Args:
        img: Image ORM object

    Returns:
        dict of column name -> value
    """
    snap: Dict[str, Any] = {}
    for col in Image.__table__.columns:
        val = getattr(img, col.name, None)
        if isinstance(val, datetime):
            val = val.isoformat()
        elif val is not None and not isinstance(val, (str, int, float, bool, list, dict)):
            val = str(val)
        snap[col.name] = val
    return snap


def archive_image(db: Session, image_id: str, operator_id: str,
                  reason: Optional[str] = None) -> Dict[str, Any]:
    """Explicit archive (soft delete): keeps the image row, sets removed_at, stores all metadata in the snapshot, restorable

    Args:
        db: Session
        image_id: image ID
        operator_id: operator
        reason: archive reason

    Returns:
        archive result (archive_id, scheduled purge time)
    """
    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        return {"archived": False}
    snap = _image_full_snapshot(img)
    snap["reason"] = reason or "Deleted by user"
    aid = _aid()
    now = datetime.utcnow()
    purge = now + timedelta(days=30)
    db.add(ImageArchiveBackup(
        archive_id=aid,
        image_id=img.image_id,
        snapshot_json=snap,
        file_path=img.file_path,
        thumbnail_path=img.thumbnail_path,
        research_group_id=img.research_group_id,
        project_id=img.project_id,
        archived_by=operator_id,
        purge_after=purge,
    ))
    img.removed_at = now
    img.removed_by = operator_id
    db.commit()
    return {"archive_id": aid, "purge_after": purge.isoformat(),
            "message": "Image archived; restore it from the archive list; marked for purge after expiry"}


def restore_archive(db: Session, archive_id: str, operator_id: str) -> Dict[str, Any]:
    """Restore an archived image: clear removed_at and write restore info to the backup record

    Args:
        db: Session
        archive_id: archive record ID
        operator_id: operator

    Returns:
        restore result
    """
    row = db.query(ImageArchiveBackup).filter(
        ImageArchiveBackup.archive_id == archive_id).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Archive record not found", http_status=404)
    if row.purged:
        raise BizError(ERR_PARAM_INVALID, "This archive is marked for purge and cannot be restored")
    if row.restored_at:
        return {"restored": True, "image_id": row.image_id, "already": True}
    img = (
        db.query(Image)
        .execution_options(include_removed=True)
        .filter(Image.image_id == row.image_id)
        .first()
    )
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND,
                       "Image row no longer exists (physical deletion before archiving became a soft delete); cannot restore automatically", http_status=404)
    img.removed_at = None
    img.removed_by = None
    row.restored_at = datetime.utcnow()
    row.restored_by = operator_id
    db.commit()
    return {"restored": True, "image_id": img.image_id}


def archive_rejected_image(db: Session, image_id: str, operator_id: str,
                           reason: Optional[str] = None) -> Dict[str, Any]:
    """Compatibility alias for the old call name: same as archive_image (no longer called when rejecting metadata requests)"""
    return archive_image(db, image_id, operator_id, reason)


def list_archives(db: Session, user: Optional[dict] = None,
                  page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    q = db.query(ImageArchiveBackup).filter(
        ImageArchiveBackup.purged.is_(False),
        ImageArchiveBackup.restored_at.is_(None),
    )
    gids = visible_group_ids(db, user)
    if gids is not None:
        if not gids:
            return {"total": 0, "page": page, "page_size": page_size, "items": []}
        q = q.filter(ImageArchiveBackup.research_group_id.in_(gids))
    total = q.count()
    items = q.order_by(ImageArchiveBackup.id.desc()).offset(
        (page - 1) * page_size).limit(page_size).all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "archive_id": r.archive_id,
                "image_id": r.image_id,
                "snapshot_json": r.snapshot_json,
                "research_group_id": r.research_group_id,
                "project_id": r.project_id,
                "archived_at": r.archived_at.isoformat() if r.archived_at else None,
                "purge_after": r.purge_after.isoformat() if r.purge_after else None,
            }
            for r in items
        ],
    }


def purge_archive(db: Session, archive_id: str) -> Dict[str, Any]:
    """Mark for purge: only sets the purged flag and makes it unrestorable; files and the image row are kept, no physical deletion"""
    row = db.query(ImageArchiveBackup).filter(
        ImageArchiveBackup.archive_id == archive_id).first()
    if not row:
        return {"purged": False}
    row.purged = True
    db.commit()
    return {"purged": True, "archive_id": archive_id}


def purge_expired_archives(db: Session) -> Dict[str, Any]:
    """Automatically purge archive backups past the retention period (purge_after reached and not yet purged)"""
    now = datetime.utcnow()
    rows = (
        db.query(ImageArchiveBackup)
        .filter(
            ImageArchiveBackup.purged.is_(False),
            ImageArchiveBackup.purge_after.isnot(None),
            ImageArchiveBackup.purge_after <= now,
        )
        .all()
    )
    purged_ids: List[str] = []
    for row in rows:
        row.purged = True
        purged_ids.append(row.archive_id)
    if purged_ids:
        db.commit()
    return {"purged_count": len(purged_ids), "archive_ids": purged_ids}


def ensure_user_can_access_image(db: Session, user: Optional[dict], image_id: str):
    """Check read-only image access: research group / is_shared / public project + engineer microscope scope"""
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this image", http_status=403)

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found", http_status=404)

    # Engineer: check microscope scope first (can still cross research groups)
    if str(user.get("role") or "").strip() == "engineer":
        if not microscope_scope_service.is_microscope_code_allowed(
            db, user, img.microscope_code
        ):
            raise BizError(ERR_UNAUTHORIZED, "No permission to access images of this microscope type", http_status=403)
        return

    if is_platform_operator(user):
        return

    if user_in_image_research_group(db, user, img):
        return
    if image_is_public_readable(db, img):
        return
    raise BizError(ERR_UNAUTHORIZED, "No permission to access this image", http_status=403)


def user_is_image_group_member(db: Session, user: Optional[dict], img: Image) -> bool:
    """Whether the user really belongs to the research group of the image (or its project); no role-based pass"""
    if not user or not img:
        return False
    gids = user_group_ids(db, user.get("user_id") or "")
    if not gids:
        return False
    if img.research_group_id and img.research_group_id in gids:
        return True
    if img.project_id:
        proj = db.query(Project).filter(Project.project_id == img.project_id).first()
        if proj and proj.research_group_id and proj.research_group_id in gids:
            return True
    return False


def ensure_user_can_modify_image(db: Session, user: Optional[dict], image_id: str,
                                 cross_group: Optional[bool] = None):
    """Check image write permission (permission matrix, no hard-coded role pass)

    Passes when:
    - admin;
    - the role has image_edit_all in the matrix (may write images of any research group; engineers are also limited by microscope scope);
    - the role has image_edit and the user is a member of the image's research group.
    is_shared / public projects are read-only.

    Args:
        db: Session
        user: current user
        image_id: image ID
        cross_group: whether the role has image_edit_all; looked up in the matrix if None
    """
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "No permission to modify this image", http_status=403)

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found", http_status=404)

    role = str(user.get("role") or "").strip()
    if role == "admin":
        return
    from services.permission_service import has_permission
    if cross_group is None:
        cross_group = has_permission(db, role, "image_edit_all")
    if cross_group:
        if role == "engineer" and not microscope_scope_service.is_microscope_code_allowed(
            db, user, img.microscope_code
        ):
            raise BizError(ERR_UNAUTHORIZED, "No permission to modify images of this microscope type", http_status=403)
        return

    if has_permission(db, role, "image_edit") and user_is_image_group_member(db, user, img):
        return
    raise BizError(ERR_UNAUTHORIZED, "No permission to modify this image (public/shared is read-only)", http_status=403)


def ensure_user_can_access_images(db: Session, user: Optional[dict],
                                  image_ids: List[str]) -> None:
    """Check image access permission in bulk"""
    for iid in image_ids or []:
        sid = (iid or "").strip()
        if sid:
            ensure_user_can_access_image(db, user, sid)


def visible_project_ids(db: Session, user: Optional[dict], *,
                        include_public: bool = True) -> Optional[List[str]]:
    """None means all projects; otherwise visible project IDs (including public projects if requested)"""
    gids = visible_group_ids(db, user)
    if gids is None:
        return None
    ids: Set[str] = set()
    if gids:
        for r in db.query(Project.project_id).filter(
            Project.research_group_id.in_(gids)
        ).all():
            if r[0]:
                ids.add(r[0])
    if include_public:
        ids.update(public_project_ids(db))
    return list(ids)


def ensure_user_can_access_project(db: Session, user: Optional[dict],
                                   project_id: str) -> Project:
    """Check whether the current user may access the project (public projects are readable by logged-in users)"""
    pid = (project_id or "").strip()
    if not pid:
        raise BizError(ERR_PARAM_INVALID, "Invalid project ID")
    proj = db.query(Project).filter(Project.project_id == pid).first()
    if not proj:
        raise BizError(ERR_NOT_FOUND, "Project not found", http_status=404)
    if is_platform_operator(user):
        return proj
    if project_is_public_readable(proj):
        return proj
    uid = (user or {}).get("user_id") or ""
    gids = user_group_ids(db, uid)
    if not gids or (proj.research_group_id and proj.research_group_id not in gids):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this project", http_status=403)
    return proj


def ensure_user_can_modify_project(db: Session, user: Optional[dict],
                                   project_id: str) -> Project:
    """Check project write permission: public visibility does not count as writable"""
    pid = (project_id or "").strip()
    if not pid:
        raise BizError(ERR_PARAM_INVALID, "Invalid project ID")
    proj = db.query(Project).filter(Project.project_id == pid).first()
    if not proj:
        raise BizError(ERR_NOT_FOUND, "Project not found", http_status=404)
    if is_platform_operator(user):
        return proj
    uid = (user or {}).get("user_id") or ""
    gids = user_group_ids(db, uid)
    if not gids or (proj.research_group_id and proj.research_group_id not in gids):
        raise BizError(ERR_UNAUTHORIZED, "No permission to modify this project (public projects are read-only)", http_status=403)
    return proj


def ensure_user_can_access_research_group(db: Session, user: Optional[dict],
                                          group_id: str) -> ResearchGroup:
    """Check whether the current user may access the research group"""
    gid = (group_id or "").strip()
    if not gid:
        raise BizError(ERR_PARAM_INVALID, "Invalid research group ID")
    row = db.query(ResearchGroup).filter(ResearchGroup.group_id == gid).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Research group not found", http_status=404)
    if is_platform_operator(user):
        return row
    gids = visible_group_ids(db, user)
    if gids is None or gid in gids:
        return row
    raise BizError(ERR_UNAUTHORIZED, "No permission to access this research group", http_status=403)


def apply_analysis_task_scope(q, db: Session, user: Optional[dict]):
    """Analysis task: created by the user or in a project of the user's research group"""
    if not user:
        return q.filter(AnalysisTask.task_id == "__none__")
    if is_platform_operator(user):
        return q
    uid = user.get("user_id") or ""
    pids = visible_project_ids(db, user) or []
    clauses = [AnalysisTask.user_id == uid]
    if pids:
        clauses.append(AnalysisTask.project_id.in_(pids))
    return q.filter(or_(*clauses))


def apply_annotation_task_scope(q, db: Session, user: Optional[dict]):
    """Annotation task: creator/annotator/reviewer or in a project of the user"""
    if not user:
        return q.filter(AnnotationTask.task_id == "__none__")
    if is_platform_operator(user):
        return q
    uid = user.get("user_id") or ""
    pids = visible_project_ids(db, user) or []
    clauses = [
        AnnotationTask.creator_id == uid,
        AnnotationTask.annotator_id == uid,
        AnnotationTask.reviewer_id == uid,
    ]
    if pids:
        clauses.append(AnnotationTask.project_id.in_(pids))
    return q.filter(or_(*clauses))


def apply_statistics_task_scope(q, db: Session, user: Optional[dict]):
    """Statistics task: created by the user or in a project of the user"""
    if not user:
        return q.filter(StatisticsTask.statistics_task_id == "__none__")
    if is_platform_operator(user):
        return q
    uid = user.get("user_id") or ""
    pids = visible_project_ids(db, user) or []
    clauses = [StatisticsTask.created_by == uid]
    if pids:
        clauses.append(StatisticsTask.project_id.in_(pids))
    return q.filter(or_(*clauses))


def apply_comparison_task_scope(q, db: Session, user: Optional[dict]):
    """Comparison task: created by the user or in a project of the user"""
    if not user:
        return q.filter(ComparisonTask.comparison_task_id == "__none__")
    if is_platform_operator(user):
        return q
    uid = user.get("user_id") or ""
    pids = visible_project_ids(db, user) or []
    clauses = [ComparisonTask.created_by == uid]
    if pids:
        clauses.append(ComparisonTask.project_id.in_(pids))
    return q.filter(or_(*clauses))


def apply_group_set_scope(q, db: Session, user: Optional[dict]):
    """Experiment group set: belongs to a project, or a project-less set created by the user"""
    if not user:
        return q.filter(ImageExperimentSet.set_id == "__none__")
    if is_platform_operator(user):
        return q
    uid = user.get("user_id") or ""
    pids = visible_project_ids(db, user) or []
    clauses = []
    if pids:
        clauses.append(ImageExperimentSet.project_id.in_(pids))
    clauses.append(
        (ImageExperimentSet.project_id.is_(None))
        & (ImageExperimentSet.created_by == uid)
    )
    return q.filter(or_(*clauses))


def _analysis_task_allowed(db: Session, user: Optional[dict],
                           task: AnalysisTask) -> bool:
    if is_platform_operator(user):
        return True
    if not user or not task:
        return False
    uid = user.get("user_id") or ""
    if task.user_id == uid:
        return True
    pids = visible_project_ids(db, user) or []
    return bool(task.project_id and task.project_id in pids)


def ensure_user_can_access_analysis_task(db: Session, user: Optional[dict],
                                         task_id: str) -> AnalysisTask:
    tid = (task_id or "").strip()
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == tid).first()
    if not task:
        raise BizError(ERR_NOT_FOUND, "Analysis task not found", http_status=404)
    if not _analysis_task_allowed(db, user, task):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this analysis task", http_status=403)
    return task


def _annotation_task_allowed(db: Session, user: Optional[dict],
                             task: AnnotationTask) -> bool:
    if is_platform_operator(user):
        return True
    if not user or not task:
        return False
    uid = user.get("user_id") or ""
    if uid and uid in (task.creator_id, task.annotator_id, task.reviewer_id):
        return True
    pids = visible_project_ids(db, user) or []
    return bool(task.project_id and task.project_id in pids)


def ensure_user_can_access_annotation_task(db: Session, user: Optional[dict],
                                           task_id: str) -> AnnotationTask:
    tid = (task_id or "").strip()
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == tid).first()
    if not task:
        raise BizError(ERR_NOT_FOUND, "Annotation task not found", http_status=404)
    if not _annotation_task_allowed(db, user, task):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this annotation task", http_status=403)
    return task


def _statistics_task_allowed(db: Session, user: Optional[dict],
                             task: StatisticsTask) -> bool:
    if is_platform_operator(user):
        return True
    if not user or not task:
        return False
    uid = user.get("user_id") or ""
    if task.created_by == uid:
        return True
    pids = visible_project_ids(db, user) or []
    if task.project_id and task.project_id in pids:
        return True
    src = (task.analysis_task_id or "").strip()
    if not src:
        return False
    ai = db.query(AnalysisTask).filter(AnalysisTask.task_id == src).first()
    if ai and _analysis_task_allowed(db, user, ai):
        return True
    ann = db.query(AnnotationTask).filter(AnnotationTask.task_id == src).first()
    return bool(ann and _annotation_task_allowed(db, user, ann))


def ensure_user_can_access_statistics_task(db: Session, user: Optional[dict],
                                           statistics_task_id: str) -> StatisticsTask:
    tid = (statistics_task_id or "").strip()
    task = db.query(StatisticsTask).filter(
        StatisticsTask.statistics_task_id == tid
    ).first()
    if not task:
        raise BizError(ERR_NOT_FOUND, "Statistics task not found", http_status=404)
    if not _statistics_task_allowed(db, user, task):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this statistics task", http_status=403)
    return task


def _comparison_task_allowed(db: Session, user: Optional[dict],
                             task: ComparisonTask) -> bool:
    if is_platform_operator(user):
        return True
    if not user or not task:
        return False
    uid = user.get("user_id") or ""
    if task.created_by == uid:
        return True
    pids = visible_project_ids(db, user) or []
    if task.project_id and task.project_id in pids:
        return True
    src = (task.statistics_task_id or "").strip()
    if not src:
        return False
    st = db.query(StatisticsTask).filter(
        StatisticsTask.statistics_task_id == src
    ).first()
    return bool(st and _statistics_task_allowed(db, user, st))


def ensure_user_can_access_comparison_task(db: Session, user: Optional[dict],
                                           comparison_task_id: str) -> ComparisonTask:
    tid = (comparison_task_id or "").strip()
    task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == tid
    ).first()
    if not task:
        raise BizError(ERR_NOT_FOUND, "Comparison task not found", http_status=404)
    if not _comparison_task_allowed(db, user, task):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this comparison task", http_status=403)
    return task


def ensure_user_can_access_group_set(db: Session, user: Optional[dict],
                                     set_id: str) -> ImageExperimentSet:
    sid = (set_id or "").strip()
    row = db.query(ImageExperimentSet).filter(
        ImageExperimentSet.set_id == sid
    ).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Group set not found", http_status=404)
    if is_platform_operator(user):
        return row
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this group set", http_status=403)
    uid = user.get("user_id") or ""
    if row.project_id:
        ensure_user_can_access_project(db, user, row.project_id)
        return row
    if row.created_by and row.created_by == uid:
        return row
    gids = [
        g.group_id for g in db.query(ImageExperimentGroup).filter(
            ImageExperimentGroup.set_id == sid
        ).all()
    ]
    if not gids:
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this group set", http_status=403)
    member_ids = [
        m[0] for m in db.query(ImageExperimentGroupMember.image_id).filter(
            ImageExperimentGroupMember.group_id.in_(gids)
        ).all()
    ]
    if not member_ids:
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this group set", http_status=403)
    for iid in member_ids:
        try:
            ensure_user_can_access_image(db, user, iid)
            return row
        except BizError:
            continue
    raise BizError(ERR_UNAUTHORIZED, "No permission to access this group set", http_status=403)


def ensure_user_can_access_detected_object(db: Session, user: Optional[dict],
                                           object_id: str) -> DetectedObject:
    """Check whether a detected/annotated object is within the user's visible scope"""
    oid = (object_id or "").strip()
    obj = db.query(DetectedObject).filter(DetectedObject.object_id == oid).first()
    if not obj:
        raise BizError(ERR_NOT_FOUND, "Object not found", http_status=404)
    tid = (obj.task_id or "").strip()
    if tid:
        if db.query(AnnotationTask).filter(AnnotationTask.task_id == tid).first():
            ensure_user_can_access_annotation_task(db, user, tid)
        elif db.query(AnalysisTask).filter(AnalysisTask.task_id == tid).first():
            ensure_user_can_access_analysis_task(db, user, tid)
        else:
            ensure_user_can_access_image(db, user, obj.image_id)
    else:
        ensure_user_can_access_image(db, user, obj.image_id)
    return obj


def ensure_user_can_access_source_task(db: Session, user: Optional[dict],
                                       task_id: str):
    """Source task for statistics/comparison: accepts an AI analysis task ID or an annotation task ID"""
    tid = (task_id or "").strip()
    if not tid:
        raise BizError(ERR_PARAM_INVALID, "Invalid source task ID")
    if db.query(AnalysisTask).filter(AnalysisTask.task_id == tid).first():
        return ensure_user_can_access_analysis_task(db, user, tid)
    if db.query(AnnotationTask).filter(AnnotationTask.task_id == tid).first():
        return ensure_user_can_access_annotation_task(db, user, tid)
    raise BizError(ERR_NOT_FOUND, "Source task not found", http_status=404)


def related_user_ids(db: Session, user: Optional[dict]) -> Optional[List[str]]:
    """user_ids of ordinary members in the same research group as the current user; None means platform roles are unrestricted.

    Administrators/engineers/technicians are often attached to several research groups and must not be counted as "same-group creators",
    otherwise group members would see all datasets and training jobs created by platform accounts.
    """
    if not user:
        return []
    if is_platform_operator(user):
        return None
    uid = user.get("user_id") or ""
    gids = user_group_ids(db, uid)
    if not gids:
        return [uid] if uid else []
    member_ids = [
        r[0] for r in db.query(ResearchGroupMember.user_id).filter(
            ResearchGroupMember.group_id.in_(gids)
        ).distinct().all()
    ]
    if member_ids:
        platform_uids = {
            r[0] for r in db.query(User.user_id).filter(
                User.user_id.in_(member_ids),
                User.role.in_(("admin", "engineer", "tech")),
            ).all()
        }
        member_ids = [mid for mid in member_ids if mid not in platform_uids]
    if uid and uid not in member_ids:
        member_ids.append(uid)
    return member_ids


def apply_dataset_scope(q, db: Session, user: Optional[dict]):
    """Training dataset: datasets created by members of the same research group are visible"""
    if not user:
        return q.filter(Dataset.dataset_id == "__none__")
    if is_platform_operator(user):
        return q
    uids = related_user_ids(db, user) or []
    if not uids:
        return q.filter(Dataset.dataset_id == "__none__")
    return q.filter(Dataset.created_by.in_(uids))


def ensure_user_can_access_dataset(db: Session, user: Optional[dict],
                                   dataset_id: str) -> Dataset:
    did = (dataset_id or "").strip()
    row = db.query(Dataset).filter(Dataset.dataset_id == did).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Dataset not found", http_status=404)
    if is_platform_operator(user):
        return row
    uids = related_user_ids(db, user) or []
    if row.created_by and row.created_by in uids:
        return row
    raise BizError(ERR_UNAUTHORIZED, "No permission to access this dataset", http_status=403)


def apply_training_job_scope(q, db: Session, user: Optional[dict]):
    """Training job: jobs created by members of the same research group are visible"""
    if not user:
        return q.filter(TrainingJob.training_id == "__none__")
    if is_platform_operator(user):
        return q
    uids = related_user_ids(db, user) or []
    if not uids:
        return q.filter(TrainingJob.training_id == "__none__")
    return q.filter(TrainingJob.created_by.in_(uids))


def ensure_user_can_access_training_job(db: Session, user: Optional[dict],
                                        training_id: str) -> TrainingJob:
    tid = (training_id or "").strip()
    row = db.query(TrainingJob).filter(TrainingJob.training_id == tid).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Training job not found", http_status=404)
    if is_platform_operator(user):
        return row
    uids = related_user_ids(db, user) or []
    if row.created_by and row.created_by in uids:
        return row
    raise BizError(ERR_UNAUTHORIZED, "No permission to access this training job", http_status=403)


def ensure_user_can_access_upload_batch(db: Session, user: Optional[dict],
                                        batch_id: str) -> None:
    """History upload batch: accessible by the creator or platform roles"""
    bid = (batch_id or "").strip()
    if not bid:
        raise BizError(ERR_PARAM_INVALID, "Invalid batch ID")
    if is_platform_operator(user):
        return
    uid = (user or {}).get("user_id") or ""
    if bid.startswith("LEG-"):
        from services.ingest_service import parse_legacy_batch_id
        parsed = parse_legacy_batch_id(bid)
        if not parsed or parsed[0] != uid:
            raise BizError(ERR_UNAUTHORIZED, "No permission to access this upload batch", http_status=403)
        return
    from models.mysql.upload_batch import UploadBatch
    row = db.query(UploadBatch).filter(UploadBatch.batch_id == bid).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, "Batch not found", http_status=404)
    if row.creator_id != uid:
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this upload batch", http_status=403)


def ensure_user_can_access_media_file(db: Session, user: Optional[dict],
                                      rel_path: str) -> None:
    """Scope check before downloading a protected media file (exports/reports/models etc.)

    Args:
        db: Session
        user: current user
        rel_path: path relative to data/
    """
    from utils.image_io import normalize_media_rel_path
    import config as app_config

    rel = normalize_media_rel_path(rel_path)
    blocked = getattr(app_config, "MEDIA_STATIC_BLOCKED_PREFIXES", ())
    if not any(rel.startswith(p) for p in blocked):
        raise BizError(ERR_PARAM_INVALID, "This path does not require authenticated download", http_status=400)

    parts = rel.split("/")
    top = parts[0]

    if top == "exports":
        if len(parts) < 2:
            raise BizError(ERR_UNAUTHORIZED, "No permission to download this file", http_status=403)
        seg = parts[1]
        if seg == "qc":
            return
        if seg.startswith("ST-"):
            ensure_user_can_access_statistics_task(db, user, seg)
            return
        if seg.startswith("CMP-"):
            ensure_user_can_access_comparison_task(db, user, seg)
            return
        raise BizError(ERR_UNAUTHORIZED, "No permission to download this export file", http_status=403)

    if top == "models":
        if is_platform_operator(user):
            return
        raise BizError(ERR_UNAUTHORIZED, "No permission to download model files", http_status=403)

    if top == "email_outbox":
        if is_platform_operator(user):
            return
        raise BizError(ERR_UNAUTHORIZED, "No permission to access the mail outbox", http_status=403)

    if top == "annotation_tasks":
        if len(parts) > 1 and parts[1].startswith("AN-"):
            ensure_user_can_access_annotation_task(db, user, parts[1])
            return
        raise BizError(ERR_UNAUTHORIZED, "No permission to download this annotation package", http_status=403)

    raise BizError(ERR_UNAUTHORIZED, "No permission to download this file", http_status=403)
