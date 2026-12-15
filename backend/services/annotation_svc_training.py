"""annotation_svc_training — split from annotation_service (behavior unchanged)"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject, ModelVersion
from models.mysql.annotation import (
    AnnotationTask,
    Dataset,
    DatasetImage,
    ImageClassLabel,
    TrainingJob,
)
from models.mysql.dict_data import DictSampleType
from models.mysql.image import Image
from models.mysql.user import User
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_TASK_FAILED
from utils.image_io import absolute_media_path, ensure_dir
from utils.log_util import get_logger
from services.research_group_service import (
    apply_annotation_task_scope,
    apply_dataset_scope,
    apply_training_job_scope,
    ensure_user_can_access_annotation_task,
    ensure_user_can_access_dataset,
    ensure_user_can_access_training_job,
    is_admin,
)
from utils.class_name_util import parse_target_codes

from services.annotation_svc_common import *  # noqa: F403
from services.annotation_svc_common import _resolve_user_display_map
from services.annotation_svc_dataset import _append_train_log, register_model, validate_dataset_for_training

def get_yolo26_training_catalog() -> Dict[str, Any]:
    """YOLO26 training catalog (task types, sizes, default hyperparameters)"""
    from core.training.yolo26_catalog import build_catalog
    return build_catalog()
def get_nnunetv2_training_catalog() -> Dict[str, Any]:
    """nnUNet v2 training catalog (configurations, folds, CLI availability)"""
    from core.training.nnunetv2_catalog import build_catalog
    return build_catalog()
def get_training_catalog_bundle() -> Dict[str, Any]:
    """YOLO26 + nnUNet v2 training catalog (front end architecture selection)"""
    return {
        "yolo26": get_yolo26_training_catalog(),
        "nnunetv2": get_nnunetv2_training_catalog(),
    }
def ensure_yolo26_weights(task_code: str, size: Optional[str] = None) -> Dict[str, Any]:
    """Pre-download YOLO26 weights"""
    from core.training.weight_manager import ensure_task_weights, ensure_weight
    from core.training.yolo26_catalog import weight_filename, resolve_task_code
    code = resolve_task_code(task_code)
    if size:
        return {"items": [ensure_weight(weight_filename(code, size))]}
    return {"items": ensure_task_weights(code)}
def check_yolo26_weight(task_code: str, size: Optional[str] = None) -> Dict[str, Any]:
    """Check whether YOLO26 weights are already local (does not trigger a download)"""
    from core.training.weight_manager import check_weight
    from core.training.yolo26_catalog import weight_filename, resolve_task_code, DEFAULT_SIZE
    code = resolve_task_code(task_code)
    sz = (size or DEFAULT_SIZE).lower()
    return check_weight(weight_filename(code, sz))
_MOCK_PARAM_KEYS = ("force_mock", "epoch_sleep")


def _mock_params_present(params: Optional[Dict[str, Any]]) -> List[str]:
    """Mock training keys present in the parameters (force_mock, seed_*)"""
    keys = []
    for key, val in (params or {}).items():
        if (key in _MOCK_PARAM_KEYS or str(key).startswith("seed_")) and val not in (None, False, "", 0):
            keys.append(str(key))
    return keys


def _reject_mock_params(params: Optional[Dict[str, Any]]) -> None:
    """Reject mock training parameters when submitting/approving/executing in a production configuration

    Args:
        params: training parameters
    """
    import config
    if getattr(config, "TRAINING_ALLOW_MOCK", False):
        return
    keys = _mock_params_present(params)
    if keys:
        raise BizError(ERR_TASK_FAILED,
                       f"Mock training parameters are disabled in production: {', '.join(sorted(keys))}",
                       http_status=400)


def _training_progress(training_id: str) -> Dict[str, Any]:
    """Read training progress from Redis (returns a fraction 0-1)

    The YOLO callback writes progress as an integer percentage 0-100, so at epoch=1 the value is 1,
    and treating "<=1 as a fraction" would read it as 100%. When epoch/epochs are available, the epoch ratio takes precedence.
    """
    from utils.database.redis_db import get_progress
    raw = get_progress(f"training:{training_id}") or {}
    epoch = raw.get("epoch")
    epochs = raw.get("epochs")
    progress = raw.get("progress")
    if epoch is not None and epochs not in (None, 0, "0"):
        try:
            progress = float(epoch) / float(max(int(epochs), 1))
        except (TypeError, ValueError):
            progress = None
    elif progress is not None:
        try:
            progress = float(progress)
            # The YOLO callback writes 0-100; nnUNet writes 0-1. Without epochs, only values >1 are converted as percentages
            if progress > 1.0:
                progress = progress / 100.0
        except (TypeError, ValueError):
            progress = None
    return {
        "progress": progress,
        "current_epoch": epoch,
        "total_epochs": epochs,
        "loss": raw.get("loss"),
    }
def _enrich_metrics_with_dataset_eval(db: Session, model_id: str,
                                      dataset_id: Optional[str],
                                      base: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """After training, evaluate on the dataset snapshot test split; the result is merged into final_metrics; the model card is written back by the evaluation itself"""
    out: Dict[str, Any] = dict(base or {})
    try:
        eval_data = evaluate_model(db, model_id, dataset_id)
        qc = eval_data.get("metrics") or {}
        for key in ("precision", "recall", "f1", "pixel_dice", "pixel_iou", "mask_ap50", "mask_ap50_95"):
            if qc.get(key) is not None:
                out[f"test_{key}"] = qc[key]
        out["eval_sample_count"] = eval_data.get("evaluated_count")
        out["eval_total_samples"] = eval_data.get("sample_count")
        out["eval_set"] = eval_data.get("eval_set")
        out["eval_source"] = eval_data.get("source")
    except Exception as exc:
        logger.warning("Post-training test set evaluation failed model=%s: %s", model_id, exc)
        out["eval_error"] = str(getattr(exc, "message", None) or exc)[:200]
    return out
def _apply_qc_metrics_to_model(db: Session, model_id: str,
                               metrics: Dict[str, Any]) -> None:
    """Model card P/R/Dice/IoU are written only by the test set evaluation (already written back inside run_test_evaluation); not overwritten here"""
    return None
def _serialize_training_job(job: TrainingJob, include_detail: bool = False,
                            *, user_map: Optional[Dict[str, Dict[str, Optional[str]]]] = None,
                            dataset_name: Optional[str] = None,
                            model_published: Optional[bool] = None) -> Dict[str, Any]:
    """Serialize a training job"""
    params = dict(job.parameter_config or {})
    prog = _training_progress(job.training_id)
    summary = params.get("training_summary") or {}
    umap = user_map or {}
    creator = umap.get(job.created_by) or {}
    review = params.get("review") or {}
    total_epochs = (
        prog.get("total_epochs")
        or params.get("epochs")
        or params.get("num_epochs")
    )
    row = {
        "training_id": job.training_id,
        "dataset_id": job.dataset_id,
        "dataset_name": dataset_name,
        "model_name": job.model_name,
        "model_type": job.model_type,
        "status": job.status,
        "output_model_id": job.output_model_id,
        "model_id": job.output_model_id,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_time": job.started_time.isoformat() if job.started_time else None,
        "finished_time": job.finished_time.isoformat() if job.finished_time else None,
        "created_by": job.created_by,
        "creator_username": creator.get("username"),
        "creator_full_name": creator.get("full_name"),
        "progress": prog.get("progress") if job.status in ("pending", "running") else (
            1.0 if job.status == "completed" else prog.get("progress")
        ),
        "current_epoch": prog.get("current_epoch") or summary.get("final_epoch"),
        "total_epochs": total_epochs,
        "loss": prog.get("loss") or summary.get("last_train_loss"),
        "gpu_id": job.gpu_id,
        "review_action": review.get("action"),
        "reviewed_at": review.get("reviewed_at"),
        "reject_reason": review.get("reason"),
        "legacy_no_review": (
            job.status in ("completed", "running", "pending", "failed", "cancelled")
            and not review.get("action")
            and job.status != "pending_approval"
        ),
    }
    if model_published is not None:
        row["model_published"] = bool(model_published)
    elif job.output_model_id:
        row["model_published"] = None
    if include_detail:
        row["parameter_config"] = params
        row["base_model"] = job.base_model
        row["artifacts"] = params.get("artifacts")
        row["final_metrics"] = params.get("final_metrics")
        row["error_message"] = params.get("error")
        review = params.get("review") or {}
        if review:
            row["review"] = review
            row["reject_reason"] = review.get("reason")
        from utils.database.redis_db import get_training_logs
        row["logs"] = get_training_logs(job.training_id)
    return row
def _training_cancelled(training_id: str) -> bool:
    """Check whether the training job has been cancelled by the user"""
    db = SessionLocal()
    try:
        job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
        return bool(job and job.status == "cancelled")
    finally:
        db.close()
def cancel_training(db: Session, training_id: str,
                    cancelled_by: Optional[str] = None) -> Dict[str, Any]:
    """Cancel a background training job (pending/running)

    Args:
        db: Session
        training_id: training job ID
        cancelled_by: operator
    Returns:
        {training_id, status}
    """
    job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
    if not job:
        raise BizError(ERR_TASK_FAILED, "Training job not found", http_status=404)
    if job.status in ("completed", "failed", "cancelled", "rejected"):
        raise BizError(ERR_TASK_FAILED,
                       f"Cannot cancel in the current status: {job.status}",
                       http_status=400)
    job.status = "cancelled"
    job.finished_time = datetime.now()
    params = dict(job.parameter_config or {})
    params["cancelled_by"] = cancelled_by or "system"
    params["cancelled_at"] = datetime.now().isoformat()
    job.parameter_config = params
    db.commit()

    if job.celery_task_id:
        try:
            from celery.result import AsyncResult
            AsyncResult(job.celery_task_id).revoke(terminate=True)
        except Exception as exc:
            logger.warning("Failed to revoke training Celery task %s: %s", training_id, exc)

    from utils.database.redis_db import publish_progress
    publish_progress(f"training:{training_id}", {
        "progress": 0,
        "training_id": training_id,
        "status": "cancelled",
        "message": "Training cancelled",
    })
    logger.info("Training cancelled training_id=%s by=%s", training_id, cancelled_by)
    return {"training_id": training_id, "status": "cancelled"}
def start_training(db: Session, *,
                   dataset_id: str,
                   model_name: str,
                   model_type: str = "yolo_seg",
                   base_model: Optional[str] = None,
                   parameter_config: Optional[Dict[str, Any]] = None,
                   gpu_id: Optional[str] = None,
                   created_by: str = "system",
                   target_code: Optional[str] = None,
                   microscope_code: Optional[str] = None) -> str:
    """Start a training job

    Args:
        db: Session
        dataset_id: training set ID
        model_name: name of the model to train (a same-named model automatically gets a timestamp appended as a new version)
        model_type: model architecture code
        base_model: pretrained weights (optional)
        parameter_config: hyperparameter dict
        gpu_id: GPU resource
        created_by: creator
        target_code / microscope_code: used to write back to the ModelVersion after training
    Returns:
        training_id
    """
    ds = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not ds:
        raise BizError(ERR_TASK_FAILED, "Dataset not found", http_status=404)
    check = validate_dataset_for_training(db, dataset_id)
    if not check.get("ready"):
        n = check.get("unlabeled_count") or 0
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"The dataset has {n} images without completed annotation; complete the annotations before training",
            http_status=400,
            detail=check,
        )
    _reject_mock_params(parameter_config)
    training_id = f"TR-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
    parameter_config = dict(parameter_config or {})
    from core.training.nnunetv2_catalog import is_nnunet_task
    if is_nnunet_task(model_type):
        from core.training.nnunetv2_catalog import (
            normalize_train_params as normalize_nnunet_params,
            resolve_task_code as resolve_nnunet_task,
        )
        task_code = resolve_nnunet_task(model_type)
        parameter_config = normalize_nnunet_params(task_code, parameter_config)
        model_type = task_code
        base_model = base_model or "nnunetv2_pretrained"
    else:
        from core.training.yolo26_catalog import (
            DEFAULT_SIZE, normalize_train_params, resolve_task_code,
        )
        task_code = resolve_task_code(model_type)
        size = parameter_config.get("size") or DEFAULT_SIZE
        parameter_config = normalize_train_params(task_code, size, parameter_config)
        if not base_model:
            base_model = parameter_config.get("base_weights")
        model_type = task_code
    parameter_config.setdefault("target_code", target_code or ds.target_code)
    parameter_config.setdefault("microscope_code",
                                microscope_code or ds.microscope_code)
    db.add(TrainingJob(
        training_id=training_id,
        dataset_id=dataset_id,
        model_name=model_name,
        model_type=model_type,
        base_model=base_model,
        parameter_config=parameter_config,
        gpu_id=gpu_id or parameter_config.get("device"),
        status="pending_approval",
        created_by=created_by,
    ))
    db.commit()
    logger.info(
        "Training job submitted for review training_id=%s dataset=%s by=%s",
        training_id, dataset_id, created_by,
    )
    return training_id
def approve_training_job(db: Session, training_id: str, *,
                         reviewer_id: str,
                         parameter_config: Optional[Dict[str, Any]] = None,
                         gpu_id: Optional[str] = None,
                         note: Optional[str] = None) -> Dict[str, Any]:
    """Administrator/engineer approves a training job and automatically starts Celery training

    Args:
        db: Session
        training_id: training job ID
        reviewer_id: reviewer user_id
        parameter_config: optional, override/fine-tune hyperparameters
        gpu_id: optional, override the GPU device
        note: optional, review note
    Returns:
        {training_id, status, celery_task_id}
    """
    job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
    if not job:
        raise BizError(ERR_TASK_FAILED, "Training job not found", http_status=404)
    if job.status != "pending_approval":
        raise BizError(ERR_TASK_FAILED,
                       f"Cannot approve in the current status: {job.status}",
                       http_status=400)

    params = dict(job.parameter_config or {})
    if parameter_config:
        params.update(parameter_config)
    _reject_mock_params(params)
    from core.training.nnunetv2_catalog import is_nnunet_task
    if is_nnunet_task(job.model_type):
        from core.training.nnunetv2_catalog import (
            normalize_train_params as normalize_nnunet_params,
            resolve_task_code as resolve_nnunet_task,
        )
        task_code = resolve_nnunet_task(job.model_type or "nnunetv2_seg")
        params = normalize_nnunet_params(task_code, params)
    else:
        from core.training.yolo26_catalog import (
            DEFAULT_SIZE, normalize_train_params, resolve_task_code,
        )
        task_code = resolve_task_code(job.model_type or "yolo26_seg")
        size = params.get("size") or DEFAULT_SIZE
        params = normalize_train_params(task_code, size, params)
    if gpu_id is not None:
        job.gpu_id = str(gpu_id)
        params["device"] = str(gpu_id)
    elif job.gpu_id:
        params.setdefault("device", job.gpu_id)

    params["review"] = {
        "action": "approved",
        "reviewed_by": reviewer_id,
        "reviewed_at": datetime.now().isoformat(),
        "note": (note or "").strip() or None,
    }
    job.parameter_config = params
    if is_nnunet_task(task_code):
        job.base_model = job.base_model or "nnunetv2_pretrained"
    elif params.get("base_weights"):
        job.base_model = params.get("base_weights")
    job.model_type = task_code
    job.status = "pending"
    db.commit()

    from tasks.ai_tasks import run_training
    async_result = run_training.delay(training_id)
    job.celery_task_id = async_result.id
    db.commit()
    logger.info(
        "Training job approved and started training_id=%s reviewer=%s celery=%s",
        training_id, reviewer_id, async_result.id,
    )
    return {
        "training_id": training_id,
        "status": "pending",
        "celery_task_id": async_result.id,
    }
def reject_training_job(db: Session, training_id: str, *,
                        reviewer_id: str,
                        reason: str) -> Dict[str, Any]:
    """Administrator/engineer rejects a training request

    Args:
        db: Session
        training_id: training job ID
        reviewer_id: reviewer user_id
        reason: rejection reason (fed back to the creator)
    Returns:
        {training_id, status, reason}
    """
    reason = (reason or "").strip()
    if len(reason) < 2:
        raise BizError(ERR_TASK_FAILED, "Enter a rejection reason", http_status=400)

    job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
    if not job:
        raise BizError(ERR_TASK_FAILED, "Training job not found", http_status=404)
    if job.status != "pending_approval":
        raise BizError(ERR_TASK_FAILED,
                       f"Cannot reject in the current status: {job.status}",
                       http_status=400)

    params = dict(job.parameter_config or {})
    params["review"] = {
        "action": "rejected",
        "reviewed_by": reviewer_id,
        "reviewed_at": datetime.now().isoformat(),
        "reason": reason,
    }
    job.parameter_config = params
    job.status = "rejected"
    job.finished_time = datetime.now()
    db.commit()
    logger.info(
        "Training job rejected training_id=%s reviewer=%s reason=%s",
        training_id, reviewer_id, reason[:80],
    )
    return {"training_id": training_id, "status": "rejected", "reason": reason}
def list_pending_training_approvals(db: Session, *,
                                    limit: int = 50,
                                    user: Optional[dict] = None
                                    ) -> List[Dict[str, Any]]:
    """List of training jobs pending approval (review center; filtered by research group scope)"""
    q = (
        db.query(TrainingJob)
        .filter(TrainingJob.status == "pending_approval")
    )
    q = apply_training_job_scope(q, db, user)
    rows = (
        q.order_by(TrainingJob.id.desc())
        .limit(max(1, min(limit, 200)))
        .all()
    )
    ds_ids = list({r.dataset_id for r in rows if r.dataset_id})
    ds_map: Dict[str, str] = {}
    if ds_ids:
        for did, dname in db.query(Dataset.dataset_id, Dataset.dataset_name).filter(
            Dataset.dataset_id.in_(ds_ids)
        ).all():
            ds_map[did] = dname
    user_map = _resolve_user_display_map(
        db, [r.created_by for r in rows if r.created_by])
    return [
        _serialize_training_job(
            j, include_detail=True,
            user_map=user_map,
            dataset_name=ds_map.get(j.dataset_id),
        )
        for j in rows
    ]
def _execute_training_nnunet(training_id: str,
                             progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """nnUNet v2 training pipeline (independent of YOLO26, does not affect the main body of execute_training)"""
    import shutil

    from ai_workers.dataset_nnunet import export_dataset_to_nnunet
    from ai_workers.train_nnunet import TrainingCancelled, run_nnunet_training
    from utils.database.redis_db import publish_progress
    from utils.image_io import absolute_media_path, ensure_dir, sync_media_to_minio

    db = SessionLocal()
    try:
        job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
        if not job:
            raise BizError(ERR_TASK_FAILED, "Training job not found")
        if job.status == "cancelled":
            return {"status": "cancelled", "training_id": training_id}
        if job.status not in ("pending", "running"):
            raise BizError(
                ERR_TASK_FAILED,
                f"Training job status does not allow execution: {job.status}",
            )
        ds = db.query(Dataset).filter(Dataset.dataset_id == job.dataset_id).first()
        params: Dict[str, Any] = dict(job.parameter_config or {})

        job.status = "running"
        job.started_time = datetime.now()
        db.commit()
        db.refresh(job)
        if job.status == "cancelled":
            return {"status": "cancelled", "training_id": training_id}

        _append_train_log(
            training_id,
            f"nnUNet v2 training started · dataset {job.dataset_id} · model {job.model_name}",
        )

        if params.get("force_mock"):
            _reject_mock_params(params)
            return _execute_training_mock(training_id, job, ds, params,
                                          progress_cb, db)

        nnunet_rel = os.path.join("training", training_id, "nnunet")
        _append_train_log(training_id, "Exporting the nnUNet v2 training set...")
        export_info = export_dataset_to_nnunet(
            db,
            job.dataset_id,
            nnunet_rel,
            training_id=training_id,
            default_class=params.get("class_name") or (ds.target_code if ds else None),
        )
        params["nnunet_dataset_id"] = export_info.get("nnunet_dataset_id")
        params["nnunet_folder"] = export_info.get("folder_name")
        _append_train_log(
            training_id,
            f"Export done: {export_info.get('image_count', 0)} training images, "
            f"Dataset ID {export_info.get('nnunet_dataset_id')}",
        )

        nnunet_root_abs = absolute_media_path(nnunet_rel)

        def _progress(meta: Dict[str, Any]) -> None:
            payload = dict(meta)
            payload["training_id"] = training_id
            if payload.get("epoch") is not None and not payload.get("epochs"):
                payload["epochs"] = params.get("num_epochs")
            publish_progress(f"training:{training_id}", payload)
            ep = payload.get("epoch")
            if ep is not None:
                loss_txt = payload.get("loss")
                loss_str = f"{float(loss_txt):.4f}" if loss_txt is not None else "-"
                _append_train_log(
                    training_id,
                    f"Epoch {ep}/{payload.get('epochs') or params.get('num_epochs') or '?'} · loss={loss_str}",
                )
            if progress_cb:
                progress_cb(state="PROGRESS", meta=payload)

        _append_train_log(
            training_id,
            f"Starting nnUNet v2 · configuration {params.get('configuration', '2d')} · fold={params.get('fold', 0)}",
        )

        train_out = run_nnunet_training(
            nnunet_root_abs=nnunet_root_abs,
            nnunet_dataset_id=int(export_info["nnunet_dataset_id"]),
            folder_name=str(export_info["folder_name"]),
            configuration=str(params.get("configuration") or "2d"),
            fold=params.get("fold", 0),
            device=str(params.get("device") or job.gpu_id or "cpu"),
            num_epochs=params.get("num_epochs"),
            verify_dataset_integrity=bool(params.get("verify_dataset_integrity", True)),
            continue_training=bool(params.get("continue_training", False)),
            trainer=params.get("trainer"),
            progress_cb=_progress,
            training_id=training_id,
            sync_media_fn=sync_media_to_minio,
            cancel_check=lambda: _training_cancelled(training_id),
        )

        if _training_cancelled(training_id):
            _append_train_log(training_id, "Training cancelled", level="warning")
            return {"status": "cancelled", "training_id": training_id}

        _append_train_log(training_id, "Training finished, saving checkpoint and registering the model...")
        import json as _json

        model_base_rel = os.path.join("models", training_id)
        bundle_rel = os.path.join(model_base_rel, "nnunet_bundle")
        bundle_abs = absolute_media_path(bundle_rel)
        model_folder = train_out.get("model_folder") or os.path.dirname(train_out["best_weights"])
        if os.path.isdir(model_folder):
            if os.path.isdir(bundle_abs):
                shutil.rmtree(bundle_abs)
            shutil.copytree(model_folder, bundle_abs)
            sync_media_to_minio(bundle_rel)

        weights_rel = os.path.join(model_base_rel, "checkpoint_final.pth")
        weights_abs = absolute_media_path(weights_rel)
        ensure_dir(weights_abs)
        shutil.copy2(train_out["best_weights"], weights_abs)
        sync_media_to_minio(weights_rel)

        fold_val = params.get("fold", 0)
        meta_rel = os.path.join(model_base_rel, "nnunet_meta.json")
        meta_payload = {
            "framework": "nnunetv2",
            "configuration": params.get("configuration") or "2d",
            "fold": fold_val,
            "labels": export_info.get("labels") or {},
            "class_names": export_info.get("class_names") or [],
            "nnunet_dataset_id": export_info.get("nnunet_dataset_id"),
            "folder_name": export_info.get("folder_name"),
            "checkpoint": "checkpoint_final.pth",
            "trainer": params.get("trainer"),
            "channel_names": export_info.get("channel_names"),
        }
        meta_abs = absolute_media_path(meta_rel)
        ensure_dir(meta_abs)
        with open(meta_abs, "w", encoding="utf-8") as fp:
            _json.dump(meta_payload, fp, ensure_ascii=False, indent=2)
        sync_media_to_minio(meta_rel)

        metrics = dict(train_out.get("metrics") or {})
        training_summary = dict(train_out.get("training_summary") or {})
        if training_summary:
            params["training_summary"] = training_summary
        metrics["train_count"] = export_info.get("image_count")
        metrics["label_count"] = export_info.get("label_count")
        metrics["class_names"] = export_info.get("class_names")
        if training_summary.get("nnunet_val_dice") is not None:
            metrics["nnunet_val_dice"] = training_summary["nnunet_val_dice"]
        from services.model_metrics_service import SOURCE_NNUNET_VAL, metric_entries
        train_entries = metric_entries(
            metrics, source=SOURCE_NNUNET_VAL, keys=("nnunet_val_dice",),
            eval_set=f"{job.dataset_id}/nnU-Net fold {params.get('fold', 0)}",
            extra={"training_id": training_id},
        )

        version_tag = (params.get("version_tag")
                       or f"v{datetime.now().strftime('%Y%m%d%H%M')}")
        output_model_id = register_model(
            db,
            model_name=job.model_name,
            version=version_tag,
            model_type=job.model_type or "nnunetv2_seg",
            target_code=params.get("target_code") or (ds.target_code if ds else None),
            microscope_code=params.get("microscope_code")
                            or (ds.microscope_code if ds else None),
            file_path=bundle_rel,
            dataset_id=job.dataset_id,
            metrics=metrics,
            description=params.get("description")
                        or f"nnUNet v2 online train from {job.dataset_id}",
            created_by=job.created_by or "system",
            published=False,
            metric_entries=train_entries,
        )

        _append_train_log(training_id, "Evaluating the model on the test set...")
        metrics = _enrich_metrics_with_dataset_eval(
            db, output_model_id, job.dataset_id, metrics,
        )
        _apply_qc_metrics_to_model(db, output_model_id, metrics)
        params["final_metrics"] = metrics
        params["artifacts"] = train_out.get("artifacts") or {}
        params["export_info"] = {
            "image_count": export_info.get("image_count"),
            "class_names": export_info.get("class_names"),
            "nnunet_dataset_id": export_info.get("nnunet_dataset_id"),
            "framework": "nnunetv2",
        }

        job.status = "completed"
        job.finished_time = datetime.now()
        job.output_model_id = output_model_id
        job.output_model_path = bundle_rel
        job.parameter_config = params
        db.commit()
        from utils.notify_util import notify_training_complete
        notify_training_complete(
            db,
            training_id=training_id,
            model_name=job.model_name or "",
            output_model_id=output_model_id,
            created_by=job.created_by,
        )
        _append_train_log(training_id, f"Training succeeded · model ID {output_model_id}")
        return {
            "status": "completed",
            "training_id": training_id,
            "output_model_id": output_model_id,
            "metrics": metrics,
        }
    except TrainingCancelled:
        logger.info("nnUNet training cancelled by the user %s", training_id)
        _append_train_log(training_id, "Training cancelled", level="warning")
        db2 = SessionLocal()
        try:
            j = db2.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
            if j and j.status != "cancelled":
                j.status = "cancelled"
                j.finished_time = datetime.now()
                db2.commit()
        finally:
            db2.close()
        return {"status": "cancelled", "training_id": training_id}
    except Exception as exc:
        logger.exception("nnUNet training failed %s", training_id)
        _append_train_log(training_id, f"Training failed: {exc}", level="error")
        db2 = SessionLocal()
        try:
            j = db2.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
            if j:
                j.status = "failed"
                j.finished_time = datetime.now()
                p = dict(j.parameter_config or {})
                p["error"] = str(exc)
                j.parameter_config = p
                db2.commit()
        finally:
            db2.close()
        return {"status": "failed", "training_id": training_id,
                "error": str(exc)}
    finally:
        db.close()
def execute_training(training_id: str,
                     progress_cb: Optional[Callable] = None) -> Dict[str, Any]:
    """Run training inside a Celery worker (YOLO26 or nnUNet v2)

    Args:
        training_id: training job ID
        progress_cb: Celery progress callback
    Returns:
        {status, output_model_id, metrics}
    """
    db = SessionLocal()
    try:
        job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
        if not job:
            raise BizError(ERR_TASK_FAILED, "Training job not found")
        from core.training.nnunetv2_catalog import is_nnunet_task
        if is_nnunet_task(job.model_type):
            return _execute_training_nnunet(training_id, progress_cb)
    finally:
        db.close()

    import shutil

    from ai_workers.dataset_yolo import export_dataset_to_yolo
    from ai_workers.train import TrainingCancelled, run_training as run_yolo_training
    from utils.database.redis_db import publish_progress
    from utils.image_io import absolute_media_path, ensure_dir, sync_media_to_minio

    db = SessionLocal()
    try:
        job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
        if not job:
            raise BizError(ERR_TASK_FAILED, "Training job not found")
        if job.status == "cancelled":
            return {"status": "cancelled", "training_id": training_id}
        if job.status not in ("pending", "running"):
            raise BizError(
                ERR_TASK_FAILED,
                f"Training job status does not allow execution: {job.status}",
            )
        ds = db.query(Dataset).filter(Dataset.dataset_id == job.dataset_id).first()
        params: Dict[str, Any] = dict(job.parameter_config or {})

        job.status = "running"
        job.started_time = datetime.now()
        db.commit()
        db.refresh(job)
        if job.status == "cancelled":
            return {"status": "cancelled", "training_id": training_id}

        _append_train_log(training_id, f"Training job started · dataset {job.dataset_id} · model {job.model_name}")

        if params.get("force_mock"):
            _reject_mock_params(params)
            return _execute_training_mock(training_id, job, ds, params,
                                        progress_cb, db)

        run_abs = absolute_media_path(os.path.join("training", training_id, "runs"))
        ensure_dir(run_abs)
        last_pt = os.path.join(run_abs, "run", "weights", "last.pt")
        do_resume = bool(params.get("resume")) and os.path.isfile(last_pt)

        yolo_rel = os.path.join("training", training_id, "yolo")
        data_yaml_abs = absolute_media_path(os.path.join(yolo_rel, "data.yaml"))
        if do_resume and os.path.isfile(data_yaml_abs):
            _append_train_log(training_id, "Checkpoint last.pt detected, skipping re-export, resuming from checkpoint...")
            export_info = {
                "data_yaml": data_yaml_abs,
                "image_count": params.get("export_image_count"),
                "label_count": params.get("export_label_count"),
                "splits": params.get("export_splits"),
            }
        else:
            do_resume = False
            _append_train_log(training_id, "Exporting the YOLO training set...")
            export_info = export_dataset_to_yolo(
                db, job.dataset_id, yolo_rel,
                default_class=params.get("class_name") or (ds.target_code if ds else None),
                export_mode=params.get("export_mode") or "seg",
            )
            params["export_image_count"] = export_info.get("image_count")
            params["export_label_count"] = export_info.get("label_count")
            params["export_splits"] = export_info.get("splits")
            job.parameter_config = params
            db.commit()
            _append_train_log(
                training_id,
                f"Export done: {export_info.get('image_count', 0)} images, "
                f"{export_info.get('label_count', 0)} labels",
            )

        def _progress(meta: Dict[str, Any]) -> None:
            payload = dict(meta)
            payload["training_id"] = training_id
            publish_progress(f"training:{training_id}", payload)
            ep = payload.get("epoch")
            if ep is not None:
                loss_txt = payload.get("loss")
                loss_str = f"{float(loss_txt):.4f}" if loss_txt is not None else "-"
                _append_train_log(
                    training_id,
                    f"Epoch {ep}/{payload.get('epochs') or params.get('epochs', '?')} · loss={loss_str}",
                )
            if progress_cb:
                progress_cb(state="PROGRESS", meta=payload)

        _append_train_log(
            training_id,
            f"{'Resuming' if do_resume else 'Starting'} Ultralytics training · {job.model_type} · imgsz={params.get('imgsz', 1280)}",
        )
        from core.training.yolo26_catalog import (
            DEFAULT_BATCH,
            DEFAULT_EPOCHS,
            DEFAULT_LR,
            DEFAULT_PATIENCE,
            DEFAULT_WORKERS,
            EM_TRAIN_DEFAULTS,
        )
        train_out = run_yolo_training(
            data_yaml=export_info["data_yaml"],
            model_type=job.model_type or "yolo26_seg",
            output_dir=run_abs,
            base_model=job.base_model or params.get("base_weights"),
            epochs=int(params.get("epochs", DEFAULT_EPOCHS)),
            batch_size=int(params.get("batch_size", DEFAULT_BATCH)),
            lr=float(params.get("lr", DEFAULT_LR)),
            imgsz=int(params.get("imgsz", 1280)),
            device=str(params.get("device") or job.gpu_id or "cpu"),
            patience=int(params.get("patience", DEFAULT_PATIENCE)),
            workers=int(params.get("workers", DEFAULT_WORKERS)),
            train_overrides={
                key: params[key] for key in EM_TRAIN_DEFAULTS if key in params
            },
            progress_cb=_progress,
            training_id=training_id,
            sync_media_fn=sync_media_to_minio,
            cancel_check=lambda: _training_cancelled(training_id),
            resume=do_resume,
        )

        if _training_cancelled(training_id):
            _append_train_log(training_id, "Training cancelled", level="warning")
            return {"status": "cancelled", "training_id": training_id}

        _append_train_log(training_id, "Training finished, saving weights and registering the model...")
        weights_rel = os.path.join("models", training_id, "best.pt")
        weights_abs = absolute_media_path(weights_rel)
        ensure_dir(weights_abs)
        shutil.copy2(train_out["best_weights"], weights_abs)
        sync_media_to_minio(weights_rel)

        metrics = dict(train_out.get("metrics") or {})
        metrics["train_count"] = export_info.get("image_count")
        metrics["label_count"] = export_info.get("label_count")
        metrics["export_splits"] = export_info.get("splits")
        from services.model_metrics_service import SOURCE_TRAIN_VAL, metric_entries
        val_split = "val"
        train_entries = metric_entries(
            metrics, source=SOURCE_TRAIN_VAL,
            eval_set=f"{job.dataset_id}/{val_split}",
            image_count=(export_info.get("splits") or {}).get(val_split),
            object_count=(export_info.get("split_labels") or {}).get(val_split),
            extra={"training_id": training_id},
        )
        params["final_metrics"] = metrics
        params["artifacts"] = train_out.get("artifacts") or {}
        params["export_info"] = {
            "image_count": export_info.get("image_count"),
            "class_names": export_info.get("class_names"),
            "export_mode": export_info.get("export_mode"),
        }

        version_tag = (params.get("version_tag")
                       or f"v{datetime.now().strftime('%Y%m%d%H%M')}")
        output_model_id = register_model(
            db,
            model_name=job.model_name,
            version=version_tag,
            model_type=job.model_type or "yolo26_seg",
            target_code=params.get("target_code") or (ds.target_code if ds else None),
            microscope_code=params.get("microscope_code")
                            or (ds.microscope_code if ds else None),
            file_path=weights_rel,
            dataset_id=job.dataset_id,
            metrics=metrics,
            description=params.get("description")
                        or f"YOLO26 online train from {job.dataset_id}",
            created_by=job.created_by or "system",
            published=False,
            metric_entries=train_entries,
        )

        _append_train_log(training_id, "Evaluating the model on the test set...")
        metrics = _enrich_metrics_with_dataset_eval(
            db, output_model_id, job.dataset_id, metrics,
        )
        _apply_qc_metrics_to_model(db, output_model_id, metrics)
        params["final_metrics"] = metrics

        job.status = "completed"
        job.finished_time = datetime.now()
        job.output_model_id = output_model_id
        job.output_model_path = weights_rel
        job.parameter_config = params
        db.commit()
        from utils.notify_util import notify_training_complete
        notify_training_complete(
            db,
            training_id=training_id,
            model_name=job.model_name or "",
            output_model_id=output_model_id,
            created_by=job.created_by,
        )
        _append_train_log(training_id, f"Training succeeded · model ID {output_model_id}")
        return {
            "status": "completed",
            "training_id": training_id,
            "output_model_id": output_model_id,
            "metrics": metrics,
        }
    except TrainingCancelled:
        logger.info("Training cancelled by the user %s", training_id)
        _append_train_log(training_id, "Training cancelled", level="warning")
        db2 = SessionLocal()
        try:
            j = db2.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
            if j and j.status != "cancelled":
                j.status = "cancelled"
                j.finished_time = datetime.now()
                db2.commit()
        finally:
            db2.close()
        return {"status": "cancelled", "training_id": training_id}
    except Exception as exc:
        logger.exception("Training failed %s", training_id)
        _append_train_log(training_id, f"Training failed: {exc}", level="error")
        db2 = SessionLocal()
        try:
            j = db2.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
            if j:
                j.status = "failed"
                j.finished_time = datetime.now()
                p = dict(j.parameter_config or {})
                p["error"] = str(exc)
                j.parameter_config = p
                db2.commit()
        finally:
            db2.close()
        return {"status": "failed", "training_id": training_id,
                "error": str(exc)}
    finally:
        db.close()
def _execute_training_mock(training_id: str, job: TrainingJob,
                           ds: Optional[Dataset], params: Dict[str, Any],
                           progress_cb: Optional[Callable],
                           db: Session) -> Dict[str, Any]:
    """Placeholder training (used when force_mock=true)"""
    import time

    from utils.database.redis_db import publish_progress
    from utils.image_io import ensure_dir, sync_media_to_minio, absolute_media_path

    _append_train_log(training_id, "Mock training mode (for testing)")
    epochs = int(params.get("epochs", 3))
    for ep in range(1, epochs + 1):
        if _training_cancelled(training_id):
            job.status = "cancelled"
            job.finished_time = datetime.now()
            db.commit()
            _append_train_log(training_id, "Training cancelled", level="warning")
            return {"status": "cancelled", "training_id": training_id}
        time.sleep(float(params.get("epoch_sleep", 0.05)))
        progress = int(100 * ep / max(epochs, 1))
        payload = {"progress": progress, "epoch": ep, "epochs": epochs, "training_id": training_id}
        publish_progress(f"training:{training_id}", payload)
        _append_train_log(training_id, f"Mock Epoch {ep}/{epochs}")
        if progress_cb:
            progress_cb(state="PROGRESS", meta=payload)

    weights_rel = os.path.join("models", training_id, "best.pt")
    weights_abs = absolute_media_path(weights_rel)
    ensure_dir(weights_abs)
    with open(weights_abs, "wb") as fp:
        fp.write(b"mock-weights")
    sync_media_to_minio(weights_rel)

    metrics = {
        "dice": float(params.get("seed_dice", 0.85)),
        "iou": float(params.get("seed_iou", 0.78)),
        "precision": float(params.get("seed_precision", 0.88)),
        "recall": float(params.get("seed_recall", 0.82)),
        "train_count": (ds.train_count if ds else None),
        "mock": True,
    }
    version_tag = params.get("version_tag") or f"v{datetime.now().strftime('%Y%m%d%H%M')}"
    output_model_id = register_model(
        db,
        model_name=job.model_name,
        version=version_tag,
        model_type=job.model_type or "yolo_seg",
        target_code=params.get("target_code") or (ds.target_code if ds else None),
        microscope_code=params.get("microscope_code") or (ds.microscope_code if ds else None),
        file_path=weights_rel,
        dataset_id=job.dataset_id,
        metrics=metrics,
        description=params.get("description") or f"mock train from {job.dataset_id}",
        created_by=job.created_by or "system",
        published=False,
        metric_entries=[],
        is_mock=True,
    )
    job.status = "completed"
    job.finished_time = datetime.now()
    job.output_model_id = output_model_id
    job.output_model_path = weights_rel
    params["final_metrics"] = metrics
    job.parameter_config = params
    db.commit()
    _append_train_log(training_id, f"Mock training finished · model {output_model_id}")
    from utils.notify_util import notify_training_complete
    notify_training_complete(
        db,
        training_id=training_id,
        model_name=job.model_name or "",
        output_model_id=output_model_id,
        created_by=job.created_by,
    )
    return {
        "status": "completed",
        "training_id": training_id,
        "output_model_id": output_model_id,
        "metrics": metrics,
        "mock": True,
    }
def get_training_status(db: Session, training_id: str) -> Dict[str, Any]:
    """Query training job status (including Redis progress and training artifacts)"""
    job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
    if not job:
        raise BizError(ERR_TASK_FAILED, "Training job not found", http_status=404)
    model_published = None
    if job.output_model_id:
        pub_row = db.query(ModelVersion.published).filter(
            ModelVersion.model_id == job.output_model_id
        ).first()
        if pub_row is not None:
            model_published = bool(pub_row[0])
    return _serialize_training_job(
        job, include_detail=True, model_published=model_published)
def list_training_jobs(db: Session, *,
                       dataset_id: Optional[str] = None,
                       status: Optional[str] = None,
                       publish_status: Optional[str] = None,
                       model_type: Optional[str] = None,
                       keyword: Optional[str] = None,
                       created_by: Optional[str] = None,
                       sort_by: str = "created_at",
                       sort_order: str = "desc",
                       page: int = 1,
                       page_size: int = 20,
                       user: Optional[dict] = None) -> Dict[str, Any]:
    """List training jobs with pagination (supports filtering, sorting and creator display)

    Args:
        publish_status: awaiting_publish | unpublished | published
    """
    q = db.query(TrainingJob)
    q = apply_training_job_scope(q, db, user)
    if dataset_id:
        q = q.filter(TrainingJob.dataset_id == dataset_id)
    pub = (publish_status or "").strip().lower()
    if pub == "awaiting_publish":
        q = (
            q.filter(
                TrainingJob.status == "completed",
                TrainingJob.output_model_id.isnot(None),
            )
            .join(
                ModelVersion,
                ModelVersion.model_id == TrainingJob.output_model_id,
            )
            .filter(ModelVersion.published.is_(False))
        )
    elif pub == "unpublished":
        q = (
            q.filter(TrainingJob.output_model_id.isnot(None))
            .join(
                ModelVersion,
                ModelVersion.model_id == TrainingJob.output_model_id,
            )
            .filter(ModelVersion.published.is_(False))
        )
    elif pub == "published":
        q = (
            q.filter(TrainingJob.output_model_id.isnot(None))
            .join(
                ModelVersion,
                ModelVersion.model_id == TrainingJob.output_model_id,
            )
            .filter(ModelVersion.published.is_(True))
        )
    if status:
        q = q.filter(TrainingJob.status == status)
    if model_type:
        q = q.filter(TrainingJob.model_type == model_type)
    if created_by:
        q = q.filter(TrainingJob.created_by == created_by)
    keyword = (keyword or "").strip()
    if keyword:
        like = f"%{keyword}%"
        creator_ids = [
            r[0] for r in db.query(User.user_id).filter(or_(
                User.username.like(like),
                User.full_name.like(like),
                User.user_id.like(like),
            )).all()
        ]
        keyword_filters = [
            TrainingJob.training_id.like(like),
            TrainingJob.model_name.like(like),
            TrainingJob.dataset_id.like(like),
        ]
        if creator_ids:
            keyword_filters.append(TrainingJob.created_by.in_(creator_ids))
        q = q.filter(or_(*keyword_filters))
    sort_cols = {
        "created_at": TrainingJob.created_at,
        "model_name": TrainingJob.model_name,
        "status": TrainingJob.status,
        "started_time": TrainingJob.started_time,
        "finished_time": TrainingJob.finished_time,
    }
    sort_col = sort_cols.get((sort_by or "created_at").strip(), TrainingJob.created_at)
    if (sort_order or "desc").lower() == "asc":
        q = q.order_by(sort_col.asc(), TrainingJob.id.asc())
    else:
        q = q.order_by(sort_col.desc(), TrainingJob.id.desc())
    total = q.count()
    rows = (
        q.offset(max(0, (page - 1) * page_size))
        .limit(page_size)
        .all()
    )
    ds_ids = list({r.dataset_id for r in rows if r.dataset_id})
    ds_map: Dict[str, str] = {}
    if ds_ids:
        for did, dname in db.query(Dataset.dataset_id, Dataset.dataset_name).filter(
            Dataset.dataset_id.in_(ds_ids)
        ).all():
            ds_map[did] = dname
    user_map = _resolve_user_display_map(
        db, [r.created_by for r in rows if r.created_by])
    model_ids = [r.output_model_id for r in rows if r.output_model_id]
    pub_map: Dict[str, bool] = {}
    if model_ids:
        for mid, pub in db.query(ModelVersion.model_id, ModelVersion.published).filter(
            ModelVersion.model_id.in_(model_ids)
        ).all():
            pub_map[mid] = bool(pub)
    items = [
        _serialize_training_job(
            j, include_detail=False,
            user_map=user_map,
            dataset_name=ds_map.get(j.dataset_id),
            model_published=pub_map.get(j.output_model_id) if j.output_model_id else None,
        )
        for j in rows
    ]
    return {"total": total, "page": page, "page_size": page_size, "items": items}
def batch_delete_training_jobs(db: Session,
                               training_ids: List[str],
                               user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch delete training history records (does not delete models, datasets, images or annotations)

    pending/running jobs cannot be deleted; cancel them first.

    Args:
        db: Session
        training_ids: list of training job IDs
        user: current user (jobs without permission are recorded in denied)

    Returns:
        affected: number deleted
        skipped: [{training_id, reason}]
        denied: no permission to delete
    """
    if not training_ids:
        return {"affected": 0, "skipped": [], "denied": []}
    ids = list({str(t).strip() for t in training_ids if t and str(t).strip()})
    skipped: List[Dict[str, str]] = []
    denied: List[str] = []
    to_delete: List[str] = []
    for tid in ids:
        job = db.query(TrainingJob).filter(TrainingJob.training_id == tid).first()
        if not job:
            continue
        if user is not None:
            try:
                ensure_user_can_access_training_job(db, user, tid)
            except BizError:
                denied.append(tid)
                continue
        if job.status in ("pending", "running"):
            skipped.append({
                "training_id": tid,
                "reason": "Job in progress; cancel it before deleting",
            })
            continue
        to_delete.append(tid)
    if to_delete:
        db.query(TrainingJob).filter(
            TrainingJob.training_id.in_(to_delete)
        ).delete(synchronize_session=False)
        db.commit()
        from utils.database.redis_db import delete_training_logs
        for tid in to_delete:
            try:
                delete_training_logs(tid)
            except Exception:
                pass
        logger.info("Batch deleted training jobs affected=%d skipped=%d",
                    len(to_delete), len(skipped))
    return {"affected": len(to_delete), "skipped": skipped, "denied": denied}
def _model_eval_meta(model: ModelVersion) -> Dict[str, Any]:
    """Base metadata shared by the model evaluation/publish drawer"""
    return {
        "model_id": model.model_id,
        "model_name": model.model_name,
        "version": model.version,
        "published": bool(model.published),
        "description": model.description,
        "target_code": model.target_code,
    }
def evaluate_model(db: Session, model_id: str,
                   dataset_id: Optional[str] = None,
                   run: bool = True) -> Dict[str, Any]:
    """T3 model test set evaluation (implemented in services.model_eval_service)

    Args:
        db: Session
        model_id: model ID
        dataset_id: evaluation dataset ID (defaults to the dataset_id recorded at model registration)
        run: True re-runs inference and writes back to the model card; False only reads the latest evaluation report
    Returns:
        {metrics, per_class, sample_count, evaluated_count, eval_set, source, ...}
    """
    from services.model_eval_service import get_eval_report, run_test_evaluation
    if not run:
        return get_eval_report(db, model_id)
    return run_test_evaluation(db, model_id, dataset_id)
def backfill_training_qc_metrics(db: Session, training_id: str) -> Dict[str, Any]:
    """Fill in training_summary and QC metrics of completed training (maintenance / backfill of historical jobs).

    Args:
        db: database session
        training_id: training job ID
    """
    job = db.query(TrainingJob).filter(TrainingJob.training_id == training_id).first()
    if not job:
        raise ValueError(f"Training job not found: {training_id}")
    if job.status != "completed":
        raise ValueError(f"Only completed jobs are supported, current status: {job.status}")

    params = dict(job.parameter_config or {})
    model_type = str(params.get("model_type") or job.model_type or "")
    model_id = job.output_model_id or params.get("model_id")
    if not model_id:
        raise ValueError("Training job has no linked model_id")

    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise ValueError(f"Model not found: {model_id}")

    dataset_id = job.dataset_id or params.get("dataset_id")
    updated: Dict[str, Any] = {"training_id": training_id, "model_id": model_id}

    if model_type.startswith("nnunetv2_"):
        from ai_workers.train_nnunet import parse_training_log_summary

        bundle_rel = job.output_model_path or model.file_path or ""
        bundle_abs = absolute_media_path(bundle_rel) if bundle_rel else ""
        summary = parse_training_log_summary(bundle_abs)
        if summary:
            params["training_summary"] = summary
            updated["training_summary"] = summary

    final_metrics = dict(params.get("final_metrics") or {})
    qc = _enrich_metrics_with_dataset_eval(db, model_id, dataset_id, final_metrics)
    summary = params.get("training_summary") or updated.get("training_summary") or {}
    if summary.get("nnunet_val_dice") is not None:
        qc.setdefault("nnunet_val_dice", summary["nnunet_val_dice"])
    if summary.get("last_val_loss") is not None:
        qc.setdefault("last_val_loss", summary["last_val_loss"])
    params["final_metrics"] = qc
    _apply_qc_metrics_to_model(db, model_id, qc)
    job.parameter_config = params
    db.commit()
    db.refresh(job)
    updated["final_metrics"] = qc
    updated["model_metrics"] = {
        "precision": model.metric_precision,
        "recall": model.metric_recall,
        "dice": model.metric_dice,
        "iou": model.metric_iou,
    }
    return updated
def publish_model(db: Session, model_id: str, published: bool = True,
                  description: Optional[str] = None,
                  operator_id: Optional[str] = None) -> Dict[str, Any]:
    """Publish a model to the module 3 model library in one step (administrators/engineers only).

    Args:
        db: Session
        model_id: model ID
        published: True to publish / False to take offline
        description: usage description entered when publishing (at least 8 characters)
        operator_id: operator user_id (for auditing, optional)
    Returns:
        latest status
    """
    _ = operator_id
    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise BizError(ERR_TASK_FAILED, "Model not found", http_status=404)
    if published:
        desc = (description or model.description or "").strip()
        if len(desc) < 8:
            raise BizError(ERR_TASK_FAILED, "A usage description of at least 8 characters is required to publish a model", http_status=400)
        model.description = desc
    model.published = bool(published)
    db.commit()
    logger.info("Model %s publish status -> %s", model_id, published)

    from services import xal_model_sync
    xal_sync = xal_model_sync.maybe_sync_on_publish(
        db, model_id, published=bool(published))
    result = {
        "model_id": model_id,
        "published": model.published,
        "description": model.description,
    }
    if xal_sync is not None:
        result["xal_sync"] = xal_sync
    return result
