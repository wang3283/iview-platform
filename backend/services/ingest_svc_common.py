"""ingest_svc_common — split from ingest_service (behavior unchanged)"""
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
from utils.scale_util import build_scale
from utils.scale_ocr import ocr_scale_label_from_path
from utils.sample_tags import build_sample_tags_from_metadata
try:
    import imagehash  # type: ignore
    _HAS_IMAGEHASH = True
except Exception:  # pragma: no cover
    _HAS_IMAGEHASH = False
import config

logger = get_logger("ingest_service")

def _is_stack_microscope_safe(microscope_code) -> bool:
    """Whether the device is a slice-stack device (SBFSEM / Micro-CT); degrades safely if import fails"""
    try:
        from services import sbfsem_service
        return sbfsem_service.is_stack_microscope(microscope_code)
    except Exception:
        return False

def compute_phash(abs_path: str) -> Optional[str]:
    """Compute the image pHash (64-bit hexadecimal string).

    Args:
        abs_path: absolute image path
    Returns:
        16-character hexadecimal string, None on failure
    """
    if not _HAS_IMAGEHASH:
        return None
    try:
        with PilImage.open(abs_path) as im:
            return str(imagehash.phash(im))
    except Exception as exc:
        logger.warning("phash computation failed %s: %s", abs_path, exc)
        return None

def _hamming_distance(a: str, b: str) -> int:
    """Hamming distance between hexadecimal pHash strings.

    Args:
        a, b: hexadecimal strings of equal length
    Returns:
        Hamming distance (bit difference)
    """
    if not a or not b or len(a) != len(b):
        return 64
    try:
        ai = int(a, 16)
        bi = int(b, 16)
    except ValueError:
        return 64
    return bin(ai ^ bi).count("1")

def find_duplicate_image(db: Session, image_id: str,
                         phash: str, threshold: int = 6) -> Optional[str]:
    """Find images in image_quality with a pHash close to the given one (excluding itself).

    Args:
        db: Session
        image_id: current image ID (to exclude itself)
        phash: pHash of the current image
        threshold: Hamming distance threshold (default <= 6 counts as duplicate)
    Returns:
        matching image_id or None
    """
    if not phash:
        return None
    others = (db.query(ImageQuality.image_id, ImageQuality.phash)
              .filter(ImageQuality.phash.isnot(None),
                      ImageQuality.image_id != image_id)
              .all())
    best: Optional[tuple] = None
    for other_id, other_hash in others:
        dist = _hamming_distance(phash, other_hash)
        if dist <= threshold and (best is None or dist < best[1]):
            best = (other_id, dist)
    return best[0] if best else None

def validate_upload_metadata(metadata: Dict[str, Any]) -> None:
    """Validate required upload metadata (species, organ, microscope)"""
    required = (
        ("sample_type_code", "species"),
        ("organ", "organ"),
        ("microscope_code", "microscope"),
    )
    for key, label in required:
        val = metadata.get(key)
        if val is None or not str(val).strip():
            raise BizError(ERR_PARAM_INVALID, f"Please enter {label}")

DEFAULT_UPLOAD_RESEARCH_GROUP_NAME = "EM Platform"

def resolve_platform_research_group_id(db: Session) -> Optional[str]:
    """Resolve the group_id of the default research group 'EM Platform'"""
    from models.mysql.research_group import ResearchGroup

    row = db.query(ResearchGroup).filter(
        ResearchGroup.group_name == DEFAULT_UPLOAD_RESEARCH_GROUP_NAME
    ).first()
    if row:
        return row.group_id
    row = db.query(ResearchGroup).filter(
        ResearchGroup.group_name.like(f"%{DEFAULT_UPLOAD_RESEARCH_GROUP_NAME}%")
    ).first()
    return row.group_id if row else None

