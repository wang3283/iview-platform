from sqlalchemy import BigInteger, Boolean, Column, DateTime, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class ResearchGroup(Base):
    """Research group"""
    __tablename__ = "research_group"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(String(40), unique=True, nullable=False, comment="Research group business ID")
    group_name = Column(String(200), nullable=False, comment="Research group name")
    description = Column(Text, comment="Description")
    created_by = Column(String(40), comment="Creator user_id")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ResearchGroupMember(Base):
    """Research group member"""
    __tablename__ = "research_group_member"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(String(40), nullable=False, index=True)
    user_id = Column(String(40), nullable=False, index=True)
    member_role = Column(String(20), default="member", comment="leader/member")
    joined_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("group_id", "user_id", name="uk_group_user"),
    )


class ImageMetadataEdit(Base):
    """Image metadata edit request (takes effect after administrator review)"""
    __tablename__ = "image_metadata_edit"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    edit_id = Column(String(40), unique=True, nullable=False)
    image_id = Column(String(40), nullable=False, index=True)
    user_id = Column(String(40), nullable=False)
    payload_json = Column(JSON, nullable=False, comment="Field changes pending review")
    status = Column(String(20), default="pending", index=True,
                    comment="pending/approved/rejected")
    reviewer_id = Column(String(40))
    review_comment = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    reviewed_at = Column(DateTime)


class ImageArchiveBackup(Base):
    """Archive backup: snapshots of images rejected in review or deleted"""
    __tablename__ = "image_archive_backup"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    archive_id = Column(String(40), unique=True, nullable=False)
    image_id = Column(String(40), nullable=False, index=True)
    snapshot_json = Column(JSON, nullable=False)
    file_path = Column(String(500))
    thumbnail_path = Column(String(500))
    research_group_id = Column(String(40), index=True)
    project_id = Column(String(40))
    archived_by = Column(String(40))
    archived_at = Column(DateTime, server_default=func.now())
    purge_after = Column(DateTime, comment="Scheduled physical purge time")
    purged = Column(Boolean, default=False)
    restored_at = Column(DateTime, comment="Restore time")
    restored_by = Column(String(40), comment="Restored by")


class UserUsageLog(Base):
    """User usage time (browsing/analysis, etc.)"""
    __tablename__ = "user_usage_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(String(40), nullable=False, index=True)
    action_type = Column(String(30), nullable=False, index=True,
                         comment="browse/analyze/upload/edit")
    duration_sec = Column(Integer, default=0)
    ref_type = Column(String(40))
    ref_id = Column(String(40))
    started_at = Column(DateTime)
    ended_at = Column(DateTime)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("idx_uul_user_action", "user_id", "action_type"),
    )


class UserNotification(Base):
    """In-site user notification"""
    __tablename__ = "user_notification"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    notification_id = Column(String(40), unique=True, nullable=False)
    user_id = Column(String(40), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    related_type = Column(String(30), default="metadata_edit", index=True)
    related_id = Column(String(40))
    read_flag = Column(Boolean, default=False, index=True)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("idx_notify_user_created", "user_id", "created_at"),
    )
