from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from services import download_service
from services.permission_service import require_permission
from utils.database.mysql_db import get_db
from utils.jwt_util import current_user


router = APIRouter(prefix="/download", tags=["Download"])


@router.get("/projects")
def list_projects(
    db: Session = Depends(get_db),
    user=Depends(current_user),
    keyword: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
) -> dict:
    """List the projects the current user can download (with image/batch counts)"""
    data = download_service.list_download_projects(
        db, user, keyword=keyword, page=page, page_size=page_size,
    )
    return {"code": 0, "data": data}


@router.get("/project/{project_id}/batches")
def list_batches(
    project_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
    keyword: Optional[str] = None,
    legacy: Optional[str] = Query(None, description="all|formal|legacy"),
    has_labels: Optional[bool] = None,
    source_mode: Optional[str] = None,
    sort_by: str = Query("created_at", description="created_at|image_count|labeled_count|batch_label"),
    sort_order: str = Query("desc", description="asc|desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
) -> dict:
    """List the upload batches under a project (filter, sort, paginate)"""
    data = download_service.list_project_batches(
        db,
        user,
        project_id,
        keyword=keyword,
        legacy=legacy,
        has_labels=has_labels,
        source_mode=source_mode,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return {"code": 0, "data": data}


class ExportImagesIn(BaseModel):
    """Request to download project images as a package"""
    project_id: str = Field(..., description="Project ID")
    batch_ids: Optional[List[str]] = Field(
        default=None, description="Specified batch IDs; if empty, all batches of the project are exported")
    mode: str = Field(
        default="unified",
        description="unified=merge into a single images directory; by_batch=subdirectories per batch",
    )
    include_metadata: bool = Field(default=True, description="Whether to include metadata.csv")
    include_annotations: bool = Field(default=False, description="Whether to include annotation files")
    annotation_format: str = Field(
        default="labelme",
        description="Annotation format: labelme | coco | yolo (takes effect when include_annotations is true)",
    )


@router.post("/export")
def export_images(
    payload: ExportImagesIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> FileResponse:
    """Download project images as a ZIP"""
    require_permission(user, db, "image_edit")
    result = download_service.export_project_images(
        db,
        user,
        project_id=payload.project_id,
        batch_ids=payload.batch_ids,
        mode=payload.mode,
        include_metadata=payload.include_metadata,
        include_annotations=payload.include_annotations,
        annotation_format=payload.annotation_format,
    )
    summary = result.get("summary") or {}
    return FileResponse(
        result["zip_path"],
        media_type="application/zip",
        filename=result["filename"],
        headers={
            "X-EMview-Download-Images": str(summary.get("copied_count", 0)),
            "X-EMview-Download-Skipped": str(summary.get("skipped_count", 0)),
            "X-EMview-Download-Mode": str(summary.get("mode", "")),
        },
    )
