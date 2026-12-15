from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from services import compare_service
from services import research_group_service
from services.permission_service import require_permission
from utils.database.mysql_db import get_db
from utils.image_io import to_media_url
from utils.jwt_util import current_user


router = APIRouter(prefix="/compare", tags=["compare"])


class CompareTaskIn(BaseModel):
    statistics_task_id: str
    group_config: Dict[str, List[str]]
    metric_config: List[str]
    statistical_method: str = "t_test"  # t_test/mann_whitney/anova/kruskal/tukey/dunn/multi_comparison
    data_level: str = "image"  # image = by biological replicate (falls back to image when no ID); object = object level (distribution description only)
    adjust_method: str = "holm"  # bonferroni/holm/fdr_bh/none; only one result is stored
    project_id: Optional[str] = None


@router.post("/task/create")
def create(payload: CompareTaskIn, db: Session = Depends(get_db),
           user=Depends(current_user)) -> dict:
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_statistics_task(
        db, user, payload.statistics_task_id)
    if payload.project_id:
        research_group_service.ensure_user_can_access_project(
            db, user, payload.project_id)
    user_id = user.get("user_id") if isinstance(user, dict) else "unknown"
    cid = compare_service.create_comparison_task(
        db,
        statistics_task_id=payload.statistics_task_id,
        group_config=payload.group_config,
        metric_config=payload.metric_config,
        statistical_method=payload.statistical_method,
        data_level=payload.data_level,
        adjust_method=payload.adjust_method,
        user_id=user_id,
        project_id=payload.project_id,
    )
    return {"code": 0, "data": {"comparison_task_id": cid}}


@router.get("/task/list")
def task_list(db: Session = Depends(get_db),
              status: Optional[str] = None,
              statistics_task_id: Optional[str] = None,
              project_id: Optional[str] = None,
              comparison_task_id: Optional[str] = None,
              page: int = Query(1, ge=1),
              page_size: int = Query(20, ge=1, le=200),
              user=Depends(current_user)) -> dict:
    """List comparison tasks (paged)"""
    if statistics_task_id:
        research_group_service.ensure_user_can_access_statistics_task(
            db, user, statistics_task_id)
    if project_id:
        research_group_service.ensure_user_can_access_project(db, user, project_id)
    return {"code": 0, "data": compare_service.list_tasks(
        db,
        {"status": status, "statistics_task_id": statistics_task_id, "project_id": project_id,
         "comparison_task_id": comparison_task_id},
        page, page_size,
        user=user,
    )}


class BatchCompareDeleteIn(BaseModel):
    comparison_task_ids: List[str]


@router.post("/task/batch/delete")
def batch_delete_tasks(payload: BatchCompareDeleteIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Batch-delete comparison tasks"""
    return {"code": 0, "data": compare_service.batch_delete_comparison_tasks(
        db, payload.comparison_task_ids, user=user)}


@router.get("/task/{comparison_task_id}/visualizations")
def visualizations(comparison_task_id: str, db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.list_visualizations(db, comparison_task_id)}


@router.get("/task/{comparison_task_id}/tests")
def tests(comparison_task_id: str, db: Session = Depends(get_db),
          user=Depends(current_user)) -> dict:
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.list_tests(db, comparison_task_id)}


@router.post("/task/{comparison_task_id}/export")
def export_task(comparison_task_id: str,
                fmt: str = Query("xlsx", pattern="^(xlsx|csv|png|pdf|json)$"),
                export_format: Optional[str] = Query(
                    None, alias="format", pattern="^(xlsx|csv|png|pdf|json)$"),
                db: Session = Depends(get_db),
                user=Depends(current_user)) -> dict:
    """Export comparison results (xlsx/csv/png-zip/pdf/json); the format parameter may be fmt or format"""
    fmt = export_format or fmt
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    if fmt == "csv":
        rel = compare_service.export_comparison_csv(db, comparison_task_id)
    elif fmt == "png":
        rel = compare_service.export_comparison_charts_png(db, comparison_task_id)
    elif fmt == "pdf":
        rel = compare_service.export_comparison_pdf(db, comparison_task_id)
    elif fmt == "json":
        rel = compare_service.export_comparison_chart_json(db, comparison_task_id)
    else:
        rel = compare_service.export_comparison_excel(db, comparison_task_id)
    return {
        "code": 0,
        "data": {
            "file_path": rel,
            "format": fmt,
            "url": to_media_url(rel),
        },
    }


@router.get("/task/{comparison_task_id}/targets")
def task_targets(comparison_task_id: str,
                 lang: Optional[str] = None,
                 db: Session = Depends(get_db),
                 user=Depends(current_user)) -> dict:
    """List the detected target classes available for a comparison task"""
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.list_task_targets(
        db, comparison_task_id, lang=lang or "zh")}


@router.post("/task/{comparison_task_id}/aggregate")
def aggregate(comparison_task_id: str, payload: "AggregateIn" = None,
              db: Session = Depends(get_db),
              user=Depends(current_user)) -> dict:
    """Component comparison: aggregated group data + statistics + chart config (analysis results driven by the task list)"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    payload = payload or AggregateIn()
    return {"code": 0, "data": compare_service.aggregate_comparison_data(
        db, comparison_task_id,
        metric=payload.metric,
        level=payload.level,
        target_code=payload.target_code,
        stat_method=payload.stat_method,
        adjust_method=payload.adjust_method,
        chart_type=payload.chart_type,
        locale=payload.locale,
    )}


# ============ On-demand charts + representative images + visualization templates ============

class GenerateChartIn(BaseModel):
    chart_type: str  # bar/scatter_bar/scatter_violin/density/box/scatter/hist/all_targets/...
    metric: Optional[str] = None
    level: Optional[str] = None
    target_code: Optional[str] = None
    stat_method: str = "t_test"
    adjust_method: str = "bonferroni"
    locale: Optional[str] = None


class AggregateIn(BaseModel):
    metric: Optional[str] = None
    level: Optional[str] = None
    target_code: Optional[str] = None
    stat_method: str = "t_test"
    adjust_method: str = "bonferroni"
    chart_type: str = "scatter_bar"
    locale: Optional[str] = None


class GalleryPdfImageIn(BaseModel):
    title: str = ""
    data_base64: str
    format: str = "png"


class GalleryPdfExportIn(BaseModel):
    images: List[GalleryPdfImageIn]
    filename: Optional[str] = None


@router.post("/task/{comparison_task_id}/export-gallery-pdf")
def export_gallery_pdf(comparison_task_id: str,
                       payload: GalleryPdfExportIn,
                       db: Session = Depends(get_db),
                       user=Depends(current_user)) -> dict:
    """Bind PNGs exported by the front end Plotly (base64) into a PDF (single image or multi-page report)"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    rel = compare_service.export_gallery_pdf_from_images(
        db,
        comparison_task_id,
        [img.model_dump() for img in payload.images],
        filename=payload.filename,
    )
    return {
        "code": 0,
        "data": {
            "file_path": rel,
            "format": "pdf",
            "url": to_media_url(rel),
        },
    }


@router.post("/task/{comparison_task_id}/chart")
def chart(comparison_task_id: str, payload: GenerateChartIn,
          db: Session = Depends(get_db),
          user=Depends(current_user)) -> dict:
    """Generate a single chart config on demand for a comparison task (without re-running significance tests)"""
    require_permission(user, db, "statistics")
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.generate_chart(
        db, comparison_task_id,
        chart_type=payload.chart_type,
        metric=payload.metric,
        level=payload.level,
        target_code=payload.target_code,
        stat_method=payload.stat_method,
        adjust_method=payload.adjust_method,
        locale=payload.locale,
    )}


class RecommendIn(BaseModel):
    top_k: int = 2
    min_quality: float = 0.5


@router.post("/task/{comparison_task_id}/representative")
def representative(comparison_task_id: str, payload: RecommendIn = RecommendIn(),
                   db: Session = Depends(get_db),
                   user=Depends(current_user)) -> dict:
    """Automatically recommend representative images for each group (close to group mean + high quality + calibrated)"""
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.recommend_representative(
        db, comparison_task_id, top_k=payload.top_k, min_quality=payload.min_quality)}


@router.get("/task/{comparison_task_id}/representative")
def representative_list(comparison_task_id: str,
                        db: Session = Depends(get_db),
                        user=Depends(current_user)) -> dict:
    """Read the saved representative image recommendations"""
    research_group_service.ensure_user_can_access_comparison_task(
        db, user, comparison_task_id)
    return {"code": 0, "data": compare_service.list_representative(
        db, comparison_task_id)}


class FigureTemplateIn(BaseModel):
    template_name: str
    chart_config: Dict[str, Any]
    layout_config: Optional[Dict[str, Any]] = None
    target_code: Optional[str] = None
    microscope_code: Optional[str] = None
    description: Optional[str] = None


@router.post("/template")
def template_create(payload: FigureTemplateIn, db: Session = Depends(get_db),
                    user=Depends(current_user)) -> dict:
    """Add a visualization template"""
    require_permission(user, db, "statistics")
    user_id = user.get("user_id") if isinstance(user, dict) else "system"
    tid = compare_service.upsert_figure_template(
        db,
        template_name=payload.template_name,
        chart_config=payload.chart_config,
        layout_config=payload.layout_config,
        target_code=payload.target_code,
        microscope_code=payload.microscope_code,
        description=payload.description,
        created_by=user_id,
    )
    return {"code": 0, "data": {"template_id": tid}}


@router.get("/template/list")
def template_list(target_code: Optional[str] = None,
                  microscope_code: Optional[str] = None,
                  db: Session = Depends(get_db),
                  user=Depends(current_user)) -> dict:
    """List visualization templates"""
    return {"code": 0, "data": compare_service.list_figure_templates(
        db, target_code=target_code, microscope_code=microscope_code, user=user)}
