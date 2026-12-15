from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_UNAUTHORIZED
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session
from utils.image_io import absolute_media_path, make_thumbnail, normalize_raster_to_png, to_media_url
import config
import os
import uuid

from services.img_svc_common import (
    _ext_of,
    _find_version_path,
    _is_browser_safe_path,
    _is_sbfsem_image,
    _sbfsem_normalized_ok,
    logger,
)

def resolve_display_media(item: Image,
                        versions: Optional[List[ImageVersion]] = None
                        ) -> Tuple[Optional[str], str]:
    """Choose the media URL suitable for front-end <img> display

    Priority: normalized PNG > original (browser-displayable) > thumbnail PNG

    Returns:
        (display_url, source)  source is normalized / original / thumbnail / none
    """
    versions = versions or []
    norm_path = _find_version_path(versions, "normalized")
    if norm_path:
        return to_media_url(norm_path), "normalized"
    if item.file_path and _is_browser_safe_path(item.file_path):
        return to_media_url(item.file_path), "original"
    if item.thumbnail_path:
        return to_media_url(item.thumbnail_path), "thumbnail"
    return None, "none"


def ensure_normalized_preview(db: Session, image_id: str,
                            item: Optional[Image] = None,
                            versions: Optional[List[ImageVersion]] = None
                            ) -> Optional[str]:
    """If normalized is missing and the original is not a browser-safe format, generate a PNG preview copy

    Args:
        db: Session
        image_id: image ID
        item: an already queried Image (optional)
        versions: an already queried version list (optional)

    Returns:
        normalized relative path, or None
    """
    item = item or db.query(Image).filter(Image.image_id == image_id).first()
    if not item or not item.file_path:
        return None
    versions = versions if versions is not None else (
        db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()
    )
    if _find_version_path(versions, "normalized") and not (
        _is_sbfsem_image(item) and not _sbfsem_normalized_ok(versions)
    ):
        return _find_version_path(versions, "normalized")

    ext = _ext_of(item.file_path)
    abs_src = absolute_media_path(item.file_path)
    norm_info = None
    proc_method = "auto_preview"

    if _is_sbfsem_image(item):
        from core.sbfsem.preview import build_sbfsem_preview_png
        norm_info = build_sbfsem_preview_png(image_id, abs_src)
        proc_method = "sbfsem_stretch"
    elif ext in getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", ()):
        from utils.em_raw_decoder import decode_em_raw_to_png
        decode_info = decode_em_raw_to_png(abs_src, image_id)
        if decode_info.get("decoded") and decode_info.get("normalized_path"):
            norm_info = decode_info
            proc_method = "em_raw_decode"
    elif ext in getattr(config, "INGEST_NORMALIZE_EXTENSIONS", ()):
        norm_info = normalize_raster_to_png(image_id, abs_src)

    if not norm_info or not norm_info.get("normalized_path"):
        return None

    norm_rel = norm_info["normalized_path"]
    if norm_info.get("width"):
        item.width = norm_info["width"]
    if norm_info.get("height"):
        item.height = norm_info["height"]
    # Replace the old normalized record when SBFSEM is re-stretched
    if _is_sbfsem_image(item) and _find_version_path(versions, "normalized"):
        for row in versions:
            if row.version_type == "normalized":
                row.file_path = norm_rel
                row.processing_method = proc_method
                db.commit()
                refresh_thumbnail_for_image(db, image_id, item=item)
                logger.info("Updated SBFSEM normalized preview image_id=%s", image_id)
                return norm_rel
    db.add(ImageVersion(
        version_id=f"VER-{uuid.uuid4().hex[:8]}",
        image_id=image_id,
        version_type="normalized",
        file_path=norm_rel,
        processing_method=proc_method,
    ))
    db.commit()
    logger.info("Generated normalized preview image_id=%s path=%s", image_id, norm_rel)
    # Refresh the thumbnail after the preview source changes, to avoid still showing the old LM composite
    refresh_thumbnail_for_image(db, image_id, item=item)
    return norm_rel


def refresh_thumbnail_for_image(db: Session, image_id: str,
                                item: Optional[Image] = None) -> Optional[str]:
    """Regenerate the thumbnail from normalized or the original and write it back to the database

    Args:
        db: Session
        image_id: image ID
        item: an already queried Image (optional)

    Returns:
        thumbnail relative path; None if the source file is missing
    """
    item = item or db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)

    versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()
    norm_path = _find_version_path(versions, "normalized")
    src_rel = norm_path or item.file_path
    if not src_rel:
        return None

    abs_src = absolute_media_path(src_rel)
    if not os.path.isfile(abs_src):
        logger.warning(
            "Thumbnail source file does not exist image_id=%s path=%s", image_id, abs_src,
        )
        return None

    thumb_rel = make_thumbnail(image_id, abs_src)
    item.thumbnail_path = thumb_rel

    thumb_ver = (
        db.query(ImageVersion)
        .filter(
            ImageVersion.image_id == image_id,
            ImageVersion.version_type == "thumbnail",
        )
        .first()
    )
    if thumb_ver:
        thumb_ver.file_path = thumb_rel
        thumb_ver.processing_method = "refresh_thumbnail"
    else:
        db.add(ImageVersion(
            version_id=f"VER-{uuid.uuid4().hex[:8]}",
            image_id=image_id,
            version_type="thumbnail",
            file_path=thumb_rel,
            processing_method="refresh_thumbnail",
        ))
    db.commit()
    logger.info(
        "Refreshed thumbnail image_id=%s path=%s src=%s", image_id, thumb_rel, src_rel,
    )
    return thumb_rel


def get_inference_image_abs(db: Session, image_id: str) -> str:
    """Image path used for inference/scale bar/OCR: normalized PNG preferred, otherwise raw

    Args:
        db: Session
        image_id: image ID

    Returns:
        absolute path
    """
    norm = (
        db.query(ImageVersion)
        .filter(
            ImageVersion.image_id == image_id,
            ImageVersion.version_type == "normalized",
        )
        .order_by(ImageVersion.version_id.desc())
        .first()
    )
    if norm and norm.file_path:
        return absolute_media_path(norm.file_path)
    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist")
    return absolute_media_path(img.file_path)
