from __future__ import annotations

import csv
import io
import json
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.research_group import ResearchGroupMember
from models.mysql.user import User
from services.permission_catalog import (
    ROLE_CODES,
    USER_STATUS_ACTIVE,
    USER_STATUS_BANNED,
    USER_STATUS_INACTIVE,
    USER_STATUS_PENDING,
)
from services import microscope_scope_service
from services import permission_service
from services import research_group_service
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_LOGIN_FAILED, ERR_USER_EXISTS
from utils.password_util import hash_password, verify_password


def _gen_user_id() -> str:
    return f"U-{uuid.uuid4().hex[:10]}"


def _normalize_password(password: Optional[str]) -> str:
    """Normalize a plaintext password (strip leading/trailing whitespace so creation and login stay consistent)"""
    return (password or "").strip()


def _normalize_optional_text(value: Optional[str]) -> Optional[str]:
    """Optional text field: an empty string is treated as NULL to avoid duplicate '' in UNIQUE columns"""
    text = (value or "").strip()
    return text if text else None


def _validate_password(password: str, *, min_len: int = 6) -> None:
    """Validate password length"""
    if len(password) < min_len:
        raise BizError(ERR_ANNOTATION_INVALID, f"Password must be at least {min_len} characters")


def _serialize_user(row: User, db: Optional[Session] = None) -> Dict[str, Any]:
    """Serialize a user; includes the microscope scope when db is given"""
    data = {
        "user_id": row.user_id,
        "username": row.username,
        "email": row.email,
        "full_name": row.full_name,
        "institution": row.institution,
        "register_group_name": row.register_group_name,
        "register_project_name": row.register_project_name,
        "register_group_leader_name": row.register_group_leader_name,
        "role": row.role,
        "status": row.status,
        "email_verified": bool(row.email_verified),
        "last_login_at": row.last_login_at.isoformat() if row.last_login_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "microscope_scopes": [],
    }
    if db is not None:
        data["microscope_scopes"] = microscope_scope_service.list_user_microscope_scopes(
            db, row.user_id
        )
    return data


def _apply_microscope_scopes_if_needed(
    db: Session,
    user: User,
    scope_codes: Optional[List[str]],
    *,
    commit: bool = True,
) -> None:
    """Only engineers get a microscope scope; the scope records of non-engineers are cleared"""
    if user.role == "engineer":
        microscope_scope_service.set_user_microscope_scopes(
            db, user.user_id, scope_codes or [], commit=commit
        )
    else:
        microscope_scope_service.set_user_microscope_scopes(
            db, user.user_id, [], commit=commit
        )


_USER_SORT_COLUMNS = {
    "created_at": User.created_at,
    "username": User.username,
    "full_name": User.full_name,
    "last_login_at": User.last_login_at,
    "status": User.status,
    "role": User.role,
    "email": User.email,
}


def list_users(db: Session, *, keyword: str = "", status: str = "",
               role: str = "", page: int = 1, page_size: int = 20,
               sort_by: str = "created_at",
               sort_order: str = "desc") -> Dict[str, Any]:
    """Paginated user list (supports keyword, status and role filtering and sorting)"""
    q = db.query(User)
    if keyword:
        like = f"%{keyword.strip()}%"
        q = q.filter(
            (User.username.like(like))
            | (User.full_name.like(like))
            | (User.email.like(like))
            | (User.user_id.like(like))
            | (User.register_group_name.like(like))
            | (User.register_project_name.like(like))
        )
    if status:
        q = q.filter(User.status == status.strip())
    if role:
        q = q.filter(User.role == role.strip())
    total = q.count()
    sort_col = _USER_SORT_COLUMNS.get(
        (sort_by or "created_at").strip(), User.created_at)
    if (sort_order or "desc").lower() == "asc":
        order = (sort_col.asc(), User.id.asc())
    else:
        order = (sort_col.desc(), User.id.desc())
    rows = q.order_by(*order).offset(
        (max(page, 1) - 1) * page_size
    ).limit(min(page_size, 200)).all()
    return {
        "items": [
            {**_serialize_user(r, db),
             "research_groups": research_group_service.list_user_groups(db, r.user_id)}
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def admin_create_user(db: Session, *, username: str, password: str,
                      role: str = "user", email: Optional[str] = None,
                      full_name: Optional[str] = None,
                      institution: Optional[str] = None,
                      status: str = USER_STATUS_ACTIVE,
                      microscope_scopes: Optional[List[str]] = None) -> Dict[str, Any]:
    """Administrator creates a user directly (effective immediately); engineers may include a microscope scope"""
    username = (username or "").strip()
    password = _normalize_password(password)
    email = _normalize_optional_text(email)
    full_name = _normalize_optional_text(full_name)
    institution = _normalize_optional_text(institution)
    if not username or not password:
        raise BizError(ERR_ANNOTATION_INVALID, "Username and password must not be empty")
    _validate_password(password)
    if db.query(User).filter(User.username == username).first():
        raise BizError(ERR_USER_EXISTS, "Username already exists")
    role = (role or "user").strip()
    if role not in ROLE_CODES:
        raise BizError(ERR_ANNOTATION_INVALID, f"Invalid role: {role}")
    if email and db.query(User).filter(User.email == email).first():
        raise BizError(ERR_USER_EXISTS, "Email already exists")
    user = User(
        user_id=_gen_user_id(),
        username=username,
        email=email,
        password_hash=hash_password(password),
        full_name=full_name,
        institution=institution,
        role=role,
        status=status or USER_STATUS_ACTIVE,
        email_verified=True,
    )
    db.add(user)
    db.flush()
    _apply_microscope_scopes_if_needed(
        db, user, microscope_scopes, commit=False
    )
    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


def register_pending_user(db: Session, *, username: str, password: str,
                          email: Optional[str] = None,
                          full_name: Optional[str] = None,
                          institution: Optional[str] = None,
                          register_group_name: Optional[str] = None,
                          register_project_name: Optional[str] = None,
                          register_group_leader_name: Optional[str] = None) -> Dict[str, Any]:
    """Self-service registration: pending review status, role fixed to user"""
    username = (username or "").strip()
    password = _normalize_password(password)
    email = _normalize_optional_text(email)
    institution = _normalize_optional_text(institution)
    group_name = (register_group_name or "").strip()
    project_name = (register_project_name or "").strip()
    leader_name = (register_group_leader_name or "").strip()
    registrant_name = (full_name or "").strip()
    if not username:
        raise BizError(ERR_ANNOTATION_INVALID, "Username must not be empty")
    if not registrant_name:
        raise BizError(ERR_ANNOTATION_INVALID, "Please enter your name")
    if not group_name:
        raise BizError(ERR_ANNOTATION_INVALID, "Please enter the research group name")
    if not leader_name:
        raise BizError(ERR_ANNOTATION_INVALID, "Please enter the research group leader's name")
    if not project_name:
        raise BizError(ERR_ANNOTATION_INVALID, "Please enter the project name")
    _validate_password(password)
    if db.query(User).filter(User.username == username).first():
        raise BizError(ERR_USER_EXISTS, "Username already exists")
    if email and db.query(User).filter(User.email == email).first():
        raise BizError(ERR_USER_EXISTS, "Email already exists")
    user = User(
        user_id=_gen_user_id(),
        username=username,
        email=email,
        password_hash=hash_password(password),
        full_name=registrant_name,
        institution=institution,
        register_group_name=group_name,
        register_project_name=project_name,
        register_group_leader_name=leader_name,
        role="user",
        status=USER_STATUS_PENDING,
        email_verified=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


def review_registration(db: Session, user_id: str, *,
                        approved: bool,
                        role: Optional[str] = None,
                        group_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Review a pending registration

    Review-based: on approval the user is only added to the [existing] research groups selected by the administrator,
    and no group/project is created automatically from the names entered at registration (prevents anonymous registrations from creating junk groups/projects).
    The group/project/leader entered at registration serve only as application information for the administrator.
    """
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    if user.status != USER_STATUS_PENDING:
        raise BizError(ERR_ANNOTATION_INVALID, "This user is not pending review")
    gids = [str(g).strip() for g in (group_ids or []) if str(g).strip()]
    if approved and not gids:
        raise BizError(ERR_ANNOTATION_INVALID, "Select at least one existing research group for this user before approving")
    if approved:
        from models.mysql.research_group import ResearchGroup as _RG
        found = {r[0] for r in db.query(_RG.group_id).filter(_RG.group_id.in_(gids)).all()}
        if len(found) != len(set(gids)):
            raise BizError(ERR_ANNOTATION_INVALID, "The selected research group does not exist, please refresh and select again")
    if approved:
        user.status = USER_STATUS_ACTIVE
        user.email_verified = True
        if role and role in ROLE_CODES:
            user.role = role
    else:
        user.status = USER_STATUS_INACTIVE
    db.commit()
    if approved:
        research_group_service.set_user_groups(db, user.user_id, gids)
    db.refresh(user)
    data = _serialize_user(user, db)
    if approved:
        data["research_groups"] = research_group_service.list_user_groups(
            db, user.user_id)
    return data


def update_user_role(db: Session, user_id: str, role: str,
                     microscope_scopes: Optional[List[str]] = None) -> Dict[str, Any]:
    """Switch a user's role; when switching to engineer the microscope scope can be written at the same time"""
    role = (role or "").strip()
    if role not in ROLE_CODES:
        raise BizError(ERR_ANNOTATION_INVALID, f"Invalid role: {role}")
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    if user.username == "admin" and role != "admin":
        raise BizError(ERR_ANNOTATION_INVALID, "Cannot change the role of the default admin account")
    user.role = role
    # Sync the microscope scope on role change: cleared for non-engineers; for engineers overwritten if provided, otherwise kept
    if role != "engineer":
        microscope_scope_service.set_user_microscope_scopes(
            db, user.user_id, [], commit=False
        )
    elif microscope_scopes is not None:
        microscope_scope_service.set_user_microscope_scopes(
            db, user.user_id, microscope_scopes, commit=False
        )
    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


def update_user_status(db: Session, user_id: str, status: str) -> Dict[str, Any]:
    """Update account status active/inactive/banned/pending"""
    status = (status or "").strip()
    allowed = {USER_STATUS_ACTIVE, USER_STATUS_INACTIVE, USER_STATUS_BANNED, USER_STATUS_PENDING}
    if status not in allowed:
        raise BizError(ERR_ANNOTATION_INVALID, f"Invalid status: {status}")
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    if user.username == "admin" and status != USER_STATUS_ACTIVE:
        raise BizError(ERR_ANNOTATION_INVALID, "Cannot disable the default admin account")
    user.status = status
    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


def update_user_microscope_scopes(
    db: Session, user_id: str, scope_codes: Optional[List[str]]
) -> Dict[str, Any]:
    """Update only the microscope scope visible to an engineer"""
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    if user.role != "engineer":
        raise BizError(ERR_ANNOTATION_INVALID, "Only engineers can have a microscope scope configured")
    microscope_scope_service.set_user_microscope_scopes(
        db, user.user_id, scope_codes or [], commit=True
    )
    return _serialize_user(user, db)


def _parse_import_rows(raw: str, fmt: str) -> List[Dict[str, Any]]:
    """Parse a JSON or CSV batch import"""
    text = (raw or "").strip()
    if not text:
        return []
    fmt = (fmt or "json").lower()
    if fmt == "json":
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("users"), list):
            return data["users"]
        if isinstance(data, list):
            return data
        raise BizError(ERR_ANNOTATION_INVALID, "JSON must be an array or {users: [...]}")
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for line in reader:
        rows.append({k.strip(): (v or "").strip() for k, v in line.items() if k})
    return rows


def batch_import_users(db: Session, raw: str, fmt: str = "json",
                       default_role: str = "user",
                       auto_activate: bool = True) -> Dict[str, Any]:
    """Batch import users"""
    rows = _parse_import_rows(raw, fmt)
    if not rows:
        raise BizError(ERR_ANNOTATION_INVALID, "Import content is empty")
    created = []
    skipped = []
    errors = []
    for idx, row in enumerate(rows, start=1):
        username = (row.get("username") or "").strip()
        password = _normalize_password(row.get("password") or "")
        if not username or not password:
            errors.append({"line": idx, "message": "Missing username or password"})
            continue
        if db.query(User).filter(User.username == username).first():
            skipped.append({"line": idx, "username": username, "reason": "Already exists"})
            continue
        role = (row.get("role") or default_role).strip()
        if role not in ROLE_CODES:
            role = default_role
        try:
            item = admin_create_user(
                db,
                username=username,
                password=password,
                role=role,
                email=_normalize_optional_text(row.get("email")),
                full_name=_normalize_optional_text(row.get("full_name")),
                institution=_normalize_optional_text(row.get("institution")),
                status=USER_STATUS_ACTIVE if auto_activate else USER_STATUS_PENDING,
            )
            created.append(item)
        except BizError as exc:
            errors.append({"line": idx, "username": username, "message": exc.message})
    return {
        "created_count": len(created),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "created": created,
        "skipped": skipped,
        "errors": errors,
    }


def list_pending_registrations(db: Session, page: int = 1,
                               page_size: int = 50,
                               keyword: str = "",
                               sort_by: str = "created_at",
                               sort_order: str = "desc") -> Dict[str, Any]:
    """Pending registration list"""
    return list_users(
        db,
        status=USER_STATUS_PENDING,
        keyword=keyword,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,
    )


def batch_delete_users(db: Session, user_ids: List[str]) -> Dict[str, Any]:
    """Batch delete users (the admin account and active accounts are protected)"""
    deleted: List[str] = []
    skipped: List[Dict[str, Any]] = []
    for raw_id in user_ids or []:
        uid = (raw_id or "").strip()
        if not uid:
            continue
        row = db.query(User).filter(User.user_id == uid).first()
        if not row:
            skipped.append({"user_id": uid, "reason": "not_found"})
            continue
        if row.username == "admin":
            skipped.append({"user_id": uid, "reason": "admin_protected"})
            continue
        if row.status == USER_STATUS_ACTIVE:
            skipped.append({"user_id": uid, "reason": "active_account"})
            continue
        db.query(ResearchGroupMember).filter(
            ResearchGroupMember.user_id == uid
        ).delete(synchronize_session=False)
        microscope_scope_service.delete_user_microscope_scopes(db, uid, commit=False)
        db.delete(row)
        deleted.append(uid)
    if deleted:
        db.commit()
    return {
        "deleted_count": len(deleted),
        "skipped_count": len(skipped),
        "deleted_ids": deleted,
        "skipped": skipped,
    }


def get_user_profile(db: Session, user_id: str) -> Optional[Dict[str, Any]]:
    """Read user details from the database (including the permission list)"""
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        return None
    data = _serialize_user(user, db)
    data["permissions"] = permission_service.permissions_for_role(db, user.role)
    data["research_groups"] = research_group_service.list_user_groups(db, user.user_id)
    return data


def reset_user_password(db: Session, user_id: str, new_password: str) -> Dict[str, Any]:
    """Administrator resets a user's password"""
    password = _normalize_password(new_password)
    _validate_password(password)
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    user.password_hash = hash_password(password)
    db.commit()
    db.refresh(user)
    return _serialize_user(user, db)


def change_own_password(db: Session, user_id: str, *,
                        old_password: str,
                        new_password: str) -> Dict[str, Any]:
    """The current user changes their own password"""
    old_pwd = _normalize_password(old_password)
    new_pwd = _normalize_password(new_password)
    _validate_password(new_pwd)
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise BizError(ERR_ANNOTATION_INVALID, "User does not exist")
    if not verify_password(old_pwd, user.password_hash):
        raise BizError(ERR_LOGIN_FAILED, "Original password is incorrect", http_status=400)
    user.password_hash = hash_password(new_pwd)
    db.commit()
    return {"user_id": user.user_id, "updated": True}
