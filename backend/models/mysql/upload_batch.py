from sqlalchemy import BigInteger, Boolean, Column, DateTime, Integer, JSON, String, Text
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class UploadBatch(Base):
    """Image upload batch table - records summary information for each batch upload"""
    __tablename__ = "upload_batch"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_id = Column(String(48), unique=True, nullable=False, comment="Batch business ID")
    creator_id = Column(String(40), nullable=False, index=True, comment="Uploader user_id")
    research_group_id = Column(String(40), comment="Research group")
    project_id = Column(String(40), index=True, comment="Project")
    image_count = Column(Integer, default=0, comment="Number of images ingested")
    raw_file_count = Column(Integer, default=0, comment="Number of original files selected by the user")
    expanded_image_count = Column(Integer, default=0, comment="Number of images after ZIP extraction")
    microscope_codes = Column(String(255), comment="Microscope types, comma separated")
    sample_type_codes = Column(String(255), comment="Sample types, comma separated")
    file_extensions = Column(String(255), comment="File extensions, comma separated")
    species = Column(String(500), comment="Species summary")
    organ = Column(String(500), comment="Organ summary")
    tissue = Column(String(500), comment="Tissue summary")
    source_mode = Column(String(30), default="files", comment="files/zip/mixed")
    has_labels = Column(Boolean, default=False, comment="Whether annotations have been imported")
    labeled_image_count = Column(Integer, default=0, comment="Number of images matched to annotations")
    label_object_count = Column(Integer, default=0, comment="Number of imported annotation objects")
    label_task_id = Column(String(40), comment="Linked annotation task ID")
    label_task_name = Column(String(200), comment="Annotation task name")
    inline_label_count = Column(Integer, default=0, comment="Number of JSON files embedded in the ZIP")
    image_ids_json = Column(JSON, comment="List of image_ids in this batch")
    remark = Column(Text)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
