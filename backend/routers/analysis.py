from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from services import ai_service
from services import research_group_service
from services.permission_service import require_permission
from utils.database.mysql_db import get_db
from utils.jwt_util import current_user
from utils.request_lang import request_lang


router = APIRouter(prefix="/analysis", tags=["analysis"])


# ============ Models ============

@router.get("/model/list")
def list_models(db: Session = Depends(get_db),
                published: Optional[bool] = None,
                target_code: Optional[str] = None,
                microscope_code: Optional[str] = None,
                model_type: Optional[str] = None,
                visibility: Optional[str] = None,
                keyword: Optional[str] = None,
                sort: Optional[str] = None,
                user=Depends(current_user)) -> dict:
    """ModelHub list (filtered by user visibility)"""
    data = ai_service.list_models(db, {
        "published": published, "target_code": target_code,
        "microscope_code": microscope_code, "model_type": model_type,
        "visibility": visibility,
        "keyword": keyword, "sort": sort,
    }, user=user)
    return {"code": 0, "data": data}


class ModelUpdateIn(BaseModel):
    description: Optional[str] = None
    visibility: Optional[str] = None
    published: Optional[bool] = None
    research_group_id: Optional[str] = None


@router.post("/model/{model_id}/update")
def update_model(model_id: str,
                 payload: ModelUpdateIn,
                 db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """Update model metadata (visibility, description, etc.)"""
    return {
        "code": 0,
        "data": ai_service.update_model(
            db, model_id, user, payload.model_dump(exclude_unset=True)),
    }


class BatchModelDeleteIn(BaseModel):
    model_ids: List[str]


@router.post("/model/batch/delete")
def batch_delete_models(payload: BatchModelDeleteIn,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Delete model versions in batch"""
    return {"code": 0, "data": ai_service.batch_delete_models(
        db, payload.model_ids, user=user)}


# ============ Tasks ============

class AnalysisTaskIn(BaseModel):
    task_name: str
    image_ids: List[str]
    model_id: str
    target_code: Optional[str] = None
    project_id: Optional[str] = None
    params: Optional[Dict[str, Any]] = None
    groups: Optional[List[Dict[str, Any]]] = None
    group_set_name: Optional[str] = None
    group_set_id: Optional[str] = None


@router.post("/task/create")
def create_task(payload: AnalysisTaskIn,
                request: Request,
                db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Create an AI task"""
    require_permission(user, db, "ai_analysis")
    if payload.project_id:
        research_group_service.ensure_user_can_access_project(
            db, user, payload.project_id)
    if payload.group_set_id:
        research_group_service.ensure_user_can_access_group_set(
            db, user, payload.group_set_id)
    research_group_service.ensure_user_can_access_images(
        db, user, payload.image_ids)
    for grp in payload.groups or []:
        research_group_service.ensure_user_can_access_images(
            db, user, (grp or {}).get("image_ids") or [])
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    tid = ai_service.create_analysis_task(
        db,
        task_name=payload.task_name,
        image_ids=payload.image_ids,
        model_id=payload.model_id,
        target_code=payload.target_code,
        user_id=user_id,
        project_id=payload.project_id,
        params=payload.params,
        groups=payload.groups,
        group_set_name=payload.group_set_name,
        group_set_id=payload.group_set_id,
        user=user,
        lang=request_lang(request),
    )
    return {"code": 0, "data": {"task_id": tid}}


class ReviewObjectIn(BaseModel):
    review_status: Optional[str] = None
    included: Optional[bool] = None
    class_name: Optional[str] = None


class ObjectGeometryIn(BaseModel):
    polygon: List[List[float]]
    # Omitted = keep the old behavior; empty list = clear holes (fill holes); non-empty = explicit inner holes (polygon is treated as the outer ring)
    holes: Optional[List[List[List[float]]]] = None


class ManualObjectIn(BaseModel):
    image_id: str
    class_name: str
    polygon: List[List[float]]


@router.put("/object/{object_id}/review")
@router.post("/object/{object_id}/review/update")
def review_object(object_id: str, payload: ReviewObjectIn,
                  db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_detected_object(db, user, object_id)
    return {"code": 0, "data": ai_service.review_object(
        db, object_id, payload.model_dump(exclude_none=True))}


class BatchReviewIn(BaseModel):
    """Batch object review"""
    image_id: Optional[str] = Field(None, description="Limit to a single image; if empty, all pending objects in the task")
    action: str = Field("accept", description="accept = keep all | reject = discard all")


@router.get("/task/{task_id}/review-progress")
def task_review_progress(task_id: str,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Task review progress and the current workflow step"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_task_review_progress(db, task_id)}


@router.post("/task/{task_id}/review/batch")
def batch_review_objects(task_id: str, payload: BatchReviewIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Process pending objects in batch (commonly used to keep all on the current image)"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    if payload.image_id:
        research_group_service.ensure_user_can_access_image(
            db, user, payload.image_id.strip())
    return {"code": 0, "data": ai_service.batch_review_objects(
        db, task_id, payload.model_dump(exclude_none=True))}


@router.put("/object/{object_id}/geometry")
@router.post("/object/{object_id}/geometry/update")
def update_object_geometry(object_id: str, payload: ObjectGeometryIn,
                           db: Session = Depends(get_db),
                           user=Depends(current_user)) -> dict:
    """Manually correct the polygon contour of an AI object and recompute morphology measures; records the current operator"""
    research_group_service.ensure_user_can_access_detected_object(db, user, object_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": ai_service.update_object_geometry(
        db, object_id, payload.polygon, user_id=user_id, holes=payload.holes)}


@router.post("/task/{task_id}/object/manual")
def create_manual_object(task_id: str, payload: ManualObjectIn,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Add a missed target: save after circling a contour with the brush, included in statistics by default"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, payload.image_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": ai_service.create_manual_object(
        db, task_id, payload.image_id, payload.class_name, payload.polygon, user_id)}


# ============ Task list (must be registered before /task/{task_id}) ============

@router.get("/task/list")
def task_list(db: Session = Depends(get_db),
              status: Optional[str] = None,
              project_id: Optional[str] = None,
              target_code: Optional[str] = None,
              keyword: Optional[str] = None,
              created_by: Optional[str] = None,
              sort_by: str = Query("created_at"),
              sort_order: str = Query("desc"),
              page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=200),
              user=Depends(current_user)) -> dict:
    """List AI analysis tasks with pagination (filtering, sorting, creator)"""
    if project_id:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    return {"code": 0, "data": ai_service.list_tasks(
        db,
        {
            "status": status,
            "project_id": project_id,
            "target_code": target_code,
            "keyword": keyword,
            "created_by": created_by,
            "sort_by": sort_by,
            "sort_order": sort_order,
        },
        page, page_size,
        user=user,
    )}


class BatchTaskDeleteIn(BaseModel):
    task_ids: List[str]


@router.post("/task/batch/delete")
def batch_delete_tasks(payload: BatchTaskDeleteIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Delete AI analysis tasks in batch"""
    return {"code": 0, "data": ai_service.batch_delete_tasks(
        db, payload.task_ids, user=user)}


# ============ Batch analysis + model A/B comparison ============
# Note: /task/compare must be registered before GET /task/{task_id}, otherwise the wildcard matches it
@router.get("/task/compare")
def model_compare_v2(task_a: str = Query(...),
                     task_b: str = Query(...),
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Compare two AI tasks (different model versions) by object count / confidence"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_a)
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_b)
    return {"code": 0, "data": ai_service.compare_models(db, task_a, task_b)}


@router.get("/task/{task_id}")
def task_progress(task_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_task_progress(db, task_id)}


@router.get("/task/{task_id}/summary")
def task_summary(task_id: str, db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """Task recognition summary: per-image overlay + detected classes (for the detail tab / choosing target_code on the statistics page)"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_task_result_summary(db, task_id)}


@router.post("/task/{task_id}/refresh-metrics")
def refresh_task_metrics(task_id: str, db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Re-run scale bar OCR and write back the physical sizes such as area_real_um2 of this task's objects"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    data = ai_service.refresh_task_real_metrics(db, task_id)
    return {"code": 0, "data": data}


@router.post("/task/{task_id}/image/{image_id}/recalc-metrics")
def recalc_task_image_metrics(task_id: str, image_id: str,
                              db: Session = Depends(get_db),
                              user=Depends(current_user)) -> dict:
    """After a single image's scale is updated, recompute the physical sizes of all its objects in this task"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    data = ai_service.recalc_task_image_metrics(db, task_id, image_id)
    return {"code": 0, "data": data}


@router.get("/task/{task_id}/groups")
def task_group_context(task_id: str, request: Request,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Task experiment groups: set, group list, per-image membership"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_task_group_context(
        db, task_id, user=user, lang=request_lang(request))}


class TaskImageGroupIn(BaseModel):
    group_name: Optional[str] = None


@router.put("/task/{task_id}/image/{image_id}/group")
@router.post("/task/{task_id}/image/{image_id}/group/update")
def assign_task_image_group(task_id: str, image_id: str,
                            payload: TaskImageGroupIn,
                            request: Request,
                            db: Session = Depends(get_db),
                            user=Depends(current_user)) -> dict:
    """Assign images in the task to experiment groups"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(db, user, image_id)
    data = ai_service.assign_task_image_group(
        db, task_id, image_id, payload.group_name,
        user=user, lang=request_lang(request))
    return {"code": 0, "data": data}


class TaskGroupSaveIn(BaseModel):
    set_name: Optional[str] = None
    set_id: Optional[str] = None
    groups: List[Dict[str, Any]]


@router.put("/task/{task_id}/groups")
@router.post("/task/{task_id}/groups/update")
def save_task_groups(task_id: str, payload: TaskGroupSaveIn,
                     request: Request,
                     db: Session = Depends(get_db),
                     user=Depends(current_user)) -> dict:
    """Save the complete group set of the task"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    data = ai_service.save_task_group_set(
        db, task_id, payload.groups,
        set_name=payload.set_name,
        set_id=payload.set_id,
        user=user,
        lang=request_lang(request))
    return {"code": 0, "data": data}


@router.get("/task/{task_id}/annotation-link")
def get_annotation_link(task_id: str, db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Annotation task linked to the AI task (no administrator review flow)"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_annotation_link(db, task_id)}


@router.post("/task/{task_id}/annotation-link/ensure")
def ensure_annotation_link(task_id: str, db: Session = Depends(get_db),
                           user=Depends(current_user)) -> dict:
    """Ensure a linked annotation task exists (status: annotating)"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": ai_service.ensure_annotation_task(db, task_id, user_id)}


class ImportImageToAnnotationIn(BaseModel):
    image_id: str


@router.post("/task/{task_id}/annotation-link/import-image")
def import_image_to_annotation(task_id: str, payload: ImportImageToAnnotationIn,
                                 db: Session = Depends(get_db),
                                 user=Depends(current_user)) -> dict:
    """Import the kept contours of a single image of the AI task into the linked annotation task"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    research_group_service.ensure_user_can_access_image(
        db, user, payload.image_id.strip())
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {
        "code": 0,
        "data": ai_service.import_ai_image_to_annotation(
            db, task_id, payload.image_id.strip(), user_id),
    }


@router.get("/task/{task_id}/training-review")
def get_training_review(task_id: str, db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Legacy path: same as annotation-link"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.get_annotation_link(db, task_id)}


@router.post("/task/{task_id}/training-review/submit")
def submit_training_review(task_id: str, db: Session = Depends(get_db),
                           user=Depends(current_user)) -> dict:
    """Legacy path: only ensures the annotation link; no longer submits for administrator review"""
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    return {"code": 0, "data": ai_service.ensure_annotation_task(db, task_id, user_id)}


@router.get("/task/{task_id}/result")
def task_results(task_id: str, db: Session = Depends(get_db),
                 page: int = Query(1, ge=1),
                 page_size: int = Query(50, ge=1, le=200),
                 user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.list_task_results(
        db, task_id, page=page, page_size=page_size)}


@router.get("/task/{task_id}/objects")
def task_objects(task_id: str,
                 image_id: Optional[str] = None,
                 page: int = Query(1, ge=1),
                 page_size: int = Query(100, ge=1, le=500),
                 db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_analysis_task(db, user, task_id)
    return {"code": 0, "data": ai_service.list_objects(
        db, task_id, image_id=image_id, page=page, page_size=page_size)}


class BatchAnalysisIn(BaseModel):
    task_name: str
    model_id: str
    target_code: Optional[str] = None
    project_id: Optional[str] = None
    microscope_code: Optional[str] = None
    sample_type_code: Optional[str] = None
    tags: Optional[str] = None
    status_in: Optional[List[str]] = None
    calibrated_only: bool = True
    quality_status: Optional[str] = None
    extra_image_ids: Optional[List[str]] = None
    params: Optional[Dict[str, Any]] = None


@router.post("/task/batch")
def batch_task(payload: BatchAnalysisIn,
               db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """Build AI analysis tasks in batch by project / group (microscope + sample + tag + QC + scale bar)"""
    require_permission(user, db, "ai_analysis")
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    data = ai_service.create_batch_analysis(
        db,
        task_name=payload.task_name,
        model_id=payload.model_id,
        target_code=payload.target_code,
        user_id=user_id,
        project_id=payload.project_id,
        microscope_code=payload.microscope_code,
        sample_type_code=payload.sample_type_code,
        tags=payload.tags,
        status_in=payload.status_in,
        calibrated_only=payload.calibrated_only,
        quality_status=payload.quality_status,
        extra_image_ids=payload.extra_image_ids,
        params=payload.params,
        user=user,
    )
    return {"code": 0, "data": data}


# (model_compare is registered earlier in the file to avoid the /task/{task_id} wildcard match)
