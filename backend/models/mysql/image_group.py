from sqlalchemy import BigInteger, Column, DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class ImageExperimentSet(Base):
    """Experiment group set"""
    __tablename__ = "image_experiment_set"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    set_id = Column(String(40), unique=True, nullable=False)
    set_name = Column(String(200), nullable=False)
    project_id = Column(String(40), index=True)
    description = Column(Text)
    created_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


class ImageExperimentGroup(Base):
    """One experiment group within a group set"""
    __tablename__ = "image_experiment_group"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(String(40), unique=True, nullable=False)
    set_id = Column(String(40), nullable=False, index=True)
    group_name = Column(String(200), nullable=False)
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, server_default=func.now())


class ImageExperimentGroupMember(Base):
    """Image member of a group"""
    __tablename__ = "image_experiment_group_member"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    group_id = Column(String(40), nullable=False)
    image_id = Column(String(40), nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("group_id", "image_id", name="uk_group_image"),
        Index("idx_member_image", "image_id"),
    )
