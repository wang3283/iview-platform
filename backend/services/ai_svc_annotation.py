# Split from ai_service.py: link between AI tasks and annotation tasks
from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from sqlalchemy.orm import Session
from datetime import datetime
import json
import uuid

from services.ai_svc_common import (  # noqa: F401
    _collect_task_image_ids,
    _parse_ann_description,
    _read_annotation_link,
    _write_annotation_link,
    logger,
)

def get_annotation_link(db: Session, task_id: str) -> Dict[str, Any]:
    """Read the annotation task ID and status linked to an AI task"""
    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task not found", http_status=404)
    link = _read_annotation_link(task.params_json)
    ann_id = link.get("annotation_task_id")
    ann_status = None
    ann_name = None
    if ann_id:
        from models.mysql.annotation import AnnotationTask
        ann = db.query(AnnotationTask).filter(AnnotationTask.task_id == ann_id).first()
        if ann:
            ann_status = ann.status
            ann_name = ann.task_name
    return {
        "analysis_task_id": task_id,
        "annotation_task_id": ann_id,
        "annotation_task_name": ann_name,
        "annotation_status": ann_status,
        **{k: v for k, v in link.items() if k not in ("annotation_task_id",)},
    }


def get_training_review(db: Session, task_id: str) -> Dict[str, Any]:
    """Legacy interface name: same as get_annotation_link"""
    return get_annotation_link(db, task_id)


AI_SOURCES = ("ai", "ai_prelabel")


def _copy_untouched(row: DetectedObject) -> bool:
    """Whether the imported copy was never edited manually (created_at equals updated_at)"""
    if row.created_at is None or row.updated_at is None:
        return True
    return row.updated_at == row.created_at


def _sync_image_objects_to_annotation(db: Session, ai_task_id: str,
                                      ann_task_id: str,
                                      image_id: str) -> Dict[str, Any]:
    """Import the "kept" objects of one image in an AI task into an annotation task

    Only replaces copies previously imported from the same AI task and not edited since (identified by origin_object_id / object_map);
    manual annotations and edited copies in the annotation task stay unchanged.
    After import, AI contours remain AI-sourced with pending_review and do not count toward manual annotation progress; manual/corrected objects in the AI task keep their original source.

    Args:
        db: Session
        ai_task_id: AI task ID
        ann_task_id: annotation task ID
        image_id: image ID

    Returns:
        imported_count / replaced_count / kept_edited_count and object_map (ai_object_id -> ann_object_id, this image only)
    """
    from models.mysql.annotation import AnnotationTask
    from services import annotation_service

    ann = db.query(AnnotationTask).filter(AnnotationTask.task_id == ann_task_id).first()
    if not ann:
        raise BizError(ERR_TASK_FAILED, "Annotation task not found", http_status=404)
    ai_task = db.query(AnalysisTask).filter(AnalysisTask.task_id == ai_task_id).first()
    task_model_id = ai_task.model_id if ai_task else None

    desc = _parse_ann_description(ann.description)
    object_map: Dict[str, str] = dict(desc.get("object_map") or {})

    rows = (
        db.query(DetectedObject)
        .filter(DetectedObject.task_id == ai_task_id,
                DetectedObject.image_id == image_id)
        .all()
    )
    ai_ids = {o.object_id for o in rows}

    # Copies previously imported from this AI task: origin_object_id points to an object of this task, or a copy recorded in the legacy object_map
    mapped_copy_ids = {object_map[k] for k in ai_ids if object_map.get(k)}
    ann_rows = (
        db.query(DetectedObject)
        .filter(DetectedObject.task_id == ann_task_id,
                DetectedObject.image_id == image_id)
        .all()
    )
    reverse_map = {v: k for k, v in object_map.items()}
    copies = [
        r for r in ann_rows
        if (r.origin_object_id and r.origin_object_id in ai_ids) or r.object_id in mapped_copy_ids
    ]
    replaced = 0
    edited_sources = set()
    for row in copies:
        src_id = row.origin_object_id or reverse_map.get(row.object_id)
        if _copy_untouched(row):
            if src_id in object_map:
                del object_map[src_id]
            db.delete(row)
            replaced += 1
        elif src_id:
            edited_sources.add(src_id)
    db.flush()

    kept = [
        o for o in rows
        if o.included is not False
        and (o.review_status or "") != "rejected"
        and o.polygon and len(o.polygon) >= 3
        and o.object_id not in edited_sources
    ]
    class_names = sorted({(o.class_name or "").strip() for o in kept if o.class_name})
    image_map: Dict[str, str] = {}

    for o in kept:
        src = o.source or "ai"
        is_ai = src in AI_SOURCES
        if src == "ai_prelabel":
            src = "ai"
        origin_model = o.origin_model_id
        if not origin_model and (is_ai or src == "corrected"):
            origin_model = task_model_id
        new_oid = f"OBJ-{uuid.uuid4().hex[:12]}"
        db.add(DetectedObject(
            object_id=new_oid,
            result_id=o.result_id,
            task_id=ann_task_id,
            image_id=o.image_id,
            class_name=o.class_name,
            confidence=o.confidence,
            bbox=o.bbox,
            polygon=o.polygon,
            area_pixel=o.area_pixel,
            area_real_um2=o.area_real_um2,
            perimeter_pixel=o.perimeter_pixel,
            perimeter_real_um=o.perimeter_real_um,
            major_axis_pixel=o.major_axis_pixel,
            major_axis_real_um=o.major_axis_real_um,
            minor_axis_pixel=o.minor_axis_pixel,
            minor_axis_real_um=o.minor_axis_real_um,
            equivalent_diameter_um=o.equivalent_diameter_um,
            equivalent_diameter_pixel=getattr(o, "equivalent_diameter_pixel", None),
            roundness=o.roundness,
            aspect_ratio=o.aspect_ratio,
            circularity=o.circularity,
            orientation_deg=o.orientation_deg,
            holes=o.holes,
            source=src,
            origin_model_id=origin_model,
            origin_task_id=o.origin_task_id or ai_task_id,
            origin_object_id=o.object_id,
            review_status="pending" if is_ai else (o.review_status or "pending"),
            included=True,
            annotator=o.annotator,
        ))
        object_map[o.object_id] = new_oid
        image_map[o.object_id] = new_oid

    if class_names:
        existing = [c.strip() for c in (ann.target_codes or "").split(",") if c.strip()]
        merged = sorted(set(existing + class_names))
        ann.target_codes = ",".join(merged)

    desc.update({
        "source_ai_task_id": ai_task_id,
        "origin": "ai_analysis_link",
        "object_map": object_map,
    })
    ann.description = json.dumps(desc, ensure_ascii=False)
    db.commit()

    annotation_service.sync_task_progress(db, ann_task_id, auto_status=True)
    return {
        "annotation_task_id": ann_task_id,
        "image_id": image_id,
        "imported_count": len(kept),
        "replaced_count": replaced,
        "kept_edited_count": len(edited_sources),
        "object_map": image_map,
        "class_names": class_names,
    }


def ensure_annotation_task(db: Session, task_id: str,
                           user_id: Optional[str] = None) -> Dict[str, Any]:
    """Ensure the AI task has a linked annotation task (status in annotation, no administrator review triggered)"""
    from models.mysql.annotation import AnnotationTask

    task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Task not found", http_status=404)

    image_ids = _collect_task_image_ids(db, task)
    if not image_ids:
        raise BizError(ERR_TASK_FAILED, "Task has no usable images")

    link = _read_annotation_link(task.params_json)
    ann_id = link.get("annotation_task_id")
    ann = None
    if ann_id:
        ann = db.query(AnnotationTask).filter(AnnotationTask.task_id == ann_id).first()
        if not ann:
            ann_id = None

    if not ann_id:
        ann_id = f"AN-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
        ann = AnnotationTask(
            task_id=ann_id,
            task_name=f"{task.task_name or task_id} · annotation continuation",
            project_id=task.project_id,
            target_codes=task.target_code or "",
            annotation_type="polygon",
            image_count=len(image_ids),
            image_ids_json=image_ids,
            creator_id=user_id,
            status="labeling",
            enable_ai_prelabel=0,
            description=json.dumps({
                "source_ai_task_id": task_id,
                "origin": "ai_analysis_link",
                "object_map": {},
            }, ensure_ascii=False),
        )
        db.add(ann)
        db.flush()
    else:
        ann.image_ids_json = image_ids
        ann.image_count = len(image_ids)
        if ann.status in ("pending_review", "unassigned", "pending_label"):
            ann.status = "labeling"

    link.update({
        "annotation_task_id": ann_id,
        "linked_at": datetime.now().isoformat(),
        "linked_by": user_id,
    })
    _write_annotation_link(task, link)
    db.commit()
    return get_annotation_link(db, task_id)


def import_ai_image_to_annotation(db: Session, task_id: str, image_id: str,
                                  user_id: Optional[str] = None) -> Dict[str, Any]:
    """Ensure the linked annotation task exists, and import the kept contours of one image of the current AI task into it"""
    link = ensure_annotation_task(db, task_id, user_id)
    ann_id = link.get("annotation_task_id")
    if not ann_id:
        raise BizError(ERR_TASK_FAILED, "Cannot create the annotation task link")
    sync_info = _sync_image_objects_to_annotation(db, task_id, ann_id, image_id)
    return {**link, **sync_info}


def submit_training_review(db: Session, task_id: str,
                           user_id: Optional[str] = None) -> Dict[str, Any]:
    """Legacy interface: only ensures the annotation link, no longer submits for administrator review"""
    return ensure_annotation_task(db, task_id, user_id)


def ensure_training_annotation_task(db: Session, task_id: str,
                                    user_id: Optional[str] = None) -> str:
    """Ensure the AI task has a linked annotation task ID"""
    data = ensure_annotation_task(db, task_id, user_id)
    return data["annotation_task_id"]
