import json
import os
from typing import Dict, List, Optional

import cv2

from ai_workers.adapters import build_segmenter
from utils.class_name_util import filter_segmentation_objects
from utils.image_io import imread_bgr
from ai_workers.postprocess import enrich_object, overlay_objects, save_mask


def run_single(image_abs_path: str,
               model_type: str,
               weights_path: str,
               conf: float,
               overlay_out: str,
               mask_out: str,
               result_json_out: str,
               detect_mode: str = "all",
               target_code: Optional[str] = None,
               pixel_size_nm: Optional[float] = None) -> Dict:
    """Run inference on a single image and write overlay/mask/json to disk

    Args:
        image_abs_path: absolute image path
        model_type: model type code (mock/yolo_seg/...)
        weights_path: weights path (optional)
        conf: confidence threshold
        overlay_out: absolute output path of the overlay JPG
        mask_out: absolute output path of the mask PNG
        result_json_out: absolute output path of the result JSON
        pixel_size_nm: optional pixel size (nm/px), used for QuantEM resampling

    Returns:
        {object_count, avg_confidence, objects[each with morphology measures]}
    """
    seg_kwargs = {}
    if pixel_size_nm is not None:
        seg_kwargs["pixel_size_nm"] = float(pixel_size_nm)
    seg = build_segmenter(model_type, weights_path=weights_path, conf=conf, **seg_kwargs)
    if hasattr(seg, "load"):
        seg.load()
    objects = seg.predict(image_abs_path)
    objects = filter_segmentation_objects(objects, target_code, detect_mode)
    adapter_meta = {
        "engine": getattr(seg, "engine", model_type),
        "fallback": bool(getattr(seg, "fallback_mode", False)),
    }
    img = imread_bgr(image_abs_path)
    if img is None:
        return {
            "object_count": 0,
            "avg_confidence": 0.0,
            "objects": [],
            "adapter": adapter_meta,
        }

    # Morphology measures
    enriched: List[Dict] = [enrich_object(obj) for obj in objects]

    overlay_objects(image_abs_path, objects, overlay_out)
    save_mask(img.shape, objects, mask_out)
    os.makedirs(os.path.dirname(result_json_out), exist_ok=True)
    with open(result_json_out, "w", encoding="utf-8") as fp:
        json.dump(enriched, fp, ensure_ascii=False)

    avg_conf = (sum(o["confidence"] for o in enriched) / len(enriched)) if enriched else 0.0
    return {
        "object_count": len(enriched),
        "avg_confidence": round(avg_conf, 4),
        "objects": enriched,
        "adapter": adapter_meta,
    }
