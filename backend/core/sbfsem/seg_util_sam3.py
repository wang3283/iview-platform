"""seg_util_sam3 — split from segmentation_util (behavior unchanged)"""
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

from core.sbfsem.seg_util_common import _scale_exemplar_shapes, _scale_polygon_shapes, init_segmentation, load_segmentation_meta, save_segmentation_meta
from core.sbfsem.seg_util_mask import _mask_for_display, _mask_for_storage, get_mask_stats, load_mask_array, save_mask_array
from core.sbfsem.seg_util_preview import _stretch_gray_to_rgb
from core.sbfsem.seg_util_roi import _read_full_slice_array
from core.sbfsem.seg_util_sam2 import _encode_rgb_for_upload, _merge_label_region, _shapes_to_mask_array

def _xal_predict_sam3(rgb_image, exemplar_shapes, sam3_model_id, conf_threshold):
    """Write the RGB image to a temporary file and call the local model service SAM3 exemplar expansion

    Args:
        rgb_image: PIL image or ndarray
        exemplar_shapes (list): exemplar shapes (inference coordinate system)
        sam3_model_id (str): SAM3 model ID
        conf_threshold (float): confidence threshold

    Returns:
        dict: predict_sam3_exemplar result
    """
    from services import xal_server_client

    data = _encode_rgb_for_upload(rgb_image)
    tmp = tempfile.NamedTemporaryFile(
        suffix=".jpg" if str(getattr(config, "XAL_UPLOAD_IMAGE_FORMAT", "JPEG")).upper() != "PNG" else ".png",
        delete=False,
    )
    try:
        tmp.write(data)
        tmp.close()
        return xal_server_client.predict_sam3_exemplar(
            tmp.name,
            exemplar_shapes,
            sam3_model_id=sam3_model_id,
            conf_threshold=conf_threshold,
        )
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass

def _prepare_sam3_inference_rgb(image_array, roi=None):
    """
    Convert a grayscale slice (or ROI crop) into RGB for SAM3 inference and downsample it per configuration.

    Args:
        image_array (numpy.ndarray): full grayscale image
        roi (dict | None): optional work area {x, y, width, height} (full-image pixels)

    Returns:
        tuple: (PIL RGB image, inference scale, inference width, inference height, ROI top-left offset (ox, oy))
    """
    from PIL import Image

    image_height, image_width = image_array.shape[:2]
    offset_x = 0
    offset_y = 0
    work_array = image_array
    if roi and int(roi.get("width") or 0) > 0 and int(roi.get("height") or 0) > 0:
        offset_x = int(max(0, min(int(roi["x"]), image_width - 1)))
        offset_y = int(max(0, min(int(roi["y"]), image_height - 1)))
        roi_width = int(max(1, min(int(roi["width"]), image_width - offset_x)))
        roi_height = int(max(1, min(int(roi["height"]), image_height - offset_y)))
        work_array = image_array[offset_y:offset_y + roi_height, offset_x:offset_x + roi_width]

    work_height, work_width = work_array.shape[:2]
    max_size = int(getattr(config, "SAM3_MAX_IMAGE_SIZE", 4096))
    infer_scale = min(1.0, max_size / max(work_height, work_width, 1))
    rgb_image = _stretch_gray_to_rgb(work_array)
    predict_width = work_width
    predict_height = work_height
    if infer_scale < 0.9999:
        predict_width = max(1, int(round(work_width * infer_scale)))
        predict_height = max(1, int(round(work_height * infer_scale)))
        rgb_image = rgb_image.resize(
            (predict_width, predict_height),
            Image.Resampling.LANCZOS
        )
    return rgb_image, infer_scale, predict_width, predict_height, (offset_x, offset_y)

def _shift_exemplar_shapes(exemplar_shapes, offset_x, offset_y):
    """
    Translate exemplar shapes into ROI-local coordinates.

    Args:
        exemplar_shapes (list): exemplars in full-image coordinates
        offset_x (int): ROI top-left X
        offset_y (int): ROI top-left Y

    Returns:
        list: exemplars in local coordinates
    """
    shifted = []
    for shape in exemplar_shapes or []:
        points = shape.get("points") or []
        shifted.append({
            **shape,
            "points": [
                [float(point[0]) - offset_x, float(point[1]) - offset_y]
                for point in points
            ],
        })
    return shifted

def _offset_polygon_shapes(shapes, offset_x, offset_y):
    """
    Translate predicted polygons back to full-image coordinates.

    Args:
        shapes (list): ROI-local shapes
        offset_x (int): ROI top-left X
        offset_y (int): ROI top-left Y

    Returns:
        list: shapes in full-image coordinates
    """
    output = []
    for shape in shapes or []:
        points = shape.get("points") or []
        output.append({
            **shape,
            "shape_type": "polygon",
            "points": [
                [float(point[0]) + offset_x, float(point[1]) + offset_y]
                for point in points
            ],
        })
    return output

def _normalize_sam3_roi(roi):
    """
    Normalize the SAM3 work area (rectangle / ellipse / arbitrary polygon) and compute its bounding rectangle.

    Args:
        roi (dict | None): raw ROI

    Returns:
        dict | None: normalized ROI
    """
    if not roi:
        return None
    shape_type = (roi.get("shape_type") or roi.get("shapeType") or "rectangle").lower()
    points = roi.get("points") or []
    if shape_type == "polygon":
        if len(points) < 3:
            raise ValueError("A polygon work area needs at least 3 vertices")
        xs = [float(point[0]) for point in points]
        ys = [float(point[1]) for point in points]
        x = int(min(xs))
        y = int(min(ys))
        width = int(max(xs) - x)
        height = int(max(ys) - y)
        if width < 1 or height < 1:
            raise ValueError("Invalid polygon work area")
        normalized_points = [[float(px), float(py)] for px, py in points]
    else:
        if shape_type not in ("rectangle", "ellipse"):
            shape_type = "rectangle"
        x = int(roi.get("x") or 0)
        y = int(roi.get("y") or 0)
        width = int(roi.get("width") or 0)
        height = int(roi.get("height") or 0)
        normalized_points = None
    if width <= 0 or height <= 0:
        return None
    return {
        "shape_type": shape_type,
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "points": normalized_points,
    }

def _build_sam3_roi_binary_mask(roi, image_width, image_height):
    """
    Generate a full-image binary mask from the SAM3 work area shape.

    Args:
        roi (dict): normalized ROI
        image_width (int): full image width
        image_height (int): full image height

    Returns:
        numpy.ndarray: 255 marks the inside of the work area
    """
    import numpy as np
    from PIL import Image, ImageDraw

    normalized = _normalize_sam3_roi(roi)
    if not normalized:
        return np.zeros((image_height, image_width), dtype=np.uint8)
    mask_image = Image.new("L", (image_width, image_height), 0)
    draw = ImageDraw.Draw(mask_image)
    shape_type = normalized["shape_type"]
    x = normalized["x"]
    y = normalized["y"]
    width = normalized["width"]
    height = normalized["height"]
    if shape_type == "polygon" and normalized.get("points"):
        polygon = [(point[0], point[1]) for point in normalized["points"]]
        draw.polygon(polygon, fill=255)
    elif shape_type == "ellipse":
        draw.ellipse([x, y, x + width, y + height], fill=255)
    else:
        draw.rectangle([x, y, x + width, y + height], fill=255)
    return np.asarray(mask_image, dtype=np.uint8)

def _clip_mask_to_roi(mask_array, roi, image_width, image_height):
    """
    Restrict a mask to the SAM3 work area ROI.

    Args:
        mask_array (numpy.ndarray): full-size binary mask
        roi (dict): work area
        image_width (int): full image width
        image_height (int): full image height

    Returns:
        numpy.ndarray: cropped mask
    """
    import numpy as np

    if not roi:
        return mask_array
    normalized = _normalize_sam3_roi(roi)
    if not normalized:
        return mask_array
    roi_mask = _build_sam3_roi_binary_mask(normalized, image_width, image_height)
    clipped = np.where(roi_mask > 0, mask_array, 0)
    return clipped.astype(mask_array.dtype, copy=False)

def _validate_exemplars_in_roi(exemplar_shapes, roi, image_width, image_height):
    """
    Check that the exemplars lie inside the SAM3 work area.

    Args:
        exemplar_shapes (list): exemplar shapes
        roi (dict): work area
        image_width (int): full image width
        image_height (int): full image height

    Returns:
        None
    """
    from services import xal_server_client

    if not roi:
        return
    normalized = _normalize_sam3_roi(roi)
    if not normalized:
        return
    roi_mask = _build_sam3_roi_binary_mask(
        normalized,
        int(image_width),
        int(image_height),
    )

    def _point_inside(px, py):
        ix = int(round(float(px)))
        iy = int(round(float(py)))
        if ix < 0 or iy < 0 or ix >= roi_mask.shape[1] or iy >= roi_mask.shape[0]:
            return False
        return roi_mask[iy, ix] > 0

    for index, shape in enumerate(exemplar_shapes or [], start=1):
        polygon = xal_server_client.shape_to_polygon(shape)
        if polygon:
            if not all(_point_inside(point[0], point[1]) for point in polygon):
                raise ValueError(f"Exemplar {index} must lie inside the SAM3 work area ROI")
            continue
        bbox = xal_server_client._shape_bbox(shape)
        if not bbox:
            raise ValueError(f"Exemplar {index} is invalid")
        cx = (bbox[0] + bbox[2]) / 2.0
        cy = (bbox[1] + bbox[3]) / 2.0
        if not _point_inside(cx, cy):
            raise ValueError(f"Exemplar {index} must lie inside the SAM3 work area ROI")

def set_sam3_roi(roi):
    """
    Save or clear the work area ROI shared by the whole SAM3 stack.

    Args:
        roi (dict | None): work area, or None to clear

    Returns:
        dict: updated segmentation metadata
    """
    meta = load_segmentation_meta()
    if roi:
        normalized = _normalize_sam3_roi(roi)
        if not normalized:
            meta.pop("sam3Roi", None)
        else:
            stored = {
                "shape_type": normalized["shape_type"],
                "x": normalized["x"],
                "y": normalized["y"],
                "width": normalized["width"],
                "height": normalized["height"],
            }
            if normalized.get("points"):
                stored["points"] = normalized["points"]
            meta["sam3Roi"] = stored
    else:
        meta.pop("sam3Roi", None)
    return save_segmentation_meta(meta)

def resolve_sam3_roi(request_roi=None):
    """
    Resolve the SAM3 work area: request parameter first, otherwise read meta.json.

    Args:
        request_roi (dict | None): ROI in the request

    Returns:
        dict | None: effective ROI
    """
    if request_roi and int(request_roi.get("width") or 0) > 0:
        return _normalize_sam3_roi(request_roi)
    meta = load_segmentation_meta()
    stored = meta.get("sam3Roi")
    if not stored:
        return None
    return _normalize_sam3_roi(stored)

def sam3_exemplar_segment_mask(
    stack_dir,
    slice_index,
    exemplar_shapes,
    aligned=False,
    merge="union",
    label_id=None,
    conf_threshold=0.25,
    model_id=None,
    roi=None,
):
    """
    Expand similar objects from SAM3 exemplars through the model service (remote only, no local model).

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        exemplar_shapes (list): exemplar shapes (full-image pixel coordinates)
        aligned (bool): whether to apply alignment
        merge (str): union only fills blanks; replace overwrites the same positions
        label_id (int | None): annotation type ID written to the mask
        conf_threshold (float): SAM3 confidence threshold
        model_id (str | None): SAM3 model ID
        roi (dict | None): optional SAM3 work area; inference and mask writing happen only inside this rectangle

    Returns:
        dict: updated metadata
    """
    import tempfile
    from pathlib import Path

    import numpy as np
    from PIL import Image

    from services import xal_server_client

    if not getattr(config, "XANYLABELING_SERVER_ENABLED", False):
        raise RuntimeError("SAM3 requires the local model service to be enabled (XANYLABELING_SERVER_ENABLED)")

    if not exemplar_shapes:
        raise ValueError("At least one exemplar box is required")
    if label_id is None:
        raise ValueError("The annotation type label_id to write must be specified")
    max_count = xal_server_client.SAM3_EXEMPLAR_MAX_COUNT
    if len(exemplar_shapes) > max_count:
        raise ValueError(f"At most {max_count} exemplars are allowed")

    status = xal_server_client.probe_status()
    if not status.get("reachable") or not status.get("healthy"):
        raise RuntimeError(status.get("message") or "The local model service is unreachable; make sure it is running")

    model_id = model_id or getattr(
        config,
        "SBFSEM_SAM3_DEFAULT_MODEL",
        "segment_anything_3"
    )
    loaded_models = status.get("model_ids") or []
    if model_id not in loaded_models:
        sam3_models = [
            mid for mid in loaded_models
            if "segment_anything_3" in str(mid).lower()
            or str(mid).lower().endswith("_sam3")
            or str(mid).lower() == "sam3"
        ]
        if not sam3_models:
            raise RuntimeError(f"The model service has not loaded the SAM3 model: {model_id}")
        model_id = sam3_models[0]

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        meta = init_segmentation(stack_dir, slice_index)

    image_array = _read_full_slice_array(stack_dir, slice_index, aligned)
    image_height, image_width = image_array.shape[:2]

    effective_roi = resolve_sam3_roi(roi)
    if effective_roi:
        _validate_exemplars_in_roi(
            exemplar_shapes,
            effective_roi,
            image_width,
            image_height,
        )

    rgb_image, infer_scale, predict_width, predict_height, (roi_offset_x, roi_offset_y) = (
        _prepare_sam3_inference_rgb(image_array, effective_roi)
    )
    local_exemplars = _shift_exemplar_shapes(exemplar_shapes, roi_offset_x, roi_offset_y)
    scaled_exemplars = _scale_exemplar_shapes(local_exemplars, infer_scale)

    predict_result = _xal_predict_sam3(
        rgb_image,
        scaled_exemplars,
        model_id,
        float(conf_threshold),
    )

    if not predict_result.get("ok"):
        raise RuntimeError(predict_result.get("message") or "Model service SAM3 inference failed")

    shapes = predict_result.get("shapes") or []
    if not shapes:
        raise RuntimeError("SAM3 detected no similar objects; adjust the exemplar boxes or confidence")

    inv_scale = 1.0 / infer_scale if infer_scale > 0 else 1.0
    local_shapes = _scale_polygon_shapes(shapes, inv_scale)
    full_shapes = _offset_polygon_shapes(local_shapes, roi_offset_x, roi_offset_y)
    image_mask = _shapes_to_mask_array(
        full_shapes,
        image_width,
        image_height,
        image_width,
        image_height
    )
    image_mask = _clip_mask_to_roi(image_mask, effective_roi, image_width, image_height)
    if image_mask.shape != (meta["maskHeight"], meta["maskWidth"]):
        image_mask = np.asarray(
            Image.fromarray(image_mask, mode="L").resize(
                (meta["maskWidth"], meta["maskHeight"]),
                Image.Resampling.NEAREST
            )
        )

    paint_id = int(label_id)
    if paint_id <= 0:
        raise ValueError("Invalid annotation type label_id")
    binary_mask = (image_mask > 0).astype(np.uint8)
    existing = load_mask_array(slice_index)
    if existing is None:
        existing = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)

    existing_for_merge = (
        _mask_for_display(existing, slice_index, aligned=True)
        if aligned
        else existing
    )
    combined = existing_for_merge.copy()
    combined = _merge_label_region(combined, binary_mask, paint_id, merge or "union")
    new_mask = _mask_for_storage(combined, slice_index, from_aligned_display=aligned)
    result = save_mask_array(slice_index, new_mask)
    result["sam3Backend"] = "xal_server"
    result["sam3ModelId"] = model_id
    result["sam3ShapeCount"] = len(full_shapes)
    result["sam3ExemplarCount"] = len(exemplar_shapes)
    result["sam3DedupRemoved"] = int(predict_result.get("dedup_removed_count") or 0)
    result["sam3RoiUsed"] = effective_roi
    result["maskStats"] = get_mask_stats(slice_index)
    return result

