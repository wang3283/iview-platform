# Restrict the public StaticFiles directories and block sensitive data/ subpaths
# Media links require authentication (HttpOnly cookie or access_token query parameter);
# paths containing an image ID are checked with ensure_user_can_access_image, sbfsem/{stack ID} by project
from __future__ import annotations

import re
import time
from typing import Optional
from urllib.parse import parse_qs

import config
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

_IMAGE_ID_RE = re.compile(r"IMG-\d{8}-[0-9a-f]{8}")

# (user_id, resource key) -> (allowed, expiry time); reduces per-thumbnail database queries
_ACCESS_CACHE: dict = {}
_ACCESS_CACHE_TTL = 60.0
_ACCESS_CACHE_MAX = 20000


def _read_token(scope) -> str:
    """Get the JWT from the cookie or the access_token query parameter

    Args:
        scope: ASGI scope

    Returns:
        JWT string, or an empty string if none
    """
    qs = parse_qs((scope.get("query_string") or b"").decode("latin-1"))
    tok = (qs.get("access_token") or [""])[0].strip()
    if tok:
        return tok
    cookie_name = getattr(config, "MEDIA_COOKIE_NAME", "emview_media_token")
    for key, val in scope.get("headers") or []:
        if key != b"cookie":
            continue
        for part in val.decode("latin-1").split(";"):
            name, _, value = part.strip().partition("=")
            if name == cookie_name and value:
                return value.strip()
    return ""


def _resolve_user(db, token: str) -> Optional[dict]:
    """Validate the JWT and return the user still active in the database; return None on failure"""
    from models.mysql.user import User
    from utils.jwt_util import decode_token

    try:
        payload = decode_token(token)
    except Exception:
        return None
    uid = payload.get("user_id") or payload.get("sub")
    if not uid:
        return None
    row = db.query(User).filter(User.user_id == uid).first()
    if not row or row.status != "active":
        return None
    return {**payload, "user_id": row.user_id, "role": row.role, "username": row.username}


def _check_resource(db, user: dict, norm: str) -> bool:
    """Decide whether the current user may read the media file by path

    Args:
        db: database session
        user: current user
        norm: path relative to data/

    Returns:
        whether access is allowed
    """
    from services import research_group_service

    m = _IMAGE_ID_RE.search(norm)
    if m:
        research_group_service.ensure_user_can_access_image(db, user, m.group(0))
        return True
    if norm.startswith("sbfsem/"):
        stack_id = norm.split("/", 2)[1] if norm.count("/") >= 1 else ""
        if not stack_id:
            return False
        research_group_service.ensure_user_can_access_project(db, user, stack_id)
        return True
    # Other paths that cannot be mapped to a specific resource: login is enough
    return True


def _media_allowed(scope, norm: str) -> int:
    """Return 0 to allow, otherwise the response status code (401/403)"""
    token = _read_token(scope)
    if not token:
        return 401
    from utils.database.mysql_db import SessionLocal

    db = SessionLocal()
    try:
        user = _resolve_user(db, token)
        if not user:
            return 401
        m = _IMAGE_ID_RE.search(norm)
        res_key = m.group(0) if m else "/".join(norm.split("/", 2)[:2])
        ck = (user["user_id"], res_key)
        now = time.time()
        hit = _ACCESS_CACHE.get(ck)
        if hit and hit[1] > now:
            return 0 if hit[0] else 403
        try:
            ok = _check_resource(db, user, norm)
        except Exception:
            ok = False
        if len(_ACCESS_CACHE) > _ACCESS_CACHE_MAX:
            _ACCESS_CACHE.clear()
        _ACCESS_CACHE[ck] = (ok, now + _ACCESS_CACHE_TTL)
        return 0 if ok else 403
    finally:
        db.close()


class RestrictedStaticFiles(StaticFiles):
    """Static media service: reject directories such as exports/reports; other files require login and per-resource permission checks"""

    async def get_response(self, path: str, scope):
        norm = (path or "").replace("\\", "/").lstrip("/")
        blocked = getattr(config, "MEDIA_STATIC_BLOCKED_PREFIXES", ())
        for prefix in blocked:
            p = prefix.rstrip("/")
            if norm == p or norm.startswith(prefix):
                return Response(status_code=404)
        status = await run_in_threadpool(_media_allowed, scope, norm)
        if status:
            return Response(status_code=status)
        response = await super().get_response(path, scope)
        # Authenticated content may only be cached privately by the browser
        if norm.startswith("sbfsem/") and "/previews/slice_" in norm and norm.endswith(".jpg"):
            response.headers["Cache-Control"] = "private, max-age=86400"
        else:
            response.headers.setdefault("Cache-Control", "private, max-age=600")
        return response
