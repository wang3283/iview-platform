"""
SAM2 assisted segmentation utilities: generate segmentation masks from prompts (points, boxes, rough-area masks) within an ROI
"""

import logging
from collections import OrderedDict

import numpy as np
from PIL import Image

import config

logger = logging.getLogger("emview")

_predictor = None
_predictor_device = ""
_predictor_embedding_key = None

_slice_gray_cache = OrderedDict()
_contrast_bounds_cache = {}


def _resolve_device():
    """
    Resolve the SAM2 inference device.

    Args:
        None

    Returns:
        str: device name
    """
    try:
        import torch
    except ImportError:
        return "cpu"

    device_pref = getattr(config, "SBFSEM_SAM2_DEVICE", "auto")
    if device_pref == "cpu":
        return "cpu"
    if device_pref == "mps" and torch.backends.mps.is_available():
        return "mps"
    if device_pref == "cuda" and torch.cuda.is_available():
        return "cuda"
    if device_pref == "auto":
        if torch.cuda.is_available():
            return "cuda"
        if torch.backends.mps.is_available():
            return "mps"
    return "cpu"


def get_sam2_status():
    """
    Check whether SAM2 is available (the remote model service is preferred).

    Args:
        None

    Returns:
        dict: availability status and description
    """
    if getattr(config, "XANYLABELING_SERVER_ENABLED", False):
        try:
            from services import xal_server_client

            remote_status = xal_server_client.probe_status()
            default_model = getattr(
                config,
                "SBFSEM_SAM2_DEFAULT_MODEL",
                getattr(config, "XAL_INTERACTIVE_DEFAULT_MODEL_ID", "sam2_hiera_tiny"),
            )
            if remote_status.get("reachable") and remote_status.get("healthy"):
                model_ids = remote_status.get("model_ids") or []
                # The local model service probe does not distinguish sam2/sam3; filter SAM2 candidates by interactive models
                sam2_models = [
                    mid for mid in model_ids
                    if xal_server_client.is_interactive_model(mid)
                ]
                chosen_model = default_model if default_model in model_ids else (
                    sam2_models[0] if sam2_models else default_model
                )
                if sam2_models or default_model in model_ids:
                    return {
                        "available": True,
                        "backend": "xal_server",
                        "reason": "Local model service SAM2 ready",
                        "device": remote_status.get("url_hint"),
                        "modelId": chosen_model,
                        "modelsLoaded": remote_status.get("models_loaded"),
                        "sam2ModelIds": sam2_models
                    }
            return {
                "available": False,
                "backend": "xal_server",
                "reason": remote_status.get("message") or "Local model service unreachable; check that 127.0.0.1:8008 is running",
                "device": remote_status.get("url_hint"),
            }
        except Exception as error:
            return {
                "available": False,
                "backend": "xal_server",
                "reason": f"Model service probe failed: {error}",
                "device": ""
            }

    try:
        import torch
    except ImportError:
        return {
            "available": False,
            "reason": "PyTorch is not installed; run: pip install torch",
            "device": ""
        }

    try:
        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor
    except ImportError:
        return {
            "available": False,
            "reason": "sam2 is not installed; run: pip install sam2",
            "device": ""
        }

    from pathlib import Path
    checkpoint = Path(str(getattr(config, "SBFSEM_SAM2_CHECKPOINT", "")))
    if not str(checkpoint) or not checkpoint.exists():
        return {
            "available": False,
            "reason": f"Local SAM2 checkpoint not found: {checkpoint}",
            "device": "",
            "checkpoint": str(checkpoint)
        }

    device = _resolve_device()
    return {
        "available": True,
        "backend": "local",
        "reason": "Local SAM2 ready",
        "device": device,
        "checkpoint": str(checkpoint),
        "modelCfg": getattr(config, "SBFSEM_SAM2_MODEL_CFG", "")
    }


def get_sam3_status():
    """
    Check whether SAM3 exemplar-based expansion is available (remote model service only, no local model).

    Args:
        None

    Returns:
        dict: availability status and description
    """
    if not getattr(config, "XANYLABELING_SERVER_ENABLED", False):
        return {
            "available": False,
            "backend": "disabled",
            "reason": "SAM3 is only supported through the remote model service; enable XANYLABELING_SERVER_ENABLED",
            "device": "",
            "modelId": "",
            "maxExemplarCount": 5,
        }
    try:
        from services import xal_server_client

        remote_status = xal_server_client.probe_status()
        default_model = getattr(
            config,
            "SBFSEM_SAM3_DEFAULT_MODEL",
            "segment_anything_3"
        )
        if remote_status.get("reachable") and remote_status.get("healthy"):
            model_ids = remote_status.get("model_ids") or []
            sam3_models = [
                mid for mid in model_ids
                if "segment_anything_3" in str(mid).lower()
                or str(mid).lower().endswith("_sam3")
                or str(mid).lower() == "sam3"
            ]
            chosen_model = default_model if default_model in model_ids else (
                sam3_models[0] if sam3_models else default_model
            )
            if sam3_models or default_model in model_ids:
                return {
                    "available": True,
                    "backend": "xal_server",
                    "reason": "Local model service SAM3 ready",
                    "device": remote_status.get("url_hint"),
                    "modelId": chosen_model,
                    "modelsLoaded": remote_status.get("models_loaded"),
                    "sam3ModelIds": sam3_models,
                    "maxExemplarCount": xal_server_client.SAM3_EXEMPLAR_MAX_COUNT,
                }
        return {
            "available": False,
            "backend": "xal_server",
            "reason": remote_status.get("message") or "Local model service unreachable or SAM3 not loaded",
            "device": remote_status.get("url_hint"),
            "modelId": default_model,
            "maxExemplarCount": 5,
        }
    except Exception as error:
        return {
            "available": False,
            "backend": "xal_server",
            "reason": f"Model service SAM3 probe failed: {error}",
            "device": "",
            "modelId": "",
            "maxExemplarCount": 5,
        }


def _get_predictor():
    """
    Lazily load the SAM2 predictor.

    Args:
        None

    Returns:
        SAM2ImagePredictor: predictor instance
    """
    global _predictor, _predictor_device

    status = get_sam2_status()
    if not status["available"]:
        raise RuntimeError(status["reason"])

    if _predictor is not None:
        return _predictor

    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    device = _resolve_device()
    checkpoint = str(getattr(config, "SBFSEM_SAM2_CHECKPOINT", ""))
    model_cfg = getattr(config, "SBFSEM_SAM2_MODEL_CFG", "")
    logger.info("Loading local SAM2 model: %s, device=%s", checkpoint, device)
    model = build_sam2(model_cfg, checkpoint, device=device)
    _predictor = SAM2ImagePredictor(model)
    _predictor_device = device
    return _predictor


def _slice_cache_key(slice_index, aligned):
    """
    Build the slice cache key.

    Args:
        slice_index (int): slice index
        aligned (bool): whether coordinates are aligned

    Returns:
        tuple: cache key
    """
    return int(slice_index), bool(aligned)


def clear_sam2_slice_cache(slice_index=None):
    """
    Clear the SAM2 slice grayscale and contrast cache.

    Args:
        slice_index (int | None): given slice; None clears all
    """
    global _slice_gray_cache, _contrast_bounds_cache, _predictor_embedding_key

    if slice_index is None:
        _slice_gray_cache.clear()
        _contrast_bounds_cache.clear()
        _predictor_embedding_key = None
        return

    target = int(slice_index)
    for aligned in (False, True):
        key = _slice_cache_key(target, aligned)
        _slice_gray_cache.pop(key, None)
        _contrast_bounds_cache.pop(key, None)
    _predictor_embedding_key = None


def get_cached_slice_gray(slice_index, aligned, loader):
    """
    Read and cache the whole-layer grayscale array so repeated clicks on the same layer avoid repeated IO.

    Args:
        slice_index (int): slice index
        aligned (bool): whether aligned
        loader (callable): function that actually reads the image

    Returns:
        numpy.ndarray: grayscale array
    """
    key = _slice_cache_key(slice_index, aligned)
    if key in _slice_gray_cache:
        _slice_gray_cache.move_to_end(key)
        return _slice_gray_cache[key]

    gray_array = loader(slice_index, aligned)
    _slice_gray_cache[key] = gray_array
    max_entries = int(getattr(config, "SAM2_SLICE_GRAY_CACHE_SIZE", 3) or 3)
    while len(_slice_gray_cache) > max_entries:
        _slice_gray_cache.popitem(last=False)
    return gray_array


def get_cached_contrast_bounds(gray_full, slice_index, aligned):
    """
    Get the contrast stretch bounds of the whole layer (computed once after downsampling).

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        slice_index (int): slice index
        aligned (bool): whether aligned

    Returns:
        tuple[float, float]: low, high
    """
    key = _slice_cache_key(slice_index, aligned)
    cached = _contrast_bounds_cache.get(key)
    if cached is not None:
        return cached

    image_height, image_width = gray_full.shape[:2]
    stats_size = int(getattr(config, "SAM2_CONTRAST_STATS_SIZE", 512) or 512)
    scale = min(1.0, stats_size / max(image_width, image_height, 1))
    if scale < 1.0:
        sample_width = max(1, int(round(image_width * scale)))
        sample_height = max(1, int(round(image_height * scale)))
        sample = np.asarray(
            Image.fromarray(gray_full).resize(
                (sample_width, sample_height),
                Image.Resampling.BILINEAR
            )
        )
    else:
        sample = gray_full

    float_array = sample.astype(np.float32)
    low = float(np.percentile(float_array, 1.0))
    high = float(np.percentile(float_array, 99.0))
    _contrast_bounds_cache[key] = (low, high)
    return low, high


def compute_sam2_crop_bbox(points, image_width, image_height, roi_size=None):
    """
    Compute the SAM2 inference ROI from prompt points (anchored at the center of the point cloud).

    Args:
        points (list): full-image coordinate points
        image_width (int): image width
        image_height (int): image height
        roi_size (int | None): maximum ROI side length

    Returns:
        tuple[int, int, int, int]: x, y, width, height
    """
    if not points:
        raise ValueError("At least one prompt point is required")

    roi_limit = int(roi_size or getattr(config, "SAM2_ROI_SIZE", 2048) or 2048)
    padding = int(getattr(config, "SAM2_ROI_PADDING", 160) or 160)
    xs = [float(point["x"]) for point in points]
    ys = [float(point["y"]) for point in points]

    span_x = max(xs) - min(xs) + padding * 2
    span_y = max(ys) - min(ys) + padding * 2
    crop_w = int(min(image_width, max(roi_limit, np.ceil(span_x))))
    crop_h = int(min(image_height, max(roi_limit, np.ceil(span_y))))

    center_x = (min(xs) + max(xs)) / 2.0
    center_y = (min(ys) + max(ys)) / 2.0
    crop_x = int(round(center_x - crop_w / 2.0))
    crop_y = int(round(center_y - crop_h / 2.0))
    crop_x = max(0, min(crop_x, image_width - crop_w))
    crop_y = max(0, min(crop_y, image_height - crop_h))
    return crop_x, crop_y, crop_w, crop_h


def compute_sam2_crop_bbox_from_box(box, image_width, image_height, roi_size=None, tight=False):
    """
    Compute the SAM2 inference ROI from a box.

    Args:
        box (list): full-image coordinates [x1, y1, x2, y2]
        image_width (int): image width
        image_height (int): image height
        roi_size (int | None): maximum ROI side length
        tight (bool): when True, crop by box + margin (scribble/outline); when False, keep the minimal point-click ROI

    Returns:
        tuple[int, int, int, int]: x, y, width, height
    """
    if not box or len(box) < 4:
        raise ValueError("Invalid box parameters")

    roi_limit = int(roi_size or getattr(config, "SAM2_ROI_SIZE", 2048) or 2048)
    padding = int(getattr(config, "SAM2_ROI_PADDING", 160) or 160)
    min_tight = int(getattr(config, "SAM2_MASK_MIN_ROI", 128) or 128)
    x1 = float(min(box[0], box[2]))
    y1 = float(min(box[1], box[3]))
    x2 = float(max(box[0], box[2]))
    y2 = float(max(box[1], box[3]))
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Box area is too small")

    span_x = (x2 - x1) + padding * 2
    span_y = (y2 - y1) + padding * 2
    if tight:
        crop_w = int(min(image_width, max(min_tight, np.ceil(span_x))))
        crop_h = int(min(image_height, max(min_tight, np.ceil(span_y))))
    else:
        crop_w = int(min(image_width, max(roi_limit, np.ceil(span_x))))
        crop_h = int(min(image_height, max(roi_limit, np.ceil(span_y))))
    center_x = (x1 + x2) / 2.0
    center_y = (y1 + y2) / 2.0
    crop_x = int(round(center_x - crop_w / 2.0))
    crop_y = int(round(center_y - crop_h / 2.0))
    crop_x = max(0, min(crop_x, image_width - crop_w))
    crop_y = max(0, min(crop_y, image_height - crop_h))
    return crop_x, crop_y, crop_w, crop_h


def compute_sam2_crop_bbox_from_mask(mask_array, image_width, image_height, roi_size=None):
    """
    Compute the SAM2 inference ROI from a rough-area binary mask.

    Args:
        mask_array (numpy.ndarray): full-image binary mask
        image_width (int): image width
        image_height (int): image height
        roi_size (int | None): maximum ROI side length

    Returns:
        tuple[int, int, int, int]: x, y, width, height
    """
    foreground = np.asarray(mask_array) > 0
    if not np.any(foreground):
        raise ValueError("Rough-area mask is empty; scribble or box an area first")

    ys, xs = np.where(foreground)
    box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
    return compute_sam2_crop_bbox_from_box(box, image_width, image_height, roi_size, tight=True)


def _normalize_box_xyxy(box, image_width, image_height):
    """
    Clip a box to the image bounds and ensure x1<x2, y1<y2.

    Args:
        box (list): [x1, y1, x2, y2]
        image_width (int): image width
        image_height (int): image height

    Returns:
        tuple[int, int, int, int]: normalized box
    """
    x1 = int(round(min(box[0], box[2])))
    y1 = int(round(min(box[1], box[3])))
    x2 = int(round(max(box[0], box[2])))
    y2 = int(round(max(box[1], box[3])))
    x1 = max(0, min(x1, image_width - 1))
    y1 = max(0, min(y1, image_height - 1))
    x2 = max(x1 + 1, min(x2, image_width))
    y2 = max(y1 + 1, min(y2, image_height))
    return x1, y1, x2, y2


def _box_center_point(box):
    """
    Compute the box center, used as the SAM2 foreground point.

    Args:
        box (list): [x1, y1, x2, y2]

    Returns:
        dict: point with x, y, label
    """
    x1, y1, x2, y2 = box
    return {
        "x": int(round((x1 + x2) / 2.0)),
        "y": int(round((y1 + y2) / 2.0)),
        "label": 1
    }


def _mask_centroid_point(mask_array):
    """
    Compute the binary mask centroid, used as the SAM2 foreground point.

    Args:
        mask_array (numpy.ndarray): binary mask

    Returns:
        dict: point with x, y, label
    """
    foreground = np.asarray(mask_array) > 0
    ys, xs = np.where(foreground)
    if len(xs) == 0:
        raise ValueError("Rough-area mask is empty")
    return {
        "x": int(round(float(np.mean(xs)))),
        "y": int(round(float(np.mean(ys)))),
        "label": 1
    }


def _prepare_sam2_rgb_crop(gray_full, crop_x, crop_y, crop_w, crop_h, slice_index, aligned):
    """
    Crop the grayscale ROI and stretch it to SAM2 input RGB.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        crop_x (int): crop top-left X
        crop_y (int): crop top-left Y
        crop_w (int): crop width
        crop_h (int): crop height
        slice_index (int): slice index
        aligned (bool): whether aligned

    Returns:
        tuple: rgb_predict, predict_width, predict_height, scale_x, scale_y
    """
    crop_gray = _crop_gray_array(gray_full, crop_x, crop_y, crop_w, crop_h)
    low, high = get_cached_contrast_bounds(gray_full, slice_index, aligned)
    rgb_crop = stretch_gray_to_rgb_uint8(crop_gray, low, high)

    crop_height, crop_width = rgb_crop.shape[:2]
    max_size = int(getattr(config, "SAM2_MAX_IMAGE_SIZE", 1024) or 1024)
    scale = min(1.0, max_size / max(crop_width, crop_height, 1))
    predict_width = max(1, int(round(crop_width * scale)))
    predict_height = max(1, int(round(crop_height * scale)))
    if scale < 1.0:
        rgb_predict = np.asarray(
            Image.fromarray(rgb_crop).resize(
                (predict_width, predict_height),
                Image.Resampling.BILINEAR
            )
        )
    else:
        rgb_predict = rgb_crop

    scale_x = predict_width / crop_width
    scale_y = predict_height / crop_height
    return rgb_predict, predict_width, predict_height, scale_x, scale_y


def prepare_sam2_input_from_box(gray_full, box, slice_index, aligned):
    """
    Crop the ROI by a box and resize it to the SAM2 input size.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        box (list): full-image coordinates [x1, y1, x2, y2]
        slice_index (int): slice index
        aligned (bool): whether aligned

    Returns:
        tuple: rgb_predict, box_predict, context
    """
    image_height, image_width = gray_full.shape[:2]
    norm_box = _normalize_box_xyxy(box, image_width, image_height)
    crop_x, crop_y, crop_w, crop_h = compute_sam2_crop_bbox_from_box(
        norm_box,
        image_width,
        image_height,
        tight=True
    )
    rgb_predict, predict_width, predict_height, scale_x, scale_y = _prepare_sam2_rgb_crop(
        gray_full,
        crop_x,
        crop_y,
        crop_w,
        crop_h,
        slice_index,
        aligned
    )
    box_predict = [
        (norm_box[0] - crop_x) * scale_x,
        (norm_box[1] - crop_y) * scale_y,
        (norm_box[2] - crop_x) * scale_x,
        (norm_box[3] - crop_y) * scale_y
    ]
    context = {
        "crop_x": crop_x,
        "crop_y": crop_y,
        "crop_w": crop_w,
        "crop_h": crop_h,
        "predict_w": predict_width,
        "predict_h": predict_height,
        "box": list(norm_box)
    }
    return rgb_predict, box_predict, context


def prepare_sam2_input_from_mask(gray_full, rough_mask, slice_index, aligned):
    """
    Crop the ROI by the bounding box of the rough-area mask.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        rough_mask (numpy.ndarray): full-image binary rough-area mask
        slice_index (int): slice index
        aligned (bool): whether aligned

    Returns:
        tuple: rgb_predict, box_predict, context, rough_mask_crop
    """
    image_height, image_width = gray_full.shape[:2]
    if rough_mask.shape != (image_height, image_width):
        rough_mask = np.asarray(
            Image.fromarray((rough_mask > 0).astype(np.uint8) * 255, mode="L").resize(
                (image_width, image_height),
                Image.Resampling.NEAREST
            )
        )

    ys, xs = np.where(rough_mask > 0)
    norm_box = _normalize_box_xyxy(
        [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1],
        image_width,
        image_height
    )
    crop_x, crop_y, crop_w, crop_h = compute_sam2_crop_bbox_from_mask(
        rough_mask,
        image_width,
        image_height
    )
    rgb_predict, predict_width, predict_height, scale_x, scale_y = _prepare_sam2_rgb_crop(
        gray_full,
        crop_x,
        crop_y,
        crop_w,
        crop_h,
        slice_index,
        aligned
    )
    box_predict = [
        (norm_box[0] - crop_x) * scale_x,
        (norm_box[1] - crop_y) * scale_y,
        (norm_box[2] - crop_x) * scale_x,
        (norm_box[3] - crop_y) * scale_y
    ]
    rough_mask_crop = rough_mask[crop_y:crop_y + crop_h, crop_x:crop_x + crop_w]
    if rough_mask_crop.shape != (crop_h, crop_w):
        rough_mask_crop = np.zeros((crop_h, crop_w), dtype=np.uint8)
    context = {
        "crop_x": crop_x,
        "crop_y": crop_y,
        "crop_w": crop_w,
        "crop_h": crop_h,
        "predict_w": predict_width,
        "predict_h": predict_height,
        "box": list(norm_box)
    }
    return rgb_predict, box_predict, context, rough_mask_crop


def stretch_gray_to_rgb_uint8(gray_array, low, high):
    """
    Stretch grayscale to RGB uint8 using the given bounds.

    Args:
        gray_array (numpy.ndarray): grayscale array
        low (float): lower bound
        high (float): upper bound

    Returns:
        numpy.ndarray: RGB image
    """
    float_array = gray_array.astype(np.float32)
    if high <= low:
        stretched = np.zeros(float_array.shape, dtype=np.uint8)
    else:
        stretched = np.clip((float_array - low) / (high - low) * 255.0, 0, 255).astype(np.uint8)
    return np.stack([stretched, stretched, stretched], axis=-1)


def _crop_gray_array(gray_array, x, y, width, height):
    """
    Crop an ROI from the grayscale array.

    Args:
        gray_array (numpy.ndarray): grayscale image
        x (int): top-left X
        y (int): top-left Y
        width (int): width
        height (int): height

    Returns:
        numpy.ndarray: cropped result
    """
    safe_x = int(np.clip(x, 0, gray_array.shape[1] - 1))
    safe_y = int(np.clip(y, 0, gray_array.shape[0] - 1))
    safe_width = int(np.clip(width, 1, gray_array.shape[1] - safe_x))
    safe_height = int(np.clip(height, 1, gray_array.shape[0] - safe_y))
    return gray_array[safe_y:safe_y + safe_height, safe_x:safe_x + safe_width]


def prepare_sam2_input(gray_full, points, slice_index, aligned):
    """
    Crop the ROI, stretch it and resize it to the SAM2 input size.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        points (list): full-image coordinate prompt points
        slice_index (int): slice index
        aligned (bool): whether aligned

    Returns:
        tuple: rgb_predict, points_predict, context
    """
    image_height, image_width = gray_full.shape[:2]
    crop_x, crop_y, crop_w, crop_h = compute_sam2_crop_bbox(
        points,
        image_width,
        image_height
    )
    crop_gray = _crop_gray_array(gray_full, crop_x, crop_y, crop_w, crop_h)
    low, high = get_cached_contrast_bounds(gray_full, slice_index, aligned)
    rgb_crop = stretch_gray_to_rgb_uint8(crop_gray, low, high)

    crop_height, crop_width = rgb_crop.shape[:2]
    max_size = int(getattr(config, "SAM2_MAX_IMAGE_SIZE", 1024) or 1024)
    scale = min(1.0, max_size / max(crop_width, crop_height, 1))
    predict_width = max(1, int(round(crop_width * scale)))
    predict_height = max(1, int(round(crop_height * scale)))
    if scale < 1.0:
        rgb_predict = np.asarray(
            Image.fromarray(rgb_crop).resize(
                (predict_width, predict_height),
                Image.Resampling.BILINEAR
            )
        )
    else:
        rgb_predict = rgb_crop

    scale_x = predict_width / crop_width
    scale_y = predict_height / crop_height
    points_predict = []
    for point in points:
        points_predict.append({
            "x": (float(point["x"]) - crop_x) * scale_x,
            "y": (float(point["y"]) - crop_y) * scale_y,
            "label": int(point.get("label", 1))
        })

    context = {
        "crop_x": crop_x,
        "crop_y": crop_y,
        "crop_w": crop_w,
        "crop_h": crop_h,
        "predict_w": predict_width,
        "predict_h": predict_height
    }
    return rgb_predict, points_predict, context


def expand_mask_to_image(mask_predict, context, image_width, image_height):
    """
    Paste the ROI inference mask back into full-image coordinates.

    Args:
        mask_predict (numpy.ndarray): binary mask at inference size
        context (dict): context returned by prepare_sam2_input
        image_width (int): full-image width
        image_height (int): full-image height

    Returns:
        numpy.ndarray: full-size mask
    """
    crop_x = int(context["crop_x"])
    crop_y = int(context["crop_y"])
    crop_w = int(context["crop_w"])
    crop_h = int(context["crop_h"])

    binary = (mask_predict > 0).astype(np.uint8) * 255
    mask_crop = np.asarray(
        Image.fromarray(binary, mode="L").resize(
            (crop_w, crop_h),
            Image.Resampling.NEAREST
        )
    )

    canvas = np.zeros((image_height, image_width), dtype=np.uint8)
    place_y1 = min(image_height, crop_y + crop_h)
    place_x1 = min(image_width, crop_x + crop_w)
    canvas[crop_y:place_y1, crop_x:place_x1] = mask_crop[
        0:place_y1 - crop_y,
        0:place_x1 - crop_x
    ]
    return canvas


def _scale_points(points, scale_x, scale_y):
    """
    Scale point coordinates by the image scaling ratio.

    Args:
        points (list): list of points
        scale_x (float): X scale
        scale_y (float): Y scale

    Returns:
        tuple: coordinate array and label array
    """
    if not points:
        raise ValueError("At least one prompt point is required")

    coords = []
    labels = []
    for point in points:
        coords.append([
            float(point["x"]) * scale_x,
            float(point["y"]) * scale_y
        ])
        labels.append(int(point.get("label", 1)))
    return np.asarray(coords, dtype=np.float32), np.asarray(labels, dtype=np.int32)


def predict_mask_on_rgb(rgb_image, points=None, box=None, embedding_key=None):
    """
    Run the local SAM2 on a prepared RGB image.

    Args:
        rgb_image (numpy.ndarray): RGB uint8
        points (list | None): image coordinate points
        box (list | None): inference coordinate system [x1, y1, x2, y2]
        embedding_key (tuple | None): cache key for reusing the embedding

    Returns:
        numpy.ndarray: binary mask at inference size (0/255)
    """
    global _predictor_embedding_key

    point_coords = None
    point_labels = None
    if points:
        point_coords, point_labels = _scale_points(points, 1.0, 1.0)

    box_array = None
    if box and len(box) >= 4:
        box_array = np.asarray([
            float(box[0]),
            float(box[1]),
            float(box[2]),
            float(box[3])
        ], dtype=np.float32)

    if point_coords is None and box_array is None:
        raise ValueError("SAM2 requires at least a point prompt or a box prompt")

    predictor = _get_predictor()
    if embedding_key is not None and embedding_key == _predictor_embedding_key:
        pass
    else:
        predictor.set_image(rgb_image)
        _predictor_embedding_key = embedding_key

    predict_kwargs = {"multimask_output": True}
    if point_coords is not None:
        predict_kwargs["point_coords"] = point_coords
        predict_kwargs["point_labels"] = point_labels
    if box_array is not None:
        predict_kwargs["box"] = box_array

    masks, scores, _ = predictor.predict(**predict_kwargs)
    if masks is None or len(masks) == 0:
        raise RuntimeError("SAM2 returned no valid mask")

    best_index = int(np.argmax(scores))
    return (masks[best_index] > 0).astype(np.uint8) * 255


def _clip_mask_to_rough_region(image_mask, rough_mask_full, dilation_radius=4):
    """
    Restrict the SAM2 result to the vicinity of the rough area so it does not spill into unrelated regions outside the box.

    Args:
        image_mask (numpy.ndarray): full-image SAM2 mask
        rough_mask_full (numpy.ndarray): full-image rough-area mask
        dilation_radius (int): dilation radius of the rough area (pixels)

    Returns:
        numpy.ndarray: clipped mask
    """
    from skimage.morphology import binary_dilation, disk

    if rough_mask_full is None:
        return image_mask
    foreground = np.asarray(rough_mask_full) > 0
    if not np.any(foreground):
        return image_mask
    radius = max(1, int(dilation_radius))
    allowed = binary_dilation(foreground, disk(radius))
    clipped = image_mask.copy()
    clipped[(clipped > 0) & (~allowed)] = 0
    return clipped


def predict_mask_for_slice_prompt(
    gray_full,
    slice_index,
    aligned,
    target_width,
    target_height,
    points=None,
    box=None,
    rough_mask=None
):
    """
    Run SAM2 on the whole slice from point/box/rough-area mask prompts.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        slice_index (int): slice index
        aligned (bool): whether aligned
        target_width (int): output mask width
        target_height (int): output mask height
        points (list | None): full-image coordinate points
        box (list | None): full-image coordinates [x1, y1, x2, y2]
        rough_mask (numpy.ndarray | None): full-image binary rough-area mask

    Returns:
        tuple[numpy.ndarray, list]: binary mask and the prompt points used by the merge/exclusion logic
    """
    image_height, image_width = gray_full.shape[:2]
    carve_points = list(points or [])

    if rough_mask is not None:
        rgb_predict, box_predict, context, rough_mask_crop = prepare_sam2_input_from_mask(
            gray_full,
            rough_mask,
            slice_index,
            aligned
        )
        centroid = _mask_centroid_point(rough_mask)
        carve_points = carve_points or [centroid]
        points_predict = [{
            "x": (float(centroid["x"]) - context["crop_x"]) * (
                context["predict_w"] / context["crop_w"]
            ),
            "y": (float(centroid["y"]) - context["crop_y"]) * (
                context["predict_h"] / context["crop_h"]
            ),
            "label": 1
        }]
        embedding_key = (
            slice_index,
            aligned,
            context["crop_x"],
            context["crop_y"],
            context["crop_w"],
            context["crop_h"],
            "mask"
        )
        mask_predict = predict_mask_on_rgb(
            rgb_predict,
            points=points_predict,
            box=box_predict,
            embedding_key=embedding_key
        )
        image_mask = expand_mask_to_image(
            mask_predict,
            context,
            image_width,
            image_height
        )
        image_mask = _clip_mask_to_rough_region(image_mask, rough_mask)
    elif box is not None:
        rgb_predict, box_predict, context = prepare_sam2_input_from_box(
            gray_full,
            box,
            slice_index,
            aligned
        )
        center_point = _box_center_point(context["box"])
        carve_points = carve_points or [center_point]
        embedding_key = (
            slice_index,
            aligned,
            context["crop_x"],
            context["crop_y"],
            context["crop_w"],
            context["crop_h"],
            "box"
        )
        mask_predict = predict_mask_on_rgb(
            rgb_predict,
            box=box_predict,
            embedding_key=embedding_key
        )
        image_mask = expand_mask_to_image(
            mask_predict,
            context,
            image_width,
            image_height
        )
    else:
        if not points:
            raise ValueError("At least one prompt point, box or rough-area mask is required")
        rgb_predict, points_predict, context = prepare_sam2_input(
            gray_full,
            points,
            slice_index,
            aligned
        )
        embedding_key = (
            slice_index,
            aligned,
            context["crop_x"],
            context["crop_y"],
            context["crop_w"],
            context["crop_h"]
        )
        mask_predict = predict_mask_on_rgb(
            rgb_predict,
            points=points_predict,
            embedding_key=embedding_key
        )
        image_mask = expand_mask_to_image(
            mask_predict,
            context,
            image_width,
            image_height
        )

    if image_mask.shape != (target_height, target_width):
        image_mask = np.asarray(
            Image.fromarray(image_mask, mode="L").resize(
                (target_width, target_height),
                Image.Resampling.NEAREST
            )
        )
    return image_mask, carve_points


def predict_mask_for_slice(gray_full, points, slice_index, aligned, target_width, target_height):
    """
    Run SAM2 on the whole slice from point prompts and return a mask of the target size.

    Args:
        gray_full (numpy.ndarray): full-image grayscale
        points (list): full-image coordinate points
        slice_index (int): slice index
        aligned (bool): whether aligned
        target_width (int): output mask width
        target_height (int): output mask height

    Returns:
        numpy.ndarray: binary mask
    """
    image_height, image_width = gray_full.shape[:2]
    rgb_predict, points_predict, context = prepare_sam2_input(
        gray_full,
        points,
        slice_index,
        aligned
    )
    embedding_key = (
        slice_index,
        aligned,
        context["crop_x"],
        context["crop_y"],
        context["crop_w"],
        context["crop_h"]
    )
    mask_predict = predict_mask_on_rgb(rgb_predict, points=points_predict, embedding_key=embedding_key)
    image_mask = expand_mask_to_image(
        mask_predict,
        context,
        image_width,
        image_height
    )
    if image_mask.shape != (target_height, target_width):
        image_mask = np.asarray(
            Image.fromarray(image_mask, mode="L").resize(
                (target_width, target_height),
                Image.Resampling.NEAREST
            )
        )
    return image_mask


def predict_mask_for_roi(roi_array, points, target_width, target_height):
    """
    Run SAM2 on the ROI image and return a mask of the target size (kept for compatibility with old callers).

    Args:
        roi_array (numpy.ndarray): ROI grayscale array
        points (list): list of ROI-relative points with x, y, label
        target_width (int): output mask width
        target_height (int): output mask height

    Returns:
        numpy.ndarray: binary mask
    """
    low = float(np.percentile(roi_array.astype(np.float32), 1.0))
    high = float(np.percentile(roi_array.astype(np.float32), 99.0))
    rgb_image = stretch_gray_to_rgb_uint8(roi_array, low, high)
    height, width = rgb_image.shape[:2]
    scale = min(1.0, int(getattr(config, "SAM2_MAX_IMAGE_SIZE", 1024)) / max(width, height, 1))
    if scale < 1.0:
        resized = np.asarray(
            Image.fromarray(rgb_image).resize(
                (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
                Image.Resampling.BILINEAR
            )
        )
        scale_x = resized.shape[1] / width
        scale_y = resized.shape[0] / height
    else:
        resized = rgb_image
        scale_x = 1.0
        scale_y = 1.0

    scaled_points = []
    for point in points:
        scaled_points.append({
            "x": float(point["x"]) * scale_x,
            "y": float(point["y"]) * scale_y,
            "label": int(point.get("label", 1))
        })
    mask_predict = predict_mask_on_rgb(resized, points=scaled_points, embedding_key=None)
    mask = mask_predict
    if mask.shape != (height, width):
        mask = np.asarray(
            Image.fromarray(mask, mode="L").resize((width, height), Image.Resampling.NEAREST)
        )
    if mask.shape != (target_height, target_width):
        mask = np.asarray(
            Image.fromarray(mask, mode="L").resize(
                (target_width, target_height),
                Image.Resampling.NEAREST
            )
        )
    return mask
