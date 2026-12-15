from models.mysql.analysis import AnalysisResult, DetectedObject, AnalysisTask
from models.mysql.annotation import AnnotationTask, ImageClassLabel
from typing import Any, Dict, List, Optional, Tuple
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_UNAUTHORIZED
from models.mysql.dict_data import DictMicroscope, DictSampleType, DictTargetType
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from sqlalchemy.orm import Session
from utils.image_io import absolute_media_path, make_thumbnail, normalize_raster_to_png, to_media_url
from datetime import datetime
import json
import os
from services.annotation_service import (
    CLASSIFICATION_ANNOTATION_TYPE,
    _build_sample_type_parent_map,
    _resolve_sample_group,
)

from services.img_svc_common import (
    _METADATA_CLASSIFICATION_DIMS,
    _dict_name_lookup,
    _is_sbfsem_image,
    _resolve_microscope_display,
    logger,
)
from services.img_svc_media import resolve_display_media



# Image database "structure recognition" tab: only the overlay preview + class legend are returned
# Note: no mask / polygon / json paths are returned, so annotations cannot be downloaded and reused
# SBFSEM: contour objects are extracted from masks, supporting click-to-highlight of a class (same as EM)


def _load_sbfsem_mask_array(mask_rel_path: str):
    """
    Read the grayscale array of an SBFSEM slice mask.

    Args:
        mask_rel_path (str): mask relative path

    Returns:
        numpy.ndarray | None: mask array
    """
    import numpy as np
    from PIL import Image

    abs_path = absolute_media_path(mask_rel_path)
    if not os.path.isfile(abs_path):
        return None
    try:
        with Image.open(abs_path) as image:
            return np.asarray(image.convert("L"))
    except Exception as exc:
        logger.warning("Failed to read SBFSEM mask %s: %s", mask_rel_path, exc)
        return None


def _build_sbfsem_annotation_objects(
    mask_array,
    label_ids: List[int],
    display_width: int,
    display_height: int,
    *,
    max_objects_per_label: int = 30,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Extract connected-component contours per label from an SBFSEM mask, for the structure recognition tab SVG overlay and click filtering.

    Args:
        mask_array: mask array (pixel values are label IDs)
        label_ids (list[int]): label ID list in the stack
        display_width (int): display image width (consistent with base_image_url)
        display_height (int): display image height
        max_objects_per_label (int): maximum number of connected components returned per label

    Returns:
        tuple[list, dict]: objects list and the count per label
    """
    import cv2
    import numpy as np
    from core.lm.geometry import mask_to_polygon

    if mask_array is None or not np.any(mask_array):
        return [], {}

    mask_h, mask_w = mask_array.shape[:2]
    disp_w = max(int(display_width or 0), mask_w)
    disp_h = max(int(display_height or 0), mask_h)
    scale_x = disp_w / mask_w if mask_w else 1.0
    scale_y = disp_h / mask_h if mask_h else 1.0

    objects: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}

    for label_id in label_ids:
        code = str(int(label_id))
        binary = (mask_array == int(label_id)).astype(np.uint8)
        if not np.any(binary):
            continue
        num_labels, labels_im = cv2.connectedComponents(binary)
        label_object_count = 0
        for comp_id in range(1, num_labels):
            if label_object_count >= max_objects_per_label:
                break
            comp_mask = (labels_im == comp_id).astype(np.uint8)
            if cv2.countNonZero(comp_mask) < 4:
                continue
            polygon = mask_to_polygon(comp_mask, max_points=64)
            if not polygon:
                continue
            scaled_poly = [
                [int(round(x * scale_x)), int(round(y * scale_y))]
                for x, y in polygon
            ]
            ys, xs = np.where(comp_mask)
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            bbox = [
                int(round(x0 * scale_x)),
                int(round(y0 * scale_y)),
                int(round((x1 - x0 + 1) * scale_x)),
                int(round((y1 - y0 + 1) * scale_y)),
            ]
            label_object_count += 1
            objects.append({
                "id": f"sbfsem-{label_id}-{comp_id}",
                "class_code": code,
                "polygon": scaled_poly,
                "bbox": bbox,
            })
        if label_object_count:
            counts[code] = label_object_count

    return objects, counts


def _get_sbfsem_image_annotations(db: Session, item: Image) -> Dict[str, Any]:
    """SBFSEM slice structure annotation summary: reuses the stack segmentation masks and labels; the front end uses the unified annotations API"""
    from models.mysql.sbfsem import SbfsemLabel, SbfsemSliceMask

    image_id = item.image_id
    stack_id = (item.project_id or "").strip()
    slice_index = int(item.slice_index) if item.slice_index is not None else 0

    mask_row = (
        db.query(SbfsemSliceMask)
        .filter(SbfsemSliceMask.image_id == image_id)
        .first()
    )
    has_mask = bool(
        mask_row
        and mask_row.mask_path
        and os.path.isfile(absolute_media_path(mask_row.mask_path))
    )

    label_rows = []
    if stack_id:
        label_rows = (
            db.query(SbfsemLabel)
            .filter(SbfsemLabel.stack_id == stack_id)
            .order_by(SbfsemLabel.sort_order, SbfsemLabel.label_id)
            .all()
        )

    seg_meta: Dict[str, Any] = {}
    if stack_id:
        from core.sbfsem import paths as sbfsem_paths
        meta_path = os.path.join(sbfsem_paths.segmentation_dir(stack_id), "meta.json")
        if os.path.isfile(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as handle:
                    seg_meta = json.load(handle)
            except (OSError, json.JSONDecodeError):
                seg_meta = {}

    classes: List[Dict[str, Any]] = []
    if label_rows:
        for lb in label_rows:
            classes.append({
                "code": str(lb.label_id),
                "label_zh": lb.name or str(lb.label_id),
                "label_en": None,
                "color": (lb.color if lb.color else "#64748b"),
                "display_mode": (lb.display_mode or "both"),
                "description": None,
                "count": 0,
                "avg_confidence": None,
            })
    else:
        from core.sbfsem.segmentation_util import _normalize_label_display_mode
        for label_def in seg_meta.get("labels") or []:
            label_id = label_def.get("id")
            if label_id is None:
                continue
            classes.append({
                "code": str(label_id),
                "label_zh": label_def.get("name") or str(label_id),
                "label_en": None,
                "color": label_def.get("color") or "#64748b",
                "display_mode": _normalize_label_display_mode(
                    label_def.get("displayMode") or label_def.get("display_mode"),
                    "contour",
                ),
                "description": None,
                "count": 0,
                "avg_confidence": None,
            })

    versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()
    display_url, _ = resolve_display_media(item, versions)
    display_w = int(item.width or 0)
    display_h = int(item.height or 0)

    objects: List[Dict[str, Any]] = []
    label_counts: Dict[str, int] = {}
    if has_mask and mask_row and mask_row.mask_path:
        if not display_w or not display_h:
            display_w = display_w or int(seg_meta.get("imageWidth") or 0)
            display_h = display_h or int(seg_meta.get("imageHeight") or 0)
        mask_array = _load_sbfsem_mask_array(mask_row.mask_path)
        label_ids = [int(lb.label_id) for lb in label_rows]
        if not label_ids:
            label_ids = [
                int(label_def.get("id"))
                for label_def in (seg_meta.get("labels") or [])
                if label_def.get("id") is not None
            ]
        if not label_ids and mask_array is not None:
            import numpy as np
            label_ids = sorted({
                int(value)
                for value in np.unique(mask_array)
                if int(value) > 0
            })
        objects, label_counts = _build_sbfsem_annotation_objects(
            mask_array,
            label_ids,
            display_w,
            display_h,
        )

    for row in classes:
        row["count"] = int(label_counts.get(row["code"], 0))

    coverage = float(mask_row.coverage_percent) if (mask_row and mask_row.coverage_percent) else None
    updated_at = mask_row.updated_at.isoformat() if (mask_row and mask_row.updated_at) else None
    total_objects = len(objects)

    return {
        "image_id": image_id,
        "has_annotation": bool(has_mask or classes),
        "overlay_url": None,
        "base_image_url": display_url or (
            to_media_url(item.file_path) if item.file_path else None
        ),
        "image_width": display_w or item.width,
        "image_height": display_h or item.height,
        "source": "sbfsem",
        "total_objects": total_objects,
        "raw_object_count": total_objects,
        "dedupe_merged_count": 0,
        "classes": classes,
        "objects": objects,
        "sbfsem_overlay": {
            "stack_id": stack_id,
            "slice_index": slice_index,
            "coverage_percent": coverage,
        } if has_mask and stack_id else None,
        "generated_at": updated_at,
        "disclaimer": "This view is for structure outreach display only; recognition results are for reference and cannot be downloaded.",
    }


def _resolve_annotation_display_colors(
    db: Session,
    objects: List[Any],
    codes: List[str],
) -> Dict[str, str]:
    """
    Structure recognition class colors: same source as the annotation editor.
    Priority: task class_colors_json override > global dictionary color > stable fallback color by code.
    Never use gray for everything when there is no dictionary color (otherwise custom classes blur into one patch in the tab).
    """
    from utils.annotation_class_color import (
        fallback_color_for_code,
        load_dict_target_colors,
        normalize_hex_color,
        resolve_task_class_colors,
    )
    from utils.class_name_util import sanitize_class_code

    resolved: Dict[str, str] = {}
    task_ids: List[str] = []
    seen_tid = set()
    for obj in objects or []:
        tid = str(getattr(obj, "task_id", None) or "").strip()
        if tid and tid not in seen_tid:
            seen_tid.add(tid)
            task_ids.append(tid)

    if task_ids:
        tasks = (
            db.query(AnnotationTask)
            .filter(AnnotationTask.task_id.in_(task_ids))
            .all()
        )
        # Older tasks are written first, newer tasks overwrite
        tasks_sorted = sorted(
            tasks,
            key=lambda t: getattr(t, "created_at", None) or datetime.min,
        )
        for task in tasks_sorted:
            bundle = resolve_task_class_colors(db, task, extra_codes=codes)
            for code, color in (bundle.get("resolved") or {}).items():
                if code and color:
                    resolved[str(code)] = normalize_hex_color(color)

    dict_defaults = load_dict_target_colors(db, codes)
    out: Dict[str, str] = {}
    for raw in codes:
        code = str(raw or "").strip()
        if not code:
            continue
        sanitized = sanitize_class_code(code) or code
        if code in resolved:
            out[code] = resolved[code]
        elif sanitized in resolved:
            out[code] = resolved[sanitized]
        elif code in dict_defaults:
            out[code] = dict_defaults[code]
        elif sanitized in dict_defaults:
            out[code] = dict_defaults[sanitized]
        else:
            out[code] = fallback_color_for_code(code)
    return out


def get_image_annotations(db: Session, image_id: str) -> Dict[str, Any]:
    """Read the structure recognition summary of the latest AI analysis of this image (for front-end visualization only)

    Design notes:
        - Only the overlay preview image URL is returned (the front end disables right-click/download, so ordinary users cannot download it)
        - Polygon contours are returned for front-end SVG drawing (consistent with interactive annotation); falls back to bbox when there is no polygon
        - Only class name / color / count / mean confidence are returned, no mask paths
        - Objects with included=False or rejected in review are not counted

    Args:
        db: Session
        image_id: image ID

    Returns:
        {
            has_annotation: bool,
            overlay_url: str | None,
            source: 'ai' | 'mixed',
            total_objects: int,
            classes: [
                {code, label_zh, label_en, count, color, description, avg_confidence}
            ],
            generated_at: ISO time,
            disclaimer: str,
        }
    """
    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)

    if _is_sbfsem_image(item):
        return _get_sbfsem_image_annotations(db, item)

    # Take the latest analysis_result (descending by id, first row), used for the overlay and timestamp
    latest = (
        db.query(AnalysisResult)
        .filter(AnalysisResult.image_id == image_id)
        .order_by(AnalysisResult.id.desc())
        .first()
    )

    # Count all "valid" objects of the current image (not restricted to a task, to allow cross-task summaries)
    objects = (
        db.query(DetectedObject)
        .filter(
            DetectedObject.image_id == image_id,
            DetectedObject.included.is_(True),
            DetectedObject.review_status != "rejected",
            DetectedObject.class_name.isnot(None),
        )
        .all()
    )
    from utils.object_dedupe import dedupe_summary_stats
    raw_count = len(objects)
    objects, merged_count = dedupe_summary_stats(objects)

    bucket: Dict[str, Dict[str, Any]] = {}
    sources: set = set()
    shapes: List[Dict[str, Any]] = []
    from services.coco_io import _polygon_bbox

    def _normalize_polygon(raw: Any) -> Optional[List[List[float]]]:
        if not isinstance(raw, list) or len(raw) < 3:
            return None
        pts: List[List[float]] = []
        for p in raw:
            if isinstance(p, (list, tuple)) and len(p) >= 2:
                pts.append([float(p[0]), float(p[1])])
        return pts if len(pts) >= 3 else None

    for obj in objects:
        code = (obj.class_name or "").strip()
        if not code:
            continue
        sources.add(obj.source or "ai")
        b = bucket.setdefault(code, {"count": 0, "conf_sum": 0.0, "conf_n": 0})
        b["count"] += 1
        if obj.confidence is not None:
            b["conf_sum"] += float(obj.confidence)
            b["conf_n"] += 1
        polygon = _normalize_polygon(obj.polygon)
        img_w = int(item.width) if item.width else 0
        img_h = int(item.height) if item.height else 0
        if polygon and img_w > 0 and img_h > 0:
            xs = [p[0] for p in polygon]
            ys = [p[1] for p in polygon]
            if max(xs) <= 1.05 and max(ys) <= 1.05 and min(xs) >= -0.05 and min(ys) >= -0.05:
                polygon = [[p[0] * img_w, p[1] * img_h] for p in polygon]
        bbox = obj.bbox if isinstance(obj.bbox, list) and len(obj.bbox) >= 4 else None
        if not bbox and polygon:
            bbox = _polygon_bbox(polygon)
        elif bbox and img_w > 0 and img_h > 0:
            bx = [float(bbox[i]) for i in range(4)]
            if max(bx[0], bx[1], bx[2], bx[3]) <= 1.05:
                bbox = [bx[0] * img_w, bx[1] * img_h, bx[2] * img_w, bx[3] * img_h]
        if not polygon and not bbox:
            continue
        entry: Dict[str, Any] = {
            "id": obj.object_id,
            "class_code": code,
        }
        if polygon:
            entry["polygon"] = polygon
        if bbox and float(bbox[2]) > 0 and float(bbox[3]) > 0:
            entry["bbox"] = [float(bbox[0]), float(bbox[1]),
                             float(bbox[2]), float(bbox[3])]
        shapes.append(entry)

    # Join the dictionary to get the display name, color and description; color has the same source as the annotation editor (task override > dictionary > stable fallback)
    codes = list(bucket.keys())
    dict_map: Dict[str, DictTargetType] = {}
    if codes:
        for row in db.query(DictTargetType).filter(DictTargetType.code.in_(codes)).all():
            dict_map[row.code] = row

    color_map = _resolve_annotation_display_colors(db, objects, codes)

    classes: List[Dict[str, Any]] = []
    for code, b in sorted(bucket.items(), key=lambda kv: kv[1]["count"], reverse=True):
        dict_row = dict_map.get(code)
        avg_conf = (b["conf_sum"] / b["conf_n"]) if b["conf_n"] > 0 else None
        classes.append({
            "code": code,
            "label_zh": (dict_row.name_zh if dict_row else None) or code,
            "label_en": dict_row.name_en if dict_row else None,
            "color": color_map.get(code) or "#64748B",
            "description": dict_row.description if dict_row else None,
            "count": b["count"],
            "avg_confidence": round(avg_conf, 4) if avg_conf is not None else None,
        })

    overlay_url = (
        to_media_url(latest.overlay_path)
        if latest and latest.overlay_path else None
    )
    versions = db.query(ImageVersion).filter(ImageVersion.image_id == image_id).all()
    display_url, _ = resolve_display_media(item, versions)

    return {
        "image_id": image_id,
        "has_annotation": bool(classes),
        "overlay_url": overlay_url,
        # Base image displayable by the browser (TIF/BMP use the normalized PNG so <img> can load it)
        "base_image_url": display_url or (
            to_media_url(item.file_path) if item.file_path else None
        ),
        "image_width": item.width,
        "image_height": item.height,
        "source": "mixed" if len(sources) > 1 else (next(iter(sources)) if sources else "ai"),
        "total_objects": sum(b["count"] for b in bucket.values()),
        "raw_object_count": raw_count,
        "dedupe_merged_count": merged_count,
        "classes": classes,
        "objects": shapes,
        "generated_at": latest.created_at.isoformat() if (latest and latest.created_at) else None,
        # Hint text: shown by the front end, reminding that this view is for outreach only
        "disclaimer": "This view is for structure outreach display only; recognition results are for reference and cannot be downloaded.",
    }


def get_image_classification_summary(db: Session, image_id: str) -> Dict[str, Any]:
    """Summarize the whole-image classification info of a single image (metadata dimensions + classification annotation tasks)

    Args:
        db: Session
        image_id: image ID

    Returns:
        metadata_dimensions: current value of each metadata dimension (usable as training set label_source)
        task_labels: class label of this image in each classification annotation task
    """
    item = db.query(Image).filter(Image.image_id == image_id).first()
    if not item:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image does not exist", http_status=404)

    parent_map = _build_sample_type_parent_map(db)
    metadata_dimensions: List[Dict[str, Any]] = []

    for field_key, label_source in _METADATA_CLASSIFICATION_DIMS:
        if field_key == "sample_group":
            raw_value = _resolve_sample_group(item.sample_type_code, parent_map)
        else:
            raw_value = (getattr(item, field_key, None) or "").strip() or None

        display_name = raw_value
        if field_key == "microscope_code" and raw_value:
            display_name = _resolve_microscope_display(db, raw_value).get("microscope_name") or raw_value
        elif field_key == "sample_type_code" and raw_value:
            display_name = _dict_name_lookup(db, DictSampleType, raw_value) or raw_value
        elif field_key == "sample_group" and raw_value:
            display_name = _dict_name_lookup(db, DictSampleType, raw_value) or raw_value

        is_derived = field_key == "sample_group"
        if is_derived:
            missing = not bool((item.sample_type_code or "").strip())
        else:
            missing = not bool(raw_value)

        metadata_dimensions.append({
            "key": field_key,
            "label_source": label_source,
            "value": raw_value,
            "display_name": display_name,
            "source": "metadata_derived" if is_derived else "metadata",
            "editable": not is_derived,
            "derived_from": "sample_type_code" if is_derived else None,
            "missing": missing,
        })

    rows = (
        db.query(ImageClassLabel, AnnotationTask)
        .join(AnnotationTask, AnnotationTask.task_id == ImageClassLabel.task_id)
        .filter(
            ImageClassLabel.image_id == image_id,
            AnnotationTask.annotation_type == CLASSIFICATION_ANNOTATION_TYPE,
        )
        .order_by(ImageClassLabel.updated_at.desc())
        .all()
    )

    task_labels: List[Dict[str, Any]] = []
    for label_row, task in rows:
        task_labels.append({
            "task_id": task.task_id,
            "task_name": task.task_name,
            "task_status": task.status,
            "target_codes": task.target_codes,
            "class_name": label_row.class_name,
            "updated_at": (
                label_row.updated_at.isoformat()
                if label_row.updated_at else None
            ),
            "updated_by": label_row.updated_by,
            "source": "annotation_task",
            "missing": False,
        })

    has_metadata = any(not d["missing"] for d in metadata_dimensions)
    return {
        "image_id": image_id,
        "metadata_dimensions": metadata_dimensions,
        "task_labels": task_labels,
        "has_any_classification": has_metadata or bool(task_labels),
    }
