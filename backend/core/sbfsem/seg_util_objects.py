"""seg_util_objects — split from segmentation_util (behavior unchanged)"""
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

from core.sbfsem.seg_util_common import _current_stack, load_segmentation_meta
from core.sbfsem.seg_util_mask import _mask_for_display, _scale_shift_to_mask, load_mask_array, save_mask_array

def _scale_polygon_image_to_mask(polygon, coord_width, coord_height, meta):
    """
    Convert polygon vertices in preview-image coordinates to mask resolution.

    Args:
        polygon (list): [[x, y], ...]
        coord_width (int): width of the image the polygon is in
        coord_height (int): height of the image the polygon is in
        meta (dict): segmentation metadata

    Returns:
        numpy.ndarray: (N, 2) int32 mask coordinates
    """
    cw = max(int(coord_width or 0), 1)
    ch = max(int(coord_height or 0), 1)
    mw = max(int(meta.get("maskWidth") or 1), 1)
    mh = max(int(meta.get("maskHeight") or 1), 1)
    scale_x = mw / cw
    scale_y = mh / ch
    points = []
    for item in polygon or []:
        if not item or len(item) < 2:
            continue
        points.append([
            int(round(float(item[0]) * scale_x)),
            int(round(float(item[1]) * scale_y)),
        ])
    if len(points) < 3:
        raise ValueError("Polygon needs at least 3 vertices")
    return np.asarray(points, dtype=np.int32)

def list_slice_mask_objects(
    slice_index,
    coord_width=None,
    coord_height=None,
    max_objects_per_label=50,
):
    """
    Extract connected-component objects from the current slice mask (same structure as image library annotations).

    Args:
        slice_index (int): slice index
        coord_width (int | None): preview image width used for the returned polygons
        coord_height (int | None): preview image height used for the returned polygons
        max_objects_per_label (int): maximum objects returned per label

    Returns:
        dict: {items, total, coordWidth, coordHeight}
    """
    import cv2
    from core.lm.geometry import mask_to_polygon

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    cw = int(coord_width or meta.get("imageWidth") or meta.get("maskWidth") or 1)
    ch = int(coord_height or meta.get("imageHeight") or meta.get("maskHeight") or 1)
    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        return {
            "items": [],
            "total": 0,
            "coordWidth": cw,
            "coordHeight": ch,
        }

    mask_h, mask_w = mask.shape[:2]
    scale_x = cw / mask_w if mask_w else 1.0
    scale_y = ch / mask_h if mask_h else 1.0
    label_ids = [
        int(item.get("id"))
        for item in (meta.get("labels") or [])
        if item.get("id") is not None
    ]
    if not label_ids:
        label_ids = sorted({
            int(value)
            for value in np.unique(mask)
            if int(value) > 0
        })

    label_name_map = {
        int(item.get("id")): str(item.get("name") or item.get("id"))
        for item in (meta.get("labels") or [])
        if item.get("id") is not None
    }
    items = []
    for label_id in label_ids:
        binary = (mask == int(label_id)).astype(np.uint8)
        if not np.any(binary):
            continue
        num_labels, labels_im = cv2.connectedComponents(binary)
        label_count = 0
        for comp_id in range(1, num_labels):
            if label_count >= max_objects_per_label:
                break
            comp_mask = (labels_im == comp_id).astype(np.uint8)
            pixel_count = int(cv2.countNonZero(comp_mask))
            if pixel_count < 4:
                continue
            polygon = mask_to_polygon(comp_mask, max_points=64)
            if not polygon:
                continue
            scaled_poly = [
                [int(round(x * scale_x)), int(round(y * scale_y))]
                for x, y in polygon
            ]
            ys, xs = np.where(comp_mask)
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            object_id = f"sbfsem-{label_id}-{comp_id}"
            label_count += 1
            bbox_w = int(round((x1 - x0 + 1) * scale_x))
            bbox_h = int(round((y1 - y0 + 1) * scale_y))
            items.append({
                "object_id": object_id,
                "label_id": int(label_id),
                "component_id": int(comp_id),
                "class_name": label_name_map.get(int(label_id), str(label_id)),
                "pixel_count": pixel_count,
                "bbox_area": bbox_w * bbox_h,
                "polygon": scaled_poly,
                "bbox": [
                    int(round(x0 * scale_x)),
                    int(round(y0 * scale_y)),
                    bbox_w,
                    bbox_h,
                ],
            })

    return {
        "items": items,
        "total": len(items),
        "coordWidth": cw,
        "coordHeight": ch,
    }

def _scale_polygon_float(polygon, coord_width, coord_height, meta):
    """
    Preview-image-coordinate polygon -> mask coordinates (fractions kept, for pixel-center rasterization).

    Args:
        polygon (list): [[x, y], ...]
        coord_width (int): width of the image the polygon is in
        coord_height (int): height of the image the polygon is in
        meta (dict): segmentation metadata

    Returns:
        numpy.ndarray: (N, 2) float64 mask coordinates
    """
    cw = max(int(coord_width or 0), 1)
    ch = max(int(coord_height or 0), 1)
    scale_x = max(int(meta.get("maskWidth") or 1), 1) / cw
    scale_y = max(int(meta.get("maskHeight") or 1), 1) / ch
    points = [
        [float(item[0]) * scale_x, float(item[1]) * scale_y]
        for item in polygon or [] if item and len(item) >= 2
    ]
    if len(points) < 3:
        raise ValueError("Polygon needs at least 3 vertices")
    return np.asarray(points, dtype=np.float64)


def rasterize_polygon_pixel_centers(points, shape):
    """
    Pixel-center rasterization: pixel (x, y) covers [x, x+1) x [y, y+1); it is foreground only if its center (x+0.5, y+0.5) lies inside the polygon.
    The area matches the analytic polygon area (boundary pixels are no longer all counted).

    Args:
        points (numpy.ndarray): (N, 2) mask coordinates
        shape (tuple): mask (H, W)

    Returns:
        numpy.ndarray: uint8 mask, foreground 255
    """
    from skimage.draw import polygon as draw_polygon

    pts = np.asarray(points, dtype=np.float64)
    rows, cols = draw_polygon(pts[:, 1] - 0.5, pts[:, 0] - 0.5, shape=shape[:2])
    fill = np.zeros(shape[:2], dtype=np.uint8)
    fill[rows, cols] = 255
    return fill


def add_slice_mask_object_polygon(
    slice_index,
    label_id,
    polygon,
    coord_width,
    coord_height,
):
    """
    Rasterize a polygon object into the mask (fills blank pixels only, same as the brush logic).

    Args:
        slice_index (int): slice index
        label_id (int): annotation type ID
        polygon (list): polygon in preview-image coordinates
        coord_width (int): polygon coordinate system width
        coord_height (int): polygon coordinate system height

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    target_id = int(label_id)
    labels = meta.get("labels") or []
    if labels and not any(int(item.get("id")) == target_id for item in labels):
        raise ValueError("Annotation type does not exist")

    mask = load_mask_array(slice_index)
    if mask is None:
        mask = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)

    fill = rasterize_polygon_pixel_centers(
        _scale_polygon_float(polygon, coord_width, coord_height, meta), mask.shape
    )
    empty = mask == 0
    painted = (fill > 0) & empty
    if not np.any(painted):
        raise ValueError("Polygon does not cover any blank area that can be annotated")
    mask = np.where(painted, target_id, mask)
    return save_mask_array(slice_index, mask)

def _resolve_component_id_at_point(mask, label_id, x, y):
    """
    Resolve the connected-component ID from click coordinates on the mask.

    Args:
        mask (numpy.ndarray): mask array
        label_id (int): annotation type ID
        x (int): mask X coordinate
        y (int): mask Y coordinate

    Returns:
        int | None: connected-component ID
    """
    import cv2

    if mask is None:
        return None
    xi = int(x)
    yi = int(y)
    h, w = mask.shape[:2]
    if xi < 0 or yi < 0 or xi >= w or yi >= h:
        return None
    if int(mask[yi, xi]) != int(label_id):
        return None
    binary = (mask == int(label_id)).astype(np.uint8)
    if not np.any(binary):
        return None
    _num_labels, labels_im = cv2.connectedComponents(binary)
    comp_id = int(labels_im[yi, xi])
    return comp_id if comp_id > 0 else None

def _clear_component_on_mask(mask, label_id, comp_id):
    """
    Clear the given connected component in the mask array.

    Args:
        mask (numpy.ndarray): writable mask
        label_id (int): annotation type ID
        comp_id (int): connected-component ID

    Returns:
        bool: whether the component was cleared
    """
    import cv2

    binary = (mask == int(label_id)).astype(np.uint8)
    if not np.any(binary):
        return False
    num_labels, labels_im = cv2.connectedComponents(binary)
    if comp_id < 1 or comp_id >= num_labels:
        return False
    mask[labels_im == comp_id] = 0
    return True

def _delete_component_by_canvas_point(storage_mask, slice_index, label_id, x, y, aligned=False):
    """
    Delete a single connected component from canvas click coordinates (supports aligned preview coordinates).

    Args:
        storage_mask (numpy.ndarray): native-coordinate mask (modified in place)
        slice_index (int): slice index
        label_id (int): annotation type ID
        x (int): canvas X
        y (int): canvas Y
        aligned (bool): whether the coordinates come from the aligned preview

    Returns:
        bool: whether the deletion succeeded
    """
    import cv2

    meta = load_segmentation_meta()
    work_mask = (
        _mask_for_display(storage_mask, slice_index, aligned=aligned)
        if aligned
        else storage_mask
    )
    comp_id = _resolve_component_id_at_point(work_mask, label_id, x, y)
    if not comp_id:
        return False

    if not aligned or meta.get("maskCoordinateSpace", "display") != "native":
        return _clear_component_on_mask(storage_mask, label_id, comp_id)

    shift_x, shift_y = get_slice_shift(_current_stack(), slice_index)
    scaled_x, scaled_y = _scale_shift_to_mask(meta, shift_x, shift_y)
    binary = (work_mask == int(label_id)).astype(np.uint8)
    _num_labels, labels_im = cv2.connectedComponents(binary)
    comp_mask = labels_im == comp_id
    ys, xs = np.where(comp_mask)
    cleared = False
    for dy, dx in zip(ys, xs):
        sy = int(dy) - scaled_y
        sx = int(dx) - scaled_x
        if 0 <= sy < storage_mask.shape[0] and 0 <= sx < storage_mask.shape[1]:
            if int(storage_mask[sy, sx]) == int(label_id):
                storage_mask[sy, sx] = 0
                cleared = True
    return cleared

def delete_slice_mask_object(slice_index, label_id, component_id):
    """
    Delete one connected-component object of the given label from the mask.

    Args:
        slice_index (int): slice index
        label_id (int): annotation type ID
        component_id (int): connected-component ID (cv2.connectedComponents)

    Returns:
        dict: updated metadata
    """
    import cv2

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        raise ValueError("No objects to delete on the current slice")

    target_label = int(label_id)
    target_comp = int(component_id)
    binary = (mask == target_label).astype(np.uint8)
    if not np.any(binary):
        raise ValueError("Object does not exist")

    num_labels, labels_im = cv2.connectedComponents(binary)
    if target_comp < 1 or target_comp >= num_labels:
        raise ValueError("Object does not exist")

    mask = mask.copy()
    mask[labels_im == target_comp] = 0
    return save_mask_array(slice_index, mask)

def delete_slice_mask_objects_batch(slice_index, items, aligned=False):
    """
    Delete several connected-component objects from the mask (single disk write).

    Args:
        slice_index (int): slice index
        items (list): [{label_id, component_id}] or [{label_id, x, y}]
        aligned (bool): whether x, y are aligned-preview canvas coordinates

    Returns:
        dict: updated metadata
    """
    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    if not items:
        raise ValueError("Select objects to delete")

    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        raise ValueError("No objects to delete on the current slice")

    mask = mask.copy()
    removed = 0
    for raw in items:
        if not raw:
            continue
        target_label = int(raw.get("label_id") or raw.get("labelId") or 0)
        if target_label < 1:
            continue
        target_comp = int(raw.get("component_id") or raw.get("componentId") or 0)
        px = raw.get("x")
        py = raw.get("y")
        if px is not None and py is not None and target_comp < 1:
            if _delete_component_by_canvas_point(mask, slice_index, target_label, px, py, aligned=aligned):
                removed += 1
            continue
        if target_comp < 1:
            continue
        if _clear_component_on_mask(mask, target_label, target_comp):
            removed += 1

    if removed < 1:
        raise ValueError("No objects were deleted; refresh the list and retry")
    return save_mask_array(slice_index, mask)

def relabel_slice_mask_object(slice_index, label_id, component_id, new_label_id):
    """
    Relabel a mask connected-component object to another annotation type.

    Args:
        slice_index (int): slice index
        label_id (int): current annotation type ID
        component_id (int): connected-component ID
        new_label_id (int): new annotation type ID

    Returns:
        dict: updated metadata
    """
    import cv2

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    target_label = int(label_id)
    target_comp = int(component_id)
    new_id = int(new_label_id)
    if target_label == new_id:
        return meta

    labels = meta.get("labels") or []
    if labels and not any(int(item.get("id")) == new_id for item in labels):
        raise ValueError("Target annotation type does not exist")

    mask = load_mask_array(slice_index)
    if mask is None or not np.any(mask):
        raise ValueError("No objects to modify on the current slice")

    binary = (mask == target_label).astype(np.uint8)
    if not np.any(binary):
        raise ValueError("Object does not exist")

    num_labels, labels_im = cv2.connectedComponents(binary)
    if target_comp < 1 or target_comp >= num_labels:
        raise ValueError("Object does not exist")

    mask = mask.copy()
    mask[labels_im == target_comp] = new_id
    return save_mask_array(slice_index, mask)

