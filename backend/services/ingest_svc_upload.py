"""ingest_svc_upload — split from ingest_service (behavior unchanged)"""
import csv
import io
import json
import os
import re
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional
import unicodedata
import cv2
import numpy as np
from PIL import Image as PilImage
from sqlalchemy.orm import Session
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from services.image_service import get_inference_image_abs
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_IMAGE_FORMAT, ERR_IMAGE_NOT_FOUND, ERR_IMAGE_TOO_LARGE, ERR_PARAM_INVALID
from utils.json_util import json_safe
from utils.image_io import (
    absolute_media_path,
    ensure_dir,
    gen_image_id,
    imread_bgr,
    imread_gray,
    make_thumbnail,
    normalize_raster_to_png,
    probe_image,
    save_uploaded,
    sync_media_to_minio,
    normalize_media_rel_path,
)
from utils.log_util import get_logger
from utils.scale_util import normalize_length_unit
from utils.scale_util import build_scale
from utils.scale_ocr import ocr_scale_label_from_path
from utils.sample_tags import build_sample_tags_from_metadata
try:
    import imagehash  # type: ignore
    _HAS_IMAGEHASH = True
except Exception:  # pragma: no cover
    _HAS_IMAGEHASH = False
import config

from services.ingest_svc_common import _is_stack_microscope_safe, compute_phash, find_duplicate_image, logger, validate_upload_metadata

def register_uploaded_image(db: Session, *,
                            filename: str,
                            content: bytes,
                            metadata: Dict[str, Any],
                            upload_user: str,
                            upload_batch_id: Optional[str] = None,
                            enforce_size_limit: bool = True) -> str:
    """Save one uploaded image to the database

    Args:
        db: Session
        filename: original file name
        content: file bytes
        metadata: metadata (microscope/sample/species/project, etc.)
        upload_user: user_id of the uploader

    Returns:
        image_id
    """
    ext = os.path.splitext(filename)[1].lower()
    is_em_raw = ext in getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", ())
    if ext not in config.ALLOWED_IMAGE_EXTENSIONS and not is_em_raw:
        raise BizError(ERR_IMAGE_FORMAT, f"Unsupported file type {ext}")
    if enforce_size_limit and len(content) > config.UPLOAD_MAX_SIZE:
        raise BizError(ERR_IMAGE_TOO_LARGE, "File exceeds the size limit")

    validate_upload_metadata(metadata)

    image_id = gen_image_id()
    rel_path, abs_path = save_uploaded(image_id, ext, content)
    # Raw EM formats (dm3/dm4/mrc) are converted to a png copy via hyperspy / mrcfile;
    # until then only the original file is stored and probe is skipped (to avoid PIL errors)
    info = None if is_em_raw else probe_image(abs_path)

    rg_id = (metadata.get("research_group_id") or "").strip() or None
    project_id = (metadata.get("project_id") or "").strip() or None
    if project_id:
        from models.mysql.project import Project
        proj = db.query(Project).filter(Project.project_id == project_id).first()
        if proj and proj.research_group_id:
            rg_id = proj.research_group_id

    img = Image(
        image_id=image_id,
        image_name=filename,
        file_path=rel_path,
        width=info.width if info else None,
        height=info.height if info else None,
        file_md5=info.md5 if info else None,
        microscope_code=metadata.get("microscope_code"),
        sample_type_code=metadata.get("sample_type_code"),
        species=metadata.get("species"),
        tissue=metadata.get("tissue"),
        cell_level=metadata.get("cell_level"),
        organ=metadata.get("organ"),
        treatment=metadata.get("treatment"),
        replicate_id=(str(metadata.get("replicate_id") or "").strip() or None),
        magnification=metadata.get("magnification"),
        target_codes=metadata.get("target_codes"),
        tags=build_sample_tags_from_metadata(metadata),
        project_id=project_id,
        research_group_id=rg_id,
        operator=metadata.get("operator"),
        instrument_model=metadata.get("instrument_model"),
        stain_method=metadata.get("stain_method"),
        fixation_method=metadata.get("fixation_method"),
        remark=metadata.get("remark"),
        upload_user=upload_user,
        upload_batch_id=upload_batch_id,
        status="unorganized",
        is_shared=bool(metadata.get("is_shared", False)),
        is_teaching=bool(metadata.get("is_teaching", False)),
    )
    db.add(img)

    # Register the original version
    db.add(ImageVersion(
        version_id=f"VER-{uuid.uuid4().hex[:8]}",
        image_id=image_id,
        version_type="original",
        file_path=rel_path,
        file_size=len(content),
    ))
    # Mark the scale bar reading at upload time (e.g. 10 μm); calibration is completed in one step once the pixel length is detected automatically
    label = metadata.get("scale_label_um")
    if label is not None and str(label).strip() != "":
        try:
            val = float(label)
            if val > 0:
                db.add(ImageScale(
                    image_id=image_id,
                    scale_bar_real_length=val,
                    scale_bar_unit=normalize_length_unit(
                        metadata.get("scale_label_unit") or "μm") or "μm",
                    calibration_method="preset",
                    reading_source="preset",
                    calibration_user=upload_user,
                ))
        except (TypeError, ValueError):
            pass
    db.commit()
    return image_id

def post_upload_for_image(image_id: str, options: Dict[str, Any]) -> Dict[str, Any]:
    """Post-upload processing: generate thumbnail + optional QC + optional scale bar recognition

    Args:
        image_id: image ID
        options: configuration

    Returns:
        {thumbnail, quality_status, scale_detected}
    """
    from services.ingest_svc_scale import auto_detect_scale
    decode_info: Optional[Dict[str, Any]] = None
    thumb_rel = ""
    db = SessionLocal()
    try:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist")
        abs_src = absolute_media_path(img.file_path)
        abs_work = abs_src
        ext = os.path.splitext(img.file_path)[1].lower()
        upload_meta = options.get("upload_metadata") or {}
        sbfsem_setup = None
        stack_error = None
        try:
            from services import sbfsem_service
            # Slice stack devices (SBFSEM / Micro-CT) use the same stack registration flow
            if sbfsem_service.is_stack_microscope(
                upload_meta.get("microscope_code") or getattr(img, "microscope_code", None)
            ):
                sbfsem_setup = sbfsem_service.setup_sbfsem_after_upload(
                    db, img, abs_src, upload_meta)
                if sbfsem_setup:
                    db.commit()
        except Exception as exc:
            stack_error = getattr(exc, "message", None) or str(exc)
            logger.warning("Slice stack registration failed %s: %s", image_id, exc)

        if ext in getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", ()):
            from utils.em_raw_decoder import decode_em_raw_to_png
            decode_info = decode_em_raw_to_png(abs_src, image_id)
            if decode_info.get("decoded") and decode_info.get("normalized_path"):
                norm_rel = decode_info["normalized_path"]
                abs_work = absolute_media_path(norm_rel)
                img.width = decode_info.get("width")
                img.height = decode_info.get("height")
                db.add(ImageVersion(
                    version_id=f"VER-{uuid.uuid4().hex[:8]}",
                    image_id=image_id,
                    version_type="normalized",
                    file_path=norm_rel,
                ))
                db.commit()
        norm_exts = getattr(config, "INGEST_NORMALIZE_EXTENSIONS", (".bmp", ".jpg", ".jpeg"))
        if sbfsem_setup or _is_stack_microscope_safe(
            upload_meta.get("microscope_code") or getattr(img, "microscope_code", "") or ""
        ):
            from core.sbfsem.preview import build_sbfsem_preview_png
            norm_info = build_sbfsem_preview_png(image_id, abs_src)
            if norm_info and norm_info.get("normalized_path"):
                decode_info = norm_info
                norm_rel = norm_info["normalized_path"]
                abs_work = absolute_media_path(norm_rel)
                img.width = norm_info.get("width") or img.width
                img.height = norm_info.get("height") or img.height
                db.add(ImageVersion(
                    version_id=f"VER-{uuid.uuid4().hex[:8]}",
                    image_id=image_id,
                    version_type="normalized",
                    file_path=norm_rel,
                    processing_method="sbfsem_stretch",
                ))
                db.commit()
        elif ext in norm_exts and getattr(config, "INGEST_NORMALIZE_RASTER", True):
            norm_info = normalize_raster_to_png(image_id, abs_src, norm_exts)
            if norm_info and norm_info.get("normalized_path"):
                decode_info = norm_info
                norm_rel = norm_info["normalized_path"]
                abs_work = absolute_media_path(norm_rel)
                img.width = norm_info.get("width") or img.width
                img.height = norm_info.get("height") or img.height
                db.add(ImageVersion(
                    version_id=f"VER-{uuid.uuid4().hex[:8]}",
                    image_id=image_id,
                    version_type="normalized",
                    file_path=norm_rel,
                ))
                db.commit()

        thumb_rel = make_thumbnail(image_id, abs_work)
        img.thumbnail_path = thumb_rel
        db.add(ImageVersion(
            version_id=f"VER-{uuid.uuid4().hex[:8]}",
            image_id=image_id,
            version_type="thumbnail",
            file_path=thumb_rel,
        ))
        if img.width is None or img.height is None:
            info = probe_image(abs_work)
            if info:
                img.width = info.width
                img.height = info.height
        db.commit()

        # SBFSEM: single-slice L1 preview cache (speeds up layer switching in the workspace; the image library still uses static thumbnails)
        if sbfsem_setup and sbfsem_setup.get("stack_id") is not None:
            try:
                from services.sbfsem_preview_service import schedule_slice_preview_cache

                slice_idx = sbfsem_setup.get("slice_index")
                if slice_idx is None:
                    slice_idx = getattr(img, "slice_index", 0)
                schedule_slice_preview_cache(
                    str(sbfsem_setup["stack_id"]),
                    int(slice_idx or 0),
                )
            except Exception as exc:
                logger.warning("SBFSEM single-slice preview cache queueing failed %s: %s", image_id, exc)
    finally:
        db.close()

    auto_qc = options.get("auto_qc", getattr(config, "INGEST_AUTO_QC", False))
    quality_status = "skipped"
    if auto_qc:
        quality_status = quality_check_image(image_id)
    else:
        _sync_image_status_after_upload(image_id)

    auto_scale = options.get("auto_scale", getattr(config, "INGEST_AUTO_SCALE", True))
    scale_result = auto_detect_scale(image_id) if auto_scale else {
        "pixel_detected": False,
        "ocr_applied": False,
        "is_calibrated": False,
    }
    return {
        "thumbnail": thumb_rel,
        "quality_status": quality_status,
        "scale_detected": scale_result.get("pixel_detected", False),
        "scale_calibrated": scale_result.get("is_calibrated", False),
        "scale_ocr": scale_result,
        "raw_decoded": bool(decode_info and decode_info.get("decoded")),
        "normalized_path": (decode_info or {}).get("normalized_path"),
        "stack_error": stack_error,
    }

def _sync_image_status_after_upload(image_id: str) -> None:
    """After upload, sync the status by whether structure annotations exist (none -> archived, some -> annotated)"""
    from services.image_service import sync_image_status_from_annotation

    db = SessionLocal()
    try:
        sync_image_status_from_annotation(db, image_id, commit=True)
    finally:
        db.close()

def quality_check_image(image_id: str) -> str:
    """Run quality control on a single image

    Args:
        image_id: image ID

    Returns:
        quality_status: pass/need_check/not_recommended
    """
    db = SessionLocal()
    try:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist")
        abs_path = get_inference_image_abs(db, image_id)
        bgr = imread_bgr(abs_path)
        if bgr is None:
            status_label = "not_recommended"
            metrics = {"error": "cannot_read"}
        else:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            contrast = float(gray.std())
            brightness = float(gray.mean())
            noise = float(cv2.fastNlMeansDenoising(gray, None, 3, 7, 21).std() - contrast)
            metrics = {
                "sharpness_score": min(1.0, laplacian_var / 500.0),
                "contrast_score": min(1.0, contrast / 80.0),
                "brightness_score": 1.0 - abs(brightness - 127) / 127,
                "noise_score": max(0.0, 1.0 - abs(noise) / 20.0),
                "laplacian_var": laplacian_var,
            }
            score = (metrics["sharpness_score"] * 0.5
                     + metrics["contrast_score"] * 0.25
                     + metrics["brightness_score"] * 0.15
                     + metrics["noise_score"] * 0.10)
            if score >= 0.7:
                status_label = "pass"
            elif score >= 0.45:
                status_label = "need_check"
            else:
                status_label = "not_recommended"

        has_scale = _has_scale_bar(abs_path) if bgr is not None else False
        metadata_complete = all([
            img.microscope_code, img.sample_type_code, img.species, img.tissue
        ])

        record = db.query(ImageQuality).filter(ImageQuality.image_id == image_id).first()
        if not record:
            record = ImageQuality(image_id=image_id)
            db.add(record)
        record.sharpness_score = metrics.get("sharpness_score")
        record.contrast_score = metrics.get("contrast_score")
        record.brightness_score = metrics.get("brightness_score")
        record.noise_score = metrics.get("noise_score")
        record.has_scale_bar = has_scale
        record.scale_bar_detected = has_scale
        record.metadata_complete = metadata_complete
        record.quality_status = status_label
        record.metrics_json = metrics
        # pHash + duplicate detection
        phash = compute_phash(abs_path) if bgr is not None else None
        record.phash = phash
        if phash:
            dup_of = find_duplicate_image(db, image_id, phash)
            if dup_of:
                record.duplicate_check = True
                record.duplicate_of = dup_of
                logger.info("Duplicate image detected %s ↔ %s", image_id, dup_of)

        # QC metrics are written to image_quality; the workflow status is synced only by whether annotations exist
        from services.image_service import sync_image_status_from_annotation
        sync_image_status_from_annotation(db, image_id, commit=False)
        db.commit()
        return status_label
    finally:
        db.close()

def _has_scale_bar(abs_path: str) -> bool:
    """Roughly judge whether a scale bar exists at the bottom of the image

    Args:
        abs_path: absolute image path

    Returns:
        whether a scale bar was detected
    """
    img = imread_gray(abs_path)
    if img is None:
        return False
    h, w = img.shape
    # Take the bottom 1/4 region
    bottom = img[int(h * 0.75):, :]
    _, thr = cv2.threshold(bottom, 220, 255, cv2.THRESH_BINARY)
    horiz = cv2.morphologyEx(thr, cv2.MORPH_OPEN,
                             cv2.getStructuringElement(cv2.MORPH_RECT, (40, 1)))
    contours, _ = cv2.findContours(horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return any(cv2.boundingRect(c)[2] > w * 0.05 for c in contours)

