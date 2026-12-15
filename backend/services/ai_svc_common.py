# Polygon measures go through compute_ring_metrics (with holes, bbox from the outer ring); morphology_columns writes the columns uniformly
# Scale always comes from pixel_size_um in the database via scale_info_from_row
# Mock models (is_mock) cannot be used for inference
# Object summaries carry origin_model_id / origin_task_id
# apply_review_status: validates the review status value; a rejection means included=False
# Object list items include perimeter_pixel / perimeter_um
# Bridged polygons without holes are automatically split back into outer ring + holes
# metrics_from_geometry: when a falsely split self-touching polygon gives a minor axis of 0, fall back to the whole contour
# metrics_from_geometry is pure computation, shared with scripts/recompute_object_morphology.py for batch recomputation
import json
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import case as sa_case
from sqlalchemy import func as sa_func
from sqlalchemy import or_
from sqlalchemy.orm import Session

import config
from ai_workers.infer import run_single
from models.mysql.analysis import (
    AnalysisResult,
    AnalysisTask,
    DetectedObject,
    ModelVersion,
)
from models.mysql.image import Image, ImageScale
from models.mysql.user import User
from utils.database.mysql_db import SessionLocal
from utils.database.redis_db import publish_progress
from utils.errors import (
    BizError,
    ERR_IMAGE_NOT_FOUND,
    ERR_MODEL_NOT_FOUND,
    ERR_SCALE_MISSING,
    ERR_TASK_FAILED,
    ERR_UNAUTHORIZED,
)
from services.research_group_service import (
    apply_analysis_task_scope,
    is_platform_operator,
    user_group_ids,
)
from services.image_service import get_inference_image_abs
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url
from utils.log_util import get_logger
from utils.class_name_util import (
    AI_TARGET_ALL_CODE,
    normalize_class_name,
    resolve_detect_mode,
    sanitize_class_code,
    is_all_target_code,
)
from utils.scale_util import pixel_area_to_um2, pixel_to_um, scale_info_from_row


logger = get_logger("ai_service")



# ====== AI task <-> annotation task association (no administrator review) ======
# Contour precedence rules (same image_id + class_name, when the display layer de-duplicates by IoU):
#   1. Annotation task AN-* contours take precedence over AI task AI-* contours
#   2. Within one task: manual/corrected > accepted > ai
#   3. The AI page reads/writes only AI task objects; the annotation page reads/writes only AN task objects; no automatic two-way sync
CONTOUR_AUTHORITY_RULE = {
    "ai_analysis": "DetectedObject in the AI task (AI-*) is authoritative, used for detection QC and quantitative statistics",
    "annotation_training": "DetectedObject in the annotation task (AN-*) is authoritative, used for training sets and SAM/XAL",
    "image_library_display": "Across tasks, de-duplicate by class + IoU for display; annotation task contours take precedence",
    "cross_edit": "When jumping from AI refinement to annotation, objects are copied to the AN task only on an explicit 'import this image', replacing any existing imported copy for that image",
}

def _group_name_map(db: Session, group_ids: List[str]) -> Dict[str, str]:
    """Resolve research group names in batch"""
    if not group_ids:
        return {}
    from models.mysql.research_group import ResearchGroup
    rows = db.query(ResearchGroup.group_id, ResearchGroup.group_name).filter(
        ResearchGroup.group_id.in_(list(set(group_ids)))
    ).all()
    return {r[0]: r[1] for r in rows}


def model_visible_to_user(db: Session, user: Optional[dict], model: ModelVersion) -> bool:
    """Whether the current user can view this model (ModelHub list)"""
    if not model:
        return False
    if is_platform_operator(user):
        return True
    uid = (user or {}).get("user_id") or ""
    vis = (model.visibility or "group").lower()
    if vis == "public":
        return True
    if vis == "private":
        return bool(uid and model.created_by == uid)
    gids = user_group_ids(db, uid)
    return bool(model.research_group_id and model.research_group_id in gids)


def model_usable_for_inference(db: Session, user: Optional[dict], model: ModelVersion) -> bool:
    """Whether the current user can use this model in AI tasks (must be published and visible)"""
    if not model or not model.published or getattr(model, "is_mock", False):
        return False
    return model_visible_to_user(db, user, model)


def can_edit_model(db: Session, user: Optional[dict], model: ModelVersion) -> bool:
    """Whether model attributes can be edited"""
    if not model:
        return False
    if is_platform_operator(user):
        return True
    uid = (user or {}).get("user_id") or ""
    gids = user_group_ids(db, uid)
    return bool(model.research_group_id and model.research_group_id in gids)


def apply_model_scope(q, db: Session, user: Optional[dict]):
    """Non-platform roles can only see: own private + research group group + platform-wide public;
    and public/group models must be published (drafts are not shown to ordinary users)."""
    if is_platform_operator(user):
        return q
    uid = (user or {}).get("user_id") or ""
    gids = user_group_ids(db, uid)
    # Public models must be published; own private drafts remain visible (those being trained by the owner)
    public_clause = (
        (ModelVersion.visibility == "public") & (ModelVersion.published.is_(True))
    )
    clauses = [public_clause]
    if uid:
        clauses.append(
            (ModelVersion.visibility == "private") & (ModelVersion.created_by == uid)
        )
    if gids:
        clauses.append(
            (ModelVersion.visibility == "group")
            & (ModelVersion.research_group_id.in_(gids))
            & (ModelVersion.published.is_(True))
        )
    if not uid and not gids:
        return q.filter(public_clause)
    return q.filter(or_(*clauses))


def _groups_have_members(groups: List[Dict[str, Any]]) -> bool:
    """Whether the group list contains at least one image"""
    for g in groups or []:
        ids = g.get("image_ids") or []
        if ids:
            return True
        for img in g.get("images") or []:
            if isinstance(img, dict) and img.get("image_id"):
                return True
    return False


def _resolve_annotator_display_map(
        db: Session, user_ids: List[str]) -> Dict[str, Dict[str, Optional[str]]]:
    """Resolve annotator user_id -> username / full_name in batch (annotation operator display)"""
    ids = list({
        str(u).strip() for u in user_ids
        if u and str(u).strip() and str(u).strip() not in ("unknown",)
    })
    if not ids:
        return {}
    rows = db.query(User.user_id, User.username, User.full_name).filter(
        User.user_id.in_(ids)).all()
    return {
        r.user_id: {
            "username": r.username,
            "full_name": r.full_name,
        }
        for r in rows
    }


def _annotator_fields(o: DetectedObject,
                      user_map: Optional[Dict[str, Dict[str, Optional[str]]]] = None
                      ) -> Dict[str, Any]:
    """Assemble operator fields (raw id + login name / full name)"""
    aid = (o.annotator or "").strip() or None
    info = (user_map or {}).get(aid or "") if aid else None
    return {
        "annotator": aid,
        "annotator_username": (info or {}).get("username"),
        "annotator_full_name": (info or {}).get("full_name"),
    }


REVIEW_STATUSES = ("pending", "accepted", "rejected", "uncertain")


def apply_review_status(obj: DetectedObject, status: Any,
                        included: Optional[bool] = None) -> str:
    """Validate and write the object review status; a rejection excludes it from statistics, approval or revoking a rejection includes it (explicit included takes precedence)

    Args:
        obj: detected object
        status: pending/accepted/rejected/uncertain
        included: optional, explicitly set whether to include

    Returns:
        status written
    """
    st = str(status or "").strip().lower()
    if st not in REVIEW_STATUSES:
        raise BizError(ERR_TASK_FAILED,
                       f"Invalid review status: {status} (choose from {'/'.join(REVIEW_STATUSES)})",
                       http_status=400)
    prev = (obj.review_status or "").strip().lower()
    obj.review_status = st
    if included is not None:
        obj.included = bool(included)
    elif st == "rejected":
        obj.included = False
    elif st == "accepted" or prev == "rejected":
        obj.included = True
    return st


def _is_object_pending_review(review_status: Optional[str]) -> bool:
    rs = (review_status or "").strip().lower()
    return not rs or rs == "pending"


def _task_review_object_summary(db: Session, task_id: str) -> Dict[str, int]:
    """Task-level object review statistics (consistent with the review center)"""
    rows = (
        db.query(DetectedObject.review_status, DetectedObject.included)
        .filter(DetectedObject.task_id == task_id)
        .all()
    )
    stats = {
        "total_object_count": 0,
        "pending_object_count": 0,
        "accepted_object_count": 0,
        "rejected_object_count": 0,
        "uncertain_object_count": 0,
        "reviewed_object_count": 0,
    }
    for review_status, included in rows:
        if included is False:
            continue
        stats["total_object_count"] += 1
        rs = (review_status or "").strip().lower()
        if _is_object_pending_review(review_status):
            stats["pending_object_count"] += 1
        elif rs == "accepted":
            stats["accepted_object_count"] += 1
            stats["reviewed_object_count"] += 1
        elif rs == "rejected":
            stats["rejected_object_count"] += 1
            stats["reviewed_object_count"] += 1
        elif rs == "uncertain":
            stats["uncertain_object_count"] += 1
            stats["reviewed_object_count"] += 1
        else:
            stats["reviewed_object_count"] += 1
    return stats


def _compute_polygon_metrics(db: Session, image_id: str,
                             polygon: List[List[float]],
                             class_name: str = "",
                             confidence: float = 1.0,
                             *,
                             require_calibrated: bool = False,
                             holes: Optional[List[List[List[float]]]] = None) -> Dict[str, Any]:
    """Compute bbox and morphology measures from a polygon (pixels + physical size)

    Args:
        polygon: display polygon (with holes, the outer ring + holes bridged into one polygon, or a plain outer ring)
        require_calibrated: when True, require the scale to be calibrated (AI detection / pre-labeling)
        holes: list of hole rings; area/moments/perimeter use the outer ring and holes, bbox uses the outer ring
    """
    if require_calibrated:
        from utils.scale_guard import require_image_scale_calibrated
        require_image_scale_calibrated(db, image_id)
    else:
        from services.ingest_service import ensure_image_scale
        ensure_image_scale(db, image_id)

    scale_row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    return metrics_from_geometry(polygon, holes, scale_info_from_row(scale_row))


def metrics_from_geometry(polygon: List[List[float]],
                          holes: Optional[List[List[List[float]]]],
                          scale_info) -> Dict[str, Any]:
    """Polygon (+ holes) + scale -> morphology measures (pure computation, no database access)

    Shared by _compute_polygon_metrics and the batch recompute script so both use the same definitions.

    Args:
        polygon: display polygon (with holes, the outer ring + holes bridged into one polygon, or a plain outer ring)
        holes: list of hole rings, may be empty
        scale_info: return value of scale_info_from_row (physical quantities are None without a scale)
    """
    from ai_workers.postprocess.morphology import (
        compute_ring_metrics, outer_from_keyhole, split_keyhole_rings)

    if not polygon or len(polygon) < 3:
        raise BizError(ERR_TASK_FAILED, "A polygon needs at least 3 vertices")

    clean_poly = [[float(p[0]), float(p[1])] for p in polygon]
    clean_holes = [
        [[float(p[0]), float(p[1])] for p in hole]
        for hole in (holes or []) if hole and len(hole) >= 3
    ]
    if clean_holes:
        outer = outer_from_keyhole(clean_poly, clean_holes)
    else:
        # Bridged polygon without holes (saved by the editor): split back into outer ring + holes; bridge edges do not count toward the perimeter
        outer, clean_holes = split_keyhole_rings(clean_poly)
    if len(outer) < 3:
        outer = clean_poly
        clean_holes = []
    metrics = compute_ring_metrics(outer, clean_holes)
    # A self-touching polygon wrongly split into "outer ring + holes" degrades the second moments (minor axis 0, aspect ratio 0):
    # in that case fall back to the whole contour to avoid writing a minor axis of 0
    if (not holes and clean_holes and (metrics.get("area_pixel") or 0) > 0
            and (metrics.get("minor_axis_pixel") or 0) <= 0):
        fallback = compute_ring_metrics(clean_poly, [])
        if (fallback.get("minor_axis_pixel") or 0) > 0:
            metrics = fallback
            clean_holes = []
    bbox = metrics["bbox"]

    eq_diam_px = metrics.get("equivalent_diameter_pixel") or 0.0
    area_px = metrics.get("area_pixel") or 0.0
    perim_px = metrics.get("perimeter_pixel") or 0.0
    major_px = metrics.get("major_axis_pixel") or 0.0
    minor_px = metrics.get("minor_axis_pixel") or 0.0

    return {
        "polygon": clean_poly,
        "holes": clean_holes or None,
        "bbox": bbox,
        "area_pixel": area_px,
        "perimeter_pixel": perim_px,
        "major_axis_pixel": major_px,
        "minor_axis_pixel": minor_px,
        "roundness": metrics.get("roundness"),
        "aspect_ratio": metrics.get("aspect_ratio"),
        "circularity": metrics.get("circularity"),
        "orientation_deg": metrics.get("orientation_deg"),
        "equivalent_diameter_pixel": eq_diam_px,
        "equivalent_diameter_um": pixel_to_um(eq_diam_px, scale_info),
        "area_real_um2": pixel_area_to_um2(area_px, scale_info),
        "perimeter_real_um": pixel_to_um(perim_px, scale_info),
        "major_axis_real_um": pixel_to_um(major_px, scale_info),
        "minor_axis_real_um": pixel_to_um(minor_px, scale_info),
    }


MORPHOLOGY_COLUMNS = (
    "bbox", "polygon", "holes",
    "area_pixel", "area_real_um2", "perimeter_pixel", "perimeter_real_um",
    "major_axis_pixel", "major_axis_real_um", "minor_axis_pixel", "minor_axis_real_um",
    "equivalent_diameter_pixel", "equivalent_diameter_um",
    "roundness", "aspect_ratio", "circularity", "orientation_deg",
)


def morphology_columns(metrics: Dict[str, Any]) -> Dict[str, Any]:
    """_compute_polygon_metrics result -> DetectedObject morphology columns (shared by construction/assignment)

    Args:
        metrics: return value of _compute_polygon_metrics
    """
    return {k: metrics.get(k) for k in MORPHOLOGY_COLUMNS}


def imported_object_morphology(db: Session, image_id: str,
                               polygon: List[List[float]],
                               class_name: str = "") -> Dict[str, Any]:
    """Imported annotation (LabelMe/YOLO/COCO) -> morphology columns; for a degenerate polygon only the outer-ring bbox is given

    Args:
        db: Session
        image_id: image ID
        polygon: vertices
        class_name: class
    """
    from ai_workers.postprocess.morphology import polygon_bbox
    try:
        return morphology_columns(_compute_polygon_metrics(
            db, image_id, polygon, class_name, 1.0, require_calibrated=False))
    except Exception:
        return {"polygon": polygon, "bbox": polygon_bbox(polygon)}


def apply_morphology(obj: DetectedObject, metrics: Dict[str, Any]) -> None:
    """Write morphology measures back to an existing DetectedObject

    Args:
        obj: object row
        metrics: return value of _compute_polygon_metrics
    """
    for key, value in morphology_columns(metrics).items():
        setattr(obj, key, value)


def _object_item_dict(o: DetectedObject,
                      db: Optional[Session] = None,
                      user_map: Optional[Dict[str, Dict[str, Optional[str]]]] = None
                      ) -> Dict[str, Any]:
    """DetectedObject -> front-end list item (with operator)"""
    umap = user_map
    if umap is None and db is not None and o.annotator:
        umap = _resolve_annotator_display_map(db, [o.annotator])
    if umap is None:
        umap = {}
    return {
        "object_id": o.object_id,
        "image_id": o.image_id,
        "class_name": o.class_name,
        "confidence": o.confidence,
        "bbox": o.bbox,
        "polygon": o.polygon,
        "area_pixel": o.area_pixel,
        "area_real_um2": o.area_real_um2,
        "perimeter_pixel": o.perimeter_pixel,
        "perimeter_um": o.perimeter_real_um,
        "major_axis_um": o.major_axis_real_um,
        "minor_axis_um": o.minor_axis_real_um,
        "roundness": o.roundness,
        "aspect_ratio": o.aspect_ratio,
        "circularity": o.circularity,
        "orientation_deg": o.orientation_deg,
        "holes": o.holes,
        "source": o.source,
        "origin_model_id": getattr(o, "origin_model_id", None),
        "origin_task_id": getattr(o, "origin_task_id", None),
        "review_status": o.review_status,
        "included": o.included,
        **_annotator_fields(o, umap),
    }


def _read_annotation_link(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Read the annotation association from AI task params (compatible with the legacy training_review key)"""
    data = params or {}
    link = data.get("annotation_link")
    if isinstance(link, dict) and link.get("annotation_task_id"):
        return dict(link)
    legacy = data.get("training_review") or {}
    if isinstance(legacy, dict) and legacy.get("annotation_task_id"):
        return dict(legacy)
    return {}


def _write_annotation_link(task: AnalysisTask, link: Dict[str, Any]) -> None:
    """Write the annotation association and clean up the legacy training_review key"""
    params = dict(task.params_json or {})
    params["annotation_link"] = link
    params.pop("training_review", None)
    task.params_json = params


def _parse_ann_description(raw: Optional[str]) -> Dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _collect_task_image_ids(db: Session, task: AnalysisTask) -> List[str]:
    """Collect all image_ids involved in an AI task"""
    ids = list(task.image_ids_json or [])
    if ids:
        return ids
    rows = (db.query(AnalysisResult.image_id)
            .filter(AnalysisResult.task_id == task.task_id)
            .distinct().all())
    return [r[0] for r in rows if r[0]]


def _task_image_ids(db: Session, task: AnalysisTask) -> List[str]:
    """Collect all image_ids associated with a task"""
    ids = list(task.image_ids_json or [])
    if ids:
        return list(dict.fromkeys(str(i).strip() for i in ids if i))
    rows = db.query(AnalysisResult.image_id).filter(
        AnalysisResult.task_id == task.task_id
    ).all()
    return list(dict.fromkeys(r[0] for r in rows if r and r[0]))
