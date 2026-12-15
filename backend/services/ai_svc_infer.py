from utils.class_name_util import AI_TARGET_ALL_CODE, normalize_class_name, resolve_detect_mode, sanitize_class_code, is_all_target_code
from models.mysql.analysis import AnalysisResult, AnalysisTask, DetectedObject, ModelVersion
from typing import Any, Callable, Dict, List, Optional
from utils.errors import BizError, ERR_IMAGE_NOT_FOUND, ERR_MODEL_NOT_FOUND, ERR_SCALE_MISSING, ERR_TASK_FAILED, ERR_UNAUTHORIZED
from models.mysql.image import Image, ImageScale
from sqlalchemy.orm import Session
from utils.database.mysql_db import SessionLocal
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url
from utils.scale_util import pixel_area_to_um2, pixel_to_um, scale_info_from_row
import config
from datetime import datetime
from services.image_service import get_inference_image_abs
from sqlalchemy import or_
import os
from utils.database.redis_db import publish_progress
from ai_workers.infer import run_single
import uuid

from services.ai_svc_common import (  # noqa: F401
    _groups_have_members,
    logger,
    model_usable_for_inference,
)
from services.ai_svc_groups import save_task_group_set


def _run_via_xal(image_abs: str,
                 model: ModelVersion,
                 conf: float,
                 overlay_out: str,
                 mask_out: str,
                 result_json_out: str,
                 detect_mode: str = "all",
                 target_code: Optional[str] = None) -> Dict[str, Any]:
    """Whole-image inference through the model service; output has the same structure as run_single"""
    import json

    from ai_workers.adapters.base import ObjectDict
    from ai_workers.postprocess import enrich_object, overlay_objects, save_mask
    from ai_workers.postprocess.morphology import polygon_bbox
    from services import xal_server_client
    from utils.class_name_util import filter_segmentation_objects
    from utils.image_io import imread_bgr

    xal_id = (model.xal_server_model_id or "").strip()
    if not xal_id:
        raise BizError(ERR_MODEL_NOT_FOUND, "Model is not bound to an XAL model_id")
    pred = xal_server_client.predict_image(
        image_abs,
        xal_id,
        {
            "conf_threshold": float(conf),
            "iou_threshold": 0.7,
        },
    )
    if not pred.get("ok"):
        raise BizError(
            ERR_TASK_FAILED,
            f"XAL inference failed: {pred.get('message') or pred.get('status_code')}",
        )
    shapes = xal_server_client.normalize_predict_shapes(pred.get("shapes") or [])
    objects: List[ObjectDict] = []
    for shape in shapes:
        poly = shape.get("points") or []
        if len(poly) < 3:
            continue
        score = shape.get("score")
        holes = [
            [[float(p[0]), float(p[1])] for p in hole]
            for hole in (shape.get("holes") or []) if hole and len(hole) >= 3
        ]
        outer = [[float(p[0]), float(p[1])] for p in poly]
        objects.append(ObjectDict(
            class_name=str(shape.get("label") or "unknown"),
            confidence=float(score) if score is not None else float(conf),
            bbox=polygon_bbox(outer),
            polygon=outer,
            holes=holes,
        ))
    objects = filter_segmentation_objects(objects, target_code, detect_mode)
    img = imread_bgr(image_abs)
    if img is None:
        return {"object_count": 0, "avg_confidence": 0.0, "objects": []}
    enriched: List[Dict[str, Any]] = [enrich_object(obj) for obj in objects]
    overlay_objects(image_abs, objects, overlay_out)
    save_mask(img.shape, objects, mask_out)
    os.makedirs(os.path.dirname(result_json_out), exist_ok=True)
    with open(result_json_out, "w", encoding="utf-8") as fp:
        json.dump(enriched, fp, ensure_ascii=False)
    avg_conf = (
        sum(o["confidence"] for o in enriched) / len(enriched)
    ) if enriched else 0.0
    return {
        "object_count": len(enriched),
        "avg_confidence": round(avg_conf, 4),
        "objects": enriched,
        "adapter": {
            "engine": "xal_server",
            "xal_model_id": xal_id,
            "description": str(pred.get("description") or ""),
        },
    }


def run_model_on_image(db: Session, model: ModelVersion, image_id: str, *,
                       conf: float,
                       detect_mode: str,
                       target_code: Optional[str],
                       overlay_out: str,
                       mask_out: str,
                       result_json_out: str) -> Dict[str, Any]:
    """Single-image inference (shared by AI analysis and model evaluation): gets the image for inference; XAL-bound models use XAL, otherwise the local adapter

    Args:
        db: Session
        model: ModelVersion
        image_id: image ID
        conf: confidence threshold
        detect_mode: detection mode
        target_code: target class
        overlay_out / mask_out / result_json_out: absolute output paths

    Returns:
        {object_count, avg_confidence, objects, ...}; coordinates are original-image pixels
    """
    scale_row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    image_abs = get_inference_image_abs(db, image_id)
    # QuantEM needs nm/px; ImageScale.pixel_size_um * 1000
    pixel_size_nm = None
    if scale_row and scale_row.pixel_size_um and float(scale_row.pixel_size_um) > 0:
        pixel_size_nm = float(scale_row.pixel_size_um) * 1000.0
    if (model.xal_server_model_id or "").strip():
        return _run_via_xal(
            image_abs,
            model,
            conf=conf,
            overlay_out=overlay_out,
            mask_out=mask_out,
            result_json_out=result_json_out,
            detect_mode=detect_mode,
            target_code=target_code,
        )
    return run_single(
        image_abs_path=image_abs,
        model_type=model.model_type or "",
        weights_path=model.file_path or "",
        conf=conf,
        overlay_out=overlay_out,
        mask_out=mask_out,
        result_json_out=result_json_out,
        detect_mode=detect_mode,
        target_code=target_code,
        pixel_size_nm=pixel_size_nm,
    )


def _infer_one(db: Session, task: AnalysisTask, model: ModelVersion, image_id: str) -> None:
    """Run inference on a single image and store the results

    Args:
        db: Session
        task: AnalysisTask
        model: ModelVersion
        image_id: image ID
    """
    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, f"Image not found {image_id}")

    scale_row = db.query(ImageScale).filter(ImageScale.image_id == image_id).first()
    scale_info = scale_info_from_row(scale_row)

    overlay_rel = os.path.join("overlays", task.task_id, f"{image_id}.jpg")
    mask_rel = os.path.join("masks", task.task_id, f"{image_id}.png")
    result_json_rel = os.path.join("overlays", task.task_id, f"{image_id}.json")
    overlay_abs = absolute_media_path(overlay_rel)
    mask_abs = absolute_media_path(mask_rel)
    result_json_abs = absolute_media_path(result_json_rel)

    conf = float((task.params_json or {}).get("conf", config.AI_DEFAULT_CONF_THRESHOLD))
    detect_mode = resolve_detect_mode(task.params_json, task.target_code)
    out = run_model_on_image(
        db, model, image_id,
        conf=conf,
        detect_mode=detect_mode,
        target_code=task.target_code,
        overlay_out=overlay_abs,
        mask_out=mask_abs,
        result_json_out=result_json_abs,
    )

    # Inference parameters returned by the model service (e.g. cell wall imgsz_list=640,1280,2560) are written to the task parameters
    xal_desc = ((out.get("adapter") or {}).get("description") or "").strip()
    if xal_desc and (task.params_json or {}).get("xal_description") != xal_desc:
        task.params_json = {**(task.params_json or {}), "xal_description": xal_desc}

    from services.dict_target_service import ensure_target_types
    ensure_target_types(db, [obj.get("class_name") for obj in out.get("objects") or []],
                        user_id=task.user_id)

    sync_media_to_minio(overlay_rel)
    sync_media_to_minio(mask_rel)
    sync_media_to_minio(result_json_rel)

    result_id = f"AR-{uuid.uuid4().hex[:10]}"
    db.add(AnalysisResult(
        result_id=result_id,
        task_id=task.task_id,
        image_id=image_id,
        model_id=model.model_id,
        overlay_path=overlay_rel,
        mask_path=mask_rel,
        result_json_path=result_json_rel,
        object_count=out["object_count"],
        avg_confidence=out["avg_confidence"],
        quality_flag=(
            "missing_scale" if not scale_info.is_calibrated
            else ("ok" if out["object_count"] else "no_object")
        ),
    ))

    # Store detected_object rows
    for obj in out["objects"]:
        area_real = pixel_area_to_um2(obj.get("area_pixel", 0.0), scale_info)
        perim_real = pixel_to_um(obj.get("perimeter_pixel", 0.0), scale_info)
        major_real = pixel_to_um(obj.get("major_axis_pixel", 0.0), scale_info)
        minor_real = pixel_to_um(obj.get("minor_axis_pixel", 0.0), scale_info)
        eq_diam_real = pixel_to_um(obj.get("equivalent_diameter_pixel", 0.0), scale_info)
        db.add(DetectedObject(
            object_id=f"OBJ-{uuid.uuid4().hex[:12]}",
            result_id=result_id,
            task_id=task.task_id,
            image_id=image_id,
            class_name=normalize_class_name(obj.get("class_name")) or model.target_code,
            confidence=obj.get("confidence"),
            bbox=obj.get("bbox"),
            polygon=obj.get("polygon"),
            holes=obj.get("holes"),
            area_pixel=obj.get("area_pixel"),
            area_real_um2=area_real,
            perimeter_pixel=obj.get("perimeter_pixel"),
            perimeter_real_um=perim_real,
            major_axis_pixel=obj.get("major_axis_pixel"),
            major_axis_real_um=major_real,
            minor_axis_pixel=obj.get("minor_axis_pixel"),
            minor_axis_real_um=minor_real,
            equivalent_diameter_um=eq_diam_real,
            equivalent_diameter_pixel=obj.get("equivalent_diameter_pixel"),
            roundness=obj.get("roundness"),
            aspect_ratio=obj.get("aspect_ratio"),
            circularity=obj.get("circularity"),
            orientation_deg=obj.get("orientation_deg"),
            source="ai",
            origin_model_id=model.model_id,
            origin_task_id=task.task_id,
        ))

    # Do not rewrite the image workflow status or ai_review_status from AI analysis results
    db.commit()


def execute_analysis_task(task_id: str,
                          progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """Actually execute the analysis task (called inside a Celery worker)

    Args:
        task_id: task ID
        progress_cb: Celery progress callback

    Returns:
        {success_count, failed_count}
    """
    db = SessionLocal()
    try:
        task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
        if not task:
            raise BizError(ERR_TASK_FAILED, "Task not found")
        model = db.query(ModelVersion).filter(ModelVersion.model_id == task.model_id).first()
        if not model:
            raise BizError(ERR_MODEL_NOT_FOUND, "Model not found")

        task.status = "running"
        task.started_time = datetime.now()
        db.commit()

        success = 0
        failed = 0
        image_ids: List[str] = list(task.image_ids_json or [])
        total = len(image_ids)
        for idx, image_id in enumerate(image_ids):
            try:
                _infer_one(db, task, model, image_id)
                success += 1
            except Exception as exc:
                logger.exception("Inference failed %s/%s", task_id, image_id)
                failed += 1
            task.finished_count = success
            task.failed_count = failed
            db.commit()
            payload = {"progress": int(100 * (idx + 1) / max(total, 1)),
                       "image_id": image_id, "task_id": task_id}
            publish_progress(f"task:{task_id}", payload)
            if progress_cb:
                progress_cb(state="PROGRESS", meta=payload)

        if total > 0 and failed == total:
            task.status = "failed"
        else:
            task.status = "completed"
        from services import research_group_service
        for image_id in image_ids:
            research_group_service.refresh_ai_review_status(db, image_id)
        task.finished_time = datetime.now()
        db.commit()
        return {"success_count": success, "failed_count": failed}
    finally:
        db.close()


def create_analysis_task(db: Session, *,
                         task_name: str,
                         image_ids: List[str],
                         model_id: str,
                         target_code: Optional[str],
                         user_id: str,
                         project_id: Optional[str] = None,
                         params: Optional[Dict[str, Any]] = None,
                         groups: Optional[List[Dict[str, Any]]] = None,
                         group_set_name: Optional[str] = None,
                         group_set_id: Optional[str] = None,
                         user: Optional[dict] = None,
                         lang: str = "zh") -> str:
    """Create an AI analysis task and submit it to Celery (lang: language of the default group name and errors, zh / en)

    Args:
        db: Session
        task_name: task name
        image_ids: list of image IDs
        model_id: model version ID
        target_code: target code; may be __all__ in all-target mode
        user_id: user ID
        project_id: project ID
        params: inference parameters (including detect_mode: all|single)
        groups: optional experiment groups [{ group_name, image_ids }]
        group_set_name: optional group set name
        group_set_id: optional existing group set ID (shared with the image library)

    Returns:
        task_id
    """
    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise BizError(ERR_MODEL_NOT_FOUND, "Model not found")
    if user is not None and not model_usable_for_inference(db, user, model):
        raise BizError(ERR_UNAUTHORIZED, "No permission to use this model, or the model is not published", http_status=403)
    if not (model.xal_server_model_id or "").strip():
        from ai_workers.adapters import segmentation_infer_type
        try:
            segmentation_infer_type(model.model_type)
        except ValueError as exc:
            raise BizError(ERR_MODEL_NOT_FOUND, str(exc), http_status=400)

    from core.training.nnunetv2_catalog import is_nnunet_task
    from utils.model_path_util import resolve_nnunet_bundle, resolve_model_weights
    if is_nnunet_task(model.model_type):
        if not resolve_nnunet_bundle(model.file_path):
            raise BizError(
                ERR_MODEL_NOT_FOUND,
                "nnUNet model bundle not found; check that training finished and the model files are intact",
                http_status=400,
            )
    elif model.file_path and not resolve_model_weights(model.file_path):
        logger.warning("Model weights path may be unavailable model_id=%s path=%s", model_id, model.file_path)

    # The scale is not required at recognition; calibrate before statistics/summary to get physical areas

    merged_params = dict(params or {})
    detect_mode = resolve_detect_mode(merged_params, target_code)
    merged_params["detect_mode"] = detect_mode

    if detect_mode == "single":
        safe_target = sanitize_class_code(target_code or model.target_code or "")
        if not safe_target:
            raise BizError(ERR_TASK_FAILED, "Single-class mode requires a target to be specified")
        task_target = safe_target
    else:
        task_target = AI_TARGET_ALL_CODE
        hint = sanitize_class_code(target_code or "")
        if hint and not is_all_target_code(hint):
            merged_params["preferred_target"] = hint

    # The confidence threshold actually used is written to the task parameters (traceable in results)
    try:
        merged_params["conf"] = float(merged_params.get("conf", config.AI_DEFAULT_CONF_THRESHOLD))
    except (TypeError, ValueError):
        merged_params["conf"] = float(config.AI_DEFAULT_CONF_THRESHOLD)
    if (model.xal_server_model_id or "").strip():
        merged_params["xal_model_id"] = model.xal_server_model_id.strip()
        merged_params["iou_threshold"] = 0.7

    from services.dict_target_service import ensure_target_types
    if detect_mode == "single":
        ensure_target_types(db, [task_target], user_id=user_id)
    task_id = f"AI-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
    task = AnalysisTask(
        task_id=task_id,
        task_name=task_name,
        project_id=project_id,
        user_id=user_id,
        microscope_code=model.microscope_code,
        target_code=task_target,
        model_id=model_id,
        image_count=len(image_ids),
        image_ids_json=image_ids,
        params_json=merged_params,
        status="pending",
    )
    sid = (group_set_id or "").strip() or None
    if sid:
        merged = dict(task.params_json or {})
        merged["group_set_id"] = sid
        task.params_json = merged
    db.add(task)
    db.commit()

    # Groups must be saved before inference is submitted; on failure the task is discarded and the error is returned to the front end (not only logged)
    en = str(lang or "").lower().startswith("en")
    if groups and _groups_have_members(groups):
        base_name = task_name or task_id
        default_set_name = f"{base_name} groups" if en else f"{base_name} groups"
        try:
            save_task_group_set(
                db, task_id, groups,
                set_name=group_set_name or default_set_name,
                set_id=sid,
                user=user,
                lang=lang,
            )
        except Exception as exc:
            logger.warning("Failed to save groups when creating task task_id=%s: %s", task_id, exc)
            db.rollback()
            _discard_task_row(db, task_id)
            detail = getattr(exc, "message", None) or str(exc)
            raise BizError(
                ERR_TASK_FAILED,
                (f"Failed to save experiment groups: {detail}" if en
                 else f"Failed to save experiment groups: {detail}"),
            )

    # Submit asynchronously
    from tasks.ai_tasks import run_inference
    async_result = run_inference.delay(task_id)
    task.celery_task_id = async_result.id
    db.commit()

    return task_id


def _discard_task_row(db: Session, task_id: str) -> None:
    """Delete the task row when saving groups failed and inference has not been submitted"""
    try:
        row = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
        if row:
            db.delete(row)
            db.commit()
    except Exception as exc:  # pragma: no cover
        db.rollback()
        logger.warning("Failed to discard task task_id=%s: %s", task_id, exc)




# ====== Batch analysis by project / group ======

def create_batch_analysis(db: Session, *,
                          task_name: str,
                          model_id: str,
                          target_code: Optional[str],
                          user_id: str,
                          project_id: Optional[str] = None,
                          microscope_code: Optional[str] = None,
                          sample_type_code: Optional[str] = None,
                          tags: Optional[str] = None,
                          status_in: Optional[List[str]] = None,
                          calibrated_only: bool = True,
                          quality_status: Optional[str] = None,
                          extra_image_ids: Optional[List[str]] = None,
                          params: Optional[Dict[str, Any]] = None,
                          user: Optional[dict] = None,
                          ) -> Dict[str, Any]:
    """Build AI tasks in batch by project / group (microscope + sample + tags + QC + scale).

    Args:
        db: Session
        task_name: task name
        model_id: model ID
        target_code: target code
        user_id: user
        project_id: project filter
        microscope_code: microscope filter
        sample_type_code: sample filter
        tags: comma-separated tags
        status_in: allowed image status list
        calibrated_only: only images with a scale
        quality_status: QC status
        extra_image_ids: additional image_ids to include
        params: inference parameters
    Returns:
        {task_id, matched: n}
    """
    from services.research_group_service import (
        apply_group_scope,
        ensure_user_can_access_image,
        ensure_user_can_access_project,
    )

    if project_id and user is not None:
        ensure_user_can_access_project(db, user, project_id)

    q = db.query(Image)
    q = apply_group_scope(q, db, user)
    if project_id:
        q = q.filter(Image.project_id == project_id)
    if microscope_code:
        q = q.filter(Image.microscope_code == microscope_code)
    if sample_type_code:
        q = q.filter(Image.sample_type_code == sample_type_code)
    if status_in:
        q = q.filter(Image.status.in_(status_in))
    if tags:
        from sqlalchemy import or_
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        if tag_list:
            q = q.filter(or_(*[Image.tags.like(f"%{t}%") for t in tag_list]))
    if calibrated_only:
        sub = (db.query(ImageScale.image_id)
               .filter(ImageScale.pixel_size_um.isnot(None),
                       ImageScale.pixel_size_um > 0)
               .subquery())
        q = q.filter(Image.image_id.in_(sub))
    if quality_status:
        from models.mysql.image import ImageQuality
        sub = (db.query(ImageQuality.image_id)
               .filter(ImageQuality.quality_status == quality_status)
               .subquery())
        q = q.filter(Image.image_id.in_(sub))

    image_ids = [row.image_id for row in q.all()]
    if extra_image_ids:
        for x in extra_image_ids:
            sid = (x or "").strip()
            if not sid:
                continue
            if user is not None:
                ensure_user_can_access_image(db, user, sid)
            if sid not in image_ids:
                image_ids.append(sid)
    if not image_ids:
        raise BizError(ERR_TASK_FAILED, "No matching images found")

    tid = create_analysis_task(
        db,
        task_name=task_name,
        image_ids=image_ids,
        model_id=model_id,
        target_code=target_code,
        user_id=user_id,
        project_id=project_id,
        params=params,
        user=user,
    )
    return {"task_id": tid, "matched": len(image_ids)}
