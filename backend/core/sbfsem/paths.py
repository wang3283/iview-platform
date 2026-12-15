# SBFSEM per-stack data directory resolution (keyed by stack_id=project_id)
# Each stack has its own directory; state / alignment / segmentation / reconstruction outputs
# all live under data/sbfsem/{stack_id}/;
# masks are stored separately under the masks/ convention to reuse MinIO sync.
import os
import re

import config
from utils.image_io import absolute_media_path, ensure_dir, normalize_media_rel_path

# SBFSEM business root subdirectory under data/
SBFSEM_SUBDIR = getattr(config, "SBFSEM_SUBDIR", "sbfsem")
# Masks follow the masks/ convention (the masks bucket syncs to MinIO automatically)
SBFSEM_MASK_SUBDIR = getattr(config, "SBFSEM_MASK_SUBDIR", "masks/sbfsem")


def safe_stack_id(stack_id):
    """Normalize stack_id into a safe directory name (only letters, digits, hyphens, underscores and dots are kept)

    Args:
        stack_id (str): stack business ID (default = project_id)

    Returns:
        str: stack ID safe to use in paths
    """
    raw = str(stack_id or "").strip()
    if not raw:
        raise ValueError("stack_id must not be empty")
    cleaned = re.sub(r"[^A-Za-z0-9_.\-]", "_", raw)
    if cleaned in (".", "..") or not cleaned:
        raise ValueError(f"Illegal stack_id: {stack_id}")
    return cleaned


def stack_rel_root(stack_id):
    """Stack data root directory (relative to data/)"""
    return f"{SBFSEM_SUBDIR}/{safe_stack_id(stack_id)}"


def stack_root(stack_id):
    """Absolute path of the stack data root directory; ensured to exist"""
    abs_path = absolute_media_path(stack_rel_root(stack_id))
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def slices_dir(stack_id):
    """Absolute path of the stack slice TIFF directory (used as stack_dir by image_util); ensured to exist"""
    abs_path = os.path.join(stack_root(stack_id), "slices")
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def alignment_path(stack_id):
    """Absolute path of the alignment parameters JSON"""
    return os.path.join(stack_root(stack_id), "alignment.json")


def segmentation_dir(stack_id):
    """Absolute path of the segmentation working directory (label JSON, prompt cache, etc.); ensured to exist"""
    abs_path = os.path.join(stack_root(stack_id), "segmentation")
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def reconstruction_rel_dir(stack_id):
    """3D reconstruction output directory (relative to data/, used by to_media_url to build download links)"""
    return f"{stack_rel_root(stack_id)}/reconstruction"


def reconstruction_dir(stack_id):
    """Absolute path of the 3D reconstruction output directory; ensured to exist"""
    abs_path = absolute_media_path(reconstruction_rel_dir(stack_id))
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def previews_dir(stack_id):
    """Browse preview JPEG cache directory (L1 pyramid, stored separately from the source image)"""
    abs_path = os.path.join(stack_root(stack_id), "previews")
    os.makedirs(abs_path, exist_ok=True)
    return abs_path


def mask_rel_path(stack_id, image_id):
    """Slice mask PNG path relative to data/ (masks/sbfsem/{stack}/{image_id}.png)"""
    return f"{SBFSEM_MASK_SUBDIR}/{safe_stack_id(stack_id)}/{image_id}.png"


def mask_abs_path(stack_id, image_id):
    """Absolute path of the slice mask PNG; the parent directory is ensured to exist"""
    rel = normalize_media_rel_path(mask_rel_path(stack_id, image_id))
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    return abs_path


def scale_image_rel_path(stack_id):
    """Source file path of the stack scale bar reference image relative to data/ (compatible with the legacy scale_reference.png)"""
    return f"{stack_rel_root(stack_id)}/scale_reference.png"


def scale_source_rel_path(stack_id, ext):
    """Scale bar reference image source file (original extension kept, e.g. .tif)"""
    suffix = ext if str(ext).startswith(".") else f".{ext}"
    return f"{stack_rel_root(stack_id)}/scale_reference_source{suffix.lower()}"


def scale_preview_rel_path(stack_id):
    """Browse preview of the scale bar reference image (percentile-stretched JPEG, same parameters as the slice preview)"""
    return f"{stack_rel_root(stack_id)}/scale_reference_preview.jpg"


def scale_image_abs_path(stack_id):
    """Absolute path of the stack scale bar reference image (legacy interface, kept for compatibility)"""
    rel = normalize_media_rel_path(scale_image_rel_path(stack_id))
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    return abs_path


def scale_source_abs_path(stack_id, ext):
    """Absolute path of the scale bar reference image source file"""
    rel = normalize_media_rel_path(scale_source_rel_path(stack_id, ext))
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    return abs_path


def scale_preview_abs_path(stack_id):
    """Absolute path of the scale bar reference image preview JPEG"""
    rel = normalize_media_rel_path(scale_preview_rel_path(stack_id))
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    return abs_path
