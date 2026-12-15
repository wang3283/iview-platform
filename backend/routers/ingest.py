# QC report CSV export; batch metadata CSV template import
# Chunked upload endpoints (avoid gateway request-size limits such as 413)
# Manual scale value > 0, base image width may be passed; auto-detect with force overrides a manual pixel length
import json
import os
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import config
from models.mysql.user import User
from services import ingest_service, research_group_service
from services.permission_service import (
    require_image_edit_permission,
    require_permission,
)
from utils.database.mysql_db import get_db
from utils.errors import BizError, ERR_PARAM_INVALID, ERR_UNAUTHORIZED
from utils.image_io import to_media_url
from utils.jwt_util import current_user
from utils.log_util import get_logger


router = APIRouter(prefix="/ingest", tags=["ingest"])
logger = get_logger("ingest_router")


def _prepare_upload_metadata(
    db: Session,
    user,
    metadata: Dict[str, Any],
) -> Tuple[Dict[str, Any], Optional[str]]:
    """Validate research group/project and fill in uploader fields; returns (metadata, upload_user)"""
    project_id = (metadata.get("project_id") or "").strip()
    if project_id:
        proj = research_group_service.ensure_user_can_access_project(db, user, project_id)
        metadata["project_id"] = project_id
        if proj.research_group_id:
            metadata["research_group_id"] = proj.research_group_id
    upload_user = user.get("user_id") if isinstance(user, dict) else None
    if not str(metadata.get("operator") or "").strip() and upload_user:
        urow = db.query(User).filter(User.user_id == upload_user).first()
        if urow and urow.full_name:
            metadata["operator"] = urow.full_name.strip()
        elif isinstance(user, dict) and user.get("username"):
            metadata["operator"] = str(user.get("username")).strip()
    if not str(metadata.get("research_group_id") or "").strip():
        platform_gid = ingest_service.resolve_platform_research_group_id(db)
        if platform_gid:
            metadata["research_group_id"] = platform_gid
    user_groups = research_group_service.user_group_ids(db, upload_user or "")
    platform_gid = ingest_service.resolve_platform_research_group_id(db)
    if len(user_groups) > 1:
        selected_gid = (metadata.get("research_group_id") or "").strip()
        if not selected_gid:
            raise BizError(
                ERR_UNAUTHORIZED,
                "Current account belongs to multiple research groups; select a research group explicitly before uploading",
                http_status=400,
            )
        if (
            selected_gid not in user_groups
            and selected_gid != platform_gid
            and not research_group_service.is_platform_operator(user)
        ):
            raise BizError(
                ERR_UNAUTHORIZED,
                "The selected research group is outside the permissions of the current account",
                http_status=403,
            )
    elif selected_gid := (metadata.get("research_group_id") or "").strip():
        if (
            user_groups
            and selected_gid not in user_groups
            and selected_gid != platform_gid
            and not research_group_service.is_platform_operator(user)
        ):
            raise BizError(
                ERR_UNAUTHORIZED,
                "The selected research group is outside the permissions of the current account",
                http_status=403,
            )
    return metadata, upload_user


def _run_upload_pipeline(
    db: Session,
    *,
    user,
    raw_payload: List[tuple],
    metadata: Dict[str, Any],
    csv_map: dict,
) -> dict:
    """Run the full ingest + post-processing flow on a file list already read into memory"""
    unlimited_upload = bool(
        isinstance(user, dict)
        and str(user.get("role") or "").strip() in {"admin", "engineer"}
    )
    if (
        not unlimited_upload
        and len(raw_payload) > int(getattr(config, "UPLOAD_BATCH_MAX_FILES", 200))
    ):
        raise BizError(
            ERR_PARAM_INVALID,
            f"Too many files in one upload, maximum: {config.UPLOAD_BATCH_MAX_FILES}",
            http_status=400,
        )
    auto_import_labels = bool(metadata.pop("auto_import_labels", False))
    label_task_name = (metadata.pop("label_task_name", None) or "Upload batch annotations").strip()
    label_target_codes = (metadata.pop("label_target_codes", None) or "").strip()
    metadata, upload_user = _prepare_upload_metadata(db, user, metadata)

    image_ids = []
    upload_pairs: List[tuple] = []
    matched_csv = 0
    batch_id = ingest_service.gen_upload_batch_id()
    expanded_files, inline_label_entries = ingest_service.expand_upload_payload(
        raw_payload,
        enforce_limits=not unlimited_upload,
    )
    for filename, content in expanded_files:
        per_meta = ingest_service.resolve_upload_metadata(
            filename, metadata, csv_map)
        if csv_map and os.path.basename(filename or "").lower() in csv_map:
            matched_csv += 1
        image_id = ingest_service.register_uploaded_image(
            db,
            filename=filename,
            content=content,
            metadata=per_meta,
            upload_user=upload_user,
            upload_batch_id=batch_id,
            enforce_size_limit=not unlimited_upload,
        )
        image_ids.append(image_id)
        upload_pairs.append((filename, image_id))

    label_import = None
    if auto_import_labels and inline_label_entries and upload_pairs:
        filename_map = ingest_service.build_upload_filename_map(upload_pairs)
        try:
            label_import = ingest_service.import_label_entries_after_upload(
                db,
                entries=inline_label_entries,
                filename_map=filename_map,
                task_name=label_task_name or "Upload batch annotations",
                target_codes=label_target_codes,
                creator_id=upload_user or "unknown",
                upload_batch_id=batch_id,
            )
        except BizError:
            raise
        except Exception as exc:
            logger.warning("Importing embedded annotations from ZIP failed: %s", exc)
            label_import = {"error": str(exc)}

    celery_task_id = None
    post_mode = "async"
    try:
        from tasks.ingest_tasks import batch_post_upload
        async_result = batch_post_upload.delay(image_ids, {
            "auto_scale": getattr(config, "INGEST_AUTO_SCALE", True),
            "auto_qc": getattr(config, "INGEST_AUTO_QC", False),
            "upload_metadata": metadata or {},
        })
        celery_task_id = async_result.id
    except Exception as exc:
        logger.warning("Celery unavailable, upload post-processing falls back to synchronous: %s", exc)
        post_mode = "sync"
        for image_id in image_ids:
            ingest_service.post_upload_for_image(image_id, {
                "auto_scale": getattr(config, "INGEST_AUTO_SCALE", True),
                "auto_qc": getattr(config, "INGEST_AUTO_QC", False),
                "upload_metadata": metadata or {},
            })
        try:
            from services.sbfsem_preview_service import finalize_ingest_batch_preview_cache

            finalize_ingest_batch_preview_cache(image_ids, metadata or {})
        except Exception as exc:
            logger.warning("Queuing SBFSEM preview cache failed: %s", exc)
    ingest_service.record_upload_batch(
        db,
        batch_id=batch_id,
        creator_id=upload_user or "unknown",
        image_ids=image_ids,
        raw_payload=raw_payload,
        expanded_files=expanded_files,
        metadata=metadata,
        inline_label_count=len(inline_label_entries),
        label_import=label_import,
    )
    return {
        "batch_id": batch_id,
        "image_ids": image_ids,
        "celery_task_id": celery_task_id,
        "post_mode": post_mode,
        "csv_matched": matched_csv,
        "csv_total_rows": len(csv_map),
        "expanded_image_count": len(expanded_files),
        "inline_label_count": len(inline_label_entries),
        "upload_names": [p[0] for p in upload_pairs],
        "label_import": label_import,
    }


@router.get("/metadata/template")
def metadata_template(user=Depends(current_user)) -> Response:
    """Download the batch metadata CSV template (rows correspond one-to-one to image files by filename)"""
    content = ingest_service.build_metadata_template_csv()
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="emview_metadata_template.csv"',
        },
    )


@router.post("/upload")
def upload(
    files: List[UploadFile] = File(...),
    metadata_json: Optional[str] = Form(None),
    metadata_csv: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Batch image upload (single multipart request; limited by the gateway body-size limit)

    Args:
        files: multiple files
        metadata_json: default metadata JSON (used for files not specified in the CSV)
        metadata_csv: optional, per-image metadata by filename column
    """
    require_permission(user, db, "image_upload")
    metadata = json.loads(metadata_json) if metadata_json else {}
    csv_map: dict = {}
    if metadata_csv and metadata_csv.filename:
        raw = metadata_csv.file.read()
        text = raw.decode("utf-8-sig", errors="replace")
        csv_map = ingest_service.parse_metadata_csv(text)
    raw_payload: List[tuple] = []
    for f in files:
        raw_payload.append((f.filename or "upload", f.file.read()))
    data = _run_upload_pipeline(
        db,
        user=user,
        raw_payload=raw_payload,
        metadata=metadata,
        csv_map=csv_map,
    )
    return {"code": 0, "data": data}


@router.post("/upload/chunk")
def upload_chunk(
    session_id: Optional[str] = Form(None),
    file_key: str = Form(...),
    filename: str = Form(...),
    chunk_index: int = Form(...),
    chunk_total: int = Form(...),
    chunk: UploadFile = File(...),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Receive a single upload chunk (a single request body must stay below the gateway limit, ~1m)"""
    require_permission(user, db, "image_upload")
    try:
        ingest_service.purge_stale_chunk_sessions()
    except Exception:
        pass
    sid = (session_id or "").strip() or ingest_service.new_upload_chunk_session()
    content = chunk.file.read()
    data = ingest_service.save_upload_chunk(
        session_id=sid,
        file_key=file_key,
        filename=filename,
        chunk_index=int(chunk_index),
        chunk_total=int(chunk_total),
        content=content,
    )
    return {"code": 0, "data": data}


@router.post("/upload/finish")
def upload_finish(
    session_id: str = Form(...),
    files_json: str = Form(...),
    metadata_json: Optional[str] = Form(None),
    metadata_csv: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """After all chunks arrive, concatenate them and run the same ingest flow as /upload"""
    require_permission(user, db, "image_upload")
    try:
        files_meta = json.loads(files_json or "[]")
    except Exception as exc:
        raise BizError(ERR_PARAM_INVALID, f"files_json is invalid: {exc}", http_status=400)
    if not isinstance(files_meta, list):
        raise BizError(ERR_PARAM_INVALID, "files_json must be an array", http_status=400)
    metadata = json.loads(metadata_json) if metadata_json else {}
    csv_map: dict = {}
    if metadata_csv and metadata_csv.filename:
        raw = metadata_csv.file.read()
        text = raw.decode("utf-8-sig", errors="replace")
        csv_map = ingest_service.parse_metadata_csv(text)
    try:
        raw_payload = ingest_service.assemble_chunked_payload(session_id, files_meta)
        data = _run_upload_pipeline(
            db,
            user=user,
            raw_payload=raw_payload,
            metadata=metadata,
            csv_map=csv_map,
        )
        data["upload_mode"] = "chunked"
        return {"code": 0, "data": data}
    finally:
        ingest_service.cleanup_chunk_session(session_id)


@router.post("/qc/run/{image_id}")
def run_qc(image_id: str, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    """Run QC asynchronously on the given images"""
    require_image_edit_permission(db, user, image_id)
    from tasks.ingest_tasks import run_quality_check
    r = run_quality_check.delay(image_id)
    return {"code": 0, "data": {"celery_task_id": r.id}}


class ManualScaleIn(BaseModel):
    scale_bar_pixel_length: float = Field(..., gt=0, description="Scale bar pixel length")
    scale_bar_real_length: float = Field(..., gt=0, description="Scale bar reading")
    scale_bar_unit: str = Field(..., description="nm/μm/mm")
    base_image_width: Optional[float] = Field(None, gt=0, description="Width of the base image used for picking points (pixels)")


@router.post("/scale/{image_id}/manual")
def manual_scale(image_id: str, payload: ManualScaleIn,
                 db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """Manual scale bar calibration"""
    require_image_edit_permission(db, user, image_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ingest_service.manual_calibrate_scale(
        db, image_id,
        payload.scale_bar_pixel_length,
        payload.scale_bar_real_length,
        payload.scale_bar_unit,
        user_id,
        base_image_width=payload.base_image_width,
    )
    return {"code": 0, "data": data}


@router.post("/scale/{image_id}/auto")
def auto_scale(image_id: str, force: bool = Query(False),
               db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """Auto-detect the scale bar pixel length and try OCR reading for calibration; with force=1, override an existing manual two-point/manual pixel length"""
    require_image_edit_permission(db, user, image_id)
    data = ingest_service.auto_detect_scale(image_id, force=force)
    return {"code": 0, "data": data}


@router.post("/decode/{image_id}")
def decode_raw(image_id: str, db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """Manually trigger decoding of an EM raw format into a PNG preview"""
    require_image_edit_permission(db, user, image_id)
    from utils.em_raw_decoder import decode_em_raw_for_image
    return {"code": 0, "data": decode_em_raw_for_image(image_id)}


@router.get("/raw/decode/status")
def raw_decode_status(user=Depends(current_user)) -> dict:
    """EM raw decoding capability and sample end-to-end guide"""
    from utils.em_raw_decoder import get_raw_decode_status
    return {"code": 0, "data": get_raw_decode_status()}


@router.post("/qc/report")
def qc_report(image_ids: List[str], db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Batch QC report"""
    research_group_service.ensure_user_can_access_images(db, user, image_ids)
    return {"code": 0, "data": ingest_service.get_qc_report(db, image_ids)}


@router.post("/qc/report/export")
def qc_report_export(image_ids: List[str], db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Export the batch QC report CSV"""
    research_group_service.ensure_user_can_access_images(db, user, image_ids)
    rel = ingest_service.export_qc_report_csv(db, image_ids)
    return {
        "code": 0,
        "data": {"file_path": rel, "url": to_media_url(rel)},
    }


# ============ pHash duplicate detection + IQA endpoints ============

@router.get("/duplicates/{image_id}")
def duplicates(image_id: str, threshold: int = 6,
               db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """Query duplicate images similar to the given image by pHash"""
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    return {"code": 0, "data": ingest_service.find_duplicates(
        db, image_id, threshold=threshold)}


class BatchPostProgressIn(BaseModel):
    image_ids: List[str]
    celery_task_id: Optional[str] = None


@router.post("/batch-progress")
def batch_post_progress(payload: BatchPostProgressIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Query post-processing progress of a batch upload (thumbnails and previews)"""
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids or [])
    data = ingest_service.get_batch_post_progress(db, payload.image_ids or [])
    celery_percent = None
    celery_state = None
    if payload.celery_task_id:
        try:
            from celery.result import AsyncResult
            ar = AsyncResult(payload.celery_task_id)
            celery_state = ar.state
            if ar.state == "PROGRESS" and isinstance(ar.info, dict):
                celery_percent = ar.info.get("progress")
            elif ar.state == "SUCCESS":
                celery_percent = 100
        except Exception:
            pass
    if celery_percent is not None:
        data["celery_percent"] = celery_percent
        data["celery_state"] = celery_state
        blend = int((data["percent"] + celery_percent) / 2)
        data["overall_percent"] = min(100, blend)
    else:
        data["overall_percent"] = data["percent"]
    data["all_ready"] = data["all_ready"] and (
        celery_state in (None, "SUCCESS") or celery_percent == 100)
    return {"code": 0, "data": data}


class IqaIn(BaseModel):
    model_id: Optional[str] = "iqa-baseline-v1"


@router.post("/iqa/{image_id}")
def iqa(image_id: str, payload: IqaIn = IqaIn(),
        db: Session = Depends(get_db),
        user=Depends(current_user)) -> dict:
    """Trigger image IQA scoring (currently falls back to empirical weighting; the endpoint is stabilized before the model goes live)"""
    require_image_edit_permission(db, user, image_id)
    return {"code": 0, "data": ingest_service.run_iqa(
        db, image_id, payload.model_id or "iqa-baseline-v1")}


@router.get("/history")
def upload_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    scope: str = Query("all", description="all=all mine=mine only"),
    creator_id: Optional[str] = Query(None, description="Filter by uploader user_id"),
    keyword: Optional[str] = Query(None, description="Keyword: batch/uploader/species/organ, etc."),
    label_status: Optional[str] = Query(None, description="Annotation status none/partial/full"),
    source_mode: Optional[str] = Query(None, description="Source files/zip/mixed"),
    microscope: Optional[str] = Query(None, description="Filter by microscope code"),
    sort_by: str = Query("created_at", description="Sort field created_at/image_count/uploader/label_status"),
    sort_order: str = Query("desc", description="asc or desc"),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Upload batch history list"""
    uid = user.get("user_id") if isinstance(user, dict) else None
    scope_effective = scope
    if not research_group_service.is_platform_operator(user):
        scope_effective = "mine"
    data = ingest_service.list_upload_history(
        db,
        page=page,
        page_size=page_size,
        creator_id=creator_id,
        scope=scope_effective,
        current_user_id=uid,
        keyword=keyword,
        label_status=label_status,
        source_mode=source_mode,
        microscope=microscope,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    return {"code": 0, "data": data}


@router.get("/history/{batch_id}")
def upload_history_detail(
    batch_id: str,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Details of a single upload batch"""
    research_group_service.ensure_user_can_access_upload_batch(db, user, batch_id)
    data = ingest_service.get_upload_history_detail(db, batch_id)
    return {"code": 0, "data": data}


class UploadHistoryDeleteIn(BaseModel):
    batch_ids: List[str]


@router.post("/history/delete")
def delete_upload_history(
    payload: UploadHistoryDeleteIn,
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Delete an upload history record (only removes the summary record, images are kept)"""
    operator = user.get("user_id") if isinstance(user, dict) else "unknown"
    is_admin = research_group_service.is_admin(user)
    data = ingest_service.delete_upload_history_records(
        db,
        batch_ids=payload.batch_ids or [],
        operator_id=operator,
        is_admin=is_admin,
    )
    return {"code": 0, "data": data}


@router.post("/labels/import")
def import_labels_after_upload(
    file: UploadFile = File(...),
    image_map_json: str = Form(...),
    task_id: Optional[str] = Form(None),
    task_name: Optional[str] = Form("Upload batch annotations"),
    target_codes: Optional[str] = Form(""),
    upload_batch_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Import LabelMe JSON / ZIP after upload, mapped to image_id by file name"""
    require_permission(user, db, "annotation")
    import json

    try:
        filename_map = json.loads(image_map_json or "{}")
    except json.JSONDecodeError as exc:
        raise BizError(ERR_PARAM_INVALID, f"image_map_json is invalid: {exc}", http_status=400)
    if not isinstance(filename_map, dict):
        raise BizError(ERR_PARAM_INVALID, "image_map_json must be an object", http_status=400)
    research_group_service.ensure_user_can_access_images(
        db, user, list(filename_map.values()))
    content = file.file.read()
    creator = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ingest_service.import_labels_after_upload(
        db,
        label_filename=file.filename or "labels.json",
        label_content=content,
        filename_map={str(k).lower(): str(v) for k, v in filename_map.items()},
        task_id=(task_id or "").strip() or None,
        task_name=task_name or "Upload batch annotations",
        target_codes=target_codes or "",
        creator_id=creator,
        upload_batch_id=(upload_batch_id or "").strip() or None,
    )
    return {"code": 0, "data": data}


@router.post("/labels/import-for-batch")
def import_labels_for_batch(
    file: UploadFile = File(...),
    batch_ids_json: str = Form(...),
    task_id: Optional[str] = Form(None),
    task_name: Optional[str] = Form("Upload batch annotations"),
    target_codes: Optional[str] = Form(""),
    db: Session = Depends(get_db),
    user=Depends(current_user),
) -> dict:
    """Import LabelMe JSON / ZIP separately for historical upload batches (no need to re-upload images)"""
    require_permission(user, db, "annotation")
    import json

    try:
        batch_ids = json.loads(batch_ids_json or "[]")
    except json.JSONDecodeError as exc:
        raise BizError(ERR_PARAM_INVALID, f"batch_ids_json is invalid: {exc}", http_status=400)
    if not isinstance(batch_ids, list):
        raise BizError(ERR_PARAM_INVALID, "batch_ids_json must be an array", http_status=400)
    for bid in batch_ids:
        if bid:
            research_group_service.ensure_user_can_access_upload_batch(db, user, str(bid))
    content = file.file.read()
    creator = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ingest_service.import_labels_for_batches(
        db,
        batch_ids=[str(b) for b in batch_ids if b],
        label_filename=file.filename or "labels.json",
        label_content=content,
        task_id=(task_id or "").strip() or None,
        task_name=task_name or "Upload batch annotations",
        target_codes=target_codes or "",
        creator_id=creator,
    )
    return {"code": 0, "data": data}
