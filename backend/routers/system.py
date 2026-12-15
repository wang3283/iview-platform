import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

import config
from models.mysql.dict_data import DictMicroscope, DictSampleType, DictTargetType
from models.mysql.project import Project
from utils.database.mysql_db import get_db
from utils.database.redis_db import get_redis
from utils.database.minio_db import get_minio, get_storage_overview, reset_minio_client
from services import overview_service, research_group_service
from services.dict_export_service import export_all_dicts, import_dicts
from services import dict_proposal_service
from services import permission_service, user_admin_service
from utils.errors import BizError, ERR_NOT_FOUND, ERR_PARAM_INVALID
from utils.image_io import absolute_media_path, normalize_media_rel_path
from utils.jwt_util import current_user, optional_user


router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def health() -> dict:
    return {"code": 0, "data": {"status": "ok"}}


@router.get("/media/file")
def media_file(path: str = Query(..., description="Path relative to data/"),
               db: Session = Depends(get_db),
               user=Depends(current_user)) -> FileResponse:
    """Authenticated download of protected media files (exports/reports/models, etc.)"""
    try:
        rel = normalize_media_rel_path(path)
    except ValueError as exc:
        raise BizError(ERR_PARAM_INVALID, str(exc), http_status=400) from exc
    research_group_service.ensure_user_can_access_media_file(db, user, rel)
    abs_path = absolute_media_path(rel)
    if not os.path.isfile(abs_path):
        raise BizError(ERR_NOT_FOUND, "File does not exist", http_status=404)
    return FileResponse(abs_path, filename=os.path.basename(abs_path))


@router.get("/deps")
def optional_deps(user=Depends(current_user)) -> dict:
    """Probe optional AI/export dependencies (torch, SAM2, hyperspy, OCR, PDF, etc.)"""
    if not research_group_service.is_platform_operator(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Platform operations permission required", http_status=403)
    from utils.optional_deps import get_optional_deps_status
    return {"code": 0, "data": get_optional_deps_status()}


@router.get("/readiness")
def readiness(db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Dependency readiness check (platform operations role only; includes internal connection info)

    status=ok means the core dependencies are available; degraded means a degradable dependency is unavailable.
    MySQL / Redis / Celery are core dependencies; MinIO may currently degrade to local storage.
    """
    if not research_group_service.is_platform_operator(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Platform operations permission required", http_status=403)
    checks = {}

    try:
        db.execute(text("SELECT 1"))
        checks["mysql"] = {"status": "ok", "database": config.DB_NAME}
    except Exception as exc:
        checks["mysql"] = {"status": "error", "message": str(exc)}

    try:
        get_redis().ping()
        checks["redis"] = {"status": "ok", "url": config.REDIS_URL_CACHE}
    except Exception as exc:
        checks["redis"] = {"status": "error", "message": str(exc)}

    try:
        from tasks.celery_app import celery_app
        pong = celery_app.control.ping(timeout=1.0) or []
        checks["celery"] = {"status": "ok" if pong else "error", "workers": pong}
    except Exception as exc:
        checks["celery"] = {"status": "error", "message": str(exc)}

    try:
        client = get_minio()
        if client is None:
            reset_minio_client()
            client = get_minio()
        storage = get_storage_overview()
        checks["minio"] = {
            "status": "ok" if client else "degraded",
            "mode": "object-storage" if client else "local-file-fallback",
            "endpoint": config.MINIO_ENDPOINT,
        }
        if storage.get("status") == "ok":
            checks["minio"]["total_objects"] = storage.get("total_objects", 0)
            checks["minio"]["total_bytes"] = storage.get("total_bytes", 0)
    except Exception as exc:
        checks["minio"] = {"status": "degraded", "message": str(exc)}
        storage = {"status": "unavailable", "total_objects": 0, "total_bytes": 0, "buckets": []}

    core_ok = all(checks[k]["status"] == "ok" for k in ("mysql", "redis", "celery"))
    storage_degraded = checks["minio"]["status"] != "ok"
    status = "ok" if core_ok and not storage_degraded else ("degraded" if core_ok else "error")
    return {"code": 0, "data": {"status": status, "checks": checks, "storage": storage}}


@router.get("/overview")
def overview(db: Session = Depends(get_db),
             user=Depends(current_user)) -> dict:
    """Dashboard overview (statistics within the scope visible to the current user)"""
    return {"code": 0, "data": overview_service.get_dashboard_overview(db, user)}


# ============ Dictionary queries ============

@router.get("/dict/microscope")
def list_microscope(db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    rows = db.query(DictMicroscope).filter(DictMicroscope.is_active.is_(True)).order_by(
        DictMicroscope.sort_order.asc(), DictMicroscope.id.asc()).all()
    return {"code": 0, "data": [
        {"code": r.code, "name_zh": r.name_zh, "name_en": r.name_en,
         "description": r.description}
        for r in rows
    ]}


@router.get("/dict/sample-type")
def list_sample_type(db: Session = Depends(get_db),
                     user=Depends(optional_user)) -> dict:
    return {"code": 0, "data": dict_proposal_service.list_sample_type_options(db, user)}


@router.get("/dict/target-type")
def list_target_type(db: Session = Depends(get_db),
                     user=Depends(optional_user),
                     microscope_code: Optional[str] = None,
                     sample_type_code: Optional[str] = None) -> dict:
    return {"code": 0, "data": dict_proposal_service.list_target_type_options(
        db, user, microscope_code=microscope_code, sample_type_code=sample_type_code)}


@router.get("/dict/organ")
def list_organ(db: Session = Depends(get_db),
               user=Depends(optional_user)) -> dict:
    """Organ dictionary list (including user-defined entries)"""
    return {"code": 0, "data": dict_proposal_service.list_organ_options(db)}


class OrganEnsureIn(BaseModel):
    name_zh: str


@router.post("/dict/organ/ensure")
def ensure_organ(payload: OrganEnsureIn,
                 db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """Register a new organ type after "Other" is chosen on the upload page (immediately visible globally)"""
    uid = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": dict_proposal_service.ensure_organ(
        db, uid, payload.name_zh)}


class SampleTypeProposeIn(BaseModel):
    code: str
    name_zh: Optional[str] = None


@router.post("/dict/sample-type/propose")
def propose_sample_type(payload: SampleTypeProposeIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    uid = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": dict_proposal_service.propose_sample_type(
        db, uid, payload.code, payload.name_zh)}


class TargetTypeProposeIn(BaseModel):
    codes: List[str]


@router.post("/dict/target-type/propose")
def propose_target_type(payload: TargetTypeProposeIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    uid = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": dict_proposal_service.propose_target_types(db, uid, payload.codes)}


class TargetTypeEnsureIn(BaseModel):
    codes: List[str]


@router.post("/dict/target-type/ensure")
def ensure_target_type(payload: TargetTypeEnsureIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Register a custom target structure (written as a user proposal, visible globally after administrator review)"""
    uid = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": dict_proposal_service.propose_target_types(db, uid, payload.codes)}


@router.get("/dict/proposals/pending")
def list_dict_proposals_pending(db: Session = Depends(get_db),
                                user=Depends(current_user),
                                page: int = Query(1, ge=1),
                                page_size: int = Query(50, ge=1, le=200)) -> dict:
    permission_service.require_permission(user, db, "dict_review")
    return {"code": 0, "data": dict_proposal_service.list_pending_proposals(
        db, page=page, page_size=page_size)}


class DictProposalReviewIn(BaseModel):
    approved: bool
    note: Optional[str] = ""


@router.post("/dict/proposals/{proposal_id}/review")
def review_dict_proposal(proposal_id: str, payload: DictProposalReviewIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    permission_service.require_permission(user, db, "dict_review")
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": dict_proposal_service.review_proposal(
        db, proposal_id, reviewer, payload.approved, payload.note or "")}


# ============ Projects ============

class ProjectIn(BaseModel):
    project_name: str
    principal_investigator: Optional[str] = None
    lab_name: Optional[str] = None
    description: Optional[str] = None
    visibility: str = "private"
    created_by: Optional[str] = None
    research_group_id: Optional[str] = None


class ProjectUpdateIn(BaseModel):
    """Project update: pass at least one editable field; the name must not be an empty string."""
    project_name: Optional[str] = None
    principal_investigator: Optional[str] = None
    lab_name: Optional[str] = None
    description: Optional[str] = None
    visibility: Optional[str] = None


@router.get("/project/list")
def list_project(db: Session = Depends(get_db),
                 user=Depends(current_user),  # login required
                 keyword: Optional[str] = None,
                 research_group_id: Optional[str] = None,
                 mine_only: bool = Query(
                     False,
                     description="Only return projects under the research groups the current user belongs to (for upload / image library; do not enable on the administrator system page)",
                 ),
                 page: int = Query(1, ge=1),
                 page_size: int = Query(20, ge=1, le=200)) -> dict:
    # mine_only: upload / image library only list projects of the user's own research group, so platform roles do not see unrelated projects
    q = db.query(Project)
    if mine_only:
        uid = (user or {}).get("user_id") or ""
        membership = research_group_service.user_group_ids(db, uid)
        if membership:
            q = q.filter(Project.research_group_id.in_(membership))
        elif research_group_id and research_group_service.is_platform_operator(user):
            # A platform role that has not joined a research group may only list projects by an explicitly specified research group
            pass
        else:
            # No research group and none specified: do not return all projects, so upload / image library are not mixed with unrelated projects
            return {"code": 0, "data": {"total": 0, "items": []}}
    else:
        # Logged-in user: projects of their own research group + read-only public projects with visibility=public
        gids = research_group_service.visible_group_ids(db, user)
        if gids is not None:
            from sqlalchemy import or_
            pub_vis = tuple(research_group_service.PUBLIC_PROJECT_VISIBILITIES)
            if gids:
                q = q.filter(or_(
                    Project.research_group_id.in_(gids),
                    Project.visibility.in_(pub_vis),
                ))
            else:
                q = q.filter(Project.visibility.in_(pub_vis))
    if research_group_id:
        # With mine_only, additionally check that ordinary users cannot peek at other groups through research_group_id
        if mine_only and not research_group_service.is_platform_operator(user):
            uid = (user or {}).get("user_id") or ""
            membership = research_group_service.user_group_ids(db, uid)
            if research_group_id not in membership:
                return {"code": 0, "data": {"total": 0, "items": []}}
        q = q.filter(Project.research_group_id == research_group_id)
    elif mine_only:
        # When no research group is specified, exclude projects without a group
        q = q.filter(Project.research_group_id.isnot(None))
    if keyword:
        q = q.filter(Project.project_name.like(f"%{keyword}%"))
    total = q.count()
    items = (q.order_by(Project.id.desc())
              .offset((page - 1) * page_size)
              .limit(page_size).all())
    gids = {r.research_group_id for r in items if r.research_group_id}
    gmap = research_group_service.group_name_map(db, gids)
    return {"code": 0, "data": {"total": total, "items": [
        {
            "project_id": r.project_id,
            "project_name": r.project_name,
            "principal_investigator": r.principal_investigator,
            "lab_name": r.lab_name,
            "research_group_id": r.research_group_id,
            "research_group_name": gmap.get(r.research_group_id) if r.research_group_id else None,
            "visibility": r.visibility,
            "description": r.description,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in items
    ]}}


@router.post("/project/create")
def create_project(payload: ProjectIn, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    import uuid
    from utils.errors import BizError, ERR_UNAUTHORIZED

    pid = f"P-{uuid.uuid4().hex[:8]}"
    gid = payload.research_group_id
    uid = user.get("user_id") if user else None
    if not research_group_service.is_platform_operator(user):
        gids = research_group_service.user_group_ids(db, uid or "")
        if not gids:
            raise BizError(ERR_UNAUTHORIZED, "Join a research group before creating a project", http_status=403)
        if gid and gid not in gids:
            raise BizError(ERR_UNAUTHORIZED, "No permission to create projects under this research group", http_status=403)
        if not gid:
            if len(gids) == 1:
                gid = gids[0]
            else:
                raise BizError(10001, "Please specify the research group", http_status=400)
    elif not gid and user:
        gids = research_group_service.user_group_ids(db, uid or "")
        if len(gids) == 1:
            gid = gids[0]
    pi = (payload.principal_investigator or "").strip()
    if not pi and uid:
        from models.mysql.user import User
        urow = db.query(User).filter(User.user_id == uid).first()
        if urow and (urow.full_name or "").strip():
            pi = urow.full_name.strip()
        elif user.get("username"):
            pi = str(user.get("username"))
    db.add(Project(
        project_id=pid,
        project_name=payload.project_name,
        principal_investigator=pi or None,
        lab_name=payload.lab_name,
        research_group_id=gid,
        description=payload.description,
        visibility=payload.visibility,
        created_by=payload.created_by or uid,
    ))
    db.commit()
    return {"code": 0, "data": {"project_id": pid, "research_group_id": gid}}


def _require_project_manage(db: Session, row: Project, user: dict, action: str) -> None:
    """Check whether the current user may manage the project (platform role or member of its research group)."""
    if research_group_service.is_platform_operator(user):
        return
    gids = research_group_service.user_group_ids(db, (user or {}).get("user_id") or "")
    if row.research_group_id not in gids:
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, f"No permission to {action} this project", http_status=403)


def _delete_project_row(db: Session, project_id: str, user: dict) -> dict:
    """Delete a project (administrator or research group member)"""
    row = db.query(Project).filter(Project.project_id == project_id).first()
    if not row:
        return {"deleted": False}
    _require_project_manage(db, row, user, "delete")
    db.delete(row)
    db.commit()
    return {"deleted": True}


def _update_project_row(db: Session, project_id: str, payload: ProjectUpdateIn,
                        user: dict) -> dict:
    """Update project name and other fields (administrator or research group member)."""
    row = db.query(Project).filter(Project.project_id == project_id).first()
    if not row:
        raise BizError(ERR_NOT_FOUND, f"Project {project_id} does not exist", http_status=404)
    _require_project_manage(db, row, user, "edit")
    data = payload.dict(exclude_unset=True)
    if not data:
        raise BizError(ERR_PARAM_INVALID, "No updatable fields provided", http_status=400)
    if "project_name" in data:
        name = (data.get("project_name") or "").strip()
        if not name:
            raise BizError(ERR_PARAM_INVALID, "Project name must not be empty", http_status=400)
        data["project_name"] = name
    for key, val in data.items():
        if key == "principal_investigator" and isinstance(val, str):
            val = val.strip() or None
        if key in ("lab_name", "description", "visibility") and isinstance(val, str):
            val = val.strip() if key != "description" else val
            if key != "description" and val == "":
                val = None
        setattr(row, key, val)
    db.commit()
    return {
        "project_id": row.project_id,
        "project_name": row.project_name,
        "principal_investigator": row.principal_investigator,
        "lab_name": row.lab_name,
        "description": row.description,
        "visibility": row.visibility,
        "research_group_id": row.research_group_id,
    }


@router.delete("/project/{project_id}")
def delete_project(project_id: str, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    return {"code": 0, "data": _delete_project_row(db, project_id, user)}


@router.post("/project/{project_id}/delete")
def delete_project_post(project_id: str, db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """POST alias: some network environments block HTTP DELETE"""
    return {"code": 0, "data": _delete_project_row(db, project_id, user)}


@router.post("/project/{project_id}/update")
def update_project(project_id: str, payload: ProjectUpdateIn,
                   db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """Update a project (some gateways only allow GET/POST, hence POST .../update)."""
    return {"code": 0, "data": _update_project_row(db, project_id, payload, user)}


# ============ Research groups ============

class ResearchGroupIn(BaseModel):
    group_name: str
    description: Optional[str] = None


class ResearchGroupUpdateIn(BaseModel):
    """Research group update: name and description are both optional, pass at least one."""
    group_name: Optional[str] = None
    description: Optional[str] = None


class GroupMemberIn(BaseModel):
    user_id: str
    member_role: str = "member"


@router.get("/research-group/list")
def list_research_groups(db: Session = Depends(get_db),
                         user=Depends(current_user),
                         page: int = Query(1, ge=1),
                         page_size: int = Query(100, ge=1, le=200)) -> dict:
    return {"code": 0, "data": research_group_service.list_groups(
        db, user, page=page, page_size=page_size)}


@router.post("/research-group/create")
def create_research_group(payload: ResearchGroupIn,
                          db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    if not research_group_service.is_admin(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Only administrators can create research groups", http_status=403)
    data = research_group_service.create_group(
        db, group_name=payload.group_name, description=payload.description,
        created_by=user.get("user_id"))
    return {"code": 0, "data": data}


def _delete_research_group_row(db: Session, group_id: str, user: dict) -> dict:
    if not research_group_service.is_admin(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Only administrators can delete research groups", http_status=403)
    return research_group_service.delete_group(db, group_id)


@router.delete("/research-group/{group_id}")
def delete_research_group(group_id: str, db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    return {"code": 0, "data": _delete_research_group_row(db, group_id, user)}


@router.post("/research-group/{group_id}/delete")
def delete_research_group_post(group_id: str, db: Session = Depends(get_db),
                               user=Depends(current_user)) -> dict:
    """POST alias: some network environments block HTTP DELETE"""
    return {"code": 0, "data": _delete_research_group_row(db, group_id, user)}


@router.post("/research-group/{group_id}/update")
def update_research_group(group_id: str, payload: ResearchGroupUpdateIn,
                          db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    """Update research group name/description (administrator only; some gateways use POST .../update)."""
    if not research_group_service.is_admin(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Only administrators can edit research groups", http_status=403)
    data = payload.dict(exclude_unset=True)
    if not data:
        raise BizError(ERR_PARAM_INVALID, "No updatable fields provided", http_status=400)
    result = research_group_service.update_group(
        db,
        group_id,
        group_name=data.get("group_name"),
        description=data.get("description"),
        has_description="description" in data,
    )
    return {"code": 0, "data": result}


@router.post("/research-group/{group_id}/member")
def add_group_member(group_id: str, payload: GroupMemberIn,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    if not research_group_service.is_admin(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Only administrators can add members", http_status=403)
    return {"code": 0, "data": research_group_service.add_member(
        db, group_id, payload.user_id, payload.member_role)}


@router.get("/research-group/{group_id}/members")
def list_group_members(group_id: str, db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    return {"code": 0, "data": research_group_service.list_members(db, group_id)}


@router.get("/my-groups")
def my_groups(db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Research groups the current user belongs to"""
    gids = research_group_service.user_group_ids(db, user.get("user_id") or "")
    if not gids:
        return {"code": 0, "data": []}
    data = research_group_service.list_groups(db, user, page_size=200)
    return {"code": 0, "data": data.get("items") or []}


# ============ Usage statistics ============

# ============ Dictionary import/export ============

@router.get("/dict/export")
def dict_export(db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    return {"code": 0, "data": export_all_dicts(db)}


class DictImportIn(BaseModel):
    data: Dict[str, Any]
    merge: bool = True


@router.post("/dict/import")
def dict_import(payload: DictImportIn, db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    permission_service.require_permission(user, db, "dict_review")
    return {"code": 0, "data": import_dicts(db, payload.data, merge=payload.merge)}


# ============ User and permission management ============

class AdminCreateUserIn(BaseModel):
    username: str
    password: str
    role: str = "user"
    email: Optional[str] = None
    full_name: Optional[str] = None
    institution: Optional[str] = None
    status: str = "active"
    microscope_scopes: Optional[List[str]] = None


class ReviewRegistrationIn(BaseModel):
    approved: bool
    role: Optional[str] = None
    # On approval the administrator assigns an existing research group (no group/project is auto-created from registration info)
    group_ids: Optional[List[str]] = None


class UpdateUserRoleIn(BaseModel):
    role: str
    microscope_scopes: Optional[List[str]] = None


class UpdateUserStatusIn(BaseModel):
    status: str


class ResetUserPasswordIn(BaseModel):
    new_password: str


class SetUserMicroscopeScopesIn(BaseModel):
    microscope_scopes: List[str] = []


class RolePermissionsIn(BaseModel):
    permissions: Dict[str, bool]


class BatchImportUsersIn(BaseModel):
    raw: str
    fmt: str = "json"
    default_role: str = "user"
    auto_activate: bool = True


class BatchDeleteUsersIn(BaseModel):
    user_ids: List[str]


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    user=Depends(current_user),
    keyword: str = "",
    status: str = "",
    role: str = "",
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
) -> dict:
    """Paginated user list"""
    permission_service.require_user_manage(user, db)
    return {"code": 0, "data": user_admin_service.list_users(
        db, keyword=keyword, status=status, role=role,
        sort_by=sort_by, sort_order=sort_order,
        page=page, page_size=page_size,
    )}


@router.get("/users/pending")
def list_pending_users(
    db: Session = Depends(get_db),
    user=Depends(current_user),
    keyword: str = "",
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict:
    """Pending registration list"""
    permission_service.require_user_manage(user, db)
    return {"code": 0, "data": user_admin_service.list_pending_registrations(
        db, keyword=keyword, sort_by=sort_by, sort_order=sort_order,
        page=page, page_size=page_size,
    )}


@router.post("/users/batch-delete")
def batch_delete_users(
    payload: BatchDeleteUsersIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Batch delete users (the admin account and active accounts cannot be deleted)"""
    permission_service.require_user_manage(user, db)
    data = user_admin_service.batch_delete_users(db, payload.user_ids or [])
    return {"code": 0, "data": data}


@router.post("/users/create")
def admin_create_user(
    payload: AdminCreateUserIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Administrator creates a user directly"""
    permission_service.require_user_manage(user, db)
    data = user_admin_service.admin_create_user(
        db,
        username=payload.username,
        password=payload.password,
        role=payload.role,
        email=payload.email,
        full_name=payload.full_name,
        institution=payload.institution,
        status=payload.status,
        microscope_scopes=payload.microscope_scopes,
    )
    return {"code": 0, "data": data}


@router.post("/users/{user_id}/review")
def review_user_registration(
    user_id: str,
    payload: ReviewRegistrationIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Review a self-service registration"""
    permission_service.require_user_manage(user, db)
    data = user_admin_service.review_registration(
        db, user_id,
        approved=payload.approved,
        role=payload.role,
        group_ids=payload.group_ids,
    )
    return {"code": 0, "data": data}


def _update_user_role_impl(user_id: str, payload: UpdateUserRoleIn,
                           db: Session, user) -> dict:
    permission_service.require_user_manage(user, db)
    data = user_admin_service.update_user_role(
        db, user_id, payload.role,
        microscope_scopes=payload.microscope_scopes,
    )
    return {"code": 0, "data": data}


def _update_user_status_impl(user_id: str, payload: UpdateUserStatusIn,
                             db: Session, user) -> dict:
    permission_service.require_user_manage(user, db)
    data = user_admin_service.update_user_status(db, user_id, payload.status)
    return {"code": 0, "data": data}


def _reset_user_password_impl(user_id: str, payload: ResetUserPasswordIn,
                              db: Session, user) -> dict:
    permission_service.require_user_manage(user, db)
    data = user_admin_service.reset_user_password(db, user_id, payload.new_password)
    return {"code": 0, "data": data, "message": "Password reset"}


@router.put("/users/{user_id}/role")
@router.post("/users/{user_id}/set-role")
def update_user_role(
    user_id: str,
    payload: UpdateUserRoleIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Switch a user's role (POST for restricted network environments, PUT kept for compatibility)"""
    return _update_user_role_impl(user_id, payload, db, user)


@router.put("/users/{user_id}/status")
@router.post("/users/{user_id}/set-status")
def update_user_status(
    user_id: str,
    payload: UpdateUserStatusIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Update user status"""
    return _update_user_status_impl(user_id, payload, db, user)


@router.put("/users/{user_id}/password")
@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: str,
    payload: ResetUserPasswordIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Administrator resets a user's password"""
    return _reset_user_password_impl(user_id, payload, db, user)


class SetUserGroupsIn(BaseModel):
    group_ids: List[str]


@router.get("/users/{user_id}/groups")
def get_user_groups(
    user_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Research groups the user belongs to"""
    permission_service.require_user_manage(user, db)
    return {"code": 0, "data": research_group_service.list_user_groups(db, user_id)}


@router.post("/users/{user_id}/set-groups")
def set_user_groups(
    user_id: str,
    payload: SetUserGroupsIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Set the research groups the user belongs to (overwrite)"""
    permission_service.require_user_manage(user, db)
    data = research_group_service.set_user_groups(db, user_id, payload.group_ids or [])
    return {"code": 0, "data": data}


@router.get("/users/{user_id}/microscope-scopes")
def get_user_microscope_scopes(
    user_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Read the microscope scope visible to the user"""
    permission_service.require_user_manage(user, db)
    from services import microscope_scope_service
    return {
        "code": 0,
        "data": {
            "user_id": user_id,
            "microscope_scopes": microscope_scope_service.list_user_microscope_scopes(
                db, user_id
            ),
            "catalog": microscope_scope_service.scope_catalog(),
        },
    }


@router.put("/users/{user_id}/microscope-scopes")
@router.post("/users/{user_id}/set-microscope-scopes")
def set_user_microscope_scopes(
    user_id: str,
    payload: SetUserMicroscopeScopesIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Set the microscope scope visible to an engineer (SEM / TEM)"""
    permission_service.require_user_manage(user, db)
    data = user_admin_service.update_user_microscope_scopes(
        db, user_id, payload.microscope_scopes or []
    )
    return {"code": 0, "data": data}


@router.get("/microscope-scopes/catalog")
def microscope_scope_catalog(
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Microscope scope category catalog (for the user management UI)"""
    permission_service.require_user_manage(user, db)
    from services import microscope_scope_service
    return {"code": 0, "data": microscope_scope_service.scope_catalog()}


@router.post("/users/batch-import")
def batch_import_users(
    payload: BatchImportUsersIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Batch import users (JSON or CSV)"""
    permission_service.require_user_manage(user, db)
    data = user_admin_service.batch_import_users(
        db,
        raw=payload.raw,
        fmt=payload.fmt,
        default_role=payload.default_role,
        auto_activate=payload.auto_activate,
    )
    return {"code": 0, "data": data}


@router.get("/permissions/matrix")
def get_permission_matrix(
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Role permission matrix"""
    permission_service.require_user_manage(user, db)
    return {"code": 0, "data": permission_service.get_permission_matrix(db)}


@router.put("/permissions/role/{role_code}")
@router.post("/permissions/role/{role_code}/save")
def update_role_permissions(
    role_code: str,
    payload: RolePermissionsIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Update a permission switch of a role (POST for restricted network environments)"""
    permission_service.require_user_manage(user, db)
    if role_code == "admin":
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "The admin role has all permissions and cannot be modified", http_status=403)
    data = permission_service.update_role_permissions(
        db, role_code, payload.permissions or {},
    )
    return {"code": 0, "data": data}
