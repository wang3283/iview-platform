from sqlalchemy import BigInteger, Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class User(Base):
    """User table"""
    __tablename__ = "user"

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="Primary key")
    user_id = Column(String(40), unique=True, nullable=False, comment="Unique business ID")
    username = Column(String(100), unique=True, nullable=False, comment="Login name")
    email = Column(String(200), unique=True, comment="Email")
    password_hash = Column(String(255), nullable=False, comment="Password bcrypt hash")
    full_name = Column(String(200), comment="Full name")
    institution = Column(String(200), comment="Institution")
    register_group_name = Column(String(200), comment="Registration request: research group name")
    register_project_name = Column(String(200), comment="Registration request: project name")
    register_group_leader_name = Column(String(200), comment="Registration request: research group leader name")
    role = Column(String(20), nullable=False, default="user",
                  comment="Role: admin/engineer/tech/user/reviewer")
    status = Column(String(20), nullable=False, default="active",
                    comment="Status: active/inactive/banned")
    email_verified = Column(Boolean, default=False, comment="Whether the email is verified")
    last_login_at = Column(DateTime, comment="Last login time")
    created_at = Column(DateTime, server_default=func.now(), comment="Created at")
    updated_at = Column(DateTime, server_default=func.now(),
                        onupdate=func.now(), comment="Updated at")


class Role(Base):
    """Role dictionary table"""
    __tablename__ = "role"

    id = Column(Integer, primary_key=True, autoincrement=True)
    role_code = Column(String(20), unique=True, nullable=False, comment="Role code")
    role_name_zh = Column(String(50), nullable=False, comment="Chinese name")
    role_name_en = Column(String(50), comment="English name")
    description = Column(Text, comment="Description")
    created_at = Column(DateTime, server_default=func.now())


class RolePermission(Base):
    """Role permission matrix"""
    __tablename__ = "role_permission"

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="Primary key")
    role_code = Column(String(20), nullable=False, index=True, comment="Role code")
    permission_key = Column(String(60), nullable=False, comment="Permission key")
    allowed = Column(Boolean, nullable=False, default=False, comment="Whether allowed")
    created_at = Column(DateTime, server_default=func.now(), comment="Created at")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(),
                        comment="Updated at")


class UserMicroscopeScope(Base):
    """Microscope visibility scope of engineers (SEM / TEM)"""
    __tablename__ = "user_microscope_scope"

    id = Column(BigInteger, primary_key=True, autoincrement=True, comment="Primary key")
    user_id = Column(String(40), nullable=False, index=True, comment="User business ID")
    scope_code = Column(String(20), nullable=False, index=True,
                        comment="SEM / TEM")
    created_at = Column(DateTime, server_default=func.now(), comment="Created at")
