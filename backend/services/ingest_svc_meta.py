"""ingest_svc_meta — split from ingest_service (behavior unchanged)"""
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

from services.ingest_svc_common import logger

METADATA_CSV_FIELDS = (
    "filename",
    "project_id",
    "microscope_code",
    "sample_type_code",
    "target_codes",
    "species",
    "tissue",
    "treatment",
    "replicate_id",
    "magnification",
    "scale_label_um",
    "operator",
    "instrument_model",
    "remark",
)

def build_metadata_template_csv() -> str:
    """Generate the batch metadata CSV template (header and an example row)"""
    import io
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(METADATA_CSV_FIELDS)
    writer.writerow([
        "metl-18-leaf-7807.bmp", "", "TEM", "PLANT_LEAF", "chloroplast",
        "soybean", "leaf", "test sample", "R1", "", "", "upload_test_images", "",
        "test images/TEM soybean leaf",
    ])
    return buf.getvalue()

def _normalize_csv_row(row: Dict[str, str]) -> Dict[str, Any]:
    """Convert a CSV row into metadata fields usable by register_uploaded_image"""
    out: Dict[str, Any] = {}
    for key in METADATA_CSV_FIELDS:
        if key == "filename":
            continue
        val = (row.get(key) or "").strip()
        if not val:
            continue
        if key in ("magnification", "scale_label_um"):
            try:
                out[key] = float(val)
            except ValueError:
                out[key] = val
        else:
            out[key] = val
    return out

def parse_metadata_csv(text: str) -> Dict[str, Dict[str, Any]]:
    """Parse the batch metadata CSV and build a mapping by filename

    Args:
        text: CSV text (UTF-8 BOM supported)

    Returns:
        dict mapping lowercase file name to metadata dict
    """
    if not text or not text.strip():
        return {}
    import io
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        raise BizError(ERR_IMAGE_FORMAT, "CSV is missing the header row", http_status=400)
    missing = [c for c in ("filename",) if c not in reader.fieldnames]
    if missing:
        raise BizError(ERR_IMAGE_FORMAT, f"CSV is missing required columns: {','.join(missing)}", http_status=400)
    mapping: Dict[str, Dict[str, Any]] = {}
    for idx, row in enumerate(reader, start=2):
        fname = (row.get("filename") or "").strip()
        if not fname or fname.startswith("#"):
            continue
        base = os.path.basename(fname)
        key = base.lower()
        if key in mapping:
            logger.warning("CSV row %d: duplicate file name: %s", idx, base)
        mapping[key] = _normalize_csv_row(row)
    return mapping

def resolve_upload_metadata(filename: str,
                            default_meta: Dict[str, Any],
                            csv_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Merge default metadata with a CSV row (the CSV overrides fields of the same name)"""
    base = os.path.basename(filename or "").lower()
    row_meta = csv_map.get(base, {})
    merged = {**default_meta, **row_meta}
    return merged

ZIP_UPLOAD_MAX_FILES = 500

ZIP_UPLOAD_MAX_UNCOMPRESSED = 500 * 1024 * 1024

def _upload_image_ext_ok(filename: str) -> bool:
    """Whether the extension is an allowed image upload extension"""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in config.ALLOWED_IMAGE_EXTENSIONS:
        return True
    return ext in getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", ())

def _label_match_keys(raw: str) -> List[str]:
    """Generate multiple (lowercase) match keys for a LabelMe imagePath / file name"""
    if not raw:
        return []
    text = unicodedata.normalize("NFC", str(raw).strip()).replace("\\", "/")
    keys: List[str] = []

    def push(part: str) -> None:
        if not part:
            return
        lower = part.lower()
        if lower and lower not in keys:
            keys.append(lower)
        stem, _ext = os.path.splitext(part)
        stem_lower = stem.lower()
        if stem_lower and stem_lower not in keys:
            keys.append(stem_lower)
        for variant in {stem_lower.replace("-", "_"), stem_lower.replace("_", "-")}:
            if variant and variant not in keys:
                keys.append(variant)

    for part in (text, os.path.basename(text)):
        push(part)
    return keys

def expand_zip_upload(
    zip_filename: str,
    content: bytes,
    *,
    enforce_limits: bool = True,
) -> tuple:
    """Extract a ZIP, separating images from embedded LabelMe JSON

    Args:
        zip_filename: uploaded ZIP file name
        content: ZIP bytes

    Returns:
        (images, label_entries)
        images: [(basename, bytes), ...]
        label_entries: [{image_id, shapes}, ...] LabelMe entries to remap
    """
    from services import xanylabeling_service

    images: List[tuple] = []
    labels: List[Dict[str, Any]] = []
    total_uncompressed = 0
    file_count = 0
    try:
        zf = zipfile.ZipFile(io.BytesIO(content), "r")
    except zipfile.BadZipFile as exc:
        raise BizError(ERR_IMAGE_FORMAT, f"Invalid ZIP file: {zip_filename}") from exc

    with zf:
        for name in zf.namelist():
            if name.endswith("/"):
                continue
            info = zf.getinfo(name)
            file_count += 1
            total_uncompressed += int(info.file_size or 0)
            if enforce_limits and file_count > ZIP_UPLOAD_MAX_FILES:
                raise BizError(
                    ERR_IMAGE_TOO_LARGE,
                    f"ZIP contains more than {ZIP_UPLOAD_MAX_FILES} files",
                )
            if enforce_limits and total_uncompressed > ZIP_UPLOAD_MAX_UNCOMPRESSED:
                raise BizError(ERR_IMAGE_TOO_LARGE, "ZIP is too large after extraction")

            base = os.path.basename(name)
            with zf.open(name) as fp:
                data = fp.read()
            lower_name = name.lower()
            if _upload_image_ext_ok(base):
                images.append((base, data))
            elif xanylabeling_service._is_label_upload_name(name):
                try:
                    parsed = xanylabeling_service.parse_label_files_from_upload(
                        name, data)
                    labels.extend(parsed)
                except Exception as exc:
                    logger.warning("Skipping annotation in ZIP %s: %s", name, exc)
    return images, labels

def expand_upload_payload(
    files: List[tuple],
    *,
    enforce_limits: bool = True,
) -> tuple:
    """Expand the upload list: a single image or a ZIP (may contain images/ + labels/)

    Args:
        files: [(filename, content_bytes), ...]

    Returns:
        (image_files, inline_label_entries)
    """
    image_files: List[tuple] = []
    inline_labels: List[Dict[str, Any]] = []
    for filename, content in files or []:
        name = filename or "upload"
        lower = name.lower()
        if lower.endswith(".zip"):
            imgs, labs = expand_zip_upload(
                name,
                content,
                enforce_limits=enforce_limits,
            )
            if not imgs and not labs:
                raise BizError(
                    ERR_IMAGE_FORMAT,
                    f"No supported image or LabelMe JSON found in ZIP: {name}",
                )
            image_files.extend(imgs)
            inline_labels.extend(labs)
        else:
            image_files.append((name, content))
    return image_files, inline_labels

def build_upload_filename_map(pairs: List[tuple]) -> Dict[str, str]:
    """Build a 'file name -> image_id' lookup table from this upload result

    Args:
        pairs: [(original file name, image_id), ...]
    Returns:
        keys include the full file name (lowercase) and the stem without extension (lowercase), to match LabelMe imagePath
    """
    mapping: Dict[str, str] = {}
    for filename, image_id in pairs:
        if not filename or not image_id:
            continue
        base = os.path.basename(filename)
        for key in _label_match_keys(base):
            mapping[key] = image_id
        for key in _label_match_keys(filename):
            mapping[key] = image_id
    return mapping

