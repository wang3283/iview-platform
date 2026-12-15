"""Convert .mrc / .dm3 / .dm4 to normalized PNG for thumbnails and quality control."""
import os
import uuid
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image

import config
from utils.image_io import (
    absolute_media_path,
    build_media_path,
    ensure_dir,
    probe_image,
    sync_media_to_minio,
)
from utils.log_util import get_logger

logger = get_logger("em_raw_decoder")


def _normalize_to_uint8(arr: np.ndarray) -> np.ndarray:
    """Normalize a float/integer array to 0-255 uint8"""
    data = np.asarray(arr, dtype=np.float64)
    if data.size == 0:
        raise ValueError("empty array")
    p1, p99 = np.percentile(data, (1, 99))
    if p99 <= p1:
        p1, p99 = float(data.min()), float(data.max())
    if p99 <= p1:
        return np.zeros(data.shape, dtype=np.uint8)
    scaled = (data - p1) / (p99 - p1)
    scaled = np.clip(scaled, 0.0, 1.0)
    return (scaled * 255.0).astype(np.uint8)


def _save_normalized_png(image_id: str, gray: np.ndarray) -> str:
    """Save the normalized PNG and sync to MinIO

    Args:
        image_id: image ID
        gray: 2D uint8 grayscale image

    Returns:
        path relative to data/
    """
    rel = build_media_path("normalized", image_id, ".png")
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    Image.fromarray(gray).save(abs_path, format="PNG")
    sync_media_to_minio(rel)
    return rel


def _decode_mrc(abs_path: str, image_id: str) -> Optional[str]:
    """Decode MRC to PNG with mrcfile"""
    try:
        import mrcfile
    except Exception as exc:
        logger.warning("mrcfile not installed, skipping MRC decoding: %s", exc)
        return None
    with mrcfile.open(abs_path, permissive=True) as mrc:
        data = np.asarray(mrc.data)
    if data.ndim > 2:
        data = data[data.shape[0] // 2]
    gray = _normalize_to_uint8(data)
    return _save_normalized_png(image_id, gray)


def _extract_signal_data(signal: Any) -> np.ndarray:
    """Extract a 2D numpy array from a hyperspy Signal"""
    data = signal.data
    if hasattr(data, "compute"):
        data = data.compute()
    arr = np.asarray(data)
    if arr.ndim > 2:
        arr = arr.reshape(-1, *arr.shape[-2:])[0]
    return arr


def _decode_dm(abs_path: str, image_id: str) -> Optional[str]:
    """Decode dm3/dm4 with hyperspy (requires conda-forge hyperspy)"""
    try:
        import hyperspy.api as hs
    except Exception as exc:
        logger.warning("hyperspy not installed, skipping DM decoding: %s", exc)
        return None
    loaded = hs.load(abs_path)
    if isinstance(loaded, (list, tuple)):
        if not loaded:
            raise ValueError("empty dm file")
        loaded = loaded[0]
    gray = _normalize_to_uint8(_extract_signal_data(loaded))
    return _save_normalized_png(image_id, gray)


def decode_em_raw_to_png(abs_path: str, image_id: str) -> Dict[str, Any]:
    """Decode an EM raw file to normalized PNG

    Args:
        abs_path: absolute path of the raw file
        image_id: image ID

    Returns:
        {decoded, normalized_path, width, height, format, message}
    """
    ext = os.path.splitext(abs_path)[1].lower()
    allowed = getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", ())
    if ext not in allowed:
        return {
            "decoded": False,
            "normalized_path": None,
            "message": "not_em_raw",
        }
    rel = None
    try:
        if ext == ".mrc":
            rel = _decode_mrc(abs_path, image_id)
        elif ext in (".dm3", ".dm4"):
            rel = _decode_dm(abs_path, image_id)
    except Exception as exc:
        logger.warning("EM raw decoding failed %s: %s", abs_path, exc)
        return {"decoded": False, "normalized_path": None, "message": str(exc)}
    if not rel:
        return {
            "decoded": False,
            "normalized_path": None,
            "message": "decoder_unavailable_or_failed",
        }
    info = probe_image(absolute_media_path(rel))
    return {
        "decoded": True,
        "normalized_path": rel,
        "width": info.width,
        "height": info.height,
        "format": info.format,
        "message": "ok",
    }


def get_raw_decode_status() -> Dict[str, Any]:
    """Return EM raw decoding capability and dependency status

    Returns:
        formats, mrc, dm, hint
    """
    import importlib.util

    mrc_ok = importlib.util.find_spec("mrcfile") is not None
    dm_ok = importlib.util.find_spec("hyperspy") is not None
    formats = list(getattr(config, "ALLOWED_EM_RAW_EXTENSIONS", (".mrc", ".dm3", ".dm4")))
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    fixture_rel = os.path.join("data", "samples", "fixture.dm3")
    fixture_abs = os.path.join(root, fixture_rel)
    fixture_ok = os.path.isfile(fixture_abs) and os.path.getsize(fixture_abs) >= 512
    return {
        "formats": formats,
        "mrc": {"available": mrc_ok, "decoder": "mrcfile"},
        "dm": {
            "available": dm_ok,
            "decoder": "hyperspy",
            "note": "Run scripts/fetch_dm_fixture.py to fetch the public test-1.dm3; or set EMVIEW_SAMPLE_FILE",
        },
        "fixture": {
            "path": fixture_rel,
            "present": fixture_ok,
            "fetch_script": "scripts/fetch_dm_fixture.py",
        },
        "sample_dir": "data/samples",
        "sample_file_env": "EMVIEW_SAMPLE_FILE",
        "e2e_script": "scripts/e2e_real_sample.sh",
    }


def decode_em_raw_for_image(image_id: str) -> Dict[str, Any]:
    """Decode by image_id and update the database (for post-processing / manual trigger)

    Args:
        image_id: image ID

    Returns:
        decode result dict
    """
    from models.mysql.image import Image, ImageVersion
    from utils.database.mysql_db import SessionLocal

    db = SessionLocal()
    try:
        img = db.query(Image).filter(Image.image_id == image_id).first()
        if not img:
            return {"decoded": False, "message": "image_not_found"}
        abs_src = absolute_media_path(img.file_path)
        result = decode_em_raw_to_png(abs_src, image_id)
        if not result.get("decoded"):
            return result
        norm_rel = result["normalized_path"]
        img.width = result.get("width")
        img.height = result.get("height")
        db.add(ImageVersion(
            version_id=f"VER-{uuid.uuid4().hex[:8]}",
            image_id=image_id,
            version_type="normalized",
            file_path=norm_rel,
        ))
        db.commit()
        result["preview_url"] = f"{config.MEDIA_PREFIX}/{norm_rel.replace(os.sep, '/')}"
        return result
    finally:
        db.close()
