# Read-only demo account (role=reviewer): block writes, allow pure-compute calls
"""Demo account write protection: reject save/modify/delete at a single entry point, allow pure-compute endpoints."""
from __future__ import annotations

import re
from typing import Any, Optional

from jose import JWTError, jwt

import config
from utils.errors import ERR_FORBIDDEN


# Role code: the platform's "read-only demo" is the reviewer role (there is no separate read-only role)
DEMO_READONLY_ROLE = "reviewer"

DEMO_READONLY_MESSAGE = "Demo account: changes will not be saved"

# Write methods (the campus gateway front end only uses GET/POST; the backend still blocks PUT/PATCH/DELETE)
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Auth entry points: demo accounts must still be able to log in
_AUTH_PASSTHROUGH = frozenset({
    "/auth/login",
    "/auth/register",
})

# Pure-compute / preview POSTs: results go back to the browser only and are not persisted.
# Orthogonal/slice previews are GET and pass naturally.
# Note: SBFSEM local SAM2/SAM3 write workspace masks, so they do not count as "compute only" and are not allowed.
# 2D annotation demo: only predict (XAL / emview) is allowed, not apply-predict / save.
_COMPUTE_EXACT = frozenset({
    "/annotation/xal-server/predict",
    "/annotation/emview/predict",
    "/annotation/dataset/preview-metadata-labels",
})

_COMPUTE_REGEX = (
    re.compile(r"^/sbfsem/stacks/[^/]+/reconstruction/preview$"),
)


def demo_readonly_usernames() -> frozenset:
    """Set of demo usernames from config (reviewer included by default)"""
    raw = getattr(config, "DEMO_READONLY_USERNAMES", ("reviewer",))
    return frozenset(str(x).strip().lower() for x in (raw or ()) if str(x).strip())


def demo_readonly_roles() -> frozenset:
    """Set of demo roles from config (reviewer included by default)"""
    raw = getattr(config, "DEMO_READONLY_ROLES", (DEMO_READONLY_ROLE,))
    return frozenset(str(x).strip().lower() for x in (raw or ()) if str(x).strip())


def is_demo_readonly_identity(
    username: Optional[str] = None,
    role: Optional[str] = None,
) -> bool:
    """True if the username or role is marked as read-only demo"""
    uname = (username or "").strip().lower()
    r = (role or "").strip().lower()
    if uname and uname in demo_readonly_usernames():
        return True
    if r and r in demo_readonly_roles():
        return True
    return False


def is_demo_readonly_user(user: Optional[dict]) -> bool:
    """Decide read-only demo from the logged-in user dict"""
    if not user:
        return False
    return is_demo_readonly_identity(
        username=user.get("username"),
        role=user.get("role"),
    )


def api_relative_path(path: str) -> str:
    """Strip the /emview/api prefix to get the route-relative path"""
    raw = (path or "").split("?", 1)[0]
    prefix = (getattr(config, "API_PREFIX", "/emview/api") or "/emview/api").rstrip("/")
    if raw.startswith(prefix + "/"):
        return raw[len(prefix):] or "/"
    if raw == prefix:
        return "/"
    return raw


def is_write_method(method: str) -> bool:
    """Whether the HTTP method modifies data"""
    return (method or "").upper() in _WRITE_METHODS


def is_auth_passthrough(rel_path: str) -> bool:
    """POSTs that must be allowed, such as login/register"""
    return (rel_path or "") in _AUTH_PASSTHROUGH


def is_compute_allowed(rel_path: str) -> bool:
    """Pure-compute / preview POSTs: demo accounts may call them"""
    path = rel_path or ""
    if path in _COMPUTE_EXACT:
        return True
    for pattern in _COMPUTE_REGEX:
        if pattern.match(path):
            return True
    return False


def peek_token_identity(authorization: str = "", access_token: str = "") -> dict:
    """Lightly parse the JWT from Header/Query (no DB lookup); returns an empty dict on failure"""
    token = ""
    if authorization:
        token = authorization.replace("Bearer ", "", 1).strip()
    elif access_token:
        token = str(access_token).strip()
    if not token:
        return {}
    try:
        payload = jwt.decode(
            token,
            config.JWT_SECRET_KEY,
            algorithms=[config.JWT_ALGORITHM],
        )
        if not isinstance(payload, dict):
            return {}
        return {
            "user_id": payload.get("user_id") or payload.get("sub"),
            "username": payload.get("username"),
            "role": payload.get("role"),
        }
    except (JWTError, Exception):
        return {}


def resolve_demo_identity(authorization: str = "", access_token: str = "") -> dict:
    """Resolve identity, trusting the database role/username (still blocks when the JWT role is stale)"""
    identity = peek_token_identity(authorization, access_token)
    user_id = str((identity or {}).get("user_id") or "").strip()
    if not user_id:
        return identity or {}
    try:
        from models.mysql.user import User
        from utils.database.mysql_db import SessionLocal

        db = SessionLocal()
        try:
            row = db.query(User).filter(User.user_id == user_id).first()
            if not row:
                return identity
            return {
                "user_id": row.user_id,
                "username": row.username,
                "role": row.role,
            }
        finally:
            db.close()
    except Exception:
        return identity or {}


def should_block_demo_write(method: str, path: str, identity: dict) -> bool:
    """Whether to return the demo read-only rejection for the current request"""
    if not is_write_method(method):
        return False
    if not is_demo_readonly_identity(
        username=(identity or {}).get("username"),
        role=(identity or {}).get("role"),
    ):
        return False
    rel = api_relative_path(path)
    if is_auth_passthrough(rel):
        return False
    if is_compute_allowed(rel):
        return False
    return True


def demo_readonly_reject_body() -> dict[str, Any]:
    """Unified rejection body (aligned with the BizError front-end interceptor)"""
    return {
        "code": ERR_FORBIDDEN,
        "message": DEMO_READONLY_MESSAGE,
    }
