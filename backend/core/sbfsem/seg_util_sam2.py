"""seg_util_sam2 — split from segmentation_util (behavior unchanged)"""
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

from core.sbfsem.seg_util_common import _current_stack, get_active_label_id, init_segmentation, load_segmentation_meta
from core.sbfsem.seg_util_mask import _mask_for_display, _mask_for_storage, get_mask_stats, load_mask_array, save_mask_array
from core.sbfsem.seg_util_roi import _read_full_slice_array

def _xal_predict_rgb(rgb_image, model_id, params):
    """Write an RGB image to a temp file, then call the local XAL predict_image (its signature takes a file path)

    Args:
        rgb_image: PIL image or ndarray
        model_id (str): XAL model ID
        params (dict): predict parameters

    Returns:
        dict: XAL predict_image result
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
        return xal_server_client.predict_image(tmp.name, model_id, params)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass

def _resolve_sam2_merge_mode(
    existing_mask,
    points,
    image_width,
    image_height,
    paint_id,
    requested_merge="union",
    allow_existing_replace=True
):
    """
    Decide how the SAM2 result is merged with the existing mask: by default only blank pixels are filled; a click on an existing annotation of the same type allows replacing that type.

    Args:
        existing_mask (numpy.ndarray): existing mask
        points (list): SAM2 prompt points
        image_width (int): full image width
        image_height (int): full image height
        paint_id (int): annotation type ID being written
        requested_merge (str): merge mode requested by the client
        allow_existing_replace (bool): when False, never overwrite even if the point is on a same-type annotation (non-instant click)

    Returns:
        str: union or replace
    """
    if allow_existing_replace and _sam2_foreground_click_on_same_label(
        existing_mask,
        points,
        image_width,
        image_height,
        paint_id
    ):
        return "replace"
    if requested_merge == "replace":
        return "replace"
    return "union"

def _merge_label_region(combined, region_binary, paint_id, merge="union"):
    """
    Write the new annotation region into the multi-label mask; never overwrites existing annotation types different from paint_id.

    Args:
        combined (numpy.ndarray): copy of the existing mask
        region_binary (numpy.ndarray): binary mask of the new region (>0 means pixels to write)
        paint_id (int): annotation type ID
        merge (str): replace may update same-type pixels; union only fills blank pixels

    Returns:
        numpy.ndarray: merged mask
    """
    region = region_binary > 0
    label_value = int(paint_id)
    empty = combined == 0
    same_label = combined == label_value
    other_label = (combined > 0) & (~same_label)
    if merge == "union":
        combined[region & empty] = label_value
    else:
        combined[region & (empty | same_label) & (~other_label)] = label_value
    return combined

def _image_point_to_mask_xy(point_x, point_y, mask_width, mask_height, image_width, image_height):
    """
    Map full-image coordinates to mask pixel indices.

    Args:
        point_x (int | float): full-image X
        point_y (int | float): full-image Y
        mask_width (int): mask width
        mask_height (int): mask height
        image_width (int): full image width
        image_height (int): full image height

    Returns:
        tuple[int, int]: mask coordinates (x, y)
    """
    safe_image_w = max(int(image_width or 1), 1)
    safe_image_h = max(int(image_height or 1), 1)
    scale_x = int(mask_width) / safe_image_w
    scale_y = int(mask_height) / safe_image_h
    mask_x = int(round(float(point_x) * scale_x))
    mask_y = int(round(float(point_y) * scale_y))
    mask_x = max(0, min(int(mask_width) - 1, mask_x))
    mask_y = max(0, min(int(mask_height) - 1, mask_y))
    return mask_x, mask_y

def _sam2_foreground_click_on_same_label(existing_mask, points, image_width, image_height, paint_id):
    """
    Check whether a SAM2 foreground point falls on existing annotation pixels of the same type as paint_id.

    Args:
        existing_mask (numpy.ndarray): existing mask of the current slice
        points (list): SAM2 prompt points
        image_width (int): full image width
        image_height (int): full image height
        paint_id (int): annotation type ID being written

    Returns:
        bool: True if any foreground point falls on a same-type annotated region
    """
    if existing_mask is None or not np.any(existing_mask):
        return False
    target_label = int(paint_id)
    mask_height, mask_width = existing_mask.shape[:2]
    foreground_points = [
        point for point in (points or [])
        if int(point.get("label", 1)) == 1
    ]
    check_points = foreground_points or list(points or [])
    for point in check_points:
        mask_x, mask_y = _image_point_to_mask_xy(
            point["x"],
            point["y"],
            mask_width,
            mask_height,
            image_width,
            image_height
        )
        if int(existing_mask[mask_y, mask_x]) == target_label:
            return True
    return False

def _sam2_foreground_click_on_existing(existing_mask, points, image_width, image_height):
    """
    Check whether a SAM2 foreground point falls on existing annotation pixels.

    Args:
        existing_mask (numpy.ndarray): existing mask of the current slice
        points (list): SAM2 prompt points
        image_width (int): full image width
        image_height (int): full image height

    Returns:
        bool: True if any foreground point falls on an annotated region
    """
    if existing_mask is None or not np.any(existing_mask):
        return False
    mask_height, mask_width = existing_mask.shape[:2]
    foreground_points = [
        point for point in (points or [])
        if int(point.get("label", 1)) == 1
    ]
    check_points = foreground_points or list(points or [])
    for point in check_points:
        mask_x, mask_y = _image_point_to_mask_xy(
            point["x"],
            point["y"],
            mask_width,
            mask_height,
            image_width,
            image_height
        )
        if existing_mask[mask_y, mask_x] > 0:
            return True
    return False

def _carve_labeled_pixels_from_sam2_mask(
    binary_mask,
    existing_mask,
    points,
    image_width,
    image_height,
    paint_id,
    allow_existing_replace=True
):
    """
    Exclude existing annotations from the new SAM2 region so other annotation types are not swallowed.

    Rules:
        1. Pixels of other types (different from paint_id) are always excluded from the new region and never overwritten.
        2. Same-type pixels are kept only if allow_existing_replace is set and a foreground point falls on the same-type region (treated as an intentional edit);
           otherwise they are excluded too (non-instant clicks never overwrite existing annotations).

    Args:
        binary_mask (numpy.ndarray): SAM2 binary region (>0 is foreground)
        existing_mask (numpy.ndarray): existing mask in the same coordinate system as binary_mask
        points (list): SAM2 prompt points
        image_width (int): full image width
        image_height (int): full image height
        paint_id (int): annotation type ID being written
        allow_existing_replace (bool): whether existing same-type regions may be modified (True for instant clicks)

    Returns:
        numpy.ndarray: processed binary region
    """
    if binary_mask is None or existing_mask is None:
        return binary_mask
    if not np.any(existing_mask):
        return binary_mask

    target_label = int(paint_id)
    carved = binary_mask.copy()
    # Always exclude other annotation types so the new segmentation does not swallow other cells
    other_label = (existing_mask > 0) & (existing_mask != target_label)
    carved[other_label & (carved > 0)] = 0

    # Same-type region: keep only if replacement is allowed and the click falls on the same type; otherwise exclude too
    keep_same_label = allow_existing_replace and _sam2_foreground_click_on_same_label(
        existing_mask,
        points,
        image_width,
        image_height,
        target_label
    )
    if not keep_same_label:
        same_label = existing_mask == target_label
        carved[same_label & (carved > 0)] = 0
    return carved

def _decode_rough_mask_png(rough_mask_png, target_width, target_height, placement_box=None):
    """
    Decode the rough-range PNG (Base64) sent by the front end into a binary mask.

    Args:
        rough_mask_png (str): PNG Base64 string
        target_width (int): target width
        target_height (int): target height
        placement_box (list | None): full-image coordinates [x1, y1, x2, y2]; if the PNG is only a crop of this rectangle, it is pasted back into the full image

    Returns:
        numpy.ndarray: uint8 binary mask (0/1)
    """
    if not rough_mask_png:
        raise ValueError("Rough-range mask is empty")
    payload = rough_mask_png.strip()
    if "," in payload:
        payload = payload.split(",", 1)[1]
    raw = base64.b64decode(payload)
    image = Image.open(BytesIO(raw)).convert("L")
    mask_array = np.asarray(image, dtype=np.uint8)
    mask_h, mask_w = mask_array.shape[:2]
    if mask_w == target_width and mask_h == target_height:
        return (mask_array > 0).astype(np.uint8)

    if placement_box and len(placement_box) >= 4:
        x1 = int(max(0, min(target_width, placement_box[0])))
        y1 = int(max(0, min(target_height, placement_box[1])))
        x2 = int(max(0, min(target_width, placement_box[2])))
        y2 = int(max(0, min(target_height, placement_box[3])))
        expect_w = max(1, x2 - x1)
        expect_h = max(1, y2 - y1)
        if mask_w != expect_w or mask_h != expect_h:
            mask_array = np.asarray(
                image.resize((expect_w, expect_h), Image.Resampling.NEAREST),
                dtype=np.uint8
            )
        full = np.zeros((target_height, target_width), dtype=np.uint8)
        patch = (mask_array > 0).astype(np.uint8)
        full[y1:y2, x1:x2] = patch[: expect_h, : expect_w]
        return full

    if mask_array.shape != (target_height, target_width):
        mask_array = np.asarray(
            image.resize((target_width, target_height), Image.Resampling.NEAREST),
            dtype=np.uint8
        )
    return (mask_array > 0).astype(np.uint8)

def sam2_segment_mask(
    stack_dir,
    slice_index,
    points=None,
    aligned=False,
    merge="union",
    label_id=None,
    prompt_type="point",
    box=None,
    rough_mask_png=None,
    allow_existing_replace=True
):
    """
    Use SAM2 to generate a segmentation mask on the whole slice (remote XAL-Server preferred).

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        points (list | None): full-image pixel coordinate points with x, y, label
        aligned (bool): whether to apply alignment
        merge (str): replace overwrites old types at the same position; union only fills blank areas
        label_id (int | None): annotation type ID written into the mask
        prompt_type (str): point / box / mask
        box (list | None): full-image rectangle [x1, y1, x2, y2]
        rough_mask_png (str | None): rough-range mask PNG Base64
        allow_existing_replace (bool): whether to overwrite existing same-type annotations (True for instant clicks, False for manual clicks)

    Returns:
        dict: updated metadata
    """
    prompt_type = (prompt_type or "point").strip().lower()
    if prompt_type == "mask" or rough_mask_png:
        prompt_type = "mask"
    elif prompt_type == "box" or box:
        prompt_type = "box"

    if getattr(config, "XANYLABELING_SERVER_ENABLED", False):
        try:
            return xal_sam2_segment_mask(
                stack_dir,
                slice_index,
                points,
                aligned,
                merge,
                label_id=label_id,
                prompt_type=prompt_type,
                box=box,
                rough_mask_png=rough_mask_png,
                allow_existing_replace=allow_existing_replace
            )
        except RuntimeError as error:
            message = str(error)
            if "XAL" not in message and "SAM2" not in message:
                raise

    from core.sbfsem.sam2_util import get_cached_slice_gray, predict_mask_for_slice_prompt

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        meta = init_segmentation(stack_dir, slice_index)

    def _load_gray(target_slice, use_aligned):
        return _read_full_slice_array(stack_dir, target_slice, use_aligned)

    image_array = get_cached_slice_gray(slice_index, aligned, _load_gray)
    image_height, image_width = image_array.shape[:2]

    rough_mask = None
    if prompt_type == "mask":
        rough_mask = _decode_rough_mask_png(
            rough_mask_png,
            image_width,
            image_height,
            placement_box=box
        )
    elif prompt_type == "box":
        if not box or len(box) < 4:
            raise ValueError("Invalid rectangle parameters")
    elif not points:
        raise ValueError("At least one prompt point, rectangle or rough-range mask is required")

    for point in points or []:
        if point["x"] >= image_width or point["y"] >= image_height:
            raise ValueError("Prompt point is outside the image")

    new_mask, carve_points = predict_mask_for_slice_prompt(
        image_array,
        slice_index,
        aligned,
        meta["maskWidth"],
        meta["maskHeight"],
        points=points,
        box=box if prompt_type == "box" else None,
        rough_mask=rough_mask
    )

    paint_id = int(label_id or get_active_label_id(meta) or 1)
    binary_mask = (new_mask > 0).astype(np.uint8)
    existing = load_mask_array(slice_index)
    if existing is None:
        existing = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)

    existing_for_merge = (
        _mask_for_display(existing, slice_index, aligned=True)
        if aligned
        else existing
    )
    binary_mask = _carve_labeled_pixels_from_sam2_mask(
        binary_mask,
        existing_for_merge,
        carve_points,
        image_width,
        image_height,
        paint_id,
        allow_existing_replace=allow_existing_replace
    )
    effective_merge = _resolve_sam2_merge_mode(
        existing_for_merge,
        carve_points or points or [],
        image_width,
        image_height,
        paint_id,
        merge,
        allow_existing_replace=allow_existing_replace
    )
    combined = existing_for_merge.copy()
    combined = _merge_label_region(combined, binary_mask, paint_id, effective_merge)
    new_mask = _mask_for_storage(combined, slice_index, from_aligned_display=aligned)
    return save_mask_array(slice_index, new_mask)

def _shapes_to_mask_array(shapes, predict_width, predict_height, target_width, target_height):
    """
    Rasterize the polygon contours returned by XAL into a mask array.

    Args:
        shapes (list): XAL shapes list
        predict_width (int): inference image width
        predict_height (int): inference image height
        target_width (int): target mask width
        target_height (int): target mask height

    Returns:
        numpy.ndarray: binary mask
    """
    from PIL import ImageDraw

    from services import xal_server_client

    mask_image = Image.new("L", (predict_width, predict_height), 0)
    draw = ImageDraw.Draw(mask_image)
    for shape in shapes or []:
        polygon = xal_server_client.shape_to_polygon(shape)
        if polygon and len(polygon) >= 3:
            draw.polygon([(point[0], point[1]) for point in polygon], fill=255)
    if (predict_width, predict_height) != (target_width, target_height):
        mask_image = mask_image.resize(
            (target_width, target_height),
            Image.Resampling.NEAREST
        )
    return np.asarray(mask_image, dtype=np.uint8)

def _encode_rgb_for_upload(rgb_image):
    """
    Encode an RGB image into upload bytes, JPEG by default (small and fast to encode, lowering click latency).

    Args:
        rgb_image (PIL.Image | numpy.ndarray): RGB image

    Returns:
        bytes: encoded image bytes (JPEG or PNG)
    """
    if isinstance(rgb_image, np.ndarray):
        pil_image = Image.fromarray(rgb_image)
    else:
        pil_image = rgb_image
    if pil_image.mode != "RGB":
        pil_image = pil_image.convert("RGB")

    upload_format = str(getattr(config, "XAL_UPLOAD_IMAGE_FORMAT", "JPEG")).upper()
    buffer = BytesIO()
    if upload_format == "PNG":
        # PNG uses the lowest compression level for encoding speed
        pil_image.save(buffer, format="PNG", compress_level=1)
    else:
        quality = int(getattr(config, "XAL_UPLOAD_JPEG_QUALITY", 90))
        pil_image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()

def _resolve_segmentation_image_size(meta, stack_dir, slice_index):
    """
    Read the full-image width and height used for segmentation (meta preferred, to avoid reading the whole image).

    Args:
        meta (dict): segmentation metadata
        stack_dir (Path): stack directory
        slice_index (int): slice index

    Returns:
        tuple[int, int]: image_width, image_height
    """
    image_width = int(meta.get("imageWidth") or 0)
    image_height = int(meta.get("imageHeight") or 0)
    if image_width > 0 and image_height > 0:
        return image_width, image_height
    slice_path = get_slice_path(stack_dir, slice_index)
    with Image.open(slice_path) as image:
        return int(image.width), int(image.height)

def _resolve_sam2_xal_preview_image(stack_id, slice_index, aligned):
    """
    Get the path of the preview JPEG used for SAM2 interactive inference (same as the annotation page: disk cache + default display parameters).

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        aligned (bool): whether to preview the aligned image

    Returns:
        tuple[str, int, int]: absolute path, preview width, preview height
    """
    from core.sbfsem.image_util import get_slice_shift
    from core.sbfsem.preview_cache import (
        DEFAULT_PREVIEW_GAMMA,
        DEFAULT_PREVIEW_HIGH,
        DEFAULT_PREVIEW_LOW,
        DEFAULT_PREVIEW_MODE,
        DEFAULT_PREVIEW_SHARPEN,
        build_slice_preview_cached,
        default_preview_cache_width,
        preview_cache_path,
    )

    preview_width = default_preview_cache_width()
    shift_x, shift_y = get_slice_shift(stack_id, slice_index) if aligned else (0, 0)
    build_slice_preview_cached(
        stack_id,
        slice_index,
        preview_width,
        DEFAULT_PREVIEW_LOW,
        DEFAULT_PREVIEW_HIGH,
        DEFAULT_PREVIEW_GAMMA,
        DEFAULT_PREVIEW_SHARPEN,
        DEFAULT_PREVIEW_MODE,
        aligned,
        shift_x,
        shift_y,
    )
    cache_path = preview_cache_path(stack_id, slice_index, preview_width, aligned=aligned)
    if not cache_path.is_file():
        raise RuntimeError("Cannot generate the SAM2 preview image, please try again later")
    with Image.open(cache_path) as image:
        width, height = image.size
    return str(cache_path), int(width), int(height)

def _scale_sam2_coord_to_preview(value, image_size, preview_size):
    """Scale a full-image coordinate component to the preview coordinate system."""
    if image_size <= 0:
        return float(value)
    return float(value) * float(preview_size) / float(image_size)

def _scale_sam2_box_to_preview(box, image_width, image_height, preview_width, preview_height):
    """
    Scale a full-image rectangle to preview coordinates.

    Args:
        box (list): [x1, y1, x2, y2] full-image coordinates
        image_width/image_height: full image size
        preview_width/preview_height: preview image size

    Returns:
        list[float]: rectangle in preview coordinates
    """
    if not box or len(box) < 4:
        return None
    return [
        _scale_sam2_coord_to_preview(box[0], image_width, preview_width),
        _scale_sam2_coord_to_preview(box[1], image_height, preview_height),
        _scale_sam2_coord_to_preview(box[2], image_width, preview_width),
        _scale_sam2_coord_to_preview(box[3], image_height, preview_height),
    ]

def _scale_sam2_points_to_preview(points, image_width, image_height, preview_width, preview_height):
    """
    Scale full-image prompt points to preview coordinates.

    Args:
        points (list): point list with x, y, label
        image_width/image_height: full image size
        preview_width/preview_height: preview image size

    Returns:
        list[dict]: points in preview coordinates
    """
    scaled = []
    for point in points or []:
        scaled.append({
            "x": _scale_sam2_coord_to_preview(point["x"], image_width, preview_width),
            "y": _scale_sam2_coord_to_preview(point["y"], image_height, preview_height),
            "label": point.get("label", 1),
        })
    return scaled

def xal_sam2_segment_mask(
    stack_dir,
    slice_index,
    points=None,
    aligned=False,
    merge="replace",
    model_id=None,
    label_id=None,
    prompt_type="point",
    box=None,
    rough_mask_png=None,
    allow_existing_replace=True
):
    """
    Call the remote SAM2 through X-AnyLabeling-Server to generate a segmentation mask on the whole slice.

    Args:
        stack_dir (Path): image stack directory
        slice_index (int): slice index
        points (list | None): full-image pixel coordinate points
        aligned (bool): whether to apply alignment
        merge (str): replace overwrites old types at the same position; union only fills blank areas
        model_id (str): XAL model ID
        label_id (int | None): annotation type ID written into the mask
        prompt_type (str): point / box / mask
        box (list | None): full-image rectangle
        rough_mask_png (str | None): rough-range mask PNG Base64
        allow_existing_replace (bool): whether to overwrite existing same-type annotations (True for instant clicks, False for manual clicks)

    Returns:
        dict: updated metadata
    """
    from services import xal_server_client

    status = xal_server_client.probe_status()
    if not status.get("reachable") or not status.get("healthy"):
        raise RuntimeError(status.get("message") or "Local XAL-Server is unreachable, please check that 127.0.0.1:8008 is running")

    model_id = model_id or getattr(
        config,
        "SBFSEM_SAM2_DEFAULT_MODEL",
        getattr(config, "XAL_INTERACTIVE_DEFAULT_MODEL_ID", "sam2_hiera_tiny"),
    )
    loaded_models = status.get("model_ids") or []
    if model_id not in loaded_models:
        sam2_models = [
            mid for mid in loaded_models
            if xal_server_client.is_interactive_model(mid)
        ]
        if not sam2_models:
            raise RuntimeError(f"XAL-Server has not loaded the SAM2 interactive model: {model_id}")
        model_id = sam2_models[0]

    meta = load_segmentation_meta()
    if not meta.get("initialized"):
        meta = init_segmentation(stack_dir, slice_index)

    image_width, image_height = _resolve_segmentation_image_size(meta, stack_dir, slice_index)

    prompt_type = (prompt_type or "point").strip().lower()
    if prompt_type == "mask" or rough_mask_png:
        prompt_type = "mask"
    elif prompt_type == "box" or box:
        prompt_type = "box"

    rough_mask = None
    carve_points = list(points or [])
    use_preview = bool(getattr(config, "SBFSEM_SAM2_USE_PREVIEW_INFERENCE", True))

    if use_preview:
        from core.sbfsem.sam2_util import _clip_mask_to_rough_region, _mask_centroid_point

        stack_id = _current_stack()
        preview_path, preview_w, preview_h = _resolve_sam2_xal_preview_image(
            stack_id,
            slice_index,
            aligned
        )
        if prompt_type == "mask":
            rough_mask = _decode_rough_mask_png(
                rough_mask_png,
                image_width,
                image_height,
                placement_box=box
            )
            centroid = _mask_centroid_point(rough_mask)
            carve_points = carve_points or [centroid]
            if not box:
                ys, xs = np.where(rough_mask > 0)
                box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
            preview_rect = _scale_sam2_box_to_preview(
                box, image_width, image_height, preview_w, preview_h
            )
            predict_params = xal_server_client.build_interactive_predict_params(
                "rectangle",
                rect=preview_rect
            )
        elif prompt_type == "box":
            if not box or len(box) < 4:
                raise ValueError("Invalid rectangle parameters")
            preview_rect = _scale_sam2_box_to_preview(
                box, image_width, image_height, preview_w, preview_h
            )
            carve_points = carve_points or [{
                "x": int(round((box[0] + box[2]) / 2)),
                "y": int(round((box[1] + box[3]) / 2)),
                "label": 1
            }]
            predict_params = xal_server_client.build_interactive_predict_params(
                "rectangle",
                rect=preview_rect
            )
        else:
            if not points:
                raise ValueError("At least one prompt point, rectangle or rough-range mask is required")
            for point in points:
                if point["x"] >= image_width or point["y"] >= image_height:
                    raise ValueError("Prompt point is outside the image")
            scaled_points = _scale_sam2_points_to_preview(
                points,
                image_width,
                image_height,
                preview_w,
                preview_h
            )
            carve_points = points
            predict_params = xal_server_client.build_interactive_predict_params(
                "point",
                [[point["x"], point["y"]] for point in scaled_points],
                [point["label"] for point in scaled_points]
            )
        predict_result = xal_server_client.predict_image(preview_path, model_id, predict_params)
        if not predict_result.get("ok"):
            raise RuntimeError(predict_result.get("message") or "XAL-Server SAM2 inference failed")
        shapes = xal_server_client.normalize_predict_shapes(predict_result.get("shapes") or [])
        if not shapes:
            raise RuntimeError("SAM2 returned no valid contour, please adjust the foreground/background points")
        image_mask = _shapes_to_mask_array(
            shapes,
            preview_w,
            preview_h,
            image_width,
            image_height
        )
        if rough_mask is not None:
            image_mask = _clip_mask_to_rough_region(image_mask, rough_mask)
    else:
        from core.sbfsem.sam2_util import (
            expand_mask_to_image,
            get_cached_slice_gray,
            prepare_sam2_input,
            prepare_sam2_input_from_box,
            prepare_sam2_input_from_mask,
            _clip_mask_to_rough_region,
            _mask_centroid_point,
        )

        def _load_gray(target_slice, use_aligned):
            return _read_full_slice_array(stack_dir, target_slice, use_aligned)

        image_array = get_cached_slice_gray(slice_index, aligned, _load_gray)
        image_height, image_width = image_array.shape[:2]

        if prompt_type == "mask":
            rough_mask = _decode_rough_mask_png(
                rough_mask_png,
                image_width,
                image_height,
                placement_box=box
            )
            rgb_image, box_predict, crop_context, _rough_crop = prepare_sam2_input_from_mask(
                image_array,
                rough_mask,
                slice_index,
                aligned
            )
            centroid = _mask_centroid_point(rough_mask)
            carve_points = carve_points or [centroid]
            predict_params = xal_server_client.build_interactive_predict_params(
                "rectangle",
                rect=box_predict
            )
        elif prompt_type == "box":
            if not box or len(box) < 4:
                raise ValueError("Invalid rectangle parameters")
            rgb_image, box_predict, crop_context = prepare_sam2_input_from_box(
                image_array,
                box,
                slice_index,
                aligned
            )
            carve_points = carve_points or [{
                "x": int(round((crop_context["box"][0] + crop_context["box"][2]) / 2)),
                "y": int(round((crop_context["box"][1] + crop_context["box"][3]) / 2)),
                "label": 1
            }]
            predict_params = xal_server_client.build_interactive_predict_params(
                "rectangle",
                rect=box_predict
            )
        else:
            if not points:
                raise ValueError("At least one prompt point, rectangle or rough-range mask is required")
            for point in points:
                if point["x"] >= image_width or point["y"] >= image_height:
                    raise ValueError("Prompt point is outside the image")
            rgb_image, scaled_points, crop_context = prepare_sam2_input(
                image_array,
                points,
                slice_index,
                aligned
            )
            carve_points = points
            predict_params = xal_server_client.build_interactive_predict_params(
                "point",
                [[point["x"], point["y"]] for point in scaled_points],
                [point["label"] for point in scaled_points]
            )
        predict_width = int(crop_context["predict_w"])
        predict_height = int(crop_context["predict_h"])
        predict_result = _xal_predict_rgb(rgb_image, model_id, predict_params)
        if not predict_result.get("ok"):
            raise RuntimeError(predict_result.get("message") or "XAL-Server SAM2 inference failed")
        shapes = predict_result.get("shapes") or []
        if not shapes:
            raise RuntimeError("SAM2 returned no valid contour, please adjust the foreground/background points")
        predict_mask = _shapes_to_mask_array(
            shapes,
            predict_width,
            predict_height,
            predict_width,
            predict_height
        )
        image_mask = expand_mask_to_image(
            predict_mask,
            crop_context,
            image_width,
            image_height
        )
        if rough_mask is not None:
            image_mask = _clip_mask_to_rough_region(image_mask, rough_mask)

    if image_mask.shape != (meta["maskHeight"], meta["maskWidth"]):
        image_mask = np.asarray(
            Image.fromarray(image_mask, mode="L").resize(
                (meta["maskWidth"], meta["maskHeight"]),
                Image.Resampling.NEAREST
            )
        )
    new_mask = image_mask

    paint_id = int(label_id or get_active_label_id(meta) or 1)
    binary_mask = (new_mask > 0).astype(np.uint8)
    existing = load_mask_array(slice_index)
    if existing is None:
        existing = np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)

    existing_for_merge = (
        _mask_for_display(existing, slice_index, aligned=True)
        if aligned
        else existing
    )
    binary_mask = _carve_labeled_pixels_from_sam2_mask(
        binary_mask,
        existing_for_merge,
        carve_points,
        image_width,
        image_height,
        paint_id,
        allow_existing_replace=allow_existing_replace
    )
    effective_merge = _resolve_sam2_merge_mode(
        existing_for_merge,
        carve_points or points or [],
        image_width,
        image_height,
        paint_id,
        merge,
        allow_existing_replace=allow_existing_replace
    )
    combined = existing_for_merge.copy()
    combined = _merge_label_region(combined, binary_mask, paint_id, effective_merge)
    new_mask = _mask_for_storage(combined, slice_index, from_aligned_display=aligned)
    result = save_mask_array(slice_index, new_mask)
    result["sam2Backend"] = "xal_server"
    result["sam2ModelId"] = model_id
    result["sam2InferenceMode"] = "preview_xal" if use_preview else "full_slice_xal"
    result["maskStats"] = get_mask_stats(slice_index)
    return result

