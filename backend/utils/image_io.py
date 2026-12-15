# Single entry point for media paths and image I/O; business code must not build media paths itself
import datetime
import hashlib
import os
import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

import config
from utils.log_util import get_logger


logger = get_logger("image_io")

# Allow very large EM TIFFs (e.g. 20k x 16k SBFSEM, about 320 million pixels) but keep a finite limit against decompression bombs
Image.MAX_IMAGE_PIXELS = int(getattr(config, "IMAGE_MAX_PIXELS", 1_000_000_000))

# images/{raw|normalized|thumbnail}/... → MinIO bucket key
_VERSION_BUCKET = {
    "raw": "raw",
    "normalized": "normalized",
    "thumbnail": "raw",
}

# Top-level data/ directory -> MinIO bucket key (AI outputs, reports, exports, etc.)
_TOP_PREFIX_BUCKET = {
    "overlays": "overlays",
    "masks": "masks",
    "reports": "reports",
    "exports": "exports",
    "eds": "reports",
}

# data/ subdirectories scanned when backfilling historical data
BACKFILL_PREFIXES = (
    "images/raw",
    "images/normalized",
    "images/thumbnail",
    "overlays",
    "masks",
    "reports",
    "exports",
    "eds",
)


def _resolve_bucket_key(rel_path: str) -> Optional[str]:
    """Resolve the MinIO bucket key from a path relative to data/"""
    rel = rel_path.replace(os.sep, "/")
    parts = rel.split("/")
    if not parts:
        return None
    if parts[0] == "images" and len(parts) > 1:
        return _VERSION_BUCKET.get(parts[1])
    if parts[0] in _TOP_PREFIX_BUCKET:
        return _TOP_PREFIX_BUCKET[parts[0]]
    return None


def _content_type_for_ext(ext: str) -> str:
    """Infer the MIME type from the file extension"""
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
        ".bmp": "image/bmp",
        ".webp": "image/webp",
        ".json": "application/json",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".html": "text/html",
        ".md": "text/markdown",
        ".csv": "text/csv",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".zip": "application/zip",
        ".pdf": "application/pdf",
    }
    return mapping.get(ext.lower(), "application/octet-stream")


def sync_media_to_minio(rel_path: str) -> bool:
    """Sync a local data/ file to MinIO (degrades silently on failure, does not affect the main flow)

    Args:
        rel_path: path relative to data/

    Returns:
        whether the sync succeeded
    """
    from utils.database.minio_db import put_object_file

    rel = rel_path.replace(os.sep, "/")
    bucket_key = _resolve_bucket_key(rel)
    if not bucket_key:
        return False
    abs_path = absolute_media_path(rel_path)
    if not os.path.isfile(abs_path):
        return False
    ext = os.path.splitext(abs_path)[1]
    return put_object_file(bucket_key, rel, abs_path, _content_type_for_ext(ext))


def backfill_media_to_minio(prefixes: Optional[List[str]] = None,
                            skip_existing: bool = True) -> Dict[str, object]:
    """Backfill historical local data/ files to MinIO in batch

    Args:
        prefixes: list of subdirectories to scan, default BACKFILL_PREFIXES
        skip_existing: when True, skip objects that already exist in MinIO

    Returns:
        summary dict: ok / skip / fail / no_bucket / total / errors
    """
    from utils.database.minio_db import object_exists

    base = os.path.abspath(config.DATA_DIR)
    scan_prefixes = prefixes or list(BACKFILL_PREFIXES)
    stats: Dict[str, object] = {
        "ok": 0,
        "skip": 0,
        "fail": 0,
        "no_bucket": 0,
        "total": 0,
        "errors": [],
    }
    for prefix in scan_prefixes:
        root = os.path.join(base, prefix.replace("/", os.sep))
        if not os.path.isdir(root):
            continue
        for dirpath, _, filenames in os.walk(root):
            for fn in filenames:
                if fn.startswith("."):
                    continue
                abs_path = os.path.join(dirpath, fn)
                if not os.path.isfile(abs_path):
                    continue
                rel = os.path.relpath(abs_path, base)
                rel_unix = rel.replace(os.sep, "/")
                stats["total"] = int(stats["total"]) + 1
                bucket_key = _resolve_bucket_key(rel_unix)
                if not bucket_key:
                    stats["no_bucket"] = int(stats["no_bucket"]) + 1
                    continue
                if skip_existing and object_exists(bucket_key, rel_unix):
                    stats["skip"] = int(stats["skip"]) + 1
                    continue
                if sync_media_to_minio(rel):
                    stats["ok"] = int(stats["ok"]) + 1
                else:
                    stats["fail"] = int(stats["fail"]) + 1
                    errors = stats["errors"]
                    if isinstance(errors, list) and len(errors) < 20:
                        errors.append(rel_unix)
    return stats


# ========= Path policy =========
def _now_ym() -> Tuple[str, str]:
    now = datetime.datetime.now()
    return f"{now.year:04d}", f"{now.month:02d}"


def gen_image_id() -> str:
    """Generate a globally unique image ID

    Returns:
        a string like IMG-20260522-abc123
    """
    short = uuid.uuid4().hex[:8]
    return f"IMG-{datetime.datetime.now().strftime('%Y%m%d')}-{short}"


def build_media_path(version_type: str, image_id: str, ext: str) -> str:
    """Build a path relative to data/ from version type / image ID / extension

    Args:
        version_type: raw / normalized / thumbnail
        image_id: image ID
        ext: extension with the dot, e.g. .png

    Returns:
        path relative to data/, e.g. images/raw/2026/05/IMG-xxx.png
    """
    if version_type not in ("raw", "normalized", "thumbnail"):
        raise ValueError(f"Unknown version_type: {version_type}")
    year, month = _now_ym()
    return os.path.join("images", version_type, year, month, f"{image_id}{ext}")


def normalize_media_rel_path(rel_path: str) -> str:
    """Validate and normalize a path relative to data/; reject directory traversal and absolute paths

    Args:
        rel_path: path relative to data/

    Returns:
        relative path using / as separator

    Raises:
        ValueError: path is invalid or tries to access outside data/
    """
    if not rel_path or not isinstance(rel_path, str):
        raise ValueError("Media path must not be empty")
    raw = rel_path.strip().replace("\\", "/")
    if raw.startswith("/") or raw.startswith("~"):
        raise ValueError("Media path must be relative to data/")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError("Media path must not contain ..")
    rel = "/".join(parts)
    if not rel:
        raise ValueError("Media path must not be empty")
    return rel


def absolute_media_path(rel_path: str) -> str:
    """Convert a path relative to data/ to an absolute path (with directory containment check)

    Args:
        rel_path: path relative to data/

    Returns:
        absolute path

    Raises:
        ValueError: path is invalid or tries to access outside data/
    """
    rel = normalize_media_rel_path(rel_path)
    base = os.path.abspath(config.DATA_DIR)
    abs_path = os.path.abspath(os.path.join(base, rel.replace("/", os.sep)))
    base_prefix = base if base.endswith(os.sep) else base + os.sep
    if abs_path != base and not abs_path.startswith(base_prefix):
        raise ValueError("Media path is outside the data/ directory")
    return abs_path


def to_media_url(rel_path: str) -> str:
    """Convert to a front-end accessible URL (/emview/media/... or the authenticated download API)

    Args:
        rel_path: path relative to data/

    Returns:
        front-end URL
    """
    rel = rel_path.replace(os.sep, "/").lstrip("/")
    if is_protected_media_path(rel):
        from urllib.parse import quote
        return f"{config.API_PREFIX}/system/media/file?path={quote(rel, safe='')}"
    return f"{config.MEDIA_PREFIX}/{rel}"


def is_protected_media_path(rel_path: str) -> bool:
    """Whether a relative path is under a protected directory that requires authenticated download"""
    rel = (rel_path or "").replace(os.sep, "/").lstrip("/")
    prefixes = getattr(config, "MEDIA_STATIC_BLOCKED_PREFIXES", ())
    return any(rel.startswith(p) for p in prefixes)


def ensure_dir(abs_path: str) -> None:
    """Ensure the directory exists

    Args:
        abs_path: absolute path of a directory or file
    """
    d = abs_path if os.path.splitext(abs_path)[1] == "" else os.path.dirname(abs_path)
    os.makedirs(d, exist_ok=True)


def build_eds_dir(image_id: str, eds_id: str) -> str:
    """Build the EDS storage directory path relative to data/

    Args:
        image_id: image ID
        eds_id: EDS record ID

    Returns:
        e.g. eds/IMG-xxx/EDS-xxx
    """
    return f"eds/{image_id}/{eds_id}"


def save_eds_file(image_id: str, eds_id: str, filename: str, content: bytes) -> str:
    """Save an EDS attachment to data/eds/{image_id}/{eds_id}/

    Args:
        image_id: image ID
        eds_id: EDS record ID
        filename: file name (e.g. spectrum.msa)
        content: file bytes

    Returns:
        path relative to data/
    """
    safe_name = os.path.basename(filename or "file")
    rel = f"{build_eds_dir(image_id, eds_id)}/{safe_name}"
    abs_ = absolute_media_path(rel)
    ensure_dir(abs_)
    with open(abs_, "wb") as fp:
        fp.write(content)
    sync_media_to_minio(rel)
    return rel


def save_uploaded(image_id: str, ext: str, content: bytes) -> Tuple[str, str]:
    """Save an uploaded original image as the raw version

    Args:
        image_id: image ID
        ext: extension (with dot)
        content: byte content

    Returns:
        (relative path, absolute path)
    """
    rel = build_media_path("raw", image_id, ext)
    abs_ = absolute_media_path(rel)
    ensure_dir(abs_)
    with open(abs_, "wb") as fp:
        fp.write(content)
    sync_media_to_minio(rel)
    return rel, abs_


def make_thumbnail(image_id: str, src_abs: str, size: Tuple[int, int] = (256, 256)) -> str:
    """Generate a thumbnail (PNG)

    Args:
        image_id: image ID
        src_abs: absolute path of the source image
        size: thumbnail size

    Returns:
        thumbnail path relative to data/
    """
    rel = build_media_path("thumbnail", image_id, ".png")
    abs_ = absolute_media_path(rel)
    ensure_dir(abs_)
    try:
        with Image.open(src_abs) as im:
            im.thumbnail(size)
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGB")
            im.save(abs_, format="PNG")
    except Exception as exc:
        logger.warning("Thumbnail generation failed %s: %s", src_abs, exc)
    sync_media_to_minio(rel)
    return rel


@dataclass
class ImageBasic:
    """Basic image information"""
    width: int
    height: int
    md5: str
    format: str


def probe_image(abs_path: str) -> Optional[ImageBasic]:
    """Read basic image information (width/height / MD5 / format)

    Args:
        abs_path: absolute path

    Returns:
        ImageBasic or None
    """
    try:
        # Large images (hundreds of MB): avoid reading into memory at once; compute MD5 by streaming
        md5_hasher = hashlib.md5()
        with open(abs_path, "rb") as fp:
            while True:
                chunk = fp.read(8 * 1024 * 1024)
                if not chunk:
                    break
                md5_hasher.update(chunk)
        md5 = md5_hasher.hexdigest()

        ext = os.path.splitext(abs_path)[1].lower()
        w = h = None
        fmt = ext.lstrip(".") or ""

        # TIFF: prefer tifffile reading only the page header, avoiding PIL limits on very large / multi-page images
        if ext in (".tif", ".tiff"):
            try:
                import tifffile
                with tifffile.TiffFile(abs_path) as tif:
                    page = tif.pages[0]
                    shape = page.shape or ()
                    if len(shape) >= 2:
                        h, w = int(shape[0]), int(shape[1])
                    fmt = "tiff"
            except Exception:
                w = h = None

        if w is None or h is None:
            with Image.open(abs_path) as im:
                if ext in (".jpg", ".jpeg"):
                    im = ImageOps.exif_transpose(im)
                w, h = im.size
                fmt = (im.format or fmt or "").lower()
        return ImageBasic(width=int(w), height=int(h), md5=md5, format=fmt)
    except Exception as exc:
        logger.warning("probe_image failed %s: %s", abs_path, exc)
        return None


def imread_bgr(abs_path: str) -> Optional[np.ndarray]:
    """Read a BGR image; fall back to PIL if OpenCV fails (compatible with BMP/TIF/JPG, etc.)

    Args:
        abs_path: absolute path

    Returns:
        BGR ndarray or None
    """
    if not abs_path or not os.path.isfile(abs_path):
        return None
    img = cv2.imread(abs_path, cv2.IMREAD_COLOR)
    if img is not None:
        return img
    try:
        with Image.open(abs_path) as im:
            ext = os.path.splitext(abs_path)[1].lower()
            if ext in (".jpg", ".jpeg"):
                im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "P", "LA"):
                im = im.convert("RGB")
            elif im.mode == "L":
                rgb = np.array(im)
                return cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
            elif im.mode != "RGB":
                im = im.convert("RGB")
            rgb = np.array(im)
            if rgb.ndim == 2:
                return cv2.cvtColor(rgb, cv2.COLOR_GRAY2BGR)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except Exception as exc:
        logger.warning("imread_bgr PIL fallback failed %s: %s", abs_path, exc)
        return None


def imread_gray(abs_path: str) -> Optional[np.ndarray]:
    """Read a grayscale image; fall back to PIL if OpenCV fails

    Args:
        abs_path: absolute path

    Returns:
        2D uint8 ndarray or None
    """
    bgr = imread_bgr(abs_path)
    if bgr is None:
        return None
    if bgr.ndim == 2:
        return bgr
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)


def _prepare_pil_for_png(im: Image.Image) -> Image.Image:
    """Convert a PIL image to a mode suitable for saving as PNG"""
    if im.mode in ("RGBA", "P", "LA"):
        return im.convert("RGB")
    if im.mode == "L":
        return im
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def normalize_raster_to_png(image_id: str, abs_src: str,
                            allowed_exts: Optional[Tuple[str, ...]] = None) -> Optional[Dict[str, Any]]:
    """Convert common raster formats to a normalized PNG working copy (the original file is kept)

    Supports BMP/JPG/JPEG/TIF/TIFF, etc.; 16-bit or multi-channel TIFFs prefer the imread_bgr fallback.

    Args:
        image_id: image ID
        abs_src: absolute path of the original file
        allowed_exts: extensions allowed for conversion, see config.INGEST_NORMALIZE_EXTENSIONS by default

    Returns:
        {decoded, normalized_path, width, height} or None
    """
    ext = os.path.splitext(abs_src)[1].lower()
    default_exts = getattr(
        config, "INGEST_NORMALIZE_EXTENSIONS",
        (".bmp", ".jpg", ".jpeg", ".tif", ".tiff"),
    )
    exts = allowed_exts or default_exts
    if ext not in exts:
        return None
    rel = build_media_path("normalized", image_id, ".png")
    abs_out = absolute_media_path(rel)
    ensure_dir(abs_out)

    # OpenCV/PIL fallback path: more robust for 16-bit EM TIFFs
    bgr = imread_bgr(abs_src)
    if bgr is not None:
        try:
            h, w = bgr.shape[:2]
            cv2.imwrite(abs_out, bgr)
            sync_media_to_minio(rel)
            return {
                "decoded": True,
                "normalized_path": rel,
                "width": int(w),
                "height": int(h),
            }
        except Exception as exc:
            logger.warning("Raster-to-PNG (cv2) failed %s: %s", abs_src, exc)

    try:
        with Image.open(abs_src) as im:
            if ext in (".jpg", ".jpeg"):
                im = ImageOps.exif_transpose(im)
            im = _prepare_pil_for_png(im)
            w, h = im.size
            im.save(abs_out, format="PNG")
            sync_media_to_minio(rel)
            return {
                "decoded": True,
                "normalized_path": rel,
                "width": w,
                "height": h,
            }
    except Exception as exc:
        logger.warning("Raster-to-PNG (PIL) failed %s: %s", abs_src, exc)
        return None


def normalize_bmp_to_png(image_id: str, abs_src: str) -> Optional[Dict[str, Any]]:
    """Convert BMP to a normalized PNG (legacy interface, see normalize_raster_to_png)"""
    return normalize_raster_to_png(image_id, abs_src, (".bmp",))
