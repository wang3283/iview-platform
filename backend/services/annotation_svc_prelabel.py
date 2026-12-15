"""annotation_svc_prelabel — split from annotation_service (behavior unchanged)
"""
from __future__ import annotations

import json
import os
import uuid

import config
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject, ModelVersion
from models.mysql.annotation import (
    AnnotationTask,
    Dataset,
    DatasetImage,
    ImageClassLabel,
    TrainingJob,
)
from models.mysql.dict_data import DictSampleType
from models.mysql.image import Image
from models.mysql.user import User
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, ensure_dir
from utils.log_util import get_logger
from services.research_group_service import (
    apply_annotation_task_scope,
    apply_dataset_scope,
    apply_training_job_scope,
    ensure_user_can_access_annotation_task,
    ensure_user_can_access_dataset,
    ensure_user_can_access_training_job,
    is_admin,
)
from utils.class_name_util import object_matches_any_target, parse_target_codes

from services.annotation_svc_common import *  # noqa: F403
from services.annotation_svc_tasks import ensure_task_annotator, sync_task_progress

def run_ai_prelabel(annotation_task_id: str, model_id: str,
                    progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """Run AI pre-labeling over all images of an annotation task

    Args:
        annotation_task_id: annotation task ID
        model_id: model version ID
        progress_cb: progress callback

    Returns:
        {success, failed}
    """
    db = SessionLocal()
    try:
        task = db.query(AnnotationTask).filter(AnnotationTask.task_id == annotation_task_id).first()
        if not task:
            raise BizError(ERR_TASK_FAILED, "Annotation task does not exist")
        model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
        if not model or model.is_mock:
            return {"success": 0, "failed": 0}
        # Reuse the single-image inference logic in ai_service (writes detected_object, source changed to ai_prelabel)
        from services.ai_service import _infer_one
        from models.mysql.analysis import AnalysisTask
        # Reused structure: create a hidden AnalysisTask
        proxy_task = AnalysisTask(
            task_id=f"AIPL-{uuid.uuid4().hex[:8]}",
            task_name=f"prelabel-of-{annotation_task_id}",
            target_code=(task.target_codes or "").split(",")[0],
            model_id=model.model_id,
            image_count=len(task.image_ids_json or []),
            image_ids_json=task.image_ids_json,
            status="running",
            user_id=task.creator_id,
        )
        db.add(proxy_task)
        db.commit()

        ok = 0
        fail = 0
        ids = list(task.image_ids_json or [])
        total = len(ids)
        target_codes = parse_target_codes(task.target_codes)
        for idx, image_id in enumerate(ids):
            try:
                # On re-run, first clear the previous pre-labels of this image (manually edited ones were turned into corrected and are unaffected)
                _delete_ai_prelabel_rows(db, annotation_task_id, image_id)
                db.commit()
                _infer_one(db, proxy_task, model, image_id)
                _drop_off_target_objects(db, proxy_task.task_id, image_id, target_codes)
                # Change the source of the objects just inserted to ai_prelabel
                (db.query(DetectedObject)
                   .filter(DetectedObject.task_id == proxy_task.task_id,
                           DetectedObject.image_id == image_id,
                           DetectedObject.source == "ai")
                   .update({DetectedObject.source: "ai_prelabel",
                            DetectedObject.task_id: annotation_task_id}))
                db.commit()
                ok += 1
            except Exception as exc:
                logger.exception("Pre-labeling failed %s/%s", annotation_task_id, image_id)
                fail += 1
            if progress_cb:
                progress_cb(state="PROGRESS",
                            meta={"progress": int(100 * (idx + 1) / max(total, 1))})

        proxy_task.status = "completed"
        proxy_task.finished_time = datetime.now()
        db.commit()
        return {"success": ok, "failed": fail, "backend": "local"}
    finally:
        db.close()


def _drop_off_target_objects(db: Session, proxy_task_id: str, image_id: str,
                             target_codes: List[str]) -> int:
    """Delete pre-label objects outside the target classes of the annotation task

    Args:
        db: Session
        proxy_task_id: pre-label proxy task ID
        image_id: image ID
        target_codes: target classes of the annotation task; no filtering when empty

    Returns:
        number of rows deleted
    """
    if not target_codes:
        return 0
    rows = (db.query(DetectedObject)
              .filter(DetectedObject.task_id == proxy_task_id,
                      DetectedObject.image_id == image_id,
                      DetectedObject.source == "ai")
              .all())
    dropped = 0
    for row in rows:
        if not object_matches_any_target(row.class_name, target_codes):
            db.delete(row)
            dropped += 1
    if dropped:
        db.commit()
    return dropped
def _image_size_from_path(image_abs: str) -> Tuple[int, int]:
    """Read the width and height of the inference image.

    Args:
        image_abs: absolute image path

    Returns:
        (width, height)
    """
    from PIL import Image as PILImage

    with PILImage.open(image_abs) as im:
        return int(im.size[0]), int(im.size[1])
def _prepare_mask_prompt_for_xal(
    image_abs: str,
    predict_params: Dict[str, Any],
) -> Tuple[Dict[str, Any], Optional[Any]]:
    """Convert a rough scribble area into a rectangle prompt accepted by XAL, keeping rough_mask for clipping the result.

    Aligned with SBFSEM: XAL interaction only supports point/rectangle, so the scribble is first reduced to a bounding box for box selection,
    then the segmentation result is clipped to the vicinity of the rough area to avoid overflow.

    Args:
        image_abs: image path
        predict_params: predict parameters from the front end (mask-specific fields are popped)

    Returns:
        (params sent to XAL, rough_mask or None)
    """
    import numpy as np
    from core.sbfsem.segmentation_util import _decode_rough_mask_png

    rough_mask_png = predict_params.pop("rough_mask_png", None) or predict_params.pop(
        "roughMaskPng", None
    )
    prompt_type = str(predict_params.get("prompt_type") or "").strip().lower()
    if prompt_type not in ("mask", "brush") and not rough_mask_png:
        return predict_params, None
    if not rough_mask_png:
        raise BizError(ERR_ANNOTATION_INVALID, "Scribble mode requires rough_mask_png")

    width, height = _image_size_from_path(image_abs)
    placement = predict_params.pop("rough_placement_box", None)
    rough_mask = _decode_rough_mask_png(
        rough_mask_png,
        width,
        height,
        placement_box=placement,
    )
    ys, xs = np.where(rough_mask > 0)
    if len(xs) == 0:
        raise BizError(ERR_ANNOTATION_INVALID, "The scribble area is empty, please scribble again")

    box = [
        int(xs.min()),
        int(ys.min()),
        int(xs.max()) + 1,
        int(ys.max()) + 1,
    ]
    # If the front end already carries a rect, prefer it when valid (it only needs to match the scribble bounding box)
    rect = predict_params.get("rect")
    if isinstance(rect, (list, tuple)) and len(rect) >= 4:
        try:
            box = [float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])]
        except (TypeError, ValueError):
            pass

    from services import xal_server_client

    conf = predict_params.pop("conf_threshold", predict_params.pop("conf", config.AI_DEFAULT_CONF_THRESHOLD))
    out = xal_server_client.build_interactive_predict_params(
        "rectangle",
        rect=box,
        extra={"conf_threshold": float(conf or config.AI_DEFAULT_CONF_THRESHOLD)},
    )
    return out, rough_mask
def _clip_shapes_to_rough_mask(
    shapes: List[Dict[str, Any]],
    rough_mask,
    dilation_radius: int = 6,
) -> List[Dict[str, Any]]:
    """Clip the contours returned by XAL to the vicinity of the rough scribble area.

    Args:
        shapes: normalized shape list (with points)
        rough_mask: full-image binary rough area
        dilation_radius: dilation of the rough area in pixels, to avoid cut edges from narrow strokes

    Returns:
        clipped shape list
    """
    if rough_mask is None or not shapes:
        return shapes

    import cv2
    import numpy as np
    from core.lm.geometry import mask_to_polygon
    from core.sbfsem.sam2_util import _clip_mask_to_rough_region

    h, w = rough_mask.shape[:2]
    clipped_shapes: List[Dict[str, Any]] = []
    for shape in shapes:
        pts = shape.get("points") or []
        if len(pts) < 3:
            continue
        canvas = np.zeros((h, w), dtype=np.uint8)
        arr = np.array(
            [[int(round(float(p[0]))), int(round(float(p[1])))] for p in pts],
            dtype=np.int32,
        )
        if arr.shape[0] < 3:
            continue
        cv2.fillPoly(canvas, [arr], 255)
        clipped = _clip_mask_to_rough_region(
            canvas,
            rough_mask,
            dilation_radius=dilation_radius,
        )
        poly = mask_to_polygon(clipped, max_points=800, epsilon_ratio=0.0008)
        if not poly or len(poly) < 3:
            continue
        next_shape = dict(shape)
        next_shape["points"] = poly
        next_shape["shape_type"] = "polygon"
        clipped_shapes.append(next_shape)
    return clipped_shapes
def _coerce_bool_param(value: Any, default: bool = True) -> bool:
    """Normalize boolean fields in front-end params to bool."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return default
def _build_included_objects_mask(
    db: Session,
    *,
    annotation_task_id: str,
    image_id: str,
    width: int,
    height: int,
    only_class_names: Optional[List[str]] = None,
    skip_replaced_ai: bool = False,
    replaced_class_names: Optional[List[str]] = None,
):
    """Rasterize the objects already included in this image into a placeholder mask for new annotations to avoid.

    Args:
        db: Session
        annotation_task_id: annotation task ID
        image_id: image ID
        width: image width
        height: image height
        only_class_names: when given, rasterize only these classes ('avoid same class only', used for nested classes such as chloroplast > starch granule)
        skip_replaced_ai: when True, skip old ai_prelabel rows that 'will be replaced by this ingest'.
            Otherwise, when re-running whole-image detection, new results would overlap the old results about to be deleted and be subtracted entirely
        replaced_class_names: classes being replaced when skip_replaced_ai is set; None means all ai_prelabel rows of this image will be replaced

    Returns:
        uint8 binary mask (255=annotated)
    """
    import cv2
    import numpy as np

    mask = np.zeros((int(height), int(width)), dtype=np.uint8)
    rows = (
        db.query(DetectedObject)
        .filter(
            DetectedObject.task_id == annotation_task_id,
            DetectedObject.image_id == image_id,
            DetectedObject.included.is_(True),
        )
        .all()
    )
    only_set = (
        {str(n).strip() for n in only_class_names if str(n or "").strip()}
        if only_class_names else None
    )
    replaced_set = (
        {str(n).strip() for n in replaced_class_names if str(n or "").strip()}
        if replaced_class_names else None
    )
    for row in rows:
        if only_set is not None and (row.class_name or "").strip() not in only_set:
            continue
        if (
            skip_replaced_ai
            and (row.source or "") == "ai_prelabel"
            and (replaced_set is None or (row.class_name or "").strip() in replaced_set)
        ):
            continue
        poly = row.polygon or []
        if len(poly) < 3:
            continue
        try:
            arr = np.array(
                [[int(round(float(p[0]))), int(round(float(p[1])))] for p in poly],
                dtype=np.int32,
            )
        except (TypeError, ValueError, IndexError):
            continue
        if arr.shape[0] < 3:
            continue
        cv2.fillPoly(mask, [arr], 255)
    return mask
def _class_name_variants(class_name: Optional[str]) -> List[str]:
    """Spellings a class name may have in the database (aliases, before and after
    normalization); used to match objects of the same class and to delete by class."""
    from utils.class_name_util import (
        class_names_for_target, normalize_class_name, sanitize_class_code)

    raw = str(class_name or "").strip()
    if not raw:
        return []
    out: List[str] = []

    def _add(value: Optional[str]) -> None:
        value = str(value or "").strip()
        if value and value not in out:
            out.append(value)

    for base in (raw, normalize_class_name(raw), sanitize_class_code(raw)):
        _add(base)
        for variant in class_names_for_target(base):
            _add(variant)
    return out


def _approx_contour_points(
    contour,
    max_points: int = 800,
    *,
    epsilon_ratio: float = 0.0008,
    min_epsilon: float = 0.5,
):
    """Approximate an OpenCV contour as [[x,y], ...] (denser by default, to avoid sparse anchors on box-selection edges)."""
    import cv2
    import numpy as np

    if contour is None or len(contour) < 3:
        return None
    peri = float(cv2.arcLength(contour, True))
    epsilon = max(float(min_epsilon), float(epsilon_ratio) * peri)
    approx = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2)
    if len(approx) < 12 and peri > 80:
        epsilon = max(0.35, 0.0005 * peri)
        approx = cv2.approxPolyDP(contour, epsilon, True).reshape(-1, 2)
    if len(approx) < 3:
        return None
    if len(approx) > max_points:
        idx = np.linspace(0, len(approx) - 1, num=max_points, dtype=np.int32)
        approx = approx[idx]
    if len(approx) < 3:
        return None
    return approx.astype(np.float64)
def _keyhole_merge_rings(outer, holes):
    """Join the outer ring and holes with bridges into a single simple polygon (for fillPoly / front-end filling with holes left empty)."""
    import numpy as np

    if outer is None or len(outer) < 3:
        return None
    result = [ [float(p[0]), float(p[1])] for p in outer ]
    for hole in holes or []:
        if hole is None or len(hole) < 3:
            continue
        hole_pts = [ [float(p[0]), float(p[1])] for p in hole ]
        best_d = None
        best_oi = 0
        best_hi = 0
        for oi, op in enumerate(result):
            for hi, hp in enumerate(hole_pts):
                d = (op[0] - hp[0]) ** 2 + (op[1] - hp[1]) ** 2
                if best_d is None or d < best_d:
                    best_d = d
                    best_oi = oi
                    best_hi = hi
        ordered = hole_pts[best_hi:] + hole_pts[:best_hi] + [hole_pts[best_hi]]
        result = result[: best_oi + 1] + ordered + result[best_oi:]
    if len(result) < 3:
        return None
    return result
def _mask_to_polygon_with_holes(mask, max_points: int = 1200):
    """Binary mask -> polygon; with holes use keyhole bridging, keeping the 'remaining area' in one piece where possible."""
    import cv2
    import numpy as np
    from core.lm.geometry import mask_to_polygon

    if mask is None or not np.any(mask):
        return None
    binary = (mask > 0).astype(np.uint8)
    contours, hierarchy = cv2.findContours(
        binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE
    )
    if not contours:
        return None
    if hierarchy is None:
        return mask_to_polygon(
            binary, max_points=max_points, epsilon_ratio=0.0008, min_epsilon=0.5
        )

    hier = hierarchy[0]
    outer_indices = [i for i, h in enumerate(hier) if int(h[3]) < 0]
    if not outer_indices:
        return mask_to_polygon(
            binary, max_points=max_points, epsilon_ratio=0.0008, min_epsilon=0.5
        )
    outer_idx = max(outer_indices, key=lambda i: cv2.contourArea(contours[i]))
    outer = _approx_contour_points(contours[outer_idx], max_points=max_points)
    if outer is None:
        return None

    holes = []
    child = int(hier[outer_idx][2])
    hole_budget = max(120, max_points // 2)
    while child >= 0:
        if cv2.contourArea(contours[child]) >= 4:
            hole = _approx_contour_points(contours[child], max_points=hole_budget)
            if hole is not None:
                holes.append(hole)
        child = int(hier[child][0])

    if not holes:
        return [[float(p[0]), float(p[1])] for p in outer]
    merged = _keyhole_merge_rings(outer, holes)
    return merged
def _shapes_from_binary_mask(
    mask,
    *,
    label: str,
    min_area: int = 32,
    merge_components: bool = True,
    largest_only: bool = False,
) -> List[Dict[str, Any]]:
    """Convert a binary region into a shape list (each connected outer ring is one object, holes saved separately, all measures computed from rings)

    Args:
        mask: binary region
        label: class name
        min_area: minimum pixel area (after subtracting holes)
        merge_components: legacy parameter; disconnected fragments are always split into independent objects and no longer merged into the largest contour
        largest_only: keep only the largest connected piece (one detection / one prompt = one object)
    """
    import numpy as np
    from ai_workers.postprocess.morphology import keyhole_merge, mask_to_rings

    if mask is None or not np.any(mask):
        return []
    max_points = 1200 if merge_components else 800
    shapes: List[Dict[str, Any]] = []
    for outer, holes in mask_to_rings(mask, min_area=float(min_area), max_points=max_points,
                                      largest_only=largest_only):
        shape = {
            "label": label,
            "points": keyhole_merge(outer, holes) if holes else outer,
            "shape_type": "polygon",
            "score": 1.0,
        }
        if holes:
            shape["holes"] = holes
        shapes.append(shape)
    return shapes


def _shape_display_points(shape: Dict[str, Any]) -> List[List[float]]:
    """shape -> display polygon: the outer ring returned by XAL + holes bridged into a single polygon (already bridged shapes are returned as is)

    Args:
        shape: normalized shape
    """
    from ai_workers.postprocess.morphology import holes_still_present, keyhole_merge

    points = shape.get("points") or []
    holes = shape.get("holes") or []
    if not holes or holes_still_present(points, holes):
        return points
    return keyhole_merge(points, holes)


def _subtract_existing_from_shapes(
    shapes: List[Dict[str, Any]],
    exclude_mask,
    *,
    min_area: int = 24,
    keep_largest: bool = True,
) -> List[Dict[str, Any]]:
    """Subtract already annotated regions from new contours to avoid overlap.

    keep_largest: after subtraction keep only the largest piece per shape (instance objects are not split into several by subtraction); pass False for semantic segmentation
    """
    import cv2
    import numpy as np

    if exclude_mask is None or not np.any(exclude_mask) or not shapes:
        return shapes
    h, w = exclude_mask.shape[:2]
    out: List[Dict[str, Any]] = []
    for shape in shapes:
        pts = shape.get("points") or []
        if len(pts) < 3:
            continue
        canvas = np.zeros((h, w), dtype=np.uint8)
        from ai_workers.postprocess.morphology import outer_from_keyhole
        holes = shape.get("holes") or []
        rings = [outer_from_keyhole(pts, holes)] + list(holes)
        try:
            arrs = [
                np.array([[int(round(float(p[0]))), int(round(float(p[1])))] for p in ring], dtype=np.int32)
                for ring in rings if ring and len(ring) >= 3
            ]
        except (TypeError, ValueError, IndexError):
            continue
        if not arrs or arrs[0].shape[0] < 3:
            continue
        cv2.fillPoly(canvas, arrs, 255)
        area = int(np.count_nonzero(canvas))
        overlap = int(np.count_nonzero((canvas > 0) & (exclude_mask > 0)))
        # Most of the new contour already lies on an annotated protrusion: drop it entirely, so a low-confidence expansion does not leave a rim of residue
        if area > 0 and overlap / float(area) >= 0.45:
            continue
        canvas[exclude_mask > 0] = 0
        label = str(shape.get("label") or "unknown")
        pieces = _shapes_from_binary_mask(
            canvas,
            label=label,
            min_area=min_area,
            merge_components=False,
            largest_only=keep_largest,
        )
        score = shape.get("score")
        for piece in pieces:
            if score is not None:
                piece["score"] = score
            out.append(piece)
    return out
def _region_mask_from_predict_params(image_abs: str, predict_params: Dict[str, Any]):
    """Build a region mask from a box / scribble / polygon prompt (SAM is not called)."""
    import cv2
    import numpy as np
    from core.sbfsem.segmentation_util import _decode_rough_mask_png

    width, height = _image_size_from_path(image_abs)
    rough_mask_png = predict_params.pop("rough_mask_png", None) or predict_params.pop(
        "roughMaskPng", None
    )
    placement = predict_params.pop("rough_placement_box", None)
    prompt_type = str(predict_params.get("prompt_type") or "").strip().lower()

    if rough_mask_png:
        return _decode_rough_mask_png(
            rough_mask_png,
            width,
            height,
            placement_box=placement,
        )

    rect = predict_params.get("rect")
    if isinstance(rect, (list, tuple)) and len(rect) >= 4:
        try:
            x0, y0, x1, y1 = [float(rect[i]) for i in range(4)]
        except (TypeError, ValueError):
            raise BizError(ERR_ANNOTATION_INVALID, "Invalid box coordinates")
        if x1 < x0:
            x0, x1 = x1, x0
        if y1 < y0:
            y0, y1 = y1, y0
        if (x1 - x0) < 2 or (y1 - y0) < 2:
            raise BizError(ERR_ANNOTATION_INVALID, "Selected box is too small")
        mask = np.zeros((height, width), dtype=np.uint8)
        cv2.rectangle(
            mask,
            (int(round(x0)), int(round(y0))),
            (int(round(x1)) - 1, int(round(y1)) - 1),
            255,
            thickness=-1,
        )
        return mask

    if prompt_type in ("point", "points"):
        raise BizError(
            ERR_ANNOTATION_INVALID,
            "Remaining-area completion requires a box, polygon or scribble area; a single point is not supported",
        )
    raise BizError(ERR_ANNOTATION_INVALID, "Remaining-area completion requires a box or scribble area")
def _build_residual_shapes(
    db: Session,
    *,
    annotation_task_id: str,
    image_id: str,
    image_abs: str,
    predict_params: Dict[str, Any],
    default_class: Optional[str],
    exclude_existing: bool = True,
) -> List[Dict[str, Any]]:
    """Region minus annotated -> remaining class contours (e.g. annotate the cell first, then box the cell wall)."""
    import numpy as np
    from utils.class_name_util import sanitize_class_code

    region = _region_mask_from_predict_params(image_abs, dict(predict_params))
    if region is None or not np.any(region):
        raise BizError(ERR_ANNOTATION_INVALID, "The completion area is empty, please box or scribble again")

    height, width = region.shape[:2]
    residual = (region > 0).astype("uint8") * 255
    if exclude_existing:
        occupied = _build_included_objects_mask(
            db,
            annotation_task_id=annotation_task_id,
            image_id=image_id,
            width=width,
            height=height,
        )
        residual[occupied > 0] = 0

    if not np.any(residual):
        raise BizError(
            ERR_ANNOTATION_INVALID,
            "The box is already fully covered by existing annotations; there is no remaining area to complete",
        )

    label = sanitize_class_code(default_class) if default_class else None
    label = (label or (default_class or "").strip() or "unknown")
    return _shapes_from_binary_mask(
        residual,
        label=label,
        min_area=32,
        merge_components=True,
    )
# Semantic segmentation models: the mask of one class may legitimately have several pieces, so do not keep only the largest piece as 'one detection, one object'
SEMANTIC_XAL_MODEL_IDS = frozenset({"cell_wall_semantic"})

# In whole-image detection the classes of the two models do not overlap: re-running cell wall keeps existing organelles, and vice versa
_AUTO_MODEL_OWN_CLASSES = {
    "organelle7_instance": (
        "chloroplast",
        "mitochondria",
        "nucleus",
        "starch_granule",
        "thylakoid",
        "endoplasmic_reticulum",
        "plastoglobule",
    ),
    "cell_wall_semantic": ("cell_wall",),
}


def _ephemeral_objects_from_shapes(db: Session,
                                   *,
                                   image_id: str,
                                   shapes: List[Dict[str, Any]],
                                   default_conf: float,
                                   annotator: str) -> List[Dict[str, Any]]:
    """Convert predict shapes into temporary objects with the same structure as list_objects (not written to the database)

    Args:
        db: Session (used only to compute morphology measures)
        image_id: image ID
        shapes: normalized shape list
        default_conf: default confidence
        annotator: annotator identifier
    """
    from services.ai_service import _compute_polygon_metrics
    from utils.class_name_util import normalize_class_name, sanitize_class_code

    objects: List[Dict[str, Any]] = []
    for shape in shapes:
        points = shape.get("points") or []
        if len(points) < 3:
            continue
        label = (
            sanitize_class_code(shape.get("label"))
            or normalize_class_name(shape.get("label"))
            or "unknown"
        )
        conf_score = shape.get("score")
        if conf_score is None:
            conf_score = default_conf
        metrics = _compute_polygon_metrics(
            db, image_id, _shape_display_points(shape), label, float(conf_score or 0),
            require_calibrated=False, holes=shape.get("holes"))
        oid = f"TMP-{uuid.uuid4().hex[:12]}"
        objects.append({
            "object_id": oid,
            "image_id": image_id,
            "image_name": image_id,
            "class_name": label,
            "confidence": float(conf_score or 0),
            "bbox": metrics.get("bbox"),
            "polygon": metrics.get("polygon") or points,
            "area_pixel": metrics.get("area_pixel"),
            "area_real_um2": metrics.get("area_real_um2"),
            "perimeter_pixel": metrics.get("perimeter_pixel"),
            "perimeter_um": metrics.get("perimeter_real_um"),
            "major_axis_um": metrics.get("major_axis_real_um"),
            "minor_axis_um": metrics.get("minor_axis_real_um"),
            "roundness": metrics.get("roundness"),
            "aspect_ratio": metrics.get("aspect_ratio"),
            "circularity": metrics.get("circularity"),
            "orientation_deg": metrics.get("orientation_deg"),
            "holes": metrics.get("holes"),
            "source": "ai_prelabel",
            "review_status": "pending",
            "included": True,
            "annotator": annotator,
            "ephemeral": True,
        })
    return objects


def _persist_xal_predict_shapes(db: Session,
                                *,
                                annotation_task_id: str,
                                image_id: str,
                                shapes: List[Dict[str, Any]],
                                default_conf: float,
                                annotator: str,
                                replace_ai: bool = True,
                                replace_class_names: Optional[List[str]] = None,
                                origin_model_id: Optional[str] = None,
                                source: str = "ai_prelabel") -> Dict[str, Any]:
    """Write XAL predict shapes into detected_object

    When replace_class_names is given, only old AI results of these classes are deleted; other classes are kept.
    origin_model_id is the model that produced the contour (not modified after writing).
    source: whole-image automatic inference is ai_prelabel; interactive segmentation with human prompts and remaining-area completion are manual.
    """
    from services.ai_service import _compute_polygon_metrics
    from services.ai_svc_common import morphology_columns
    from utils.class_name_util import normalize_class_name, sanitize_class_code

    if replace_ai:
        _delete_ai_prelabel_rows(
            db,
            annotation_task_id,
            image_id,
            class_names=replace_class_names,
        )
        db.commit()

    object_ids: List[str] = []
    for shape in shapes:
        label = sanitize_class_code(shape.get("label")) or normalize_class_name(shape.get("label")) or "unknown"
        conf_score = shape.get("score")
        if conf_score is None:
            conf_score = default_conf
        metrics = _compute_polygon_metrics(
            db, image_id, _shape_display_points(shape), label, float(conf_score or 0),
            require_calibrated=False, holes=shape.get("holes"))
        oid = f"OBJ-{uuid.uuid4().hex[:12]}"
        db.add(DetectedObject(
            object_id=oid,
            task_id=annotation_task_id,
            image_id=image_id,
            class_name=label,
            confidence=float(conf_score or 0),
            **morphology_columns(metrics),
            source=source,
            origin_model_id=(str(origin_model_id)[:80] if origin_model_id else None),
            origin_task_id=annotation_task_id,
            review_status="pending",
            annotator=annotator,
        ))
        object_ids.append(oid)
    db.commit()
    if object_ids:
        from services.image_service import sync_image_status_from_annotation
        sync_image_status_from_annotation(db, image_id, commit=True)
        ensure_task_annotator(db, annotation_task_id, annotator, commit=True)
    return {"object_ids": object_ids, "shape_count": len(object_ids)}


def _finalize_predict_shapes(db: Session,
                             *,
                             annotation_task_id: str,
                             image_id: str,
                             shapes: List[Dict[str, Any]],
                             default_conf: float,
                             annotator: str,
                             replace_ai: bool,
                             replace_class_names: Optional[List[str]],
                             persist: bool,
                             origin_model_id: Optional[str] = None,
                             source: str = "ai_prelabel") -> Dict[str, Any]:
    """Persist, or return an ephemeral object list (see _persist_xal_predict_shapes for source)"""
    # Interactive segmentation with human prompts and remaining-area completion (source=manual) always record confidence 1.0, consistent with hand-drawn objects.
    # Previously, when SAM2 returned no score the request threshold 0.3 was written, and rebuilding a contour while avoiding existing objects hard-coded 1.0; neither is a model score,
    # and when filtering statistics objects by minimum confidence, manual objects at 0.3 were wrongly filtered out.
    # SAM3 results (exemplar expansion / text prompt) are recorded as manual but keep SAM3's own score.
    if source == "manual" and not str(origin_model_id or "").strip().lower().startswith("segment_anything_3"):
        default_conf = 1.0
        shapes = [dict(s, score=1.0) for s in shapes]
    if not persist:
        objects = _ephemeral_objects_from_shapes(
            db,
            image_id=image_id,
            shapes=shapes,
            default_conf=default_conf,
            annotator=annotator,
        )
        for o in objects:
            o["source"] = source
        return {
            "object_ids": [o["object_id"] for o in objects],
            "shape_count": len(objects),
            "objects": objects,
            "ephemeral": True,
            "persist": False,
            "replace_ai": bool(replace_ai),
            "replace_class_names": list(replace_class_names) if replace_class_names else None,
        }
    saved = _persist_xal_predict_shapes(
        db,
        annotation_task_id=annotation_task_id,
        image_id=image_id,
        shapes=shapes,
        default_conf=default_conf,
        annotator=annotator,
        replace_ai=replace_ai,
        replace_class_names=replace_class_names,
        origin_model_id=origin_model_id,
        source=source,
    )
    saved["ephemeral"] = False
    saved["persist"] = True
    return saved


PROMPT_PARAM_KEYS = ("marks", "points", "rect", "rough_mask_png", "rough_mask",
                     "text_prompt", "text", "prompt", "exemplar_shapes")
PROMPT_WORKFLOWS = ("grounding_then_sam3", "sam3_text", "sam3_exemplar")


def _is_prompted_predict(params: Dict[str, Any], workflow: str = "") -> bool:
    """Whether this is interactive segmentation with a human prompt (point / box / scribble / text / exemplar); if so the result is recorded as manual

    Args:
        params: predict parameters (before pop)
        workflow: workflow name
    """
    if (workflow or "").strip().lower() in PROMPT_WORKFLOWS:
        return True
    return any(params.get(k) not in (None, "", [], {}) for k in PROMPT_PARAM_KEYS)


def apply_xal_predict_for_image(db: Session,
                                *,
                                annotation_task_id: str,
                                image_id: str,
                                model_id: Optional[str] = None,
                                params: Optional[Dict[str, Any]] = None,
                                annotator: str = "xal-server",
                                replace_ai: bool = True,
                                default_class: Optional[str] = None,
                                workflow: Optional[str] = None,
                                grounding_model_id: Optional[str] = None,
                                sam3_model_id: Optional[str] = None,
                                persist: bool = True) -> Dict[str, Any]:
    """Single-image inference through the model service and persistence (web AI assistance)

    Args:
        db: Session
        annotation_task_id: annotation task ID
        image_id: image ID
        model_id: XAL model ID
        params: predict parameters (conf / SAM point-box prompts / text_prompt, etc.)
        annotator: annotation source identifier
        replace_ai: whether to clear this image's ai_prelabel first
        default_class: default class when interactive segmentation has no label
        workflow: optional grounding_then_sam3 / sam3_text / sam3_exemplar (exemplar box expansion of the same class)
        grounding_model_id: Grounding model for workflow, default qwen3vl_grounding_transformers
        sam3_model_id: SAM3 model for workflow, default segment_anything_3
        persist: when False, only compute without saving and return ephemeral objects (demo read-only)
        params.display_adjust: optional, same as the brightness/contrast panel on the annotation page; affects only the pixels sent to the model this time, coordinates remain in the original image
    """
    import config
    from services.image_service import get_inference_image_abs
    from services import xal_server_client
    from services import xanylabeling_service

    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == annotation_task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task does not exist", http_status=404)
    if image_id not in (task.image_ids_json or []):
        raise BizError(ERR_ANNOTATION_INVALID, "Image is not in this annotation task", http_status=400)

    mid = model_id or getattr(config, "XANYLABELING_SERVER_DEFAULT_MODEL", "plant_organelle_seg")
    from services import xal_model_sync
    mid = xal_model_sync.resolve_xal_model_id(db, model_id) if model_id else mid

    image_abs = get_inference_image_abs(db, image_id)
    if not image_abs or not os.path.isfile(image_abs):
        raise BizError(ERR_ANNOTATION_INVALID, f"Image unavailable: {image_id}", http_status=404)

    # Release the read-only transaction, so a long XAL inference does not block clearing ai_prelabel of the same image
    db.commit()

    wf = (workflow or (params or {}).get("workflow") or "").strip().lower()
    predict_params = dict(params or {})
    predict_params.pop("workflow", None)
    prompted = _is_prompted_predict(predict_params, wf)
    # Display adjustments are not passed in XAL params; they only decide the pixels sent to the model
    display_adjust = predict_params.pop("display_adjust", None)
    fill_mode = str(predict_params.pop("fill_mode", "") or "").strip().lower()
    exclude_existing = _coerce_bool_param(
        predict_params.pop("exclude_existing", True), default=True
    )
    # Avoidance scope: all = avoid all classes (default, behavior unchanged);
    # same_class = avoid only existing objects of the same class as default_class (nested classes: chloroplast > starch granule, nucleus > nucleolus).
    # Remaining-area completion and whole-image detection (no default_class) always use all
    exclude_scope = str(predict_params.pop("exclude_scope", "all") or "all").strip().lower()
    if exclude_scope not in ("all", "same_class"):
        exclude_scope = "all"
    default_conf = 0.3
    rough_mask_for_clip = None

    # Remaining-area completion: box/scribble area minus existing annotations, SAM not called (suits annotating the cell first, then boxing the whole cell wall)
    if fill_mode == "residual":
        shapes = _build_residual_shapes(
            db,
            annotation_task_id=annotation_task_id,
            image_id=image_id,
            image_abs=image_abs,
            predict_params=predict_params,
            default_class=default_class,
            exclude_existing=exclude_existing,
        )
        saved = _finalize_predict_shapes(
            db,
            annotation_task_id=annotation_task_id,
            image_id=image_id,
            shapes=shapes,
            default_conf=1.0,
            annotator=annotator,
            replace_ai=replace_ai,
            replace_class_names=_owned_classes_for_model(mid) if replace_ai else None,
            persist=persist,
            origin_model_id="residual_fill",
            source="manual",
        )
        target_codes = None
        if persist:
            registry = xanylabeling_service.refresh_task_target_codes(db, annotation_task_id)
            sync_task_progress(db, annotation_task_id, auto_status=False)
            target_codes = registry.get("target_codes")
        out = {
            "backend": "residual_fill",
            "model_id": mid,
            "shape_count": saved.get("shape_count", 0),
            "object_ids": saved.get("object_ids") or [],
            "shapes": shapes,
            "target_codes": target_codes,
            "workflow": "residual",
            "exclude_existing": exclude_existing,
            "fill_mode": "residual",
            "ephemeral": bool(saved.get("ephemeral")),
            "persist": bool(saved.get("persist", persist)),
        }
        if saved.get("objects") is not None:
            out["objects"] = saved["objects"]
            out["replace_ai"] = saved.get("replace_ai")
            out["replace_class_names"] = saved.get("replace_class_names")
        return out

    from services.image_display_adjust import adjusted_inference_image

    # Point / expansion / text all use the adjusted grayscale; boxes and points remain original-image pixel coordinates
    with adjusted_inference_image(image_abs, display_adjust) as (infer_abs, display_adjust_applied):
        if wf == "grounding_then_sam3":
            text_prompt = str(
                predict_params.get("text_prompt")
                or predict_params.get("text")
                or predict_params.get("prompt")
                or ""
            ).strip()
            if not text_prompt:
                raise BizError(ERR_ANNOTATION_INVALID, "grounding_then_sam3 requires text_prompt")
            conf_val = predict_params.get("conf_threshold", predict_params.get("conf"))
            g_mid = grounding_model_id or predict_params.pop("grounding_model_id", None) or "qwen3vl_grounding_transformers"
            s_mid = sam3_model_id or predict_params.pop("sam3_model_id", None) or "segment_anything_3"
            pred = xal_server_client.predict_grounding_then_sam3(
                infer_abs,
                text_prompt,
                grounding_model_id=g_mid,
                sam3_model_id=s_mid,
                conf_threshold=float(conf_val) if conf_val is not None else None,
            )
            mid = s_mid
            default_conf = float(conf_val or 0.25)
        elif wf == "sam3_exemplar":
            exemplar_shapes = predict_params.pop("exemplar_shapes", None) or []
            if not exemplar_shapes:
                raise BizError(
                    ERR_ANNOTATION_INVALID,
                    "sam3_exemplar requires exemplar_shapes (at least one polygon/rectangle exemplar)",
                )
            max_ex = getattr(xal_server_client, "SAM3_EXEMPLAR_MAX_COUNT", 5)
            if len(exemplar_shapes) > max_ex:
                raise BizError(
                    ERR_ANNOTATION_INVALID,
                    f"sam3_exemplar allows at most {max_ex} exemplars",
                )
            s_mid = sam3_model_id or predict_params.pop("sam3_model_id", None) or "segment_anything_3"
            conf_val = predict_params.get("conf_threshold", predict_params.get("conf", 0.25))
            pred = xal_server_client.predict_sam3_exemplar(
                infer_abs,
                exemplar_shapes,
                sam3_model_id=s_mid,
                conf_threshold=float(conf_val) if conf_val is not None else None,
                extra_params=predict_params,
            )
            mid = s_mid
            default_conf = float(conf_val or 0.25)
        elif wf == "sam3_text" or (not wf and mid and "segment_anything_3" in str(mid).lower()):
            text_prompt = str(
                predict_params.get("text_prompt")
                or predict_params.get("text")
                or ""
            ).strip()
            if not text_prompt:
                raise BizError(ERR_ANNOTATION_INVALID, "SAM3 text segmentation requires text_prompt")
            s_mid = sam3_model_id or mid or "segment_anything_3"
            conf_val = predict_params.get("conf_threshold", predict_params.get("conf", 0.25))
            pred = xal_server_client.predict_grounding_then_sam3(
                infer_abs,
                text_prompt,
                sam3_model_id=s_mid,
                conf_threshold=float(conf_val) if conf_val is not None else None,
                skip_grounding=True,
            )
            mid = s_mid
            default_conf = float(conf_val or 0.25)
        else:
            # Scribble rough area: converted to a rectangle prompt for XAL, and the result is clipped back to the rough area. The mask is decoded at original image size
            predict_params, rough_mask_for_clip = _prepare_mask_prompt_for_xal(
                image_abs, predict_params
            )
            pred = xal_server_client.predict_image(infer_abs, mid, predict_params)
            default_conf = float(
                predict_params.pop("conf_threshold", predict_params.pop("conf", config.AI_DEFAULT_CONF_THRESHOLD)) or config.AI_DEFAULT_CONF_THRESHOLD
            )

    if not pred.get("ok"):
        msg = pred.get("message") or "Model service inference failed"
        if pred.get("status_code") == 503:
            raise xal_server_client.XalServerBusyError(msg)
        raise BizError(ERR_TASK_FAILED, msg)

    shapes = xal_server_client.normalize_predict_shapes(pred.get("shapes") or [])
    if rough_mask_for_clip is not None:
        shapes = _clip_shapes_to_rough_mask(shapes, rough_mask_for_clip)
    if default_class:
        from utils.class_name_util import sanitize_class_code
        fallback = sanitize_class_code(default_class.strip()) or default_class.strip()
        placeholder_labels = {"unknown", "autolabel_object", "object", "autolabel", ""}
        for shape in shapes:
            raw_label = str(shape.get("label") or "").strip()
            norm_label = raw_label.lower().replace("-", "_")
            if not raw_label or norm_label in placeholder_labels:
                shape["label"] = fallback

    # Old ai_prelabel rows that will be deleted before this ingest must not occupy space, otherwise re-running whole-image detection subtracts the new result using the old one
    replaced_classes = _owned_classes_for_model(mid) if replace_ai else None
    skip_replaced = bool(replace_ai and persist)
    if exclude_existing and shapes:
        width, height = _image_size_from_path(image_abs)
        only_classes = None
        if exclude_scope == "same_class" and default_class:
            only_classes = _class_name_variants(default_class) or None
        occupied = _build_included_objects_mask(
            db,
            annotation_task_id=annotation_task_id,
            image_id=image_id,
            width=width,
            height=height,
            only_class_names=only_classes,
            skip_replaced_ai=skip_replaced,
            replaced_class_names=replaced_classes,
        )
        shapes = _subtract_existing_from_shapes(
            shapes, occupied, keep_largest=mid not in SEMANTIC_XAL_MODEL_IDS)

    saved = _finalize_predict_shapes(
        db,
        annotation_task_id=annotation_task_id,
        image_id=image_id,
        shapes=shapes,
        default_conf=default_conf,
        annotator=annotator,
        replace_ai=replace_ai,
        replace_class_names=replaced_classes,
        persist=persist,
        origin_model_id=mid,
        source="manual" if prompted else "ai_prelabel",
    )
    target_codes = None
    if persist:
        registry = xanylabeling_service.refresh_task_target_codes(db, annotation_task_id)
        sync_task_progress(db, annotation_task_id, auto_status=False)
        target_codes = registry.get("target_codes")
    out = {
        "backend": "xal_server",
        "model_id": mid,
        "shape_count": saved.get("shape_count", 0),
        "object_ids": saved.get("object_ids") or [],
        "shapes": shapes,
        "target_codes": target_codes,
        "workflow": wf or None,
        "exclude_existing": exclude_existing,
        "exclude_scope": exclude_scope,
        "grounding_shape_count": pred.get("grounding_shape_count"),
        "used_marks": pred.get("used_marks"),
        "exemplar_mark_count": pred.get("exemplar_mark_count"),
        "dedup_removed_count": pred.get("dedup_removed_count"),
        "degenerate_removed_count": pred.get("degenerate_removed_count"),
        "dedup_iou_threshold": pred.get("dedup_iou_threshold"),
        "display_adjust_applied": bool(display_adjust_applied),
        "ephemeral": bool(saved.get("ephemeral")),
        "persist": bool(saved.get("persist", persist)),
    }
    if saved.get("objects") is not None:
        out["objects"] = saved["objects"]
        out["replace_ai"] = saved.get("replace_ai")
        out["replace_class_names"] = saved.get("replace_class_names")
    return out


def list_emview_prelabel_models(db: Session,
                                target_code: Optional[str] = None,
                                user: Optional[dict] = None) -> List[Dict[str, Any]]:
    """List published models that can run local inference on the annotation page (architectures such as nnUNet / QuantEM not synced to XAL)

    Args:
        db: database session
        target_code: optional, filter by target structure
    """
    from core.training.nnunetv2_catalog import is_nnunet_task
    from services.ai_service import model_usable_for_inference
    from services.xal_model_sync import _is_yolo_seg_type
    from utils.model_path_util import resolve_model_weights, resolve_nnunet_bundle

    target = (target_code or "").strip()
    rows: List[Dict[str, Any]] = []
    models = (db.query(ModelVersion)
              .filter(ModelVersion.published.is_(True),
                      ModelVersion.is_mock.isnot(True))
              .order_by(ModelVersion.created_at.desc())
              .all())
    from ai_workers.adapters import supports_segmentation_inference
    for m in models:
        if user is not None and not model_usable_for_inference(db, user, m):
            continue
        if not (m.xal_server_model_id or "").strip() and not supports_segmentation_inference(m.model_type):
            continue
        if target and m.target_code and m.target_code != target:
            continue
        if _is_yolo_seg_type(m.model_type) and m.xal_server_model_id:
            continue
        if is_nnunet_task(m.model_type):
            if not resolve_nnunet_bundle(m.file_path):
                continue
            backend = "emview_nnunet"
        elif _is_yolo_seg_type(m.model_type):
            if not resolve_model_weights(m.file_path):
                continue
            backend = "emview_yolo"
        else:
            continue
        rows.append({
            "model_id": m.model_id,
            "model_name": m.model_name,
            "model_type": m.model_type,
            "target_code": m.target_code,
            "version": m.version,
            "backend": backend,
            "metric_dice": m.metric_dice,
            "metric_precision": m.metric_precision,
            "metric_recall": m.metric_recall,
        })
    return rows
def apply_emview_predict_for_image(db: Session,
                                   *,
                                   annotation_task_id: str,
                                   image_id: str,
                                   emview_model_id: str,
                                   params: Optional[Dict[str, Any]] = None,
                                   annotator: str = "emview",
                                   replace_ai: bool = True,
                                   default_class: Optional[str] = None,
                                   persist: bool = True) -> Dict[str, Any]:
    """Single-image local inference (nnUNet / YOLO not on XAL) with writing to ai_prelabel

    When persist=False only ephemeral objects are returned and nothing is written to the database (demo read-only).
    """
    import config
    import tempfile
    from ai_workers.infer import run_single
    from services.image_service import get_inference_image_abs
    from utils.class_name_util import sanitize_class_code

    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == annotation_task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task does not exist", http_status=404)
    if image_id not in (task.image_ids_json or []):
        raise BizError(ERR_ANNOTATION_INVALID, "Image is not in this annotation task", http_status=400)

    model = db.query(ModelVersion).filter(ModelVersion.model_id == emview_model_id).first()
    if not model or not model.published:
        raise BizError(ERR_TASK_FAILED, "Model does not exist or is not published", http_status=404)

    image_abs = get_inference_image_abs(db, image_id)
    if not image_abs or not os.path.isfile(image_abs):
        raise BizError(ERR_ANNOTATION_INVALID, f"Image unavailable: {image_id}", http_status=404)

    predict_params = dict(params or {})
    display_adjust = predict_params.pop("display_adjust", None)
    conf = float(
        predict_params.get("conf_threshold")
        or predict_params.get("conf")
        or config.AI_DEFAULT_CONF_THRESHOLD
    )
    fallback_class = sanitize_class_code(default_class or model.target_code or "") or model.target_code

    from models.mysql.image import ImageScale
    pixel_size_nm = None
    scale_row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    if scale_row and scale_row.pixel_size_um and float(scale_row.pixel_size_um) > 0:
        pixel_size_nm = float(scale_row.pixel_size_um) * 1000.0
    if predict_params.get("pixel_size_nm") is not None:
        try:
            pixel_size_nm = float(predict_params["pixel_size_nm"])
        except (TypeError, ValueError):
            pass

    db.commit()

    try:
        with tempfile.TemporaryDirectory(prefix="emview-ann-pred-") as tmp:
            overlay = os.path.join(tmp, "overlay.jpg")
            mask = os.path.join(tmp, "mask.png")
            result_json = os.path.join(tmp, "result.json")
            from services.image_display_adjust import adjusted_inference_image
            with adjusted_inference_image(image_abs, display_adjust) as (infer_abs, display_adjust_applied):
                infer_out = run_single(
                    image_abs_path=infer_abs,
                    model_type=model.model_type or "",
                    weights_path=model.file_path or "",
                    conf=conf,
                    overlay_out=overlay,
                    mask_out=mask,
                    result_json_out=result_json,
                    target_code=model.target_code,
                    pixel_size_nm=pixel_size_nm,
                )
    except Exception as exc:
        if isinstance(exc, (ValueError, RuntimeError)) and not isinstance(exc, BizError):
            raise BizError(ERR_TASK_FAILED, f"Model inference failed: {exc}", http_status=400) from exc
        raise

    shapes: List[Dict[str, Any]] = []
    for obj in infer_out.get("objects") or []:
        poly = obj.get("polygon") or []
        if len(poly) < 3:
            continue
        label = sanitize_class_code(obj.get("class_name")) or fallback_class or "unknown"
        shapes.append({
            "label": label,
            "score": obj.get("confidence"),
            "points": poly,
        })

    saved = _finalize_predict_shapes(
        db,
        annotation_task_id=annotation_task_id,
        image_id=image_id,
        shapes=shapes,
        default_conf=conf,
        annotator=annotator,
        replace_ai=replace_ai,
        replace_class_names=None,
        persist=persist,
        origin_model_id=emview_model_id,
    )
    target_codes = None
    if persist:
        from services import xanylabeling_service
        registry = xanylabeling_service.refresh_task_target_codes(db, annotation_task_id)
        sync_task_progress(db, annotation_task_id, auto_status=False)
        target_codes = registry.get("target_codes")
    out = {
        "backend": "emview_local",
        "model_id": emview_model_id,
        "model_type": model.model_type,
        "shape_count": saved.get("shape_count", 0),
        "object_ids": saved.get("object_ids") or [],
        "shapes": shapes,
        "target_codes": target_codes,
        "display_adjust_applied": bool(display_adjust_applied),
        "ephemeral": bool(saved.get("ephemeral")),
        "persist": bool(saved.get("persist", persist)),
    }
    if saved.get("objects") is not None:
        out["objects"] = saved["objects"]
        out["replace_ai"] = saved.get("replace_ai")
        out["replace_class_names"] = saved.get("replace_class_names")
    return out
def _owned_classes_for_model(model_id: Optional[str]) -> Optional[List[str]]:
    """Classes each whole-image detection model is responsible for; unknown models return None, meaning whole-image replacement."""
    names = _AUTO_MODEL_OWN_CLASSES.get((model_id or "").strip())
    if not names:
        return None
    # Expand Chinese/English aliases (some classes are stored in the database under Chinese codes), otherwise old rows cannot be deleted on re-run
    out: List[str] = []
    for name in names:
        for variant in _class_name_variants(name):
            if variant not in out:
                out.append(variant)
    return out


def _delete_ai_prelabel_rows(db: Session,
                            task_id: str,
                            image_id: Optional[str] = None,
                            *,
                            class_names: Optional[List[str]] = None,
                            batch_size: int = 300) -> int:
    """Delete ai_prelabel objects in batches to shorten row-lock hold time

    Args:
        db: Session
        task_id: annotation/analysis task ID
        image_id: optional, delete a single image only
        class_names: optional, delete only these classes
        batch_size: DELETE LIMIT per batch
    Returns:
        cumulative number of rows deleted
    """
    total = 0
    lim = max(1, int(batch_size))
    class_filter = [str(name).strip() for name in (class_names or []) if str(name).strip()]
    while True:
        params: Dict[str, Any] = {
            "task_id": task_id,
            "source": "ai_prelabel",
        }
        sql = (
            "DELETE FROM detected_object "
            "WHERE task_id = :task_id AND source = :source "
        )
        if image_id:
            sql += "AND image_id = :image_id "
            params["image_id"] = image_id
        if class_filter:
            placeholders = []
            for idx, name in enumerate(class_filter):
                key = f"cls_{idx}"
                placeholders.append(f":{key}")
                params[key] = name
            sql += "AND class_name IN (" + ", ".join(placeholders) + ") "
        # Some MySQL drivers do not support LIMIT placeholders; batch_size is an internal constant, so it is safe to inline
        sql += f" LIMIT {lim}"
        try:
            result = db.execute(text(sql), params)
            n = int(result.rowcount or 0)
        except Exception as exc:
            db.rollback()
            msg = str(exc)
            if "1205" in msg or "Lock wait timeout" in msg:
                raise BizError(ERR_TASK_FAILED, "Database busy, please try again later", http_status=503) from exc
            raise
        total += n
        db.commit()
        if n < batch_size:
            break
    return total
def clear_ai_prelabel_objects(db: Session,
                              annotation_task_id: str,
                              image_id: Optional[str] = None) -> Dict[str, Any]:
    """Clear AI pre-label objects under an annotation task"""
    deleted = _delete_ai_prelabel_rows(db, annotation_task_id, image_id)
    # Clearing ai_prelabel does not change manual/corrected annotation progress, so sync_task_progress is not needed
    return {"deleted": deleted, "task_id": annotation_task_id, "image_id": image_id}
def run_xal_server_prelabel(annotation_task_id: str,
                            xal_model_id: Optional[str] = None,
                            conf: float = 0.3,
                            progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """Batch pre-label annotation task images through the model service

    Args:
        annotation_task_id: annotation task ID
        xal_model_id: XAL model ID, default plant_organelle_seg
        conf: confidence threshold
        progress_cb: Celery progress callback
    """
    import config
    from services.image_service import get_inference_image_abs
    from services import xal_server_client
    from services.ai_service import _compute_polygon_metrics
    from utils.class_name_util import normalize_class_name, sanitize_class_code

    model_id = xal_model_id or getattr(config, "XANYLABELING_SERVER_DEFAULT_MODEL", "plant_organelle_seg")
    db = SessionLocal()
    try:
        task = db.query(AnnotationTask).filter(AnnotationTask.task_id == annotation_task_id).first()
        if not task:
            raise BizError(ERR_TASK_FAILED, "Annotation task does not exist")

        st = xal_server_client.probe_status()
        if not st.get("reachable") or (st.get("models_loaded") or 0) < 1:
            raise xal_server_client.XalServerBusyError("Model service unavailable or no model loaded")

        ids = list(task.image_ids_json or [])
        total = len(ids)
        ok = 0
        fail = 0
        params = {"conf_threshold": float(conf), "iou_threshold": 0.7}
        target_codes = parse_target_codes(task.target_codes)

        for idx, image_id in enumerate(ids):
            try:
                image_abs = get_inference_image_abs(db, image_id)
                if not image_abs or not os.path.isfile(image_abs):
                    fail += 1
                    continue

                pred = xal_server_client.predict_image(image_abs, model_id, params)
                if not pred.get("ok"):
                    msg = pred.get("message") or "predict failed"
                    if pred.get("status_code") == 503:
                        raise xal_server_client.XalServerBusyError(msg)
                    fail += 1
                    continue

                shapes = xal_server_client.normalize_predict_shapes(pred.get("shapes") or [])
                shapes = [
                    sh for sh in shapes
                    if object_matches_any_target(sh.get("label"), target_codes)
                ]
                _persist_xal_predict_shapes(
                    db,
                    annotation_task_id=annotation_task_id,
                    image_id=image_id,
                    shapes=shapes,
                    default_conf=float(conf),
                    annotator=task.creator_id or "xal-server",
                    replace_ai=True,
                    origin_model_id=model_id,
                )
                ok += 1
            except xal_server_client.XalServerBusyError:
                db.rollback()
                raise
            except Exception as exc:
                db.rollback()
                logger.exception("XAL pre-labeling failed %s/%s: %s", annotation_task_id, image_id, exc)
                fail += 1

            if progress_cb:
                progress_cb(state="PROGRESS",
                            meta={"progress": int(100 * (idx + 1) / max(total, 1)),
                                  "backend": "xal_server"})

        from services.dict_target_service import ensure_target_types
        class_names = [sanitize_class_code(c) for c in (task.target_codes or "").split(",") if c.strip()]
        ensure_target_types(db, class_names, user_id=task.creator_id)
        sync_task_progress(db, annotation_task_id)
        return {"success": ok, "failed": fail, "backend": "xal_server", "model_id": model_id}
    finally:
        db.close()
