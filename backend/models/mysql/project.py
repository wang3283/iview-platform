from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class Project(Base):
    """Project table; all images and analysis tasks belong to a project"""
    __tablename__ = "project"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    project_id = Column(String(40), unique=True, nullable=False, comment="Business unique ID")
    project_name = Column(String(200), nullable=False, comment="Project name")
    principal_investigator = Column(String(100), comment="Principal investigator")
    lab_name = Column(String(200), comment="Laboratory")
    research_group_id = Column(String(40), index=True, comment="Research group")
    description = Column(Text, comment="Project description")
    visibility = Column(String(20), default="private",
                        comment="Visibility: public/private/lab")
    created_by = Column(String(40), comment="Creator user_id")
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
