# Upload history batches that have been hidden
from sqlalchemy import BigInteger, Column, DateTime, String
from sqlalchemy.sql import func

from utils.database.mysql_db import Base


class UploadBatchDismiss(Base):
    """Batches the user removed from the upload history list (images are not deleted)"""
    __tablename__ = "upload_batch_dismiss"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_id = Column(String(48), unique=True, nullable=False, index=True)
    dismissed_by = Column(String(40))
    created_at = Column(DateTime, server_default=func.now())
