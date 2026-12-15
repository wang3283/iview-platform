# Split from stats_service: task creation / listing / async submission / batch deletion
# statistics_config.source_task_ids: extra source tasks are also checked for existence and scale bar
# The statistics route (annotation / model, never mixed) is fixed at task creation and stored in statistics_config.route;
# the scale bar only needs at least one calibrated image among those included; uncalibrated images are dropped at run time and listed
from typing import Any, Callable, Dict, List, Optional
from datetime import datetime
import csv
import os
import uuid

import numpy as np
from sqlalchemy import and_, func as sa_func, or_
from sqlalchemy.orm import Session

from models.mysql.analysis import AnalysisTask, DetectedObject
from utils.class_name_util import is_all_target_code
from models.mysql.image import Image, ImageScale
from models.mysql.statistics import (
    GroupStatistics,
    ImageStatistics,
    MeasurementObject,
    SampleStatistics,
    StatisticsTask,
)
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_SCALE_MISSING, ERR_STATS_NO_DATA, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, sync_media_to_minio
from services.research_group_service import apply_statistics_task_scope, ensure_user_can_access_statistics_task
from utils.scale_util import ScaleInfo, build_scale, pixel_area_to_um2, pixel_to_um

from services.stats_svc_common import (
    logger,
    _ensure_statistics_config_groups,
    _resolve_groups_dict,
    _resolve_target_codes,
    _target_display_label,
    _validate_statistics_source,
    _check_route_sources,
    _source_task_ids_from_cfg,
)
from services.stats_svc_execute import execute_statistics

def create_statistics_task(db: Session, *,
                           analysis_task_id: str,
                           target_code: Optional[str],
                           filter_config: Dict[str, Any],
                           statistics_config: Dict[str, Any],
                           created_by: str,
                           project_id: Optional[str] = None) -> str:
    """Create a statistics task and run it immediately (V1 runs synchronously; V2 uses Celery)

    Args:
        db: Session
        analysis_task_id: source task ID (AI task AI-* or annotation task AN-*; same task_id in the object table)
        target_code: target code
        filter_config: exclusion rules
        statistics_config: grouping and measure configuration
        created_by: user
        project_id: project

    Returns:
        statistics_task_id
    """
    # Route validation replaces rejecting when any image is uncalibrated
    source_ids = _source_task_ids_from_cfg(analysis_task_id, statistics_config)

    statistics_task_id = f"ST-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    codes = _resolve_target_codes(target_code, filter_config)
    display_target = ",".join(codes) if codes else target_code
    flt = dict(filter_config or {})
    if codes and not flt.get("target_codes"):
        flt["target_codes"] = codes
    stats_cfg = _ensure_statistics_config_groups(
        db, analysis_task_id, statistics_config or {}
    )
    stats_cfg["route"] = _check_route_sources(db, source_ids, stats_cfg.get("groups"))
    db.add(StatisticsTask(
        statistics_task_id=statistics_task_id,
        project_id=project_id,
        analysis_task_id=analysis_task_id,
        target_code=display_target,
        filter_config=flt,
        statistics_config=stats_cfg,
        created_by=created_by,
        status="running",
    ))
    db.commit()
    execute_statistics(statistics_task_id)
    return statistics_task_id

def list_tasks(db: Session, filters: Dict[str, Any],
               page: int, page_size: int,
               user: Optional[dict] = None) -> Dict[str, Any]:
    """List statistics tasks (paginated; includes object/image counts for lookup against the source task)"""
    from models.mysql.annotation import AnnotationTask

    q = db.query(StatisticsTask)
    q = apply_statistics_task_scope(q, db, user)
    existing_ai = db.query(AnalysisTask.task_id)
    existing_ann = db.query(AnnotationTask.task_id)
    q = q.filter(
        or_(
            StatisticsTask.analysis_task_id.is_(None),
            StatisticsTask.analysis_task_id == "",
            StatisticsTask.analysis_task_id.in_(existing_ai),
            StatisticsTask.analysis_task_id.in_(existing_ann),
        )
    )
    if filters.get("status"):
        q = q.filter(StatisticsTask.status == filters["status"])
    if filters.get("analysis_task_id"):
        q = q.filter(StatisticsTask.analysis_task_id == filters["analysis_task_id"])
    if filters.get("project_id"):
        q = q.filter(StatisticsTask.project_id == filters["project_id"])
    keyword = (filters.get("keyword") or "").strip()
    if keyword:
        like = f"%{keyword}%"
        q = q.filter(
            (StatisticsTask.statistics_task_id.like(like))
            | (StatisticsTask.analysis_task_id.like(like))
            | (StatisticsTask.target_code.like(like))
        )
    total = q.count()
    items = (q.order_by(StatisticsTask.id.desc())
             .offset((page - 1) * page_size)
             .limit(page_size).all())
    task_ids = [t.statistics_task_id for t in items]
    source_ids = list({t.analysis_task_id for t in items if t.analysis_task_id})
    ai_name_map: Dict[str, str] = {}
    ann_name_map: Dict[str, str] = {}
    if source_ids:
        ai_rows = db.query(AnalysisTask.task_id, AnalysisTask.task_name).filter(
            AnalysisTask.task_id.in_(source_ids)
        ).all()
        ai_name_map = {r[0]: r[1] for r in ai_rows if r[0]}
        ann_rows = db.query(AnnotationTask.task_id, AnnotationTask.task_name).filter(
            AnnotationTask.task_id.in_(source_ids)
        ).all()
        ann_name_map = {r[0]: r[1] for r in ann_rows if r[0]}
    valid_source_ids = set(ai_name_map.keys()) | set(ann_name_map.keys())
    count_map: Dict[str, Dict[str, int]] = {}
    if task_ids:
        rows = (
            db.query(
                MeasurementObject.statistics_task_id,
                sa_func.count(MeasurementObject.id),
                sa_func.count(sa_func.distinct(MeasurementObject.image_id)),
            )
            .filter(MeasurementObject.statistics_task_id.in_(task_ids))
            .group_by(MeasurementObject.statistics_task_id)
            .all()
        )
        for tid, obj_cnt, img_cnt in rows:
            count_map[tid] = {
                "object_count": int(obj_cnt or 0),
                "image_count": int(img_cnt or 0),
            }
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "statistics_task_id": t.statistics_task_id,
                "analysis_task_id": t.analysis_task_id,
                "analysis_task_name": (
                    ai_name_map.get(t.analysis_task_id or "")
                    or ann_name_map.get(t.analysis_task_id or "")
                ),
                "source_task_type": (
                    "ai" if (t.analysis_task_id or "") in ai_name_map
                    else ("annotation" if (t.analysis_task_id or "") in ann_name_map else "unknown")
                ),
                "target_code": t.target_code,
                "target_label": _target_display_label(t.target_code),
                "project_id": t.project_id,
                "status": t.status,
                "object_count": count_map.get(t.statistics_task_id, {}).get("object_count", 0),
                "image_count": count_map.get(t.statistics_task_id, {}).get("image_count", 0),
                "groups": _resolve_groups_dict(db, t),
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in items
            if (not t.analysis_task_id) or (t.analysis_task_id in valid_source_ids)
        ],
    }

def submit_statistics_async(db: Session, *,
                            analysis_task_id: str,
                            target_code: Optional[str],
                            filter_config: Dict[str, Any],
                            statistics_config: Dict[str, Any],
                            created_by: str,
                            project_id: Optional[str] = None) -> str:
    """Submit a statistics task to the Celery stats queue for asynchronous execution.

    Arguments are the same as create_statistics_task.

    Returns:
        statistics_task_id
    """
    # Route validation replaces rejecting when any image is uncalibrated
    source_ids = _source_task_ids_from_cfg(analysis_task_id, statistics_config)

    statistics_task_id = f"ST-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    codes = _resolve_target_codes(target_code, filter_config)
    display_target = ",".join(codes) if codes else target_code
    flt = dict(filter_config or {})
    if codes and not flt.get("target_codes"):
        flt["target_codes"] = codes
    stats_cfg = _ensure_statistics_config_groups(
        db, analysis_task_id, statistics_config or {}
    )
    stats_cfg["route"] = _check_route_sources(db, source_ids, stats_cfg.get("groups"))
    db.add(StatisticsTask(
        statistics_task_id=statistics_task_id,
        project_id=project_id,
        analysis_task_id=analysis_task_id,
        target_code=display_target,
        filter_config=flt,
        statistics_config=stats_cfg,
        created_by=created_by,
        status="pending",
    ))
    db.commit()
    from tasks.stats_tasks import run_statistics
    run_statistics.apply_async(args=[statistics_task_id], queue="stats")
    return statistics_task_id

def batch_delete_tasks(db: Session, statistics_task_ids: List[str],
                       user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch-delete statistics summary tasks and their per-level summary data

    Args:
        db: Session
        statistics_task_ids: list of summary task IDs
        user: current user (tasks without permission are recorded in denied)

    Returns:
        affected: number of tasks deleted; denied: those not permitted
    """
    if not statistics_task_ids:
        return {"affected": 0, "denied": []}
    ids = list({str(t).strip() for t in statistics_task_ids if t and str(t).strip()})
    if not ids:
        return {"affected": 0, "denied": []}
    allowed: List[str] = []
    denied: List[str] = []
    for tid in ids:
        if user is not None:
            try:
                ensure_user_can_access_statistics_task(db, user, tid)
            except BizError:
                denied.append(tid)
                continue
        allowed.append(tid)
    if not allowed:
        return {"affected": 0, "denied": denied}
    db.query(MeasurementObject).filter(
        MeasurementObject.statistics_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    db.query(ImageStatistics).filter(
        ImageStatistics.statistics_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    db.query(SampleStatistics).filter(
        SampleStatistics.statistics_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    db.query(GroupStatistics).filter(
        GroupStatistics.statistics_task_id.in_(allowed)
    ).delete(synchronize_session=False)
    affected = (db.query(StatisticsTask)
                .filter(StatisticsTask.statistics_task_id.in_(allowed))
                .delete(synchronize_session=False))
    db.commit()
    logger.info("Batch delete of summary tasks affected=%d denied=%d", affected, len(denied))
    return {"affected": int(affected), "denied": denied}
