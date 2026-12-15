# Module 5 quantitative statistics routes
# GET /statistics/image/{image_id}/object-summary (per-image counts and areas by class)
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from services import stats_service
from services import research_group_service
from services.permission_service import require_permission
from utils.database.mysql_db import get_db
from utils.image_io import to_media_url
from utils.jwt_util import current_user


router = APIRouter(prefix="/statistics", tags=["statistics"])


class StatsTaskIn(BaseModel):
    analysis_task_id: str
    target_code: Optional[str] = None
    filter_config: Dict[str, Any] = {}
    statistics_config: Dict[str, Any] = {}
    project_id: Optional[str] = None


@router.get("/source-task/{task_id}/hints")
def source_task_hints(task_id: str, db: Session = Depends(get_db),
                      user=Depends(current_user)) -> dict:
    """Unified summary for AI / annotation tasks: detected classes, object count, scale bar status"""
    research_group_service.ensure_user_can_access_source_task(db, user, task_id)
    return {"code": 0, "data": stats_service.get_source_task_hints(db, task_id)}


@router.get("/image/{image_id}/object-summary")
def image_object_summary(image_id: str,
                         task_id: Optional[str] = None,
                         db: Session = Depends(get_db),
                         user=Depends(current_user)) -> dict:
    """Per-image object summary: count, total area and mean area per class (manual objects and model predictions counted separately)

    task_id is optional: an annotation task or AI task; if omitted, the annotation task with the most manual objects on this image is used.
    """
    research_group_service.ensure_user_can_access_images(db, user, [image_id])
    if task_id:
        research_group_service.ensure_user_can_access_source_task(db, user, task_id)
    return {"code": 0, "data": stats_service.get_image_object_summary(db, image_id, task_id)}


@router.post("/task/create")
def create(payload: StatsTaskIn, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_source_task(
        db, user, payload.analysis_task_id)
    for extra_tid in (payload.statistics_config or {}).get("source_task_ids") or []:
        research_group_service.ensure_user_can_access_source_task(db, user, str(extra_tid))
    if payload.project_id:
        research_group_service.ensure_user_can_access_project(
            db, user, payload.project_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    tid = stats_service.create_statistics_task(
        db,
        analysis_task_id=payload.analysis_task_id,
        target_code=payload.target_code,
        filter_config=payload.filter_config,
        statistics_config=payload.statistics_config,
        created_by=user_id,
        project_id=payload.project_id,
    )
    return {"code": 0, "data": {"statistics_task_id": tid}}


@router.get("/task/list")
def task_list(db: Session = Depends(get_db),
              status: Optional[str] = None,
              analysis_task_id: Optional[str] = None,
              project_id: Optional[str] = None,
              keyword: Optional[str] = None,
              page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=200),
              user=Depends(current_user)) -> dict:
    """List statistics tasks (paginated)"""
    if analysis_task_id:
        research_group_service.ensure_user_can_access_source_task(
            db, user, analysis_task_id)
    if project_id:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    return {"code": 0, "data": stats_service.list_tasks(
        db,
        {
            "status": status,
            "analysis_task_id": analysis_task_id,
            "project_id": project_id,
            "keyword": keyword,
        },
        page, page_size,
        user=user,
    )}


class BatchStatsDeleteIn(BaseModel):
    statistics_task_ids: List[str]


@router.post("/task/batch/delete")
def batch_delete_tasks(payload: BatchStatsDeleteIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Batch-delete statistics summary tasks"""
    return {"code": 0, "data": stats_service.batch_delete_tasks(
        db, payload.statistics_task_ids, user=user)}


@router.get("/task/{statistics_task_id}/object")
def object_table(statistics_task_id: str, db: Session = Depends(get_db),
                 page: int = Query(1, ge=1),
                 page_size: int = Query(100, ge=1, le=500),
                 user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.get_object_table(
        db, statistics_task_id, page=page, page_size=page_size)}


@router.get("/task/{statistics_task_id}/image-summary")
def image_summary(statistics_task_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.get_image_summary(db, statistics_task_id)}


@router.get("/task/{statistics_task_id}/sample-summary")
def sample_summary(statistics_task_id: str, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.get_sample_summary(db, statistics_task_id)}


@router.get("/task/{statistics_task_id}/group-summary")
def group_summary(statistics_task_id: str, db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.get_group_summary(db, statistics_task_id)}


@router.get("/task/{statistics_task_id}/outliers")
def outliers(statistics_task_id: str,
             z: float = Query(3.5, ge=1.0, le=10.0),
             metric_name: str = Query("area_real_um2"),
             db: Session = Depends(get_db),
             user=Depends(current_user)) -> dict:
    """Outlier flagging: robust z per group per class (median / MAD); flags only, nothing is removed"""
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.detect_outliers(
        db, statistics_task_id, z, metric_name=metric_name)}


@router.post("/task/{statistics_task_id}/export")
def export(statistics_task_id: str,
           level: str = "all",
           sync: bool = Query(True, description="True exports synchronously and returns the download URL; False runs asynchronously via Celery"),
           db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    """Export statistics to Excel; by default returns file_path / url synchronously for direct download"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    if sync:
        rel = stats_service.export_statistics_excel(statistics_task_id, level)
        return {
            "code": 0,
            "data": {
                "file_path": rel,
                "url": to_media_url(rel),
                "mode": "sync",
            },
        }
    from tasks.stats_tasks import export_excel
    r = export_excel.delay(statistics_task_id, level)
    return {"code": 0, "data": {"celery_task_id": r.id, "mode": "async"}}


@router.post("/task/{statistics_task_id}/export/csv")
def export_csv(statistics_task_id: str,
               level: str = Query("all", pattern="^(object|image|sample|group|all)$"),
               db: Session = Depends(get_db),
               user=Depends(current_user)) -> dict:
    """Export statistics to CSV; real data tables only."""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    rel = stats_service.export_statistics_csv(statistics_task_id, level)
    return {
        "code": 0,
        "data": {
            "file_path": rel,
            "url": to_media_url(rel),
            "mode": "sync",
        },
    }


# ============ V2: advanced significance tests + async statistics via Celery ============

class StatsTestIn(BaseModel):
    metric_name: str = "area_real_um2"
    methods: Optional[List[str]] = None  # t_test/mann_whitney/anova/kruskal/tukey/dunn
    group_filter: Optional[Dict[str, List[str]]] = None
    adjust_method: str = "holm"  # bonferroni/fdr_bh/holm/none; each method forms its own correction family
    class_name: Optional[str] = None  # class; empty = first class of the task
    level: str = "auto"  # auto = biological replicate (falls back to image if no ID) / image / object (distribution description only)
    summary_stat: Optional[str] = None  # mean / median


@router.post("/task/{statistics_task_id}/tests")
def run_tests(statistics_task_id: str, payload: StatsTestIn,
              db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Group significance tests (Welch t / Mann-Whitney / ANOVA / Kruskal / Tukey / Dunn); the unit is the biological replicate by default"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    data = stats_service.run_statistical_tests(
        db, statistics_task_id,
        metric_name=payload.metric_name,
        methods=payload.methods,
        group_filter=payload.group_filter,
        adjust_method=payload.adjust_method,
        class_name=payload.class_name,
        level=payload.level,
        summary_stat=payload.summary_stat,
    )
    return {"code": 0, "data": data}


@router.get("/task/{statistics_task_id}/pca-cluster")
def pca_cluster(statistics_task_id: str,
                n_clusters: Optional[int] = Query(None, ge=2, le=20),
                n_components: int = Query(2, ge=2, le=5),
                label_mode: str = Query(
                    "cluster",
                    pattern="^(cluster|group)$",
                    description="cluster=KMeans coloring; group=color by experiment group",
                ),
                locale: Optional[str] = Query(None),
                db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Image-level morphology PCA; optional KMeans or experiment-group coloring"""
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, statistics_task_id)
    return {"code": 0, "data": stats_service.compute_pca_clustering(
        db, statistics_task_id,
        n_clusters=n_clusters,
        n_components=n_components,
        label_mode=label_mode,
        locale=locale,
    )}


@router.post("/task/async")
def create_async(payload: StatsTaskIn, db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """Submit a statistics task to the Celery stats queue for asynchronous execution"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_source_task(
        db, user, payload.analysis_task_id)
    for extra_tid in (payload.statistics_config or {}).get("source_task_ids") or []:
        research_group_service.ensure_user_can_access_source_task(db, user, str(extra_tid))
    if payload.project_id:
        research_group_service.ensure_user_can_access_project(
            db, user, payload.project_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    tid = stats_service.submit_statistics_async(
        db,
        analysis_task_id=payload.analysis_task_id,
        target_code=payload.target_code,
        filter_config=payload.filter_config,
        statistics_config=payload.statistics_config,
        created_by=user_id,
        project_id=payload.project_id,
    )
    return {"code": 0, "data": {"statistics_task_id": tid}}
