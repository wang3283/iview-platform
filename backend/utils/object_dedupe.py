# Cross-task contour de-duplication (display-layer IoU merge)
# Stored bbox is [x,y,w,h]; convert to [x1,y1,x2,y2] before computing IoU
# Rule: for the same image_id + class_name, annotation tasks AN-* take priority over AI tasks AI-*;
#       within one task manual/corrected > accepted > ai (see services.ai_service.CONTOUR_AUTHORITY_RULE)
from typing import Any, Dict, List, Optional, Tuple


def _task_scope_bonus(obj: Any) -> int:
    """Task-domain priority: annotation tasks rank above AI tasks"""
    tid = (getattr(obj, "task_id", None) or "").strip()
    if tid.startswith("AN-"):
        return 50
    if tid.startswith("AI-"):
        return 0
    return 20


def _xywh_to_xyxy(box: List[float]) -> Tuple[float, float, float, float]:
    """Stored bbox [x,y,w,h] -> [x1,y1,x2,y2]"""
    x, y, w, h = float(box[0]), float(box[1]), float(box[2]), float(box[3])
    return x, y, x + w, y + h


def _bbox_iou(a: List[float], b: List[float]) -> float:
    """IoU of two [x,y,w,h] bboxes (detected_object.bbox format)"""
    if not a or not b or len(a) < 4 or len(b) < 4:
        return 0.0
    ax1, ay1, ax2, ay2 = _xywh_to_xyxy(a)
    bx1, by1, bx2, by2 = _xywh_to_xyxy(b)
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _object_priority(obj: Any) -> int:
    """Combined priority of source and task domain (higher value is kept first)"""
    rs = (getattr(obj, "review_status", None) or "").lower()
    src = (getattr(obj, "source", None) or "ai").lower()
    scope = _task_scope_bonus(obj)
    if rs == "accepted" and src in ("manual", "corrected"):
        return scope + 100
    if rs == "accepted":
        return scope + 85
    mapping = {
        "manual": 80,
        "corrected": 70,
        "xal": 60,
        "labelme": 55,
        "coco": 55,
        "ai_prelabel": 45,
        "ai": 40,
    }
    return scope + mapping.get(src, 30)


def dedupe_detected_objects(objects: List[Any],
                            iou_threshold: float = 0.45) -> List[Any]:
    """De-duplicate by class + bbox IoU, keeping the higher-priority contour

    Args:
        objects: DetectedObject or similar objects with bbox/class_name
        iou_threshold: IoU above this threshold counts as a duplicate

    Returns:
        de-duplicated object list
    """
    if not objects:
        return []
    ranked = sorted(objects, key=_object_priority, reverse=True)
    kept: List[Any] = []
    for obj in ranked:
        code = (getattr(obj, "class_name", None) or "").strip()
        bbox = getattr(obj, "bbox", None)
        if not code or not isinstance(bbox, list) or len(bbox) < 4:
            kept.append(obj)
            continue
        dup = False
        for prev in kept:
            if (getattr(prev, "class_name", None) or "").strip() != code:
                continue
            pb = getattr(prev, "bbox", None)
            if isinstance(pb, list) and len(pb) >= 4:
                if _bbox_iou(bbox, pb) >= iou_threshold:
                    dup = True
                    break
        if not dup:
            kept.append(obj)
    return kept


def dedupe_summary_stats(objects: List[Any],
                         iou_threshold: float = 0.45) -> Tuple[List[Any], int]:
    """De-duplicate and return the number merged"""
    deduped = dedupe_detected_objects(objects, iou_threshold=iou_threshold)
    return deduped, max(0, len(objects) - len(deduped))
