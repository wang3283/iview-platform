# Module 1 image database routes
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from services import (
    annotation_export,
    image_group_service,
    image_service,
    ingest_service,
    research_group_service,
)
from utils.request_lang import request_lang
from services.permission_service import (
    require_image_edit_permission,
    require_image_edit_permission_batch,
    require_permission,
)
from utils.database.mysql_db import get_db
from utils.jwt_util import current_user, optional_user


router = APIRouter(prefix="/image", tags=["image"])


# ============ Experiment groups (must be registered before /{image_id}) ============

class GroupItemIn(BaseModel):
    group_name: str
    image_ids: List[str] = Field(default_factory=list)
    sort_order: int = 0


class GroupSetCreateIn(BaseModel):
    set_name: str
    groups: List[GroupItemIn] = Field(..., min_length=1)
    project_id: Optional[str] = None
    description: Optional[str] = None


class GroupSetUpdateIn(BaseModel):
    set_name: Optional[str] = None
    groups: Optional[List[GroupItemIn]] = None
    project_id: Optional[str] = None
    description: Optional[str] = None


class GroupAppendIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)


class GroupSetBatchDeleteIn(BaseModel):
    set_ids: List[str] = Field(..., min_length=1)


@router.get("/group-set/list")
def list_group_sets(db: Session = Depends(get_db),
                    project_id: Optional[str] = None,
                    keyword: Optional[str] = None,
                    page: int = Query(1, ge=1),
                    page_size: int = Query(50, ge=1, le=200),
                    user=Depends(current_user)) -> dict:
    """List of group sets"""
    data = image_group_service.list_sets(
        db, project_id=project_id, keyword=keyword,
        page=page, page_size=page_size, user=user)
    return {"code": 0, "data": data}


@router.post("/group-set/create")
def create_group_set(payload: GroupSetCreateIn,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Create a group set"""
    groups = [g.model_dump() for g in payload.groups]
    user_id = user.get("user_id") if isinstance(user, dict) else None
    data = image_group_service.create_set(
        db,
        set_name=payload.set_name,
        groups=groups,
        project_id=payload.project_id,
        description=payload.description,
        created_by=user_id,
        user=user,
    )
    return {"code": 0, "data": data}


@router.get("/group-set/{set_id}")
def get_group_set(set_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """Get group set details"""
    return {"code": 0, "data": image_group_service.get_set(db, set_id, user=user)}


class ScaleLabelIn(BaseModel):
    """Actual scale bar reading (e.g. 10 means 10 μm); no OCR needed"""
    scale_label_um: float = Field(..., gt=0, description="Actual length represented by the scale bar")
    scale_bar_unit: str = Field("μm", description="nm/μm/mm")
    scale_bar_pixel_length: Optional[float] = Field(
        None, gt=0,
        description="Optional: pixel length obtained from two-point calibration",
    )
    base_image_width: Optional[float] = Field(
        None, gt=0,
        description="Optional: base image width (pixels) used for the two-point picking; the backend converts to original pixels",
    )
    bar_points: Optional[Dict[str, Any]] = Field(None, description="Optional: two-point coordinates {p1, p2}")


def _apply_image_scale_label(image_id: str, payload: ScaleLabelIn,
                             db: Session, user: dict) -> dict:
    """Set the scale bar reading of an image (shared by PUT/POST)"""
    from services import ingest_service
    from services.permission_service import require_image_edit_permission
    require_image_edit_permission(db, user, image_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ingest_service.set_scale_label(
        db, image_id,
        scale_bar_real_length=payload.scale_label_um,
        scale_bar_unit=payload.scale_bar_unit,
        user_id=user_id,
        scale_bar_pixel_length=payload.scale_bar_pixel_length,
        base_image_width=payload.base_image_width,
        bar_points=payload.bar_points,
    )
    return {"code": 0, "data": data}


@router.put("/{image_id}/scale-label")
def set_image_scale_label(image_id: str, payload: ScaleLabelIn,
                          db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    """Set the scale bar reading of an image (1/5/10 μm etc.); the pixel length is detected automatically and calibration is completed"""
    return _apply_image_scale_label(image_id, payload, db, user)


@router.post("/{image_id}/scale-label")
def set_image_scale_label_post(image_id: str, payload: ScaleLabelIn,
                               db: Session = Depends(get_db),
                               user=Depends(current_user)) -> dict:
    """POST alias: some external gateways block PUT, so the front end uses this endpoint by default"""
    return _apply_image_scale_label(image_id, payload, db, user)


class ScaleVerifyIn(BaseModel):
    """Manual review of the scale bar"""
    verified: bool = Field(True, description="True=confirm reviewed, False=revoke")


@router.post("/{image_id}/scale-verify")
def verify_image_scale(image_id: str, payload: ScaleVerifyIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Confirm or revoke the manual scale bar review (after calibration, review is required before AI recognition/statistics)"""
    from services import ingest_service
    from services.permission_service import require_image_edit_permission
    require_image_edit_permission(db, user, image_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ingest_service.verify_image_scale(
        db, image_id, user_id=user_id, verified=payload.verified)
    return {"code": 0, "data": data}


def _apply_group_set_update(set_id: str, payload: GroupSetUpdateIn,
                            db: Session, user: dict) -> dict:
    """Update a group set (shared by PUT/POST)"""
    groups = None
    if payload.groups is not None:
        groups = [g.model_dump() for g in payload.groups]
    data = image_group_service.update_set(
        db, set_id,
        set_name=payload.set_name,
        groups=groups,
        project_id=payload.project_id,
        description=payload.description,
        user=user,
    )
    return {"code": 0, "data": data}


@router.put("/group-set/{set_id}")
def update_group_set(set_id: str, payload: GroupSetUpdateIn,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Update a group set"""
    return _apply_group_set_update(set_id, payload, db, user)


@router.post("/group-set/{set_id}/update")
def update_group_set_post(set_id: str, payload: GroupSetUpdateIn,
                          db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    """POST alias: some gateways block PUT, so the front end saves group sets through this endpoint by default"""
    return _apply_group_set_update(set_id, payload, db, user)


@router.post("/group-set/{set_id}/delete")
@router.delete("/group-set/{set_id}")
def delete_group_set(set_id: str, db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Delete a group set"""
    return {"code": 0, "data": image_group_service.delete_set(db, set_id, user=user)}


@router.post("/group-set/batch-delete")
def batch_delete_group_sets(payload: GroupSetBatchDeleteIn,
                            db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """Batch-delete group sets"""
    data = image_group_service.batch_delete_sets(db, payload.set_ids, user=user)
    return {"code": 0, "data": data}


@router.post("/group-set/group/{group_id}/append")
def append_group_images(group_id: str, payload: GroupAppendIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Add images to an existing experiment group"""
    data = image_group_service.append_images_to_group(
        db, group_id, payload.image_ids, user=user)
    return {"code": 0, "data": data}


@router.get("/archive/list")
def list_archives(db: Session = Depends(get_db),
                  user=Depends(current_user),
                  page: int = Query(1, ge=1),
                  page_size: int = Query(50, ge=1, le=200)) -> dict:
    """Archive backup list (soft-deleted images, e.g. rejected in review)"""
    return {"code": 0, "data": research_group_service.list_archives(
        db, user, page=page, page_size=page_size)}


@router.post("/archive/{archive_id}/purge")
@router.delete("/archive/{archive_id}/purge")
def purge_archive(archive_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """Mark an archive record as purged (matrix image_archive; only sets a flag, files and records are not deleted; cannot be restored afterwards)"""
    require_permission(user, db, "image_archive")
    return {"code": 0, "data": research_group_service.purge_archive(db, archive_id)}


@router.post("/archive/{archive_id}/restore")
def restore_archive(archive_id: str, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """Restore an archived image: matrix image_archive, or a member of the image's research group"""
    from models.mysql.research_group import ImageArchiveBackup
    from utils.errors import BizError, ERR_UNAUTHORIZED

    row = db.query(ImageArchiveBackup).filter(
        ImageArchiveBackup.archive_id == archive_id).first()
    from services.permission_service import has_permission
    allowed = has_permission(db, user.get("role"), "image_archive")
    if not allowed and row is not None:
        gids = research_group_service.user_group_ids(db, user.get("user_id") or "")
        allowed = bool(row.research_group_id and row.research_group_id in gids)
    if not allowed:
        raise BizError(ERR_UNAUTHORIZED, "No permission to restore this archive", http_status=403)
    data = research_group_service.restore_archive(db, archive_id, user.get("user_id") or "")
    return {"code": 0, "data": data, "message": "Image restored"}


@router.get("/metadata-edit/pending")
def list_pending_edits(db: Session = Depends(get_db),
                       user=Depends(current_user),
                       page: int = Query(1, ge=1),
                       page_size: int = Query(50, ge=1, le=200)) -> dict:
    """Metadata edit requests pending review (permission matrix meta_review)"""
    require_permission(user, db, "meta_review")
    return {"code": 0, "data": research_group_service.list_pending_edits(
        db, page=page, page_size=page_size)}


class MetadataReviewIn(BaseModel):
    approve: bool
    comment: Optional[str] = None


@router.post("/metadata-edit/{edit_id}/review")
def review_metadata_edit(edit_id: str, payload: MetadataReviewIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Review a metadata edit (approval takes effect; rejection only rejects the request and notifies, the image is unchanged)"""
    require_permission(user, db, "meta_review")
    data = research_group_service.review_metadata_edit(
        db, edit_id, user.get("user_id") or "",
        payload.approve, payload.comment)
    msg = "Approved and applied" if payload.approve else "Request rejected and the submitter notified; image and metadata unchanged"
    return {"code": 0, "data": data, "message": msg}


@router.get("/notification/list")
def list_notifications(db: Session = Depends(get_db),
                       user=Depends(current_user),
                       page: int = Query(1, ge=1),
                       page_size: int = Query(50, ge=1, le=200)) -> dict:
    """Notification list of the logged-in user (shows messages such as metadata review rejections)"""
    user_id = user.get("user_id") if isinstance(user, dict) else ""
    return {"code": 0, "data": research_group_service.list_notifications(
        db, user_id, page=page, page_size=page_size)}


@router.get("/partitions")
def list_partitions(db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """List of administrator-defined partition labels"""
    from models.mysql.image import Image
    rows = db.query(Image.admin_partition).filter(
        Image.admin_partition.isnot(None),
        Image.admin_partition != "",
    ).distinct().all()
    return {"code": 0, "data": [r[0] for r in rows if r[0]]}


class BatchPartitionIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)
    admin_partition: Optional[str] = None


@router.post("/batch/partition")
def batch_partition(payload: BatchPartitionIn, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """Batch-set administrator partitions (administrators only)"""
    from models.mysql.image import Image
    if not research_group_service.is_admin(user):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "Only administrators can set partitions", http_status=403)
    affected = (db.query(Image).filter(Image.image_id.in_(payload.image_ids))
                .update({Image.admin_partition: payload.admin_partition or None},
                        synchronize_session=False))
    db.commit()
    return {"code": 0, "data": {"affected": int(affected)}}


@router.get("/list")
def list_images(db: Session = Depends(get_db),
                user=Depends(current_user),
                microscope_code: Optional[str] = None,
                sample_type_code: Optional[str] = None,
                species: Optional[str] = None,
                tissue: Optional[str] = None,
                target_code: Optional[str] = None,
                status: Optional[str] = None,
                project_id: Optional[str] = None,
                project_ids: Optional[str] = Query(
                    None, description="V2: project ID list, comma-separated"),
                upload_user: Optional[str] = None,
                keyword: Optional[str] = None,
                tags: Optional[str] = Query(
                    None, description="V2: tag filter, comma-separated; any match counts"),
                has_annotation: Optional[bool] = Query(
                    None, description="V2: whether added to an annotation task"),
                has_analysis: Optional[bool] = Query(
                    None, description="V2: whether analyzed by AI"),
                calibrated: Optional[bool] = Query(
                    None, description="V2: whether scale bar calibration is done"),
                quality_status: Optional[str] = Query(
                    None, description="V2: QC status pass/need_check/not_recommended"),
                is_shared: Optional[bool] = None,
                is_teaching: Optional[bool] = None,
                teaching_exemplar: Optional[bool] = Query(
                    None, description="Whether recommended as a teaching case (high-quality representative image)"),
                magnification_min: Optional[float] = Query(None, ge=0),
                magnification_max: Optional[float] = Query(None, ge=0),
                pixel_size_um_min: Optional[float] = Query(
                    None, ge=0, description="Lower bound of μm per px"),
                pixel_size_um_max: Optional[float] = Query(
                    None, ge=0, description="Upper bound of μm per px"),
                scale_bar_um_min: Optional[float] = Query(
                    None, ge=0, description="Lower bound of scale bar reading (μm, e.g. 1/5/10)"),
                scale_bar_um_max: Optional[float] = Query(
                    None, ge=0, description="Upper bound of scale bar reading (μm)"),
                captured_from: Optional[str] = Query(
                    None, description="V2: acquisition start time, ISO string"),
                captured_to: Optional[str] = Query(
                    None, description="V2: acquisition end time, ISO string"),
                fulltext: Optional[str] = Query(
                    None, description="V2: FULLTEXT search keywords"),
                research_group_id: Optional[str] = Query(
                    None, description="Research group ID; __none__ means unassigned"),
                training_used: Optional[bool] = Query(
                    None, description="Whether already used for model training"),
                ai_review_status: Optional[str] = Query(
                    None, description="AI review: none/pending/reviewed"),
                admin_partition: Optional[str] = Query(
                    None, description="Administrator-defined partition"),
                microscope_code_not_in: Optional[str] = Query(
                    None, description="Excluded EM types, comma-separated, e.g. SEM,TEM"),
                microscope_code_in: Optional[str] = Query(
                    None, description="Included microscopes, comma-separated, e.g. SBFSEM,TEM"),
                has_structure_labels: Optional[bool] = Query(
                    None, description="Whether structure annotations exist (polygons/AI results)"),
                has_eds: Optional[bool] = Query(
                    None, description="Whether EDS spectrum data exist"),
                representative_only: Optional[bool] = Query(
                    None, description="SBFSEM/Micro-CT stack representative image: returns only is_stack_representative=1"),
                collapse_stack_slices: Optional[bool] = Query(
                    None,
                    description="Combined list collapses stack slices: non-stack images are all kept; SBFSEM/Micro-CT keep one representative image per project",
                ),
                page: int = Query(1, ge=1),
                page_size: int = Query(20, ge=1, le=200)) -> dict:
    """Image list (with V2 advanced search)"""
    pid_list: Optional[List[str]] = None
    if project_ids:
        pid_list = [p.strip() for p in project_ids.split(",") if p.strip()]
    data = image_service.list_images(
        db,
        filters={
            "microscope_code": microscope_code,
            "sample_type_code": sample_type_code,
            "species": species,
            "tissue": tissue,
            "target_code": target_code,
            "status": status,
            "project_id": project_id,
            "project_ids": pid_list,
            "upload_user": upload_user,
            "keyword": keyword,
            "tags": tags,
            "has_annotation": has_annotation,
            "has_analysis": has_analysis,
            "calibrated": calibrated,
            "quality_status": quality_status,
            "is_shared": is_shared,
            "is_teaching": is_teaching,
            "teaching_exemplar": teaching_exemplar,
            "magnification_min": magnification_min,
            "magnification_max": magnification_max,
            "pixel_size_um_min": pixel_size_um_min,
            "pixel_size_um_max": pixel_size_um_max,
            "scale_bar_um_min": scale_bar_um_min,
            "scale_bar_um_max": scale_bar_um_max,
            "captured_from": captured_from,
            "captured_to": captured_to,
            "fulltext": fulltext,
            "research_group_id": research_group_id,
            "training_used": training_used,
            "ai_review_status": ai_review_status,
            "admin_partition": admin_partition,
            "microscope_code_not_in": microscope_code_not_in,
            "microscope_code_in": microscope_code_in,
            "has_structure_labels": has_structure_labels,
            "has_eds": has_eds,
            "representative_only": representative_only,
            "collapse_stack_slices": collapse_stack_slices,
        },
        page=page, page_size=page_size,
        user=user,
    )
    return {"code": 0, "data": data}


# Batch export of annotations as a ZIP by image/project/research group
class ExportAnnotationsIn(BaseModel):
    """Batch annotation export request

    Provide at least one of image_ids / project_id / research_group_id
    """
    image_ids: Optional[List[str]] = Field(
        default=None, description="Explicit list of image IDs")
    project_id: Optional[str] = Field(
        default=None, description="Export annotations of all images in this project")
    research_group_id: Optional[str] = Field(
        default=None, description="Export annotations of all images in this research group")
    format: str = Field(
        default="labelme",
        description="Export format: labelme / coco / yolo (default labelme)",
    )
    include_images: bool = Field(
        default=True, description="Whether to include the original images in the ZIP (if not, only annotations are packed)")


@router.post("/export-annotations")
def export_annotations(payload: ExportAnnotationsIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> FileResponse:
    """Batch-export annotations as a ZIP by image/project/research group

    POST instead of GET: image_ids can be very long, and a JSON body is needed for include_images.
    Returns a binary ZIP (the front end parses it with responseType=blob).
    """
    require_permission(user, db, "annotation")
    result = annotation_export.export_annotations(
        db,
        image_ids=payload.image_ids,
        project_id=payload.project_id,
        research_group_id=payload.research_group_id,
        fmt=payload.format,
        include_images=payload.include_images,
        user=user,
    )
    return FileResponse(
        result["zip_path"],
        media_type="application/zip",
        filename=result["filename"],
        # X-EMview-Summary header: also carries the summary out, so the front end can parse and display it
        headers={
            "X-EMview-Export-Format": payload.format,
            "X-EMview-Export-Images": str(result["summary"].get("image_count", 0)),
            "X-EMview-Export-Labels": str(result["summary"].get("label_count", 0)),
        },
    )


# ============ EDS spectrum analysis (must be registered before /{image_id}) ============

@router.get("/{image_id}")
def detail(image_id: str, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    """Image details"""
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    return {"code": 0, "data": image_service.get_image_detail(db, image_id)}


# Image database "structure recognition" tab endpoints
@router.get("/{image_id}/annotations")
def annotations(image_id: str, db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Image structure recognition summary (returns only the overlay preview + class legend; downloading raw annotations is not allowed)"""
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    return {"code": 0, "data": image_service.get_image_annotations(db, image_id)}


@router.get("/{image_id}/classification-summary")
def classification_summary(image_id: str, db: Session = Depends(get_db),
                           user=Depends(current_user)) -> dict:
    """Whole-image classification info: metadata dimensions + classification annotation task labels"""
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    return {"code": 0, "data": image_service.get_image_classification_summary(db, image_id)}


class ImageUpdateIn(BaseModel):
    image_name: Optional[str] = None
    microscope_code: Optional[str] = None
    sample_type_code: Optional[str] = None
    species: Optional[str] = None
    tissue: Optional[str] = None
    cell_level: Optional[str] = None
    organ: Optional[str] = None
    treatment: Optional[str] = None
    replicate_id: Optional[str] = None
    magnification: Optional[float] = None
    target_codes: Optional[str] = None
    tags: Optional[str] = None
    project_id: Optional[str] = None
    operator: Optional[str] = None
    instrument_model: Optional[str] = None
    remark: Optional[str] = None
    is_shared: Optional[bool] = None
    is_teaching: Optional[bool] = None
    training_used: Optional[bool] = None
    admin_partition: Optional[str] = None
    research_group_id: Optional[str] = None


@router.put("/{image_id}")
def update(image_id: str, payload: ImageUpdateIn,
           db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    """Update image metadata (research group members submit for review; administrators apply directly)"""
    return _apply_image_update(image_id, payload, db, user)


@router.post("/{image_id}/update")
def update_image_post(image_id: str, payload: ImageUpdateIn,
                      db: Session = Depends(get_db),
                      user=Depends(current_user)) -> dict:
    """POST alias: some external gateways block PUT, so the front end uses this endpoint by default"""
    return _apply_image_update(image_id, payload, db, user)


def _apply_image_update(image_id: str, payload: ImageUpdateIn,
                        db: Session, user: dict) -> dict:
    require_image_edit_permission(db, user, image_id)
    data = image_service.update_image(
        db, image_id, payload.model_dump(exclude_none=True), user=user)
    if data.get("edit_id"):
        return {"code": 0, "data": data,
                "message": "Edit submitted for administrator review; usable for model training after approval"}
    return {"code": 0, "data": data}


class StatusIn(BaseModel):
    status: str


@router.post("/{image_id}/status/update")
@router.put("/{image_id}/status")
def update_status(image_id: str, payload: StatusIn,
                  db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """Image state machine transition"""
    require_image_edit_permission(db, user, image_id)
    return {"code": 0, "data": {"status": image_service.transition_status(
        db, image_id, payload.status, user=user)}}


@router.delete("/{image_id}")
def remove(image_id: str, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    require_permission(user, db, "image_archive")
    return {"code": 0, "data": image_service.delete_image(db, image_id, user=user)}


# ============ V2: batch operations ============

class BatchTagsIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)
    add: List[str] = Field(default_factory=list)
    remove: List[str] = Field(default_factory=list)


@router.post("/batch/tags")
def batch_tags(payload: BatchTagsIn, db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """V2: batch add/remove tags"""
    require_image_edit_permission_batch(db, user, payload.image_ids)
    return {"code": 0, "data": image_service.batch_update_tags(
        db, payload.image_ids, payload.add, payload.remove, user=user)}


class BatchProjectIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)
    project_id: Optional[str] = None


@router.post("/batch/project")
def batch_project(payload: BatchProjectIn, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """V2: batch assign project (empty project_id clears the assignment)"""
    require_image_edit_permission_batch(db, user, payload.image_ids)
    return {"code": 0, "data": image_service.batch_assign_project(
        db, payload.image_ids, payload.project_id, user=user)}


class BatchStatusIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)
    status: str
    force: bool = False


@router.post("/batch/status")
def batch_status(payload: BatchStatusIn, db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """V2: batch change status (force=true skips state machine validation)"""
    require_image_edit_permission_batch(db, user, payload.image_ids)
    return {"code": 0, "data": image_service.batch_transition_status(
        db, payload.image_ids, payload.status, force=payload.force, user=user)}


class BatchDeleteIn(BaseModel):
    image_ids: List[str] = Field(..., min_length=1)


@router.post("/batch/delete")
def batch_delete(payload: BatchDeleteIn, db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """V2: batch delete (moved to the archive backup)"""
    require_permission(user, db, "image_archive")
    return {"code": 0, "data": image_service.batch_delete(
        db, payload.image_ids, user=user)}


# Must be registered after two-segment POSTs such as /batch/delete, otherwise "batch" is taken as image_id
@router.post("/{image_id}/delete")
def remove_post(image_id: str, db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Delete a single image (POST alias; the campus gateway does not allow DELETE)"""
    return remove(image_id, db=db, user=user)
