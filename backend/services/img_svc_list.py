from models.mysql.analysis import AnalysisResult, DetectedObject, AnalysisTask
from models.mysql.annotation import AnnotationTask, ImageClassLabel
from typing import Any, Dict, List, Optional, Tuple
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from sqlalchemy.orm import Session
from sqlalchemy import and_, exists, func, or_, text

from services.img_svc_common import (
    _batch_has_eds,
    _batch_has_structure_labels,
    _batch_scale_summary,
    _display_status,
    _eds_exists,
    _ensure_sbfsem_stack_scales_synced,
    _parse_dt,
    _resolve_microscope_display,
    _structure_labels_exist,
    _thumbnail_media_url,
    logger,
)
from services.img_svc_media import resolve_display_media
from services.img_svc_status import _sync_list_status_from_annotation

def list_images(db: Session, filters: Dict[str, Any],
                page: int = 1, page_size: int = 20,
                user: Optional[dict] = None) -> Dict[str, Any]:
    """Image list query

    Args:
        db: Session
        filters: filter conditions
            basic: microscope_code/sample_type_code/species/tissue/target_code/status/upload_user/keyword
            extended: tags (comma separated, any tag matches) / project_ids (list)
                     has_annotation(bool) / has_analysis(bool) / has_eds(bool)
                     calibrated(bool) / quality_status / is_shared / is_teaching
                     magnification_min / magnification_max
                     pixel_size_um_min / pixel_size_um_max (μm per 1 px)
                     scale_bar_um_min / scale_bar_um_max (scale bar reading in μm)
                     captured_from / captured_to (ISO strings)
                     fulltext (FULLTEXT preferred)
        page: page number
        page_size: items per page

    Returns:
        {total, items, page, page_size}
    """
    from services import research_group_service

    q = db.query(Image)
    q = research_group_service.apply_group_scope(q, db, user)
    # Basic filters
    if filters.get("microscope_code"):
        q = q.filter(Image.microscope_code == filters["microscope_code"])
    if filters.get("microscope_code_in"):
        # Multi-microscope filter (comma separated, e.g. SBFSEM,TEM): any match counts
        include = [
            c.strip().upper() for c in str(filters["microscope_code_in"]).split(",")
            if c and c.strip()
        ]
        if include:
            q = q.filter(Image.microscope_code.in_(include))
    if filters.get("microscope_code_not_in"):
        exclude = [
            c.strip() for c in str(filters["microscope_code_not_in"]).split(",")
            if c and c.strip()
        ]
        if exclude:
            q = q.filter(or_(
                Image.microscope_code.is_(None),
                Image.microscope_code == "",
                ~Image.microscope_code.in_(exclude),
            ))
    if filters.get("sample_type_code"):
        q = q.filter(Image.sample_type_code == filters["sample_type_code"])
    if filters.get("species"):
        q = q.filter(Image.species.like(f"%{filters['species']}%"))
    if filters.get("tissue"):
        q = q.filter(Image.tissue.like(f"%{filters['tissue']}%"))
    if filters.get("status") == "pending_label":
        # pending_label = no structure annotation yet (the status field is often synced to archived, so filtering by the column alone is not enough)
        q = q.filter(~_structure_labels_exist())
    elif filters.get("status") == "unorganized":
        q = q.filter(Image.status.in_(["unorganized", "archived"]))
    elif filters.get("status"):
        q = q.filter(Image.status == filters["status"])
    if filters.get("project_id"):
        q = q.filter(Image.project_id == filters["project_id"])
    if filters.get("project_ids"):
        ids = [p for p in filters["project_ids"] if p]
        if ids:
            q = q.filter(Image.project_id.in_(ids))
    if filters.get("research_group_id"):
        gid = str(filters["research_group_id"]).strip()
        if gid == "__none__":
            q = q.filter(
                (Image.research_group_id.is_(None)) | (Image.research_group_id == ""))
        else:
            q = q.filter(Image.research_group_id == gid)
    if filters.get("training_used") is not None:
        q = q.filter(Image.training_used == bool(filters["training_used"]))
    if filters.get("ai_review_status"):
        q = q.filter(Image.ai_review_status == filters["ai_review_status"])
    if filters.get("admin_partition"):
        q = q.filter(Image.admin_partition == filters["admin_partition"])
    if filters.get("upload_user"):
        q = q.filter(Image.upload_user == filters["upload_user"])
    if filters.get("representative_only"):
        # Representative images only (SBFSEM / Micro-CT sub-categories); fall back to slice_index=0 when there is no representative mark, to avoid blank stacks
        stack_codes = ["SBFSEM"]
        projects_with_rep = (
            db.query(Image.project_id)
            .filter(
                Image.microscope_code.in_(stack_codes),
                Image.is_stack_representative.is_(True),
                Image.project_id.isnot(None),
            )
            .distinct()
        )
        q = q.filter(or_(
            Image.is_stack_representative.is_(True),
            and_(
                Image.microscope_code.in_(stack_codes),
                Image.slice_index == 0,
                ~Image.project_id.in_(projects_with_rep),
            ),
        ))
    elif filters.get("collapse_stack_slices"):
        # Combined lists such as all images: show only one image per project for stack-type instruments, so thousands of slices do not swamp SEM/TEM
        stack_codes = ["SBFSEM"]
        projects_with_rep = (
            db.query(Image.project_id)
            .filter(
                Image.microscope_code.in_(stack_codes),
                Image.is_stack_representative.is_(True),
                Image.project_id.isnot(None),
            )
            .distinct()
        )
        q = q.filter(or_(
            ~Image.microscope_code.in_(stack_codes),
            Image.is_stack_representative.is_(True),
            and_(
                Image.microscope_code.in_(stack_codes),
                Image.slice_index == 0,
                ~Image.project_id.in_(projects_with_rep),
            ),
        ))
    if filters.get("target_code"):
        q = q.filter(Image.target_codes.like(f"%{filters['target_code']}%"))

    # Tag filter (any match)
    if filters.get("tags"):
        tag_list = [t.strip() for t in str(filters["tags"]).split(",") if t.strip()]
        if tag_list:
            q = q.filter(or_(*[Image.tags.like(f"%{t}%") for t in tag_list]))

    # Shared / teaching
    if filters.get("is_shared") is not None:
        q = q.filter(Image.is_shared == bool(filters["is_shared"]))
    if filters.get("is_teaching") is not None:
        q = q.filter(Image.is_teaching == bool(filters["is_teaching"]))
    if filters.get("teaching_exemplar") is not None:
        q = q.filter(Image.teaching_exemplar == bool(filters["teaching_exemplar"]))

    # Magnification range
    if filters.get("magnification_min") is not None:
        q = q.filter(Image.magnification >= float(filters["magnification_min"]))
    if filters.get("magnification_max") is not None:
        q = q.filter(Image.magnification <= float(filters["magnification_max"]))

    # Capture time range
    if filters.get("captured_from"):
        q = q.filter(Image.captured_at >= _parse_dt(filters["captured_from"]))
    if filters.get("captured_to"):
        q = q.filter(Image.captured_at <= _parse_dt(filters["captured_to"]))

    # Scale bar calibration status
    if filters.get("calibrated") is not None:
        sub = db.query(ImageScale.image_id).filter(
            ImageScale.pixel_size_um.isnot(None),
            ImageScale.pixel_size_um > 0,
        ).subquery()
        if bool(filters["calibrated"]):
            q = q.filter(Image.image_id.in_(sub))
        else:
            q = q.filter(~Image.image_id.in_(sub))

    # Pixel size (1 px = X μm) range
    if filters.get("pixel_size_um_min") is not None:
        sub = db.query(ImageScale.image_id).filter(
            ImageScale.pixel_size_um.isnot(None),
            ImageScale.pixel_size_um >= float(filters["pixel_size_um_min"]),
        ).subquery()
        q = q.filter(Image.image_id.in_(sub))
    if filters.get("pixel_size_um_max") is not None:
        sub = db.query(ImageScale.image_id).filter(
            ImageScale.pixel_size_um.isnot(None),
            ImageScale.pixel_size_um <= float(filters["pixel_size_um_max"]),
        ).subquery()
        q = q.filter(Image.image_id.in_(sub))

    # Scale bar reading (normalized to μm, e.g. 1/5/10 μm bars)
    if filters.get("scale_bar_um_min") is not None or filters.get("scale_bar_um_max") is not None:
        from sqlalchemy import case
        scale_um = case(
            (ImageScale.scale_bar_unit == "nm", ImageScale.scale_bar_real_length / 1000.0),
            (ImageScale.scale_bar_unit == "mm", ImageScale.scale_bar_real_length * 1000.0),
            else_=ImageScale.scale_bar_real_length,
        )
        sq = db.query(ImageScale.image_id).filter(
            ImageScale.scale_bar_real_length.isnot(None),
            ImageScale.scale_bar_real_length > 0,
        )
        if filters.get("scale_bar_um_min") is not None:
            sq = sq.filter(scale_um >= float(filters["scale_bar_um_min"]))
        if filters.get("scale_bar_um_max") is not None:
            sq = sq.filter(scale_um <= float(filters["scale_bar_um_max"]))
        q = q.filter(Image.image_id.in_(sq.subquery()))

    # QC status
    if filters.get("quality_status"):
        sub = db.query(ImageQuality.image_id).filter(
            ImageQuality.quality_status == filters["quality_status"]
        ).subquery()
        q = q.filter(Image.image_id.in_(sub))

    # Whether analyzed
    if filters.get("has_analysis") is not None:
        sub = db.query(AnalysisResult.image_id).distinct().subquery()
        if bool(filters["has_analysis"]):
            q = q.filter(Image.image_id.in_(sub))
        else:
            q = q.filter(~Image.image_id.in_(sub))

    # Whether EDS spectra exist
    if filters.get("has_eds") is not None:
        if bool(filters["has_eds"]):
            q = q.filter(_eds_exists())
        else:
            q = q.filter(~_eds_exists())

    # Whether structure annotations exist (annotation objects / SBFSEM masks, consistent with the list badge; pure AI analysis excluded)
    if filters.get("has_structure_labels") is not None:
        if bool(filters["has_structure_labels"]):
            q = q.filter(_structure_labels_exist())
        else:
            q = q.filter(~_structure_labels_exist())

    # Whether added to an annotation task
    if filters.get("has_annotation") is not None:
        # annotation_task.image_ids_json is a JSON array; use JSON_CONTAINS
        if bool(filters["has_annotation"]):
            q = q.filter(exists().where(
                func.json_contains(AnnotationTask.image_ids_json,
                                   func.json_quote(Image.image_id))
            ))
        else:
            q = q.filter(~exists().where(
                func.json_contains(AnnotationTask.image_ids_json,
                                   func.json_quote(Image.image_id))
            ))

    # Full-text search (FULLTEXT preferred; ngram index built)
    if filters.get("fulltext"):
        keyword = str(filters["fulltext"]).strip()
        if keyword:
            q = q.filter(
                text("MATCH(image_name, remark, species, tissue) "
                     "AGAINST (:kw IN NATURAL LANGUAGE MODE)")
                .bindparams(kw=keyword)
            )

    # Compatible with the legacy fuzzy keyword match
    if filters.get("keyword"):
        kw = f"%{filters['keyword']}%"
        q = q.filter(or_(Image.image_name.like(kw), Image.remark.like(kw),
                         Image.species.like(kw), Image.tags.like(kw)))

    total = q.count()
    items = (q.order_by(Image.id.desc())
              .offset((page - 1) * page_size)
              .limit(page_size)
              .all())
    gids = {i.research_group_id for i in items if i.research_group_id}
    gmap = research_group_service.group_name_map(db, gids)
    pids = {i.project_id for i in items if i.project_id}
    pmap = research_group_service.project_name_map(db, pids)
    _sync_list_status_from_annotation(db, items)
    image_ids = [i.image_id for i in items]
    _ensure_sbfsem_stack_scales_synced(db, items)
    label_map = _batch_has_structure_labels(db, image_ids)
    eds_map = _batch_has_eds(db, image_ids)
    scale_map = _batch_scale_summary(db, image_ids)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            _to_card(
                db,
                item,
                gmap,
                label_map.get(item.image_id, False),
                scale_map.get(item.image_id),
                has_eds=eds_map.get(item.image_id, False),
                project_map=pmap,
            )
            for item in items
        ],
    }


def _to_card(db: Session,
             item: Image,
             group_map: Optional[Dict[str, str]] = None,
             has_structure_labels: bool = False,
             scale: Optional[Dict[str, Any]] = None,
             has_eds: bool = False,
             project_map: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Image card rendering data

    Args:
        db: database session (resolves the microscope display name)
        item: Image ORM object
        group_map: research group ID -> name
        has_structure_labels: whether structure annotations exist (badge)
        has_eds: whether EDS spectra exist (badge)
        project_map: project ID -> project name

    Returns:
        fields needed by the front-end card
    """
    thumb_url = _thumbnail_media_url(item)
    if not thumb_url:
        display_url, _src = resolve_display_media(item)
        thumb_url = display_url
    return {
        "image_id": item.image_id,
        "image_name": item.image_name,
        "thumbnail_url": thumb_url,
        "microscope_code": item.microscope_code,
        **_resolve_microscope_display(db, item.microscope_code),
        "sample_type_code": item.sample_type_code,
        "species": item.species,
        "tissue": item.tissue,
        "target_codes": item.target_codes,
        "tags": item.tags,
        "status": _display_status(item.status),
        "project_id": item.project_id,
        "project_name": (project_map or {}).get(item.project_id) if item.project_id else None,
        "research_group_id": item.research_group_id,
        "research_group_name": (group_map or {}).get(item.research_group_id) if item.research_group_id else "None",
        "admin_partition": item.admin_partition,
        "upload_user": item.upload_user,
        "upload_time": item.upload_time.isoformat() if item.upload_time else None,
        "magnification": item.magnification,
        "has_structure_labels": bool(has_structure_labels),
        "has_eds": bool(has_eds),
        "teaching_exemplar": bool(getattr(item, "teaching_exemplar", False)),
        "teaching_exemplar_by": getattr(item, "teaching_exemplar_by", None),
        "teaching_exemplar_at": (
            item.teaching_exemplar_at.isoformat()
            if getattr(item, "teaching_exemplar_at", None) else None
        ),
        "is_scale_calibrated": bool((scale or {}).get("is_scale_calibrated")),
        "pixel_size_um": (scale or {}).get("pixel_size_um"),
        "scale_bar_real_length": (scale or {}).get("scale_bar_real_length"),
        "scale_bar_unit": (scale or {}).get("scale_bar_unit"),
        "calibration_method": (scale or {}).get("calibration_method"),
        "slice_index": getattr(item, "slice_index", None),
        "slice_total": getattr(item, "slice_total", None),
        "is_stack_representative": bool(getattr(item, "is_stack_representative", False)),
    }
