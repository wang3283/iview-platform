from typing import Any, Dict, List, Optional, Tuple
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_UNAUTHORIZED
from models.mysql.analysis import AnalysisResult, DetectedObject, AnalysisTask
from models.mysql.dict_data import DictMicroscope, DictSampleType, DictTargetType
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from sqlalchemy.orm import Session
from utils.image_io import absolute_media_path, make_thumbnail, normalize_raster_to_png, to_media_url
from services.annotation_service import (
    _build_sample_type_parent_map,
    _resolve_sample_group,
)

from services.img_svc_common import (
    STATUS_TRANSITIONS,
    _dict_name_lookup,
    _display_status,
    _find_version_path,
    _is_browser_safe_path,
    _is_sbfsem_image,
    _quality_to_dict,
    _resolve_microscope_display,
    _sbfsem_normalized_ok,
    _sbfsem_slice_mask_exists,
    _scale_to_dict,
    _thumbnail_media_url,
    logger,
)
from services.img_svc_media import ensure_normalized_preview, refresh_thumbnail_for_image, resolve_display_media
from services.img_svc_status import sync_image_status_from_annotation

def get_image_detail(db: Session, image_id: str) -> Dict[str, Any]:
    """Image details: original, thumbnail, scale bar, quality control, version list

    Args:
        db: Session
        image_id: image ID

    Returns:
        full details dict
    """
    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)

    sync_image_status_from_annotation(db, image_id, commit=True)
    db.refresh(item)

    if _is_sbfsem_image(item) and item.project_id:
        from services.sbfsem_stack_service import ensure_image_scales_from_stack_calibration
        if ensure_image_scales_from_stack_calibration(db, item.project_id):
            db.commit()

    scale = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    quality = db.query(ImageQuality).filter(ImageQuality.image_id == image_id).first()
    versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()

    # When the original is TIFF/BMP etc., generate a PNG preview automatically so the detail page <img> can display it
    need_norm = (
        not _find_version_path(versions, "normalized") and not _is_browser_safe_path(item.file_path)
    ) or (_is_sbfsem_image(item) and not _sbfsem_normalized_ok(versions))
    if need_norm:
        ensure_normalized_preview(db, image_id, item, versions)
        versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()

    # If an SBFSEM image has no thumbnail after ingest, generate it lazily on detail access (avoid the list linking directly to a 201MB TIFF)
    if _is_sbfsem_image(item) and not item.thumbnail_path:
        ensure_normalized_preview(db, image_id, item, versions)
        refresh_thumbnail_for_image(db, image_id, item=item)
        versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()
        db.refresh(item)

    display_url, display_source = resolve_display_media(item, versions)

    # Whether annotated: only annotation objects / SBFSEM masks count (pure AI analysis does not)
    has_detected = (
        db.query(DetectedObject.id)
        .filter(
            DetectedObject.image_id == image_id,
            DetectedObject.included.is_(True),
            DetectedObject.review_status != "rejected",
            DetectedObject.class_name.isnot(None),
        )
        .first()
        is not None
    )
    has_sbfsem_mask = _sbfsem_slice_mask_exists(db, image_id)
    has_annotation = has_detected or has_sbfsem_mask

    project_name = None
    if item.project_id:
        from models.mysql.project import Project
        proj = db.query(Project).filter(
            Project.project_id == item.project_id).first()
        project_name = proj.project_name if proj else None
    from services import research_group_service
    group_map = research_group_service.group_name_map(
        db,
        {item.research_group_id} if item.research_group_id else set(),
    )
    research_group_name = (
        group_map.get(item.research_group_id) if item.research_group_id else None
    )

    parent_map = _build_sample_type_parent_map(db)
    sample_group_code = _resolve_sample_group(item.sample_type_code, parent_map)
    sample_type_name = _dict_name_lookup(db, DictSampleType, item.sample_type_code)
    sample_group_name = _dict_name_lookup(db, DictSampleType, sample_group_code)
    microscope_display = _resolve_microscope_display(db, item.microscope_code)

    return {
        "image_id": item.image_id,
        "image_name": item.image_name,
        "file_url": to_media_url(item.file_path),
        "display_url": display_url,
        "display_source": display_source,
        "thumbnail_url": _thumbnail_media_url(item),
        "width": item.width,
        "height": item.height,
        "microscope_code": item.microscope_code,
        "microscope_name": microscope_display.get("microscope_name"),
        "microscope_name_en": microscope_display.get("microscope_name_en"),
        "sample_type_code": item.sample_type_code,
        "sample_type_name": sample_type_name,
        "sample_group": sample_group_code,
        "sample_group_name": sample_group_name,
        "species": item.species,
        "tissue": item.tissue,
        "cell_level": item.cell_level,
        "organ": item.organ,
        "treatment": item.treatment,
        "replicate_id": getattr(item, "replicate_id", None),
        "magnification": item.magnification,
        "target_codes": item.target_codes,
        "tags": item.tags,
        "project_id": item.project_id,
        "project_name": project_name,
        "research_group_id": item.research_group_id,
        "research_group_name": research_group_name,
        "training_used": bool(item.training_used),
        "ai_review_status": item.ai_review_status or "none",
        "admin_partition": item.admin_partition,
        "operator": item.operator,
        "instrument_model": item.instrument_model,
        "upload_user": item.upload_user,
        "upload_time": item.upload_time.isoformat() if item.upload_time else None,
        "captured_at": item.captured_at.isoformat() if item.captured_at else None,
        "status": _display_status(item.status),
        "remark": item.remark,
        "is_shared": item.is_shared,
        "is_teaching": item.is_teaching,
        "teaching_exemplar": bool(getattr(item, "teaching_exemplar", False)),
        "teaching_exemplar_by": getattr(item, "teaching_exemplar_by", None),
        "teaching_exemplar_at": (
            item.teaching_exemplar_at.isoformat()
            if getattr(item, "teaching_exemplar_at", None) else None
        ),
        "teaching_exemplar_reason": getattr(item, "teaching_exemplar_reason", None),
        "has_annotation": has_annotation,
        "modality": getattr(item, "modality", "em") or "em",
        "channel_count": item.channel_count,
        "slice_index": getattr(item, "slice_index", None),
        "slice_total": getattr(item, "slice_total", None),
        "is_stack_representative": bool(getattr(item, "is_stack_representative", False)),
        "scale": _scale_to_dict(scale),
        "quality": _quality_to_dict(quality),
        "versions": [
            {
                "version_type": v.version_type,
                "url": to_media_url(v.file_path),
                "processing_method": v.processing_method,
            }
            for v in versions
        ],
    }


def update_image(db: Session, image_id: str, payload: Dict[str, Any],
                 user: Optional[dict] = None,
                 require_approval: bool = False) -> Dict[str, Any]:
    """Update image metadata; edits by research group members take effect after administrator approval

    Args:
        db: Session
        image_id: image ID
        payload: fields to update
        user: current user JWT payload
        require_approval: whether to force approval (non-administrators)

    Returns:
        latest details or approval request info
    """
    from services import research_group_service

    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)
    research_group_service.ensure_user_can_access_image(db, user, image_id)

    mutable = {
        "image_name", "microscope_code", "sample_type_code", "species", "tissue",
        "cell_level", "organ", "treatment", "replicate_id", "magnification", "target_codes", "tags",
        "project_id", "operator", "instrument_model", "remark",
        "is_shared", "is_teaching",
    }
    admin_only = {"training_used", "admin_partition", "research_group_id", "status"}

    changes = {k: v for k, v in payload.items()
               if k in mutable or (research_group_service.is_admin(user) and k in admin_only)}

    if require_approval or (user and not research_group_service.is_admin(user)):
        edit_payload = {k: v for k, v in changes.items() if k in mutable}
        if not edit_payload:
            return get_image_detail(db, image_id)
        # Sample grouping (tags only) takes effect immediately for research group members, so LM group statistics need not wait for approval
        if set(edit_payload.keys()) <= {"tags"}:
            for k, v in edit_payload.items():
                setattr(item, k, v)
            db.commit()
            return get_image_detail(db, image_id)
        return research_group_service.submit_metadata_edit(
            db, image_id, user.get("user_id") or "", edit_payload)

    for k, v in changes.items():
        setattr(item, k, v)
    db.commit()
    return get_image_detail(db, image_id)


def transition_status(db: Session, image_id: str, new_status: str,
                    user: Optional[dict] = None) -> str:
    """Change image status, with state machine validation

    Args:
        db: Session
        image_id: image ID
        new_status: target status
        user: current user (permission check)

    Returns:
        actual status
    """
    from services import research_group_service

    research_group_service.ensure_user_can_access_image(db, user, image_id)
    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)
    allowed = STATUS_TRANSITIONS.get(item.status, set())
    if new_status not in allowed and new_status != item.status:
        logger.warning("Illegal status transition %s -> %s", item.status, new_status)
    item.status = new_status
    db.commit()
    return item.status


def delete_image(db: Session, image_id: str,
                 user: Optional[dict] = None,
                 reason: Optional[str] = None) -> Dict[str, Any]:
    """Delete an image: move it to the archive backup, cleaned up automatically after 30 days

    Args:
        db: Session
        image_id: image ID
        user: current user (permission check)
        reason: archive reason

    Returns:
        archive result
    """
    from services import permission_service, research_group_service

    permission_service.require_image_edit_permission(db, user, image_id)
    operator_id = (user or {}).get("user_id") or "system"
    result = research_group_service.archive_image(
        db, image_id, operator_id, reason or "Deleted by user")
    if not result.get("archive_id"):
        return {"deleted": False, "archived": False}
    logger.info("Image archived image_id=%s operator=%s", image_id, operator_id)
    return {"deleted": True, "archived": True, **result}
