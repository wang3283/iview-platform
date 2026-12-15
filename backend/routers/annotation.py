# Module 4 annotation and training routes
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from services import annotation_service, coco_io, xanylabeling_service
from services import research_group_service, xal_server_client
from services.permission_service import require_permission
from utils.database.mysql_db import get_db
from utils.errors import BizError, ERR_PARAM_INVALID, ERR_UNAUTHORIZED
from utils.jwt_util import current_user


router = APIRouter(prefix="/annotation", tags=["annotation"])


# ============ Tasks ============

class AnnotationTaskIn(BaseModel):
    task_name: str
    image_ids: List[str]
    target_codes: Optional[str] = ""
    annotation_type: str = "polygon"
    project_id: Optional[str] = None
    annotator_id: Optional[str] = None
    reviewer_id: Optional[str] = None
    enable_ai_prelabel: bool = True
    pretrained_model_id: Optional[str] = None
    description: Optional[str] = None


@router.post("/task/create")
def create_task(payload: AnnotationTaskIn, db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    require_permission(user, db, "annotation")
    if payload.project_id:
        research_group_service.ensure_user_can_access_project(
            db, user, payload.project_id)
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids)
    creator = user.get("user_id") if isinstance(user, dict) else "unknown"
    tid = annotation_service.create_annotation_task(
        db,
        task_name=payload.task_name,
        image_ids=payload.image_ids,
        target_codes=payload.target_codes,
        annotation_type=payload.annotation_type,
        creator_id=creator,
        project_id=payload.project_id,
        annotator_id=payload.annotator_id,
        reviewer_id=payload.reviewer_id,
        enable_ai_prelabel=payload.enable_ai_prelabel,
        pretrained_model_id=payload.pretrained_model_id,
        description=payload.description,
    )
    return {"code": 0, "data": {"task_id": tid}}


@router.get("/task/list")
def task_list(db: Session = Depends(get_db),
              status: Optional[str] = None,
              scope: Optional[str] = Query(
                  "active",
                  description="active=in_progress history=history all=all",
              ),
              keyword: Optional[str] = None,
              sort_by: Optional[str] = Query("created_at"),
              sort_order: Optional[str] = Query("desc"),
              annotator_id: Optional[str] = None,
              project_id: Optional[str] = None,
              image_id: Optional[str] = None,
              page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=200),
              user=Depends(current_user)) -> dict:
    if project_id:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    if image_id:
        research_group_service.ensure_user_can_access_image(db, user, image_id)
    return {"code": 0, "data": annotation_service.list_tasks(
        db, {
            "status": status,
            "scope": scope,
            "keyword": keyword,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "annotator_id": annotator_id,
            "project_id": project_id,
            "image_id": image_id,
        },
        page, page_size, user=user)}


class BatchAnnotationTaskDeleteIn(BaseModel):
    task_ids: List[str]


@router.post("/task/batch-delete")
def batch_delete_tasks(payload: BatchAnnotationTaskDeleteIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Batch-delete annotation tasks (linked detected objects are deleted too)"""
    return {"code": 0, "data": annotation_service.batch_delete_annotation_tasks(
        db, payload.task_ids, user=user)}


class TaskStatusIn(BaseModel):
    status: str


@router.get("/task/{task_id}/progress")
def task_progress(task_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """Query annotation task progress (status is not changed automatically)"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.get_task_labeling_stats(db, task_id)}


@router.get("/task/{task_id}/detail")
def task_detail(task_id: str, db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Annotation task details (with image_ids, used to prefill dataset creation)"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.get_annotation_task_detail(db, task_id)}


class TaskClassColorIn(BaseModel):
    class_name: str
    color: str


@router.post("/task/{task_id}/class-color/update")
def update_task_class_color(task_id: str, payload: TaskClassColorIn,
                            db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """Update task-level class display colors (override the global dictionary defaults; affects only this task's canvas)"""
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.update_annotation_task_class_color(
        db, task_id, payload.class_name, payload.color)}


class ImageClassLabelIn(BaseModel):
    image_id: str
    class_name: str


@router.get("/task/{task_id}/class-labels")
def task_class_labels(task_id: str, db: Session = Depends(get_db),
                      user=Depends(current_user)) -> dict:
    """Get all labels of a whole-image classification annotation task"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.get_task_image_class_labels(db, task_id)}


@router.post("/task/{task_id}/class-label")
def save_class_label(task_id: str, payload: ImageClassLabelIn,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Save the whole-image classification label of one image"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = annotation_service.save_image_class_label(
        db,
        task_id=task_id,
        image_id=payload.image_id,
        class_name=payload.class_name,
        updated_by=user_id,
    )
    return {"code": 0, "data": data}


@router.post("/task/{task_id}/class-label/{image_id}/delete")
@router.delete("/task/{task_id}/class-label/{image_id}")
def clear_class_label(task_id: str, image_id: str,
                      db: Session = Depends(get_db),
                      user=Depends(current_user)) -> dict:
    """Clear the whole-image classification label of one image"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    data = annotation_service.clear_image_class_label(
        db, task_id=task_id, image_id=image_id)
    return {"code": 0, "data": data}


@router.post("/task/{task_id}/progress/sync")
def task_progress_sync(task_id: str, db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Sync annotation progress and advance the task status automatically"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.sync_task_progress(db, task_id)}


@router.get("/task/{task_id}/active-learning")
def task_active_learning(task_id: str,
                         limit: int = Query(10, ge=1, le=100),
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Active learning: recommend images to review/annotate first"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.suggest_active_learning(
        db, task_id, limit=limit)}


@router.get("/task/{task_id}/conflicts")
def task_conflicts(task_id: str,
                   iou_threshold: Optional[float] = Query(None, ge=0, le=1),
                   db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """Detect multi-annotator conflicts (same image and class, different annotators, IoU above threshold)"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": annotation_service.detect_annotation_conflicts(
        db, task_id, iou_threshold=iou_threshold)}


class ConflictMergeIn(BaseModel):
    strategy: str
    conflict_ids: Optional[List[str]] = None
    winner_object_id: Optional[str] = None
    winner_annotator: Optional[str] = None


@router.post("/task/{task_id}/conflicts/merge")
def task_conflicts_merge(task_id: str, payload: ConflictMergeIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Merge annotation conflicts (keep one, the rest excluded=false)"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": annotation_service.merge_annotation_conflicts(
        db, task_id,
        strategy=payload.strategy,
        conflict_ids=payload.conflict_ids,
        winner_object_id=payload.winner_object_id,
        winner_annotator=payload.winner_annotator,
        reviewer=reviewer,
    )}


@router.put("/task/{task_id}/status")
@router.post("/task/{task_id}/status/update")
def task_status(task_id: str, payload: TaskStatusIn,
                db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": {"status": annotation_service.update_task_status(
        db, task_id, payload.status)}}


class TrainingApproveIn(BaseModel):
    approved: bool = True


@router.post("/task/{task_id}/training-approve")
def training_approve(task_id: str, payload: TrainingApproveIn,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Administrator review of AI-to-training annotation tasks"""
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    role = user.get("role") if isinstance(user, dict) else ""
    return {"code": 0, "data": annotation_service.admin_approve_training_task(
        db, task_id, reviewer, role, payload.approved)}


# ============ Lightweight web annotation ============

class ManualAnnotationIn(BaseModel):
    image_id: str
    annotation_task_id: Optional[str] = None
    class_name: str
    polygon: List[List[float]]
    bbox: Optional[List[float]] = None
    # List of hole rings; if omitted and polygon is a bridged polygon, the backend splits out the holes automatically
    holes: Optional[List[List[List[float]]]] = None


@router.post("/save")
def save_annotation(payload: ManualAnnotationIn, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    if payload.annotation_task_id:
        research_group_service.ensure_user_can_access_annotation_task(
            db, user, payload.annotation_task_id)
    annotator = user.get("user_id") if isinstance(user, dict) else "unknown"
    oid = annotation_service.save_manual_annotation(
        db,
        image_id=payload.image_id,
        annotation_task_id=payload.annotation_task_id,
        class_name=payload.class_name,
        polygon=payload.polygon,
        annotator=annotator,
        bbox=payload.bbox,
        holes=payload.holes,
    )
    return {"code": 0, "data": oid}


class ReviewIn(BaseModel):
    object_id: str
    status: str


@router.put("/review")
@router.post("/review")
def review(payload: ReviewIn, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_detected_object(
        db, user, payload.object_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    s = annotation_service.review_annotation(db, payload.object_id, payload.status, reviewer)
    return {"code": 0, "data": {"status": s}}


@router.delete("/object/{object_id}")
def delete_annotation_object(object_id: str,
                             annotation_task_id: Optional[str] = Query(None),
                             db: Session = Depends(get_db),
                             user=Depends(current_user)) -> dict:
    """Delete a single annotation/pre-label object"""
    research_group_service.ensure_user_can_access_detected_object(
        db, user, object_id)
    if annotation_task_id:
        research_group_service.ensure_user_can_access_annotation_task(
            db, user, annotation_task_id)
    data = annotation_service.delete_annotation_object(
        db, object_id, annotation_task_id=annotation_task_id)
    return {"code": 0, "data": data}


class DeleteAnnotationObjectIn(BaseModel):
    """Delete annotation objects (POST, avoiding DELETE failures in some environments)"""
    object_id: str
    annotation_task_id: Optional[str] = None


@router.post("/object/delete")
def delete_annotation_object_post(payload: DeleteAnnotationObjectIn,
                                  db: Session = Depends(get_db),
                                  user=Depends(current_user)) -> dict:
    """Delete a single annotation/pre-label object (POST is equivalent to DELETE)"""
    research_group_service.ensure_user_can_access_detected_object(
        db, user, payload.object_id)
    if payload.annotation_task_id:
        research_group_service.ensure_user_can_access_annotation_task(
            db, user, payload.annotation_task_id)
    data = annotation_service.delete_annotation_object(
        db, payload.object_id, annotation_task_id=payload.annotation_task_id)
    return {"code": 0, "data": data}


class BatchDeleteAnnotationObjectsIn(BaseModel):
    """Batch-delete annotation objects"""
    object_ids: List[str]
    annotation_task_id: Optional[str] = None


@router.post("/object/batch-delete")
def batch_delete_annotation_objects(payload: BatchDeleteAnnotationObjectsIn,
                                    db: Session = Depends(get_db),
                                    user=Depends(current_user)) -> dict:
    """Batch-delete annotation/pre-label objects"""
    if not (payload.annotation_task_id or "").strip():
        raise BizError(ERR_PARAM_INVALID, "annotation_task_id is required for batch deletion", http_status=400)
    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    for oid in payload.object_ids or []:
        if oid:
            research_group_service.ensure_user_can_access_detected_object(
                db, user, oid)
    data = annotation_service.batch_delete_annotation_objects(
        db, payload.object_ids, annotation_task_id=payload.annotation_task_id)
    return {"code": 0, "data": data}


# ============ Model service task package ============

@router.get("/xal/status")
def xal_status(user=Depends(current_user)) -> dict:
    """Model service status (desktop offline mode is deprecated; only server mode is kept)"""
    data = xal_server_client.probe_status()
    return {"code": 0, "data": {"xal_server": data, "desktop_xal_enabled": False}}


class XalImportIn(BaseModel):
    task_id: str
    label_files: List[Dict[str, Any]]


@router.get("/xal-server/status")
def xal_server_status(user=Depends(current_user)) -> dict:
    """Model service health and GPU summary (login required)"""
    return {"code": 0, "data": xal_server_client.get_full_status()}


@router.get("/xal-server/models")
def xal_server_models(user=Depends(current_user)) -> dict:
    """List of models loaded in the model service (login required)"""
    return {"code": 0, "data": xal_server_client.list_models()}


class XalServerPredictIn(BaseModel):
    """Model service single-image inference request"""
    image_id: str
    model_id: str = "plant_organelle_seg"
    task_id: Optional[str] = None
    params: Dict[str, Any] = {}


@router.post("/xal-server/predict")
def xal_server_predict(payload: XalServerPredictIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Proxy call to model service predict (compute only, nothing stored; supports SAM point prompts params.points)

    params.display_adjust: same as the annotation page brightness panel; only affects the pixels fed to the model.
    """
    require_permission(user, db, "annotation")
    from services.image_service import get_inference_image_abs
    from services.image_display_adjust import adjusted_inference_image

    if not payload.image_id:
        return {"code": 400, "message": "Missing image_id"}
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    if payload.task_id:
        research_group_service.ensure_user_can_access_annotation_task(
            db, user, payload.task_id)
    image_abs = get_inference_image_abs(db, payload.image_id)
    if not image_abs or not os.path.isfile(image_abs):
        return {"code": 404, "message": f"Image unavailable: {payload.image_id}"}
    predict_params = dict(payload.params or {})
    display_adjust = predict_params.pop("display_adjust", None)
    with adjusted_inference_image(image_abs, display_adjust) as (infer_abs, display_adjust_applied):
        result = xal_server_client.predict_image(
            infer_abs,
            payload.model_id,
            predict_params,
        )
    if not result.get("ok"):
        return {
            "code": 502,
            "message": result.get("message") or "Model service inference failed",
            "data": result,
        }
    shapes = xal_server_client.normalize_predict_shapes(result.get("shapes") or [])
    result = dict(result)
    result["shapes"] = shapes
    result["shape_count"] = len(shapes)
    result["display_adjust_applied"] = bool(display_adjust_applied)
    return {"code": 0, "data": result}


class XalApplyPredictIn(BaseModel):
    """Model service inference, written as ai_prelabel"""
    annotation_task_id: str
    image_id: str
    model_id: str = "plant_organelle_seg"
    params: Dict[str, Any] = {}
    replace_existing: bool = True
    default_class: Optional[str] = None
    workflow: Optional[str] = None
    grounding_model_id: Optional[str] = None
    sam3_model_id: Optional[str] = None


@router.post("/xal-server/apply-predict")
def xal_server_apply_predict(payload: XalApplyPredictIn,
                             db: Session = Depends(get_db),
                             user=Depends(current_user)) -> dict:
    """Single-image model service inference stored in the database, for the AI assist panel of the web annotation editor

    Read-only demo account: compute only, nothing stored (persist=False); the result goes back to the browser canvas only.
    """
    require_permission(user, db, "annotation")
    from fastapi import HTTPException
    from utils.demo_readonly import is_demo_readonly_user

    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    annotator = user.get("user_id") if isinstance(user, dict) else "unknown"
    persist = not is_demo_readonly_user(user)
    try:
        data = annotation_service.apply_xal_predict_for_image(
            db,
            annotation_task_id=payload.annotation_task_id,
            image_id=payload.image_id,
            model_id=payload.model_id,
            params=payload.params,
            annotator=annotator,
            replace_ai=payload.replace_existing,
            default_class=payload.default_class,
            workflow=payload.workflow,
            grounding_model_id=payload.grounding_model_id,
            sam3_model_id=payload.sam3_model_id,
            persist=persist,
        )
    except xal_server_client.XalServerBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    models_resp = xal_server_client.list_models()
    models_map = models_resp.get("models") or {}
    data["interactive_models"] = xal_server_client.list_interactive_model_ids(models_map)
    data["text_prompt_models"] = xal_server_client.list_text_prompt_model_ids(models_map)
    return {"code": 0, "data": data}


class EmviewApplyPredictIn(BaseModel):
    """Local iView inference, written as ai_prelabel (nnUNet and other models not synced to the model service)"""
    annotation_task_id: str
    image_id: str
    model_id: str
    params: Dict[str, Any] = {}
    replace_existing: bool = True
    default_class: Optional[str] = None


@router.get("/emview-models")
def emview_prelabel_models(target_code: Optional[str] = Query(None),
                           db: Session = Depends(get_db),
                           user=Depends(current_user)) -> dict:
    """Local iView inference models available on the annotation page (nnUNet etc.)"""
    return {
        "code": 0,
        "data": annotation_service.list_emview_prelabel_models(
            db, target_code, user=user),
    }


@router.post("/emview/apply-predict")
def emview_apply_predict(payload: EmviewApplyPredictIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Single-image local iView inference stored in the database (annotation editor AI assist)"""
    from fastapi import HTTPException

    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    annotator = user.get("user_id") if isinstance(user, dict) else "unknown"
    try:
        data = annotation_service.apply_emview_predict_for_image(
            db,
            annotation_task_id=payload.annotation_task_id,
            image_id=payload.image_id,
            emview_model_id=payload.model_id,
            params=payload.params,
            annotator=annotator,
            replace_ai=payload.replace_existing,
            default_class=payload.default_class,
            persist=True,
        )
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status or 400, detail=exc.message)
    return {"code": 0, "data": data}


@router.post("/emview/predict")
def emview_predict(payload: EmviewApplyPredictIn,
                   db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """Local iView inference, compute only (for demo accounts / preview; ai_prelabel is not written)"""
    from fastapi import HTTPException

    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    annotator = user.get("user_id") if isinstance(user, dict) else "unknown"
    try:
        data = annotation_service.apply_emview_predict_for_image(
            db,
            annotation_task_id=payload.annotation_task_id,
            image_id=payload.image_id,
            emview_model_id=payload.model_id,
            params=payload.params,
            annotator=annotator,
            replace_ai=payload.replace_existing,
            default_class=payload.default_class,
            persist=False,
        )
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status or 400, detail=exc.message)
    return {"code": 0, "data": data}


@router.delete("/xal-server/clear-prelabel")
def xal_server_clear_prelabel(annotation_task_id: str = Query(...),
                              image_id: Optional[str] = Query(None),
                              db: Session = Depends(get_db),
                              user=Depends(current_user)) -> dict:
    """Clear AI pre-labels of an annotation task (optionally limited to one image_id)"""
    research_group_service.ensure_user_can_access_annotation_task(
        db, user, annotation_task_id)
    if image_id:
        research_group_service.ensure_user_can_access_image(db, user, image_id)
    data = annotation_service.clear_ai_prelabel_objects(db, annotation_task_id, image_id)
    return {"code": 0, "data": data}


class XalClearPrelabelIn(BaseModel):
    """Clear AI pre-labels (POST, avoiding DELETE-with-query failures in some environments)"""
    annotation_task_id: str
    image_id: Optional[str] = None


@router.post("/xal-server/clear-prelabel")
def xal_server_clear_prelabel_post(payload: XalClearPrelabelIn,
                                   db: Session = Depends(get_db),
                                   user=Depends(current_user)) -> dict:
    """Clear AI pre-labels of an annotation task (POST is equivalent to DELETE)"""
    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    if payload.image_id:
        research_group_service.ensure_user_can_access_image(
            db, user, payload.image_id)
    data = annotation_service.clear_ai_prelabel_objects(
        db, payload.annotation_task_id, payload.image_id)
    return {"code": 0, "data": data}


@router.get("/task/{task_id}/objects")
def annotation_task_objects(task_id: str,
                            image_id: Optional[str] = None,
                            page: int = Query(1, ge=1),
                            page_size: int = Query(200, ge=1, le=500),
                            db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """List detected_object of an annotation task (for overlay display in the web editor)"""
    from services import ai_service

    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    return {"code": 0, "data": ai_service.list_objects(
        db, task_id, image_id=image_id, page=page, page_size=page_size)}


@router.post("/task/{task_id}/image/{image_id}/recalc-metrics")
def recalc_annotation_image_metrics(task_id: str, image_id: str,
                                    db: Session = Depends(get_db),
                                    user=Depends(current_user)) -> dict:
    """Recompute physical morphology measures of the given images in an annotation task after a scale bar change"""
    from services import ai_service
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    data = ai_service.recalc_task_image_metrics(db, task_id, image_id)
    return {"code": 0, "data": data}


@router.get("/xal-server/model-registry")
def xal_model_registry(db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """iView <-> model service model registry comparison"""
    from services import xal_model_sync

    return {"code": 0, "data": xal_model_sync.get_registry_status(db)}


class XalModelSyncIn(BaseModel):
    reload_server: bool = False


@router.post("/xal-server/model-registry/sync")
def xal_model_registry_sync_all(payload: XalModelSyncIn,
                                db: Session = Depends(get_db),
                                user=Depends(current_user)) -> dict:
    """Sync all published yolo_seg models to the model service config"""
    from services import xal_model_sync

    _require_admin(user)
    return {"code": 0, "data": xal_model_sync.sync_published_models(
        db, reload_server=payload.reload_server)}


@router.post("/xal-server/model-registry/sync/{model_id}")
def xal_model_registry_sync_one(model_id: str,
                                payload: XalModelSyncIn,
                                db: Session = Depends(get_db),
                                user=Depends(current_user)) -> dict:
    """Sync a single model to the model service config"""
    from services import xal_model_sync

    _require_admin(user)
    return {"code": 0, "data": xal_model_sync.sync_model_to_xal(
        db, model_id, enable=True, reload_server=payload.reload_server)}


def _require_admin(user) -> None:
    """Only administrators can change the inference service config"""
    from fastapi import HTTPException
    from services import research_group_service

    if not research_group_service.is_admin(user):
        raise HTTPException(status_code=403, detail="Administrator permission required")


@router.get("/xal-server/sam2-variants")
def xal_sam2_variants_status(user=Depends(current_user)) -> dict:
    """SAM2 multi-scale config status (administrator)"""
    from services import sam2_variant_admin

    _require_admin(user)
    return {"code": 0, "data": sam2_variant_admin.build_admin_status()}


class Sam2VariantsApplyIn(BaseModel):
    """SAM2 variant switch apply request"""
    variant_keys: List[str] = ["tiny"]
    download_missing: bool = True
    restart_server: bool = True


@router.post("/xal-server/sam2-variants/apply")
def xal_sam2_variants_apply(payload: Sam2VariantsApplyIn,
                            user=Depends(current_user)) -> dict:
    """Apply SAM2 variant switches and optionally restart the model service (administrator)"""
    from fastapi import HTTPException
    from services import sam2_variant_admin
    from utils.errors import BizError

    _require_admin(user)
    try:
        data = sam2_variant_admin.apply_variants(
            payload.variant_keys,
            download_missing=payload.download_missing,
            restart_server=payload.restart_server,
        )
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)
    return {"code": 0, "data": data}


@router.post("/xal-server/economy-standby")
def xal_economy_standby(user=Depends(current_user)) -> dict:
    """Economy standby: plant_organelle + sam2_hiera_tiny + yolo11n (administrator)"""
    from fastapi import HTTPException
    from services import sam2_variant_admin
    from utils.errors import BizError

    _require_admin(user)
    try:
        data = sam2_variant_admin.apply_economy_standby(restart_server=True)
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)
    return {"code": 0, "data": data}


@router.get("/xal-server/sam3")
def xal_sam3_status(user=Depends(current_user)) -> dict:
    """SAM3 weights / enabled / load status (administrator)"""
    from services import sam2_variant_admin

    _require_admin(user)
    return {"code": 0, "data": sam2_variant_admin.build_sam3_status()}


class Sam3EnableIn(BaseModel):
    download_weights: bool = True
    restart_server: bool = True
    gpu_tier: str = "C"


@router.post("/xal-server/sam3/enable")
def xal_sam3_enable(payload: Sam3EnableIn,
                    user=Depends(current_user)) -> dict:
    """Download weights (optional), enable segment_anything_3 and restart the model service at Tier C (administrator)"""
    from fastapi import HTTPException
    from services import sam2_variant_admin
    from utils.errors import BizError

    _require_admin(user)
    try:
        data = sam2_variant_admin.apply_sam3(
            download_weights=payload.download_weights,
            restart_server=payload.restart_server,
            gpu_tier=payload.gpu_tier or "C",
        )
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)
    return {"code": 0, "data": data}


class Sam3DisableIn(BaseModel):
    restart_server: bool = True


@router.post("/xal-server/sam3/disable")
def xal_sam3_disable(payload: Sam3DisableIn,
                     user=Depends(current_user)) -> dict:
    """Remove segment_anything_3 from enabled_models and restart the model service (administrator)"""
    from fastapi import HTTPException
    from services import sam2_variant_admin
    from utils.errors import BizError

    _require_admin(user)
    try:
        data = sam2_variant_admin.disable_sam3(
            restart_server=payload.restart_server,
        )
    except BizError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message)
    return {"code": 0, "data": data}


@router.post("/xal/import")
def xal_import(payload: XalImportIn, db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.task_id)
    r = xanylabeling_service.import_task_results(db, payload.task_id,
                                                 payload.label_files, reviewer)
    return {"code": 0, "data": r}


@router.post("/xal/import-file")
def xal_import_file(task_id: str = Form(...),
                    file: UploadFile = File(...),
                    db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    content = file.file.read()
    label_files = xanylabeling_service.parse_label_files_from_upload(
        file.filename or "labels.json", content)
    r = xanylabeling_service.import_task_results(db, task_id, label_files, reviewer)
    r["files"] = len(label_files)
    return {"code": 0, "data": r}


# ============ COCO annotation import/export ============

@router.get("/coco/export/{task_id}")
def coco_export(task_id: str, db: Session = Depends(get_db),
                user=Depends(current_user)) -> FileResponse:
    """Export an annotation task as COCO Instance Segmentation JSON

    Users get a standard COCO file directly, with no task package structure to keep,
    for use with training pipelines such as YOLOv8 / Detectron2 / MMDetection.
    """
    import json
    import tempfile
    import uuid

    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    payload = coco_io.export_task_to_coco(db, task_id)
    # Written to a temp file and streamed back; not kept long-term, to avoid disk growth
    tmp_dir = tempfile.gettempdir()
    out_path = os.path.join(tmp_dir, f"{task_id}-coco-{uuid.uuid4().hex[:8]}.json")
    with open(out_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
    return FileResponse(
        out_path,
        media_type="application/json",
        filename=f"{task_id}-coco.json",
    )


@router.post("/coco/import-file")
def coco_import_file(task_id: str = Form(...),
                     file: UploadFile = File(...),
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Upload COCO annotation JSON / ZIP and import into the given annotation task"""
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_annotation_task(db, user, task_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    content = file.file.read()
    payload = coco_io.parse_coco_upload(file.filename or "coco.json", content)
    r = coco_io.import_coco_to_task(db, task_id, payload, reviewer)
    return {"code": 0, "data": r}


# ============ AI pre-labeling ============

class PrelabelIn(BaseModel):
    annotation_task_id: str
    model_id: Optional[str] = None
    backend: Optional[str] = None
    xal_model_id: Optional[str] = None
    conf: float = 0.3


@router.post("/prelabel")
def prelabel(payload: PrelabelIn, db: Session = Depends(get_db),
             user=Depends(current_user)) -> dict:
    """Submit AI pre-labeling (auto prefers the model service, otherwise local YOLO)"""
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_annotation_task(
        db, user, payload.annotation_task_id)
    from fastapi import HTTPException
    from models.mysql.annotation import AnnotationTask
    from services import xal_server_client
    from services.annotation_service import CLASSIFICATION_ANNOTATION_TYPE

    task = db.query(AnnotationTask).filter(
        AnnotationTask.task_id == payload.annotation_task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="Annotation task does not exist")
    if (task.annotation_type or "").strip().lower() == CLASSIFICATION_ANNOTATION_TYPE:
        raise HTTPException(status_code=400, detail="Whole-image classification tasks do not support AI pre-labeling")

    if payload.model_id:
        from models.mysql.analysis import ModelVersion
        from services.ai_service import model_usable_for_inference

        model = db.query(ModelVersion).filter(
            ModelVersion.model_id == payload.model_id
        ).first()
        if not model or not model_usable_for_inference(db, user, model):
            raise HTTPException(status_code=403, detail="No permission to use this model, or the model is not published")

    backend = xal_server_client.resolve_prelabel_backend(payload.backend)
    if backend == "xal_server":
        from tasks.ai_tasks import run_xal_server_prelabel

        xal_model = (
            payload.xal_model_id
            or xal_server_client.map_emview_model_to_xal(payload.model_id, db)
        )
        r = run_xal_server_prelabel.delay(
            payload.annotation_task_id,
            xal_model,
            payload.conf,
        )
    else:
        if not payload.model_id:
            raise HTTPException(status_code=400, detail="Local pre-labeling requires model_id")
        from tasks.ai_tasks import run_prelabel

        r = run_prelabel.delay(payload.annotation_task_id, payload.model_id)
    return {"code": 0, "data": {"celery_task_id": r.id, "backend": backend}}


# ============ Dataset / model registration ============

class DatasetIn(BaseModel):
    dataset_name: str
    target_code: Optional[str] = None
    image_ids: List[str]
    split: Dict[str, float] = {"train": 0.8, "val": 0.1, "test": 0.1}
    version: str = "v1.0"
    description: Optional[str] = None
    annotation_task_id: Optional[str] = None
    label_source: Optional[str] = "segmentation"
    # Segmentation label source tasks (by priority; if empty, use annotation_task_id or automatically the task with the most manual objects)
    source_task_ids: Optional[List[str]] = None
    # Split random seed (if empty, generated randomly and recorded in the dataset)
    split_seed: Optional[int] = Field(None, ge=0)
    # image: random split by image; replicate: images of the same biological replicate go to the same split
    split_by: str = Field("image", pattern="^(image|replicate)$")


class ValidateImagesIn(BaseModel):
    image_ids: List[str]
    annotation_task_id: Optional[str] = None
    label_source: Optional[str] = None
    source_task_ids: Optional[List[str]] = None


class PreviewMetadataLabelsIn(BaseModel):
    image_ids: List[str]
    label_source: str


@router.get("/dataset/label-sources")
def dataset_label_sources(user=Depends(current_user)) -> dict:
    """Available label sources for a training set (segmentation / manual classification / image metadata)"""
    return {"code": 0, "data": annotation_service.list_dataset_label_sources()}


@router.post("/dataset/preview-metadata-labels")
def dataset_preview_metadata_labels(payload: PreviewMetadataLabelsIn,
                                    db: Session = Depends(get_db),
                                    user=Depends(current_user)) -> dict:
    """Preview coverage and distribution of a metadata field used as a whole-image classification label"""
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids)
    return {
        "code": 0,
        "data": annotation_service.preview_metadata_labels(
            db, payload.image_ids, payload.label_source),
    }


@router.post("/dataset/create")
def dataset_create(payload: DatasetIn, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids)
    for tid in [payload.annotation_task_id] + list(payload.source_task_ids or []):
        if tid:
            research_group_service.ensure_user_can_access_annotation_task(db, user, tid)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    did = annotation_service.create_dataset(
        db,
        dataset_name=payload.dataset_name,
        target_code=payload.target_code,
        image_ids=payload.image_ids,
        split=payload.split,
        version=payload.version,
        description=payload.description,
        created_by=user_id,
        annotation_task_id=payload.annotation_task_id,
        label_source=payload.label_source,
        source_task_ids=payload.source_task_ids,
        split_seed=payload.split_seed,
        split_by=payload.split_by,
    )
    from models.mysql.annotation import Dataset
    from services.dataset_snapshot_service import split_warnings
    ds = db.query(Dataset).filter(Dataset.dataset_id == did).first()
    warnings = split_warnings(ds.train_count or 0, ds.val_count or 0, ds.test_count or 0) if ds else []
    return {"code": 0, "data": {"dataset_id": did, "warnings": warnings}}


@router.post("/dataset/validate-images")
def dataset_validate_images(payload: ValidateImagesIn, db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """Check that all images in the list are annotated (check before creating a training set / training)"""
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids)
    for tid in [payload.annotation_task_id] + list(payload.source_task_ids or []):
        if tid:
            research_group_service.ensure_user_can_access_annotation_task(db, user, tid)
    return {
        "code": 0,
        "data": annotation_service.validate_images_for_training(
            db, payload.image_ids,
            annotation_task_id=payload.annotation_task_id,
            label_source=payload.label_source,
            source_task_ids=payload.source_task_ids),
    }


@router.get("/dataset/{dataset_id}/validate")
def dataset_validate(dataset_id: str, db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Check whether a dataset is trainable (all images annotated)"""
    research_group_service.ensure_user_can_access_dataset(db, user, dataset_id)
    return {
        "code": 0,
        "data": annotation_service.validate_dataset_for_training(db, dataset_id),
    }


@router.get("/dataset/list")
def dataset_list(db: Session = Depends(get_db),
                 target_code: Optional[str] = None,
                 status: Optional[str] = None,
                 keyword: Optional[str] = None,
                 created_by: Optional[str] = None,
                 sort_by: Optional[str] = "created_at",
                 sort_order: Optional[str] = "desc",
                 page: int = 1,
                 page_size: int = 20,
                 user=Depends(current_user)) -> dict:
    """Training dataset list (filter / sort / pagination)"""
    return {
        "code": 0,
        "data": annotation_service.list_datasets(
            db,
            target_code=target_code,
            status=status,
            keyword=keyword,
            created_by=created_by,
            sort_by=sort_by or "created_at",
            sort_order=sort_order or "desc",
            page=page,
            page_size=page_size,
            user=user,
        ),
    }


@router.get("/dataset/{dataset_id}")
def dataset_detail(dataset_id: str, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """Training dataset details"""
    research_group_service.ensure_user_can_access_dataset(db, user, dataset_id)
    return {"code": 0, "data": annotation_service.get_dataset_detail(db, dataset_id)}


class DatasetBatchDeleteIn(BaseModel):
    dataset_ids: List[str]


@router.post("/dataset/batch-delete")
def dataset_batch_delete(payload: DatasetBatchDeleteIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Batch-delete training datasets (deletable when not referenced by training/models)"""
    return {"code": 0, "data": annotation_service.batch_delete_datasets(
        db, payload.dataset_ids, user=user)}


class ModelRegisterIn(BaseModel):
    model_name: str
    version: str
    model_type: str
    target_code: str
    microscope_code: Optional[str] = None
    file_path: str
    dataset_id: Optional[str] = None
    metrics: Dict[str, float] = {}
    description: Optional[str] = None
    published: bool = False


@router.post("/model/register")
def model_register(payload: ModelRegisterIn, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    if not research_group_service.is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    if payload.dataset_id:
        research_group_service.ensure_user_can_access_dataset(
            db, user, payload.dataset_id)
    mid = annotation_service.register_model(
        db, **payload.model_dump(),
        created_by=user_id,
    )
    return {"code": 0, "data": {"model_id": mid}}


@router.post("/model/upload")
async def model_upload(file: UploadFile = File(...),
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Upload YOLO / segmentation model weights (.pt/.pth/.onnx) to data/models/upload/"""
    if not research_group_service.is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    content = await file.read()
    data = annotation_service.upload_model_weights(
        db,
        filename=file.filename or "best.pt",
        content=content,
        created_by=user_id,
    )
    return {"code": 0, "data": data}


# ============ V2: online training / model evaluation / one-click publish ============

class TrainingIn(BaseModel):
    dataset_id: str
    model_name: str
    model_type: str = "yolo26_seg"
    base_model: Optional[str] = None
    parameter_config: Optional[Dict[str, Any]] = None
    gpu_id: Optional[str] = None
    target_code: Optional[str] = None
    microscope_code: Optional[str] = None


@router.get("/training/catalog")
def training_catalog(framework: Optional[str] = None,
                     user=Depends(current_user)) -> dict:
    """Training catalog: YOLO26 / nnUNet v2; returns YOLO26 when no framework is given (compatible with older front ends)"""
    if framework == "nnunetv2":
        return {"code": 0, "data": annotation_service.get_nnunetv2_training_catalog()}
    if framework == "all":
        return {"code": 0, "data": annotation_service.get_training_catalog_bundle()}
    return {"code": 0, "data": annotation_service.get_yolo26_training_catalog()}


@router.get("/training/nnunetv2/status")
def training_nnunetv2_status(user=Depends(current_user)) -> dict:
    """Check whether the nnUNet v2 CLI is available on the training server"""
    from core.training.nnunetv2_catalog import check_nnunet_cli_available
    return {"code": 0, "data": check_nnunet_cli_available()}


@router.post("/training/ensure-weights")
def training_ensure_weights(task_code: str = "yolo26_seg",
                            size: Optional[str] = None,
                            db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """Pre-download YOLO26 pretrained weights (cached automatically by Ultralytics)"""
    require_permission(user, db, "inference_manage")
    return {"code": 0, "data": annotation_service.ensure_yolo26_weights(task_code, size)}


@router.get("/training/weight-status")
def training_weight_status(task_code: str = "yolo26_seg",
                           size: Optional[str] = None,
                           user=Depends(current_user)) -> dict:
    """Check whether YOLO26 weights are already local (no download is triggered)"""
    return {"code": 0, "data": annotation_service.check_yolo26_weight(task_code, size)}


@router.post("/training/start")
def training_start(payload: TrainingIn, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """V2: submit a training request (Celery starts after the review center approves)"""
    require_permission(user, db, "annotation")
    research_group_service.ensure_user_can_access_dataset(db, user, payload.dataset_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "system"
    tid = annotation_service.start_training(
        db,
        dataset_id=payload.dataset_id,
        model_name=payload.model_name,
        model_type=payload.model_type,
        base_model=payload.base_model,
        parameter_config=payload.parameter_config,
        gpu_id=payload.gpu_id,
        target_code=payload.target_code,
        microscope_code=payload.microscope_code,
        created_by=user_id,
    )
    return {"code": 0, "data": {"training_id": tid}}


@router.get("/training/list")
def training_list(db: Session = Depends(get_db),
                  dataset_id: Optional[str] = None,
                  status: Optional[str] = None,
                  model_type: Optional[str] = None,
                  keyword: Optional[str] = None,
                  created_by: Optional[str] = None,
                  sort_by: str = Query("created_at"),
                  sort_order: str = Query("desc"),
                  page: int = Query(1, ge=1),
                  page_size: int = Query(20, ge=1, le=200),
                  user=Depends(current_user)) -> dict:
    """Training job list (pagination, filter, sort)"""
    if dataset_id:
        research_group_service.ensure_user_can_access_dataset(db, user, dataset_id)
    return {"code": 0, "data": annotation_service.list_training_jobs(
        db,
        dataset_id=dataset_id,
        status=status,
        model_type=model_type,
        keyword=keyword,
        created_by=created_by,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
        user=user,
    )}


class TrainingBatchDeleteIn(BaseModel):
    training_ids: List[str]


@router.post("/training/batch-delete")
def training_batch_delete(payload: TrainingBatchDeleteIn,
                          db: Session = Depends(get_db),
                          user=Depends(current_user)) -> dict:
    """Batch-delete training history (running jobs must be cancelled first)"""
    return {"code": 0, "data": annotation_service.batch_delete_training_jobs(
        db, payload.training_ids, user=user)}


@router.get("/training/{training_id}/logs")
def training_logs(training_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """Live log of a training job"""
    research_group_service.ensure_user_can_access_training_job(
        db, user, training_id)
    from utils.database.redis_db import get_training_logs
    return {"code": 0, "data": {"logs": get_training_logs(training_id)}}


@router.get("/training/{training_id}")
def training_status(training_id: str, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """V2: query training job status"""
    research_group_service.ensure_user_can_access_training_job(
        db, user, training_id)
    return {"code": 0, "data": annotation_service.get_training_status(db, training_id)}


@router.post("/training/{training_id}/refresh-metrics")
def training_refresh_metrics(training_id: str, db: Session = Depends(get_db),
                             user=Depends(current_user)) -> dict:
    """Backfill QC metrics and training_summary of completed training (backfill of historical jobs)"""
    from services.research_group_service import is_platform_operator
    from utils.errors import BizError, ERR_UNAUTHORIZED
    if not is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    research_group_service.ensure_user_can_access_training_job(db, user, training_id)
    return {"code": 0, "data": annotation_service.backfill_training_qc_metrics(db, training_id)}


@router.post("/training/{training_id}/cancel")
def training_cancel(training_id: str, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """V2: cancel a background training job (pending_approval/pending/running)"""
    research_group_service.ensure_user_can_access_training_job(
        db, user, training_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "system"
    return {"code": 0, "data": annotation_service.cancel_training(
        db, training_id, cancelled_by=user_id)}


class TrainingJobApproveIn(BaseModel):
    """Approve a training job (hyperparameters and GPU can be adjusted)"""
    parameter_config: Optional[Dict[str, Any]] = None
    gpu_id: Optional[str] = None
    note: Optional[str] = None


class TrainingJobRejectIn(BaseModel):
    """Reject a training job"""
    reason: str


@router.post("/training/{training_id}/approve")
def training_job_approve(training_id: str, payload: TrainingJobApproveIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Administrator/engineer approves a training job and it starts automatically"""
    from services.research_group_service import is_platform_operator
    from utils.errors import BizError, ERR_UNAUTHORIZED
    if not is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    research_group_service.ensure_user_can_access_training_job(db, user, training_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": annotation_service.approve_training_job(
        db,
        training_id,
        reviewer_id=reviewer,
        parameter_config=payload.parameter_config,
        gpu_id=payload.gpu_id,
        note=payload.note,
    )}


@router.post("/training/{training_id}/reject")
def training_job_reject(training_id: str, payload: TrainingJobRejectIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Administrator/engineer rejects a training request"""
    from services.research_group_service import is_platform_operator
    from utils.errors import BizError, ERR_UNAUTHORIZED
    if not is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    research_group_service.ensure_user_can_access_training_job(db, user, training_id)
    reviewer = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": annotation_service.reject_training_job(
        db, training_id, reviewer_id=reviewer, reason=payload.reason)}


def _check_model_eval_access(db: Session, user, model_id: str, dataset_id: Optional[str]) -> None:
    """Model evaluation permission: may edit the model and access the given dataset"""
    from services.ai_service import can_edit_model
    from models.mysql.analysis import ModelVersion
    row = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not row:
        from utils.errors import BizError, ERR_MODEL_NOT_FOUND
        raise BizError(ERR_MODEL_NOT_FOUND, "Model does not exist", http_status=404)
    if not can_edit_model(db, user, row):
        from utils.errors import BizError, ERR_UNAUTHORIZED
        raise BizError(ERR_UNAUTHORIZED, "No permission to evaluate this model", http_status=403)
    if dataset_id:
        research_group_service.ensure_user_can_access_dataset(db, user, dataset_id)


@router.get("/model/{model_id}/evaluate")
def model_evaluate(model_id: str, dataset_id: Optional[str] = None,
                   db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """V2: read the latest test-set evaluation report of a model (no re-inference)"""
    _check_model_eval_access(db, user, model_id, dataset_id)
    return {"code": 0, "data": annotation_service.evaluate_model(
        db, model_id, dataset_id=dataset_id, run=False)}


@router.post("/model/{model_id}/evaluate")
def model_evaluate_run(model_id: str, dataset_id: Optional[str] = None,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Re-evaluate on all images of the dataset snapshot test split and write back to the model card and metric provenance"""
    _check_model_eval_access(db, user, model_id, dataset_id)
    return {"code": 0, "data": annotation_service.evaluate_model(
        db, model_id, dataset_id=dataset_id, run=True)}


class PublishIn(BaseModel):
    published: bool = True
    description: Optional[str] = None


@router.post("/model/{model_id}/publish")
def model_publish(model_id: str, payload: PublishIn = PublishIn(),
                  db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """V2: one-click publish / unpublish a model to module 3 (administrators/engineers only)"""
    from services.research_group_service import is_platform_operator
    from utils.errors import BizError, ERR_UNAUTHORIZED
    if not is_platform_operator(user):
        raise BizError(ERR_UNAUTHORIZED, "Administrator, engineer or technician permission required", http_status=403)
    operator = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": annotation_service.publish_model(
        db, model_id, published=payload.published,
        description=payload.description, operator_id=operator)}
