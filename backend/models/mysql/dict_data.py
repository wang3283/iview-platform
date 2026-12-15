from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class DictMicroscope(Base):
    """Microscope type dictionary: TEM / SEM / Cryo-EM ..."""
    __tablename__ = "dict_microscope"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(40), unique=True, nullable=False, comment="Code")
    name_zh = Column(String(80), nullable=False, comment="Chinese name")
    name_en = Column(String(80), comment="English name")
    description = Column(Text, comment="Description")
    sort_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)


class DictSampleType(Base):
    """Sample type dictionary: plant / animal / microorganism / material ..."""
    __tablename__ = "dict_sample_type"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(40), unique=True, nullable=False)
    name_zh = Column(String(80), nullable=False)
    name_en = Column(String(80))
    parent_code = Column(String(40), comment="Parent (optional, for building a hierarchy)")
    sort_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)


class DictTargetType(Base):
    """Target structure dictionary: chloroplast / mitochondrion / bacterium / particle ...

    metric_config: measure system JSON; the statistics module renders table headers from it
    """
    __tablename__ = "dict_target_type"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(60), unique=True, nullable=False)
    name_zh = Column(String(80), nullable=False)
    name_en = Column(String(80))
    microscope_codes = Column(String(255), comment="Applicable microscopes, comma separated")
    sample_type_codes = Column(String(255), comment="Applicable samples, comma separated")
    annotation_types = Column(String(255), comment="Supported annotation modes: polygon,mask,point,line")
    color = Column(String(16), comment="UI color #RRGGBB")
    example_image_path = Column(String(255), comment="Relative path of the example image")
    metric_config = Column(JSON, comment="Measure system configuration")
    description = Column(Text)
    sort_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)


class DictOrgan(Base):
    """Organ dictionary: root / stem / leaf ...; entries custom-defined by users via "Other" are written to this table"""
    __tablename__ = "dict_organ"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(80), unique=True, nullable=False, comment="Code (same as the display name)")
    name_zh = Column(String(80), nullable=False, comment="Chinese name")
    name_en = Column(String(80), comment="English name")
    sort_order = Column(Integer, default=0)
    is_active = Column(Boolean, default=True)
    created_by = Column(String(50), comment="First registered by")
    created_at = Column(DateTime, server_default=func.now())


class DictUserProposal(Base):
    """User-submitted custom sample types / target structures (written to the global dictionary after administrator review)"""
    __tablename__ = "dict_user_proposal"

    id = Column(Integer, primary_key=True, autoincrement=True)
    proposal_id = Column(String(40), unique=True, nullable=False, comment="Proposal ID")
    dict_type = Column(String(20), nullable=False, index=True, comment="sample_type | target_type | organ")
    code = Column(String(60), nullable=False, index=True, comment="Dictionary code")
    name_zh = Column(String(80), nullable=False, comment="Chinese name")
    name_en = Column(String(80), comment="English name")
    owner_user_id = Column(String(50), nullable=False, index=True, comment="Submitting user")
    status = Column(String(20), default="pending", index=True, comment="pending|approved|rejected")
    reviewed_by = Column(String(50), comment="Reviewer")
    reviewed_at = Column(DateTime, comment="Reviewed at")
    review_note = Column(String(255), comment="Review note")
    created_at = Column(DateTime, server_default=func.now())
