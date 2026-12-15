# Role permission matrix read/write and validation
from __future__ import annotations

from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.user import Role, RolePermission, User
from services.permission_catalog import (
    PERMISSION_CATALOG,
    ROLE_CODES,
    VALID_PERMISSION_KEYS,
    default_role_permissions,
)
from services import research_group_service
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_UNAUTHORIZED
from utils.log_util import get_logger


logger = get_logger("permission_service")


def ensure_reviewer_role(db: Session) -> None:
    """Ensure the reviewer role and default permissions exist, and mark login name reviewer with this role (idempotent)"""
    role = db.query(Role).filter(Role.role_code == "reviewer").first()
    if not role:
        db.add(Role(
            role_code="reviewer",
            role_name_zh="Reviewer",
            role_name_en="Reviewer",
            description="Demo account: can browse and run pure-compute operations; save/modify/delete are always rejected",
        ))
        logger.info("Wrote role.reviewer")
    else:
        role.role_name_zh = role.role_name_zh or "Reviewer"
        role.role_name_en = role.role_name_en or "Reviewer"

    defaults = default_role_permissions().get("reviewer") or {}
    for key, allowed in defaults.items():
        row = db.query(RolePermission).filter(
            RolePermission.role_code == "reviewer",
            RolePermission.permission_key == key,
        ).first()
        if row is None:
            db.add(RolePermission(
                role_code="reviewer",
                permission_key=key,
                allowed=bool(allowed),
            ))

    # Login name reviewer: if still a plain user, upgrade to reviewer (left alone if an admin changed it to another role)
    demo_user = db.query(User).filter(User.username == "reviewer").first()
    if demo_user and (demo_user.role or "").strip() in ("", "user"):
        demo_user.role = "reviewer"
        logger.info("Set the role of user reviewer to reviewer")

    db.commit()


def require_user_manage(user: Optional[dict], db: Session) -> None:
    """Manage system users and the permission matrix: decided by user_manage in the matrix (admin always passes).

    Args:
        user: current logged-in user dict
        db: database session
    """
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "Authentication information not provided", http_status=401)
    if has_permission(db, user.get("role"), "user_manage"):
        return
    raise BizError(ERR_UNAUTHORIZED, "Missing permission: user_manage", http_status=403)


def require_permission(user: Optional[dict], db: Session, key: str) -> None:
    """Check whether the current user's role has the given permission key (admin always passes)"""
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "Authentication information not provided", http_status=401)
    if has_permission(db, user.get("role"), key):
        return
    raise BizError(ERR_UNAUTHORIZED, f"Missing permission: {key}", http_status=403)


def require_image_edit_permission(db: Session, user: Optional[dict],
                                  image_id: str) -> None:
    """
    Check edit permission for a single image (fully matrix-based).

    Pass conditions (any one):
    - admin;
    - the role has image_edit_all in the matrix (across research groups; engineer is still limited to its microscope scope);
    - the role has image_edit and the user is a member of the image's research group.
    Note: is_shared / public projects are read-only and do not grant write access.
    """
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "Authentication information not provided", http_status=401)
    research_group_service.ensure_user_can_modify_image(
        db, user, image_id,
        cross_group=has_permission(db, user.get("role"), "image_edit_all"),
    )


def require_image_edit_permission_batch(db: Session, user: Optional[dict],
                                        image_ids: List[str]) -> None:
    """
    Batch check of image edit permission (same as require_image_edit_permission; public sharing is not writable).
    """
    if not user:
        raise BizError(ERR_UNAUTHORIZED, "Authentication information not provided", http_status=401)
    cross = has_permission(db, user.get("role"), "image_edit_all")
    for iid in image_ids or []:
        sid = (iid or "").strip()
        if sid:
            research_group_service.ensure_user_can_modify_image(
                db, user, sid, cross_group=cross)


def ensure_default_permissions(db: Session) -> None:
    """Write the default matrix when the table is empty"""
    count = db.query(RolePermission).count()
    if count > 0:
        return
    defaults = default_role_permissions()
    for role_code, perms in defaults.items():
        for key, allowed in perms.items():
            db.add(RolePermission(
                role_code=role_code,
                permission_key=key,
                allowed=bool(allowed),
            ))
    db.commit()
    logger.info("Initialized default role_permission matrix")


def list_roles(db: Session) -> List[Dict[str, Any]]:
    """List of role dicts"""
    rows = db.query(Role).order_by(Role.id.asc()).all()
    return [{
        "role_code": r.role_code,
        "role_name_zh": r.role_name_zh,
        "role_name_en": r.role_name_en,
        "description": r.description,
    } for r in rows]


def get_permission_matrix(db: Session) -> Dict[str, Any]:
    """Return the permission catalog plus per-role switch states"""
    ensure_default_permissions(db)
    rows = db.query(RolePermission).all()
    matrix: Dict[str, Dict[str, bool]] = {code: {} for code in ROLE_CODES}
    for row in rows:
        if row.role_code in matrix:
            matrix[row.role_code][row.permission_key] = bool(row.allowed)
    for role_code in ROLE_CODES:
        for item in PERMISSION_CATALOG:
            key = item["key"]
            matrix[role_code].setdefault(key, False)
    return {
        "catalog": PERMISSION_CATALOG,
        "roles": list_roles(db),
        "matrix": matrix,
    }


def update_role_permissions(db: Session, role_code: str,
                          permissions: Dict[str, bool]) -> Dict[str, Any]:
    """Update permission switches of a role"""
    role_code = (role_code or "").strip()
    if role_code not in ROLE_CODES:
        raise BizError(ERR_ANNOTATION_INVALID, f"Invalid role: {role_code}")
    ensure_default_permissions(db)
    for key, allowed in (permissions or {}).items():
        if key not in VALID_PERMISSION_KEYS:
            continue
        row = db.query(RolePermission).filter(
            RolePermission.role_code == role_code,
            RolePermission.permission_key == key,
        ).first()
        if row:
            row.allowed = bool(allowed)
        else:
            db.add(RolePermission(
                role_code=role_code,
                permission_key=key,
                allowed=bool(allowed),
            ))
    db.commit()
    return get_permission_matrix(db)


def has_permission(db: Optional[Session], role: Optional[str], key: str) -> bool:
    """Whether the role has a permission; admin is always True"""
    role = (role or "").strip()
    if role == "admin":
        return True
    if key not in VALID_PERMISSION_KEYS:
        return False
    if db is None:
        return False
    ensure_default_permissions(db)
    row = db.query(RolePermission).filter(
        RolePermission.role_code == role,
        RolePermission.permission_key == key,
    ).first()
    if not row:
        return False
    return bool(row.allowed)


def permissions_for_role(db: Session, role: Optional[str]) -> List[str]:
    """List of permission keys enabled for a role"""
    role = (role or "").strip()
    if role == "admin":
        return list(VALID_PERMISSION_KEYS)
    ensure_default_permissions(db)
    rows = db.query(RolePermission).filter(
        RolePermission.role_code == role,
        RolePermission.allowed.is_(True),
    ).all()
    return [r.permission_key for r in rows]
