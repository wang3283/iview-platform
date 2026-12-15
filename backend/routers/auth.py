from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel

import config
from sqlalchemy.orm import Session

from models.mysql.user import User
from services import permission_service, user_admin_service
from utils.database.mysql_db import get_db
from utils.demo_readonly import is_demo_readonly_identity
from utils.errors import BizError, ERR_LOGIN_FAILED
from utils.jwt_util import create_access_token, current_user
from utils.password_util import hash_password, verify_password


router = APIRouter(prefix="/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str
    password: str


def _set_media_cookie(response: Response, token: str) -> None:
    """Issue the media auth cookie (HttpOnly, path limited to the project prefix, sent automatically with <img> requests)

    Args:
        response: FastAPI response object
        token: currently valid JWT
    """
    response.set_cookie(
        key=config.MEDIA_COOKIE_NAME,
        value=token,
        max_age=int(config.JWT_EXPIRE_MINUTES) * 60,
        httponly=True,
        samesite="lax",
        path=f"/{config.PROJECT_NAME}",
    )


@router.post("/login")
def login(payload: LoginIn, response: Response, db: Session = Depends(get_db)) -> dict:
    """Username/password login"""
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    plain = (payload.password or "").strip()
    if not user or not verify_password(plain, user.password_hash):
        raise BizError(ERR_LOGIN_FAILED, "Incorrect username or password", http_status=401)
    if user.status == "pending":
        raise BizError(ERR_LOGIN_FAILED, "Account is pending administrator review, please try again later", http_status=403)
    if user.status != "active":
        raise BizError(ERR_LOGIN_FAILED, "Account has been disabled", http_status=403)
    user.last_login_at = datetime.utcnow()
    db.commit()
    token = create_access_token({"user_id": user.user_id, "role": user.role,
                                 "username": user.username})
    _set_media_cookie(response, token)
    perms = permission_service.permissions_for_role(db, user.role)
    from services import research_group_service
    groups = research_group_service.list_user_groups(db, user.user_id)
    user_payload = {
        "user_id": user.user_id,
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "permissions": perms,
        "research_groups": groups,
        "demo_readonly": is_demo_readonly_identity(
            username=user.username, role=user.role,
        ),
    }
    return {
        "code": 0,
        "data": {
            "token": token,
            "user": user_payload,
        },
    }


@router.get("/me")
def me(response: Response,
       user=Depends(current_user),
       authorization: str = Header(default=""),
       db: Session = Depends(get_db)) -> dict:
    """Get the current user (with the latest role and permissions from the database); also re-issues the media auth cookie"""
    tok = authorization.replace("Bearer ", "", 1).strip()
    if tok:
        _set_media_cookie(response, tok)
    profile = user_admin_service.get_user_profile(db, user.get("user_id"))
    if profile:
        profile["demo_readonly"] = is_demo_readonly_identity(
            username=profile.get("username"),
            role=profile.get("role"),
        )
        return {"code": 0, "data": profile}
    data = dict(user)
    data["demo_readonly"] = is_demo_readonly_identity(
        username=data.get("username"),
        role=data.get("role"),
    )
    return {"code": 0, "data": data}


@router.post("/logout")
def logout(response: Response) -> dict:
    """Log out: clear the media auth cookie (the JWT itself is discarded by the front end)"""
    response.delete_cookie(config.MEDIA_COOKIE_NAME, path=f"/{config.PROJECT_NAME}")
    return {"code": 0, "data": None}


class RegisterIn(BaseModel):
    username: str
    password: str
    email: Optional[str] = None
    full_name: str
    institution: Optional[str] = None
    register_group_name: str
    register_group_leader_name: str
    register_project_name: str


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


@router.post("/change-password")
def change_password(payload: ChangePasswordIn,
                    user=Depends(current_user),
                    db: Session = Depends(get_db)) -> dict:
    """Change the current user's login password"""
    data = user_admin_service.change_own_password(
        db,
        user.get("user_id") or "",
        old_password=payload.old_password,
        new_password=payload.new_password,
    )
    return {"code": 0, "data": data, "message": "Password updated"}


@router.post("/register")
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> dict:
    """Self-registration: usable after administrator review (research group and project required)"""
    data = user_admin_service.register_pending_user(
        db,
        username=payload.username,
        password=payload.password,
        email=payload.email,
        full_name=payload.full_name,
        institution=payload.institution,
        register_group_name=payload.register_group_name,
        register_project_name=payload.register_project_name,
        register_group_leader_name=payload.register_group_leader_name,
    )
    return {
        "code": 0,
        "data": data,
        "message": "Registration submitted, please wait for administrator review",
    }
