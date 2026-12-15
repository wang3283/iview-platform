from typing import List, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from models.mysql.analysis import AnalysisTask, ModelVersion
from models.mysql.annotation import AnnotationTask
from models.mysql.image import Image, ImageScale
from models.mysql.project import Project
from services.image_service import _structure_labels_exist
from services import research_group_service


def _calibrated_image_ids_subquery(db: Session):
    """Subquery of image_ids with a calibrated scale bar"""
    return (
        db.query(ImageScale.image_id)
        .filter(
            ImageScale.pixel_size_um.isnot(None),
            ImageScale.pixel_size_um > 0,
        )
        .subquery()
    )


def _scoped_image_query(db: Session, user: Optional[dict]):
    """Filter an image query by research group/project"""
    q = db.query(Image)
    return research_group_service.apply_group_scope(q, db, user)


def _visible_project_ids(db: Session, user: Optional[dict]) -> Optional[List[str]]:
    return research_group_service.visible_project_ids(db, user)


def _scope_analysis_tasks(q, db: Session, user: Optional[dict]):
    return research_group_service.apply_analysis_task_scope(q, db, user)


def _scope_annotation_tasks(q, db: Session, user: Optional[dict]):
    return research_group_service.apply_annotation_task_scope(q, db, user)


def _related_user_ids(db: Session, user: Optional[dict]) -> Optional[List[str]]:
    """user_ids in the same research group as the current user; None means platform roles are not restricted"""
    return research_group_service.related_user_ids(db, user)


def get_dashboard_overview(db: Session, user: Optional[dict] = None) -> dict:
    """Dashboard overview: statistics of images, projects, models and tasks within the user's visible scope"""
    img_q = _scoped_image_query(db, user)
    calibrated_sub = _calibrated_image_ids_subquery(db)
    calibrated_ids = db.query(calibrated_sub.c.image_id)

    images_total = img_q.with_entities(func.count(Image.id)).scalar() or 0
    pending_annotation = (
        img_q.filter(~_structure_labels_exist())
        .with_entities(func.count(Image.id))
        .scalar() or 0
    )
    no_scale = (
        img_q.filter(~Image.image_id.in_(calibrated_ids))
        .with_entities(func.count(Image.id))
        .scalar() or 0
    )
    annotated = (
        img_q.filter(_structure_labels_exist())
        .with_entities(func.count(Image.id))
        .scalar() or 0
    )

    pq = db.query(func.count(Project.id))
    pids = _visible_project_ids(db, user)
    if pids is not None:
        if not pids:
            projects_total = 0
        else:
            projects_total = pq.filter(
                Project.project_id.in_(pids)
            ).scalar() or 0
    else:
        projects_total = pq.scalar() or 0

    mq = db.query(func.count(ModelVersion.id))
    related_uids = _related_user_ids(db, user)
    if related_uids is not None:
        if not related_uids:
            models_total = 0
        else:
            models_total = mq.filter(
                ModelVersion.created_by.in_(related_uids)
            ).scalar() or 0
    else:
        models_total = mq.scalar() or 0

    aq = _scope_analysis_tasks(db.query(AnalysisTask), db, user)
    analysis_running = (
        aq.filter(AnalysisTask.status.in_(["pending", "running"]))
        .with_entities(func.count(AnalysisTask.id))
        .scalar() or 0
    )
    analysis_total = aq.with_entities(func.count(AnalysisTask.id)).scalar() or 0

    ann_q = _scope_annotation_tasks(db.query(AnnotationTask), db, user)
    annotation_active = (
        ann_q.filter(AnnotationTask.status.in_(
            ["unassigned", "pending_label", "labeling", "pending_review", "need_revision"]))
        .with_entities(func.count(AnnotationTask.id))
        .scalar() or 0
    )

    return {
        "scoped": not research_group_service.is_platform_operator(user),
        "images": {
            "total": images_total,
            "pending_annotation": pending_annotation,
            "no_scale": no_scale,
            "annotated": annotated,
            "need_qc": 0,
            "not_recommended": 0,
            "analyzed": annotated,
        },
        "projects": {
            "total": projects_total,
        },
        "models": {
            "total": models_total,
        },
        "tasks": {
            "analysis_running": analysis_running,
            "analysis_total": analysis_total,
            "annotation_active": annotation_active,
        },
    }
