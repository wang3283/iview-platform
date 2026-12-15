# JWT generation and parsing helpers
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Depends, Header, Query
from jose import JWTError, jwt
from sqlalchemy.orm import Session

import config
from models.mysql.user import User
from utils.database.mysql_db import get_db
from utils.errors import BizError, ERR_UNAUTHORIZED, ERR_TOKEN_EXPIRED


def create_access_token(payload: dict, expires_minutes: Optional[int] = None) -> str:
    """Generate a JWT access token

    Args:
        payload: custom payload, usually containing user_id and role
        expires_minutes: expiry in minutes; defaults to config

    Returns:
        JWT string
    """
    to_encode = dict(payload)
    exp = datetime.utcnow() + timedelta(
        minutes=expires_minutes or config.JWT_EXPIRE_MINUTES
    )
    to_encode["exp"] = exp
    return jwt.encode(to_encode, config.JWT_SECRET_KEY, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    """Parse a JWT; raises BizError if expired or invalid

    Args:
        token: JWT string

    Returns:
        payload dict
    """
    try:
        return jwt.decode(token, config.JWT_SECRET_KEY, algorithms=[config.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise BizError(ERR_TOKEN_EXPIRED, "Token expired", http_status=401)
    except JWTError:
        raise BizError(ERR_UNAUTHORIZED, "Invalid token", http_status=401)


def current_user(authorization: str = Header(default=""),
                 access_token: str = Query(default="", description="for use when a header cannot be sent, e.g. img preview"),
                 db: Session = Depends(get_db)) -> dict:
    """FastAPI dependency: resolve the current user from the Authorization header or access_token query parameter

    Args:
        authorization: HTTP header Authorization: Bearer <token>
        access_token: JWT in the query parameter (for <img src> and similar)
        db: MySQL session (checks the user is still valid)

    Returns:
        dict with user_id / role / username (role taken from the database)
    """
    token = ""
    if authorization:
        token = authorization.replace("Bearer ", "", 1).strip()
    elif access_token:
        token = str(access_token).strip()
    if not token:
        raise BizError(ERR_UNAUTHORIZED, "Authentication information not provided", http_status=401)
    payload = decode_token(token)
    user_id = payload.get("user_id") or payload.get("sub")
    if not user_id:
        raise BizError(ERR_UNAUTHORIZED, "Invalid token", http_status=401)
    row = db.query(User).filter(User.user_id == user_id).first()
    if not row or row.status != "active":
        raise BizError(ERR_UNAUTHORIZED, "Account unavailable or disabled", http_status=401)
    return {
        **payload,
        "user_id": row.user_id,
        "username": row.username,
        "role": row.role,
    }


def optional_user(authorization: str = Header(default=""),
                  db: Session = Depends(get_db)) -> Optional[dict]:
    """FastAPI dependency: optional user (None if not logged in; if logged in, checks the account is still valid)

    Args:
        authorization: HTTP header
        db: MySQL session

    Returns:
        payload dict or None
    """
    if not authorization:
        return None
    try:
        token = authorization.replace("Bearer ", "", 1).strip()
        payload = decode_token(token)
        user_id = payload.get("user_id") or payload.get("sub")
        if not user_id:
            return None
        row = db.query(User).filter(User.user_id == user_id).first()
        if not row or row.status != "active":
            return None
        return {
            **payload,
            "user_id": row.user_id,
            "username": row.username,
            "role": row.role,
        }
    except BizError:
        return None
