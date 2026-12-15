"""seg_util_common — split from segmentation_util (behavior unchanged)"""
import base64
import json
import os
import shutil
import tempfile
import threading
from datetime import datetime
from io import BytesIO
from pathlib import Path
import numpy as np
from PIL import Image, ImageChops, ImageFilter
import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import (
    _array_to_preview_image,
    _crop_array,
    _image_to_jpeg_bytes,
    create_preview_image,
    get_slice_path,
    get_slice_shift,
    list_tiff_files
)

Image.MAX_IMAGE_PIXELS = int(getattr(config, "IMAGE_MAX_PIXELS", 1_000_000_000))  # finite upper limit

def _mask_max_width():
    """
    Maximum pixel count of the longest side of the segmentation mask (from config, default 2048).

    Returns:
        int: longest mask side
    """
    return int(getattr(config, "SBFSEM_MASK_MAX_WIDTH", 2048))

MASK_MAX_WIDTH = _mask_max_width()

_stack_ctx = threading.local()

_mask_read_ctx = threading.local()

def set_active_stack(stack_id):
    """Set the stack ID handled by the current thread (lets segmentation/reconstruction reuse the single-stack SBFSEM logic)

    Args:
        stack_id (str): stack business ID (default = project_id)
    """
    _stack_ctx.stack_id = sbfsem_paths.safe_stack_id(stack_id)

def _current_stack():
    """Get the active stack of the current thread; fall back to default when unset"""
    return getattr(_stack_ctx, "stack_id", "default")

def set_mask_read_masks_dir(masks_dir=None):
    """
    Temporarily set the mask reading directory (for read-only reconstruction from version snapshots).

    Args:
        masks_dir (str | Path | None): mask directory; None clears the override
    """
    if masks_dir:
        _mask_read_ctx.masks_dir = str(masks_dir)
    elif hasattr(_mask_read_ctx, "masks_dir"):
        del _mask_read_ctx.masks_dir

def clear_mask_read_masks_dir():
    """Clear the mask reading directory override."""
    if hasattr(_mask_read_ctx, "masks_dir"):
        del _mask_read_ctx.masks_dir

def set_mask_read_meta(meta=None):
    """
    Temporarily set the mask reading metadata (for read-only reconstruction from version snapshots).

    Args:
        meta (dict | None): metadata; None clears the override
    """
    if meta is not None:
        _mask_read_ctx.meta = meta
    elif hasattr(_mask_read_ctx, "meta"):
        del _mask_read_ctx.meta

def clear_mask_read_meta():
    """Clear the mask metadata override."""
    if hasattr(_mask_read_ctx, "meta"):
        del _mask_read_ctx.meta

def _scale_exemplar_shapes(exemplar_shapes, scale):
    """Scale the vertices of exemplar shapes by a ratio (not provided by the XAL client, so implemented locally)

    Args:
        exemplar_shapes (list): exemplar shapes (with points)
        scale (float): scale ratio

    Returns:
        list: scaled shapes
    """
    if scale == 1.0:
        return list(exemplar_shapes or [])
    scaled = []
    for shape in exemplar_shapes or []:
        points = shape.get("points") or []
        scaled.append({
            **shape,
            "points": [[float(p[0]) * scale, float(p[1]) * scale] for p in points],
        })
    return scaled

def _scale_polygon_shapes(shapes, scale):
    """Scale the vertices of predicted polygon shapes by a ratio

    Args:
        shapes (list): predicted shapes
        scale (float): scale ratio

    Returns:
        list: scaled shapes
    """
    if scale == 1.0:
        return list(shapes or [])
    scaled = []
    for shape in shapes or []:
        points = shape.get("points") or []
        scaled.append({
            **shape,
            "points": [[float(p[0]) * scale, float(p[1]) * scale] for p in points],
        })
    return scaled

DEFAULT_LABEL_COLORS = [
    "#22c55e",
    "#3b82f6",
    "#f59e0b",
    "#ef4444",
    "#8b5cf6",
    "#06b6d4",
    "#ec4899",
    "#84cc16"
]

def get_segmentation_dir():
    """
    Get the segmentation data directory of the current active stack (data/sbfsem/{stack_id}/segmentation).

    Args:
        None

    Returns:
        Path: segmentation data directory
    """
    path = Path(sbfsem_paths.segmentation_dir(_current_stack()))
    path.mkdir(parents=True, exist_ok=True)
    (path / "masks").mkdir(parents=True, exist_ok=True)
    return path

def get_mask_path(slice_index):
    """
    Get the mask file path of the given slice.

    Args:
        slice_index (int): slice index

    Returns:
        Path: mask PNG path
    """
    override_dir = getattr(_mask_read_ctx, "masks_dir", None)
    if override_dir:
        return Path(override_dir) / f"slice_{slice_index:05d}.png"
    return get_segmentation_dir() / "masks" / f"slice_{slice_index:05d}.png"

def load_segmentation_meta():
    """
    Read the segmentation session metadata.

    Args:
        None

    Returns:
        dict: segmentation metadata
    """
    override_meta = getattr(_mask_read_ctx, "meta", None)
    if override_meta is not None:
        return override_meta

    meta_path = get_segmentation_dir() / "meta.json"
    if not meta_path.exists():
        return {
            "stackId": _current_stack(),
            "initialized": False,
            "imageWidth": 0,
            "imageHeight": 0,
            "maskWidth": 0,
            "maskHeight": 0,
            "labelValue": 1,
            "labels": [],
            "activeLabelId": None,
            "nextLabelId": 1,
            "maskedSlices": [],
            "activeMaskVersionId": None,
            "maskVersionCatalog": [],
            "candidateVersionCatalog": [],
            "reconstructionVersionPolicy": "bind_to_mask_snapshot",
        }
    with open(meta_path, "r", encoding="utf-8") as file:
        meta = json.load(file)
    meta.setdefault("activeMaskVersionId", None)
    meta.setdefault("maskVersionCatalog", [])
    meta.setdefault("candidateVersionCatalog", [])
    meta.setdefault("reconstructionVersionPolicy", "bind_to_mask_snapshot")
    return meta

def save_segmentation_meta(meta):
    """
    Save the segmentation session metadata.

    Args:
        meta (dict): segmentation metadata

    Returns:
        dict: saved metadata
    """
    meta_path = get_segmentation_dir() / "meta.json"
    with open(meta_path, "w", encoding="utf-8") as file:
        json.dump(meta, file, ensure_ascii=False, indent=2)
    return meta

def _list_masked_slices_from_disk():
    """
    Rebuild the annotated slice list from the PNG files in the masks directory.

    Args:
        None

    Returns:
        list: slice indices in ascending order
    """
    masks_dir = get_segmentation_dir() / "masks"
    if not masks_dir.exists():
        return []
    indices = []
    for path in masks_dir.glob("slice_*.png"):
        try:
            slice_index = int(path.stem.split("_")[1])
        except (ValueError, IndexError):
            continue
        try:
            with Image.open(path) as image:
                array = np.asarray(image.convert("L"))
            if not np.any(array > 0):
                continue
        except Exception:
            continue
        indices.append(slice_index)
    return sorted(indices)

def _read_mask_dimensions_from_disk():
    """
    Infer the mask resolution from existing mask PNGs on disk (the largest file is used as the reference).

    Args:
        None

    Returns:
        tuple: (mask_width, mask_height); (None, None) when there are no masks
    """
    masks_dir = get_segmentation_dir() / "masks"
    if not masks_dir.exists():
        return None, None
    best_area = 0
    best_width = None
    best_height = None
    for path in sorted(masks_dir.glob("slice_*.png")):
        try:
            with Image.open(path) as image:
                width, height = int(image.width), int(image.height)
        except Exception:
            continue
        if width > 0 and height > 0 and width * height >= best_area:
            best_area = width * height
            best_width = width
            best_height = height
    return best_width, best_height

def _calculate_mask_dimensions(image_width, image_height):
    """
    Compute the mask resolution from the full image size and the configured limit.

    Args:
        image_width (int): original image width
        image_height (int): original image height

    Returns:
        tuple: (mask_width, mask_height)
    """
    scale = min(1.0, _mask_max_width() / max(image_width, image_height, 1))
    mask_width = max(1, int(round(image_width * scale)))
    mask_height = max(1, int(round(image_height * scale)))
    return mask_width, mask_height

def _sync_segmentation_meta_from_disk(meta):
    """
    Align maskedSlices and the mask size with the files on disk.

    Args:
        meta (dict): segmentation metadata

    Returns:
        bool: whether anything changed
    """
    changed = False
    disk_masked = _list_masked_slices_from_disk()
    if meta.get("maskedSlices") != disk_masked:
        meta["maskedSlices"] = disk_masked
        changed = True
    disk_width, disk_height = _read_mask_dimensions_from_disk()
    if disk_width and disk_height:
        if meta.get("maskWidth") != disk_width or meta.get("maskHeight") != disk_height:
            meta["maskWidth"] = disk_width
            meta["maskHeight"] = disk_height
            changed = True
    return changed

def init_segmentation(stack_dir, slice_index=0):
    """
    Initialize the segmentation session with the whole-slice size (masks aligned with the full image).

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index used to read the size

    Returns:
        dict: initialized metadata
    """
    slice_path = get_slice_path(stack_dir, slice_index)
    with Image.open(slice_path) as image:
        width = int(image.width)
        height = int(image.height)

    calculated_width, calculated_height = _calculate_mask_dimensions(width, height)
    disk_width, disk_height = _read_mask_dimensions_from_disk()
    if disk_width and disk_height:
        mask_width = disk_width
        mask_height = disk_height
    else:
        mask_width = calculated_width
        mask_height = calculated_height

    existing = load_segmentation_meta()
    if existing.get("initialized"):
        existing["stackId"] = _current_stack()
        existing["imageWidth"] = width
        existing["imageHeight"] = height
        # Keep the resolution of existing masks on disk, so that a meta/PNG size mismatch does not hide annotations
        existing["maskWidth"] = mask_width
        existing["maskHeight"] = mask_height
        existing.setdefault("maskCoordinateSpace", "native")
        existing["maskedSlices"] = _list_masked_slices_from_disk()
        return save_segmentation_meta(existing)

    meta = {
        "stackId": _current_stack(),
        "initialized": True,
        "imageWidth": width,
        "imageHeight": height,
        "maskWidth": mask_width,
        "maskHeight": mask_height,
        "maskCoordinateSpace": "native",
        "labelValue": 1,
        "labels": [],
        "activeLabelId": None,
        "nextLabelId": 1,
        "maskedSlices": []
    }
    return save_segmentation_meta(meta)

def _hex_to_rgb(hex_color):
    """
    Convert a hexadecimal color to an RGB tuple.

    Args:
        hex_color (str): color string

    Returns:
        tuple: RGB
    """
    value = str(hex_color or "#22c55e").lstrip("#")
    if len(value) != 6:
        return (34, 197, 94)
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))

def list_segment_labels():
    """
    Get the defined annotation types.

    Args:
        None

    Returns:
        list: annotation types
    """
    meta = load_segmentation_meta()
    return meta.get("labels") or []

def get_active_label_id(meta=None):
    """
    Get the ID of the currently active annotation type.

    Args:
        meta (dict | None): optional metadata

    Returns:
        int | None: annotation ID
    """
    data = meta or load_segmentation_meta()
    active_id = data.get("activeLabelId")
    if active_id:
        return int(active_id)
    labels = data.get("labels") or []
    if labels:
        return int(labels[0]["id"])
    return None

def add_segment_label(name):
    """
    Add an annotation type and make it the active one.

    Args:
        name (str): type name

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Please enter an annotation type name")

    labels = list(meta.get("labels") or [])
    if any(item.get("name") == clean_name for item in labels):
        raise ValueError("This annotation type already exists")

    next_id = int(meta.get("nextLabelId") or 1)
    used_ids = {int(item["id"]) for item in labels}
    while next_id in used_ids:
        next_id += 1

    color = DEFAULT_LABEL_COLORS[(next_id - 1) % len(DEFAULT_LABEL_COLORS)]
    labels.append({
        "id": next_id,
        "name": clean_name,
        "color": color,
        "displayMode": "contour"
    })
    meta["labels"] = labels
    meta["nextLabelId"] = next_id + 1
    meta["activeLabelId"] = next_id
    meta["labelValue"] = next_id
    return save_segmentation_meta(meta)

def set_active_segment_label(label_id):
    """
    Set the currently active annotation type.

    Args:
        label_id (int): annotation ID

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    labels = meta.get("labels") or []
    target_id = int(label_id)
    if not any(int(item["id"]) == target_id for item in labels):
        raise ValueError("Annotation type does not exist")
    meta["activeLabelId"] = target_id
    meta["labelValue"] = target_id
    return save_segmentation_meta(meta)

def update_segment_label(label_id, name=None, color=None, display_mode=None):
    """
    Modify the name, color or display style of an annotation type.

    Args:
        label_id (int): annotation ID
        name (str | None): new name
        color (str | None): new color (hexadecimal)
        display_mode (str | None): display style contour / fill / both

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    target_id = int(label_id)
    labels = list(meta.get("labels") or [])
    target = next((item for item in labels if int(item["id"]) == target_id), None)
    if not target:
        raise ValueError("Annotation type does not exist")

    if name is not None:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("Please enter an annotation type name")
        if any(int(item["id"]) != target_id and item.get("name") == clean_name for item in labels):
            raise ValueError("This annotation type already exists")
        target["name"] = clean_name

    if color is not None:
        clean_color = str(color or "").strip()
        if clean_color:
            target["color"] = clean_color

    if display_mode is not None:
        mode = str(display_mode or "contour").strip().lower()
        if mode not in {"contour", "fill", "both"}:
            raise ValueError("Display style is not supported")
        target["displayMode"] = mode

    meta["labels"] = labels
    return save_segmentation_meta(meta)

def delete_segment_label(label_id):
    """
    Delete an annotation type and clear its mask pixels on all slices.

    Args:
        label_id (int): annotation ID

    Returns:
        dict: updated metadata
    """
    from core.sbfsem.seg_util_mask import clear_mask_label
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    target_id = int(label_id)
    labels = list(meta.get("labels") or [])
    if not any(int(item["id"]) == target_id for item in labels):
        raise ValueError("Annotation type does not exist")

    for slice_index in list(meta.get("maskedSlices") or []):
        clear_mask_label(slice_index, target_id)

    meta = load_segmentation_meta()
    remaining = [item for item in meta.get("labels") or [] if int(item["id"]) != target_id]
    meta["labels"] = remaining
    if int(meta.get("activeLabelId") or 0) == target_id:
        meta["activeLabelId"] = int(remaining[0]["id"]) if remaining else None
        meta["labelValue"] = meta["activeLabelId"] or 1
    return save_segmentation_meta(meta)

def build_segmentation_summary():
    """
    Build the segmentation session summary.

    Args:
        None

    Returns:
        dict: segmentation summary
    """
    meta = load_segmentation_meta()
    if _sync_segmentation_meta_from_disk(meta):
        meta = save_segmentation_meta(meta)
    files = list_tiff_files(sbfsem_paths.slices_dir(_current_stack()))
    meta["sliceCount"] = len(files)
    return meta

