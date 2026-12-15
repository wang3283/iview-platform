"""annotation_svc_dataset — split from annotation_service (behavior unchanged)"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from sqlalchemy import and_, func, or_, text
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
from services.annotation_svc_metadata import _infer_label_codes_from_map, _is_classification_dataset, _is_classification_task, _is_metadata_label_source, build_metadata_label_map, preview_metadata_labels

# Chunk large IN queries to avoid overly long SQL
_DATASET_ID_CHUNK = 800


def _chunked(items: List[str], size: int = _DATASET_ID_CHUNK) -> List[List[str]]:
    """Split an ID list into fixed-size chunks.

    Args:
        items: list of string IDs
        size: chunk size
    """
    if size <= 0:
        return [list(items)]
    return [items[i:i + size] for i in range(0, len(items), size)]


def _trainable_object_filter():
    """Training labels use only manual/corrected or approved objects (same as dataset_snapshot_service)"""
    from services.dataset_snapshot_service import human_object_filter
    return human_object_filter()


def _batch_labeled_image_ids(db: Session, image_ids: List[str],
                             source_task_ids: Optional[List[str]] = None) -> Set[str]:
    """Find in batch the image_ids that already have manual polygon annotations (replaces per-image _collect_objects).

    Args:
        db: Session
        image_ids: image IDs to check
        source_task_ids: restrict to these source annotation tasks (empty = no restriction)
    """
    labeled: Set[str] = set()
    if not image_ids:
        return labeled
    filt = _trainable_object_filter()
    for chunk in _chunked(image_ids):
        q = db.query(DetectedObject.image_id).filter(DetectedObject.image_id.in_(chunk), filt)
        if source_task_ids:
            q = q.filter(DetectedObject.task_id.in_(source_task_ids))
        rows = q.distinct().all()
        for row in rows:
            if row and row[0]:
                labeled.add(str(row[0]))
    return labeled


def validate_images_for_training(db: Session,
                                 image_ids: List[str],
                                 annotation_task_id: Optional[str] = None,
                                 label_source: Optional[str] = None,
                                 source_task_ids: Optional[List[str]] = None,
                                 ) -> Dict[str, Any]:
    """Check whether images have labels usable for training

    Segmentation/detection: polygon objects required;
    Whole-image classification: image_class_label or a metadata field required.

    Args:
        db: Session
        image_ids: list of image IDs
        annotation_task_id: optional, classification annotation task ID
        label_source: label source (segmentation / classification_task / metadata:...)

    Returns:
        ready, total, labeled_count, unlabeled_count, unlabeled_image_ids, mode
    """
    src = (label_source or LABEL_SOURCE_SEGMENTATION).strip()
    if _is_metadata_label_source(src):
        return preview_metadata_labels(db, image_ids, src)

    ids = list({str(i).strip() for i in (image_ids or []) if i and str(i).strip()})
    ann_task = None
    if annotation_task_id:
        ann_task = db.query(AnnotationTask).filter(
            AnnotationTask.task_id == annotation_task_id).first()
    is_cls = (
        src == LABEL_SOURCE_CLASSIFICATION_TASK
        or _is_classification_task(ann_task)
    )
    labeled: List[str] = []
    unlabeled: List[str] = []
    if is_cls and annotation_task_id:
        label_rows = (db.query(ImageClassLabel.image_id)
                      .filter(ImageClassLabel.task_id == annotation_task_id,
                              ImageClassLabel.image_id.in_(ids))
                      .all())
        labeled_set = {r[0] for r in label_rows if r and r[0]}
        for iid in ids:
            if iid in labeled_set:
                labeled.append(iid)
            else:
                unlabeled.append(iid)
    else:
        sources = list(source_task_ids or ([annotation_task_id] if annotation_task_id else []))
        labeled_set = _batch_labeled_image_ids(db, ids, sources or None)
        for iid in ids:
            if iid in labeled_set:
                labeled.append(iid)
            else:
                unlabeled.append(iid)
    result = {
        "ready": len(unlabeled) == 0 and len(ids) > 0,
        "mode": "classification" if is_cls else "segmentation",
        "label_source": src,
        "total": len(ids),
        "labeled_count": len(labeled),
        "unlabeled_count": len(unlabeled),
        "unlabeled_image_ids": unlabeled[:100],
        "unlabeled_truncated": len(unlabeled) > 100,
    }
    if not is_cls:
        from services.dataset_snapshot_service import LABEL_RULE
        result["label_rule"] = LABEL_RULE
    if is_cls and labeled:
        cls_rows = (db.query(ImageClassLabel.class_name)
                    .filter(ImageClassLabel.task_id == annotation_task_id,
                            ImageClassLabel.image_id.in_(labeled))
                    .all())
        dist: Dict[str, int] = {}
        for r in cls_rows:
            cn = (r[0] or "").strip()
            if cn:
                dist[cn] = dist.get(cn, 0) + 1
        result["class_distribution"] = dist
        result["class_names"] = sorted(dist.keys())
    return result
def validate_dataset_for_training(db: Session, dataset_id: str) -> Dict[str, Any]:
    """Check whether all images in the dataset are fully annotated"""
    ds = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not ds:
        raise BizError(ERR_TASK_FAILED, "Dataset does not exist", http_status=404)
    rows = db.query(DatasetImage).filter(
        DatasetImage.dataset_id == dataset_id).all()
    if _is_classification_dataset(ds):
        labeled = [r.image_id for r in rows if (r.class_name or "").strip()]
        unlabeled = [r.image_id for r in rows if not (r.class_name or "").strip()]
        result = {
            "ready": len(unlabeled) == 0 and len(rows) > 0,
            "mode": "classification",
            "total": len(rows),
            "labeled_count": len(labeled),
            "unlabeled_count": len(unlabeled),
            "unlabeled_image_ids": unlabeled[:100],
            "unlabeled_truncated": len(unlabeled) > 100,
        }
    else:
        image_ids = [r.image_id for r in rows if r and r.image_id]
        result = validate_images_for_training(db, image_ids,
                                              source_task_ids=ds.source_task_ids or None)
    result["dataset_id"] = dataset_id
    result["dataset_name"] = ds.dataset_name
    result["annotation_mode"] = ds.annotation_mode or "segmentation"
    return result
def _append_train_log(training_id: str, message: str,
                        level: str = "info") -> None:
    """Write training logs to Redis"""
    from utils.database.redis_db import append_training_log
    append_training_log(training_id, message, level=level)
def create_dataset(db: Session, *, dataset_name: str, target_code: Optional[str],
                   image_ids: List[str], split: Dict[str, float],
                   created_by: str, version: str = "v1.0",
                   description: Optional[str] = None,
                   annotation_task_id: Optional[str] = None,
                   label_source: Optional[str] = None,
                   source_task_ids: Optional[List[str]] = None,
                   split_seed: Optional[int] = None,
                   split_by: str = "image") -> str:
    """Create a training dataset version

    Segmentation labels use only manually annotated/approved objects, de-duplicated by source task;
    the split uses a fixed seed (stored in the dataset) and can keep biological replicates together; a label snapshot is written at creation.

    Args:
        db: Session
        dataset_name: name
        target_code: target (optional; inferred from annotation class_name if empty)
        image_ids: list of image IDs
        split: {train: 0.8, val: 0.1, test: 0.1}
        created_by: creator
        version: version number
        description: description
        annotation_task_id: linked annotation task (the label source for classification; the default source task for segmentation)
        label_source: segmentation / classification_task / metadata:field
        source_task_ids: segmentation label source tasks (by priority)
        split_seed: split random seed; if empty, generated randomly and recorded
        split_by: image / replicate

    Returns:
        dataset_id
    """
    ann_task = None
    if annotation_task_id:
        ann_task = db.query(AnnotationTask).filter(
            AnnotationTask.task_id == annotation_task_id).first()
    src = (label_source or LABEL_SOURCE_SEGMENTATION).strip()
    if src == LABEL_SOURCE_SEGMENTATION and ann_task and _is_classification_task(ann_task):
        src = LABEL_SOURCE_CLASSIFICATION_TASK

    is_metadata = _is_metadata_label_source(src)
    is_cls = is_metadata or src == LABEL_SOURCE_CLASSIFICATION_TASK

    seg_sources: List[str] = []
    if not is_cls:
        seg_sources = [str(t).strip() for t in (source_task_ids or []) if str(t).strip()]
        if not seg_sources and annotation_task_id:
            seg_sources = [annotation_task_id]
    check = validate_images_for_training(
        db,
        image_ids,
        annotation_task_id=annotation_task_id if src == LABEL_SOURCE_CLASSIFICATION_TASK else None,
        label_source=src,
        source_task_ids=seg_sources or None,
    )
    if not check.get("ready"):
        n = check.get("unlabeled_count") or 0
        if is_metadata:
            msg = f"There are {n} images that lack the selected metadata field and cannot be used as classification labels"
        elif is_cls:
            msg = f"There are {n} images with no whole-image classification annotation; complete them before creating a training set"
        else:
            msg = (f"There are {n} images with no manually annotated or approved objects (unreviewed AI pre-labels are not counted as training labels); "
                   "review or complete the annotations before creating a training set")
        raise BizError(
            ERR_ANNOTATION_INVALID,
            msg,
            http_status=400,
            detail=check,
        )
    label_codes = (target_code or "").strip()
    label_map: Dict[str, str] = {}
    if is_metadata:
        label_map = build_metadata_label_map(db, image_ids, src)
        if not label_codes:
            label_codes = _infer_label_codes_from_map(label_map)
    elif is_cls and annotation_task_id:
        if not label_codes:
            label_codes = _infer_classification_labels(db, annotation_task_id, image_ids)
        cls_rows = (db.query(ImageClassLabel)
                    .filter(ImageClassLabel.task_id == annotation_task_id,
                            ImageClassLabel.image_id.in_(image_ids))
                    .all())
        label_map = {r.image_id: r.class_name for r in cls_rows}
    else:
        if not label_codes:
            label_codes = _infer_dataset_labels(db, image_ids)
    import random
    from services.dataset_snapshot_service import LABEL_RULE, split_image_ids, write_snapshot
    seed = int(split_seed) if split_seed is not None else random.SystemRandom().randint(1, 2 ** 31 - 1)
    mode = "replicate" if split_by == "replicate" else "image"
    parts = split_image_ids(db, image_ids, split, seed, mode)
    train_ids, val_ids, test_ids = parts["train"], parts["val"], parts["test"]
    n = len(train_ids) + len(val_ids) + len(test_ids)
    dataset_id = f"DS-{uuid.uuid4().hex[:8]}"
    ds_row = Dataset(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        target_code=label_codes or None,
        annotation_mode="classification" if is_cls else "segmentation",
        label_source=src,
        image_count=n,
        train_count=len(train_ids),
        val_count=len(val_ids),
        test_count=len(test_ids),
        version=version,
        status="published",
        description=description,
        created_by=created_by,
        # Classification datasets also record source tasks, used to revert task status when the dataset is deleted
        source_task_ids=seg_sources or ([annotation_task_id] if annotation_task_id else None),
        label_rule=None if is_cls else LABEL_RULE,
        split_seed=seed,
        split_by=mode,
    )
    db.add(ds_row)
    for img_id, split_type in (
        [(i, "train") for i in train_ids]
        + [(i, "val") for i in val_ids]
        + [(i, "test") for i in test_ids]
    ):
        cls_name = label_map.get(img_id) if is_cls else None
        db.add(DatasetImage(
            dataset_id=dataset_id,
            image_id=img_id,
            split_type=split_type,
            class_name=cls_name,
            annotation_count=1 if cls_name else 0,
        ))
    if annotation_task_id:
        ann = db.query(AnnotationTask).filter(
            AnnotationTask.task_id == annotation_task_id).first()
        if ann and ann.status in ("done", "pending_review"):
            ann.status = "in_training_set"
    db.flush()
    snap = write_snapshot(db, ds_row)
    if not is_cls:
        per_img: Dict[int, int] = {}
        for a in snap["annotations"]:
            per_img[a["image_id"]] = per_img.get(a["image_id"], 0) + 1
        counts = {im["image_id"]: per_img.get(im["id"], 0) for im in snap["images"]}
        for row in db.query(DatasetImage).filter(DatasetImage.dataset_id == dataset_id).all():
            row.annotation_count = counts.get(row.image_id, 0)
    db.commit()
    return dataset_id
def _serialize_dataset_row(db: Session, row: Dataset,
                           *, training_count: Optional[int] = None,
                           model_count: Optional[int] = None,
                           user_map: Optional[Dict[str, Dict[str, Optional[str]]]] = None
                           ) -> Dict[str, Any]:
    """Serialize a single training dataset row"""
    from services.dataset_snapshot_service import split_warnings
    umap = user_map or {}
    creator = umap.get(row.created_by) or {}
    return {
        "dataset_id": row.dataset_id,
        "dataset_name": row.dataset_name,
        "target_code": row.target_code,
        "annotation_mode": row.annotation_mode or "segmentation",
        "label_source": row.label_source or "segmentation",
        "microscope_code": row.microscope_code,
        "image_count": row.image_count or 0,
        "train_count": row.train_count or 0,
        "val_count": row.val_count or 0,
        "test_count": row.test_count or 0,
        "object_count": row.object_count or 0,
        "version": row.version,
        "status": row.status,
        "description": row.description,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "created_by": row.created_by,
        "creator_username": creator.get("username"),
        "creator_full_name": creator.get("full_name"),
        "training_count": training_count if training_count is not None else 0,
        "model_count": model_count if model_count is not None else 0,
        "source_task_ids": row.source_task_ids or [],
        "label_rule": row.label_rule,
        "split_seed": row.split_seed,
        "split_by": row.split_by,
        "snapshot_md5": row.snapshot_md5,
        "content_md5": getattr(row, "content_md5", None),
        "warnings": split_warnings(row.train_count or 0, row.val_count or 0, row.test_count or 0),
        "snapshot_at": row.snapshot_at.isoformat() if row.snapshot_at else None,
    }
def list_datasets(db: Session, *,
                  target_code: Optional[str] = None,
                  status: Optional[str] = None,
                  keyword: Optional[str] = None,
                  created_by: Optional[str] = None,
                  sort_by: str = "created_at",
                  sort_order: str = "desc",
                  page: int = 1,
                  page_size: int = 20,
                  user: Optional[dict] = None) -> Dict[str, Any]:
    """List training datasets with pagination (filtering, sorting, creator display)

    Args:
        db: Session
        target_code: target class
        status: draft / published / archived
        keyword: dataset ID / name / creator
        created_by: creator user_id
        sort_by: created_at / dataset_name / image_count / version / status
        sort_order: asc / desc
        page: page number
        page_size: rows per page
    """
    q = db.query(Dataset)
    q = apply_dataset_scope(q, db, user)
    if target_code:
        q = q.filter(Dataset.target_code == target_code)
    if status:
        q = q.filter(Dataset.status == status)
    if created_by:
        q = q.filter(Dataset.created_by == created_by)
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
            Dataset.dataset_id.like(like),
            Dataset.dataset_name.like(like),
            Dataset.description.like(like),
        ]
        if creator_ids:
            keyword_filters.append(Dataset.created_by.in_(creator_ids))
        q = q.filter(or_(*keyword_filters))
    sort_cols = {
        "created_at": Dataset.created_at,
        "dataset_name": Dataset.dataset_name,
        "image_count": Dataset.image_count,
        "version": Dataset.version,
        "status": Dataset.status,
    }
    sort_col = sort_cols.get((sort_by or "created_at").strip(), Dataset.created_at)
    if (sort_order or "desc").lower() == "asc":
        q = q.order_by(sort_col.asc(), Dataset.id.asc())
    else:
        q = q.order_by(sort_col.desc(), Dataset.id.desc())
    total = q.count()
    rows = (
        q.offset(max(0, (page - 1) * page_size))
        .limit(page_size)
        .all()
    )
    ds_ids = [r.dataset_id for r in rows]
    train_counts: Dict[str, int] = {}
    model_counts: Dict[str, int] = {}
    if ds_ids:
        for did, cnt in db.query(
            TrainingJob.dataset_id, func.count(TrainingJob.id)
        ).filter(TrainingJob.dataset_id.in_(ds_ids)).group_by(
            TrainingJob.dataset_id
        ).all():
            train_counts[did] = int(cnt or 0)
        for did, cnt in db.query(
            ModelVersion.dataset_id, func.count(ModelVersion.id)
        ).filter(ModelVersion.dataset_id.in_(ds_ids)).group_by(
            ModelVersion.dataset_id
        ).all():
            model_counts[did] = int(cnt or 0)
    user_map = _resolve_user_display_map(
        db, [r.created_by for r in rows if r.created_by])
    items = [
        _serialize_dataset_row(
            db, r,
            training_count=train_counts.get(r.dataset_id, 0),
            model_count=model_counts.get(r.dataset_id, 0),
            user_map=user_map,
        )
        for r in rows
    ]
    return {"total": total, "page": page, "page_size": page_size, "items": items}
def get_dataset_detail(db: Session, dataset_id: str) -> Dict[str, Any]:
    """Dataset details (with split statistics and counts of linked training jobs/models)"""
    row = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not row:
        raise BizError(ERR_TASK_FAILED, "Dataset does not exist", http_status=404)
    training_count = db.query(TrainingJob).filter(
        TrainingJob.dataset_id == dataset_id).count()
    model_count = db.query(ModelVersion).filter(
        ModelVersion.dataset_id == dataset_id).count()
    user_map = _resolve_user_display_map(db, [row.created_by] if row.created_by else [])
    detail = _serialize_dataset_row(
        db, row,
        training_count=training_count,
        model_count=model_count,
        user_map=user_map,
    )
    split_rows = db.query(
        DatasetImage.split_type, func.count(DatasetImage.id)
    ).filter(DatasetImage.dataset_id == dataset_id).group_by(
        DatasetImage.split_type
    ).all()
    detail["split_stats"] = {s: int(c) for s, c in split_rows}
    if _is_classification_dataset(row):
        cls_rows = db.query(
            DatasetImage.class_name, func.count(DatasetImage.id)
        ).filter(
            DatasetImage.dataset_id == dataset_id,
            DatasetImage.class_name.isnot(None),
            DatasetImage.class_name != "",
        ).group_by(DatasetImage.class_name).all()
        detail["class_distribution"] = {c: int(n) for c, n in cls_rows if c}
    return detail
def batch_delete_datasets(db: Session, dataset_ids: List[str],
                          user: Optional[dict] = None) -> Dict[str, Any]:
    """Batch-delete training dataset records (source images and annotation objects are kept)

    Datasets referenced by training jobs or model versions cannot be deleted.

    Args:
        db: Session
        dataset_ids: list of dataset IDs
        user: current user (datasets without permission are recorded in denied)

    Returns:
        affected: number of rows deleted
        skipped: [{dataset_id, reason}]
        denied: dataset IDs the user may not delete
    """
    if not dataset_ids:
        return {"affected": 0, "skipped": [], "denied": []}
    ids = list({str(d).strip() for d in dataset_ids if d and str(d).strip()})
    skipped: List[Dict[str, str]] = []
    denied: List[str] = []
    to_delete: List[str] = []
    for did in ids:
        row = db.query(Dataset).filter(Dataset.dataset_id == did).first()
        if not row:
            continue
        if user is not None:
            try:
                ensure_user_can_access_dataset(db, user, did)
            except BizError:
                denied.append(did)
                continue
        train_cnt = db.query(TrainingJob).filter(
            TrainingJob.dataset_id == did).count()
        if train_cnt > 0:
            skipped.append({
                "dataset_id": did,
                "reason": f"Referenced by {train_cnt} training jobs",
            })
            continue
        model_cnt = db.query(ModelVersion).filter(
            ModelVersion.dataset_id == did).count()
        if model_cnt > 0:
            skipped.append({
                "dataset_id": did,
                "reason": f"Referenced by {model_cnt} model versions",
            })
            continue
        to_delete.append(did)
    reverted: List[str] = []
    if to_delete:
        source_tids = set()
        for ds in db.query(Dataset).filter(Dataset.dataset_id.in_(to_delete)).all():
            source_tids.update(str(t) for t in (ds.source_task_ids or []) if t)
        db.query(DatasetImage).filter(
            DatasetImage.dataset_id.in_(to_delete)
        ).delete(synchronize_session=False)
        db.query(Dataset).filter(
            Dataset.dataset_id.in_(to_delete)
        ).delete(synchronize_session=False)
        reverted = _revert_task_status_after_dataset_delete(db, source_tids)
        db.commit()
        logger.info("Batch delete of datasets affected=%d skipped=%d reverted=%s",
                    len(to_delete), len(skipped), reverted)
    return {"affected": len(to_delete), "skipped": skipped, "denied": denied,
            "reverted_tasks": reverted}


def _revert_task_status_after_dataset_delete(db: Session, task_ids: Set[str]) -> List[str]:
    """After deleting datasets: source annotation tasks no longer referenced by any dataset revert from "in_training_set" to "done" (no commit)

    Args:
        db: Session
        task_ids: source annotation task IDs of the deleted datasets
    """
    if not task_ids:
        return []
    still_used = set()
    for (srcs,) in db.query(Dataset.source_task_ids).filter(Dataset.source_task_ids.isnot(None)).all():
        still_used.update(str(t) for t in (srcs or []) if t)
    out: List[str] = []
    for task in db.query(AnnotationTask).filter(AnnotationTask.task_id.in_(list(task_ids))).all():
        if task.task_id not in still_used and (task.status or "") == "in_training_set":
            task.status = "done"
            out.append(task.task_id)
    return out
def upload_model_weights(db: Session, *, filename: str, content: bytes,
                         created_by: str) -> Dict[str, Any]:
    """Upload model weights to data/models/upload/ for register_model to reference

    Args:
        db: Session (placeholder only, for writing an audit table later)
        filename: original file name
        content: file bytes
        created_by: uploading user

    Returns:
        {upload_id, file_path, size_bytes}
    """
    _ = db
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in (".pt", ".pth", ".onnx"):
        raise BizError(ERR_ANNOTATION_INVALID, "Only .pt / .pth / .onnx weight files are supported")
    if not content:
        raise BizError(ERR_ANNOTATION_INVALID, "Weight file is empty")
    import config as app_config
    max_bytes = int(getattr(app_config, "MODEL_UPLOAD_MAX_BYTES", 600 * 1024 * 1024))
    if len(content) > max_bytes:
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Weight file exceeds the {max_bytes // (1024 * 1024)}MB limit",
        )

    upload_id = f"MU-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"
    save_name = "best.pt" if ext == ".pt" else f"weights{ext}"
    rel = os.path.join("models", "upload", upload_id, save_name).replace("\\", "/")
    abs_path = absolute_media_path(rel)
    ensure_dir(abs_path)
    with open(abs_path, "wb") as fp:
        fp.write(content)

    return {
        "upload_id": upload_id,
        "file_path": rel,
        "filename": save_name,
        "size_bytes": len(content),
        "created_by": created_by,
    }
def register_model(db: Session, *, model_name: str, version: str, model_type: str,
                   target_code: str, microscope_code: Optional[str],
                   file_path: str, dataset_id: Optional[str],
                   metrics: Dict[str, float], description: Optional[str],
                   created_by: str, published: bool = False,
                   research_group_id: Optional[str] = None,
                   visibility: Optional[str] = None,
                   metric_entries: Optional[List[Dict[str, Any]]] = None,
                   is_mock: bool = False) -> str:
    """Register a new model version

    Model card Dice/IoU/precision/recall are written only by test-set evaluation; no card columns are written here.
    metric_entries are metric provenance entries; if omitted, values in metrics are recorded as "entered by the user at registration".

    Arguments are the same as the ModelVersion fields; is_mock marks a simulated training output

    Returns:
        model_id
    """
    from services.research_group_service import user_group_ids
    from models.mysql.annotation import DatasetImage
    from models.mysql.image import Image
    from utils.image_io import absolute_media_path, normalize_media_rel_path
    from utils.errors import BizError, ERR_ANNOTATION_INVALID
    from utils.model_path_util import is_allowed_model_storage_path

    safe_path = normalize_media_rel_path(file_path)
    if not is_allowed_model_storage_path(safe_path):
        raise BizError(
            ERR_ANNOTATION_INVALID,
            "Model weight path must be models/upload/... or a training output models/TR-.../...",
        )
    abs_weights = absolute_media_path(safe_path)
    if not os.path.isfile(abs_weights):
        raise BizError(ERR_ANNOTATION_INVALID, "Model weight file does not exist; upload it first")
    file_path = safe_path

    gid = (research_group_id or "").strip() or None
    if not gid and dataset_id:
        row = (
            db.query(Image.research_group_id)
            .join(DatasetImage, DatasetImage.image_id == Image.image_id)
            .filter(DatasetImage.dataset_id == dataset_id, Image.research_group_id.isnot(None))
            .first()
        )
        if row and row[0]:
            gid = row[0]
    if not gid and created_by:
        gids = user_group_ids(db, created_by)
        gid = gids[0] if gids else None
    vis = (visibility or "group").strip().lower()
    if vis not in ("private", "group", "public"):
        vis = "group"
    model_id = f"{model_name}__{version}"
    from services.model_metrics_service import SOURCE_USER, metric_entries as build_entries
    entries = list(metric_entries) if metric_entries is not None else build_entries(
        metrics or {}, source=SOURCE_USER)
    db.add(ModelVersion(
        model_id=model_id,
        model_name=model_name,
        version=version,
        model_type=model_type,
        target_code=target_code,
        microscope_code=microscope_code,
        file_path=file_path,
        dataset_id=dataset_id,
        metrics_json={"entries": entries},
        is_mock=bool(is_mock),
        train_image_count=metrics.get("train_count"),
        published=published,
        research_group_id=gid,
        visibility=vis,
        description=description,
        created_by=created_by,
    ))
    db.commit()
    from services import xal_model_sync
    sync_info = xal_model_sync.maybe_sync_on_register(db, model_id)
    if sync_info:
        logger.info("Model synced to model service model=%s xal=%s", model_id, sync_info.get("xal_server_model_id"))
    return model_id
def _infer_dataset_labels(db: Session, image_ids: List[str]) -> str:
    """Infer training classes from image annotation objects (comma-separated class_name)"""
    ids = [str(i).strip() for i in (image_ids or []) if i and str(i).strip()]
    names: set = set()
    if not ids:
        return ""
    filt = _trainable_object_filter()
    for chunk in _chunked(ids):
        rows = (
            db.query(DetectedObject.class_name)
            .filter(DetectedObject.image_id.in_(chunk), filt)
            .distinct()
            .all()
        )
        for row in rows:
            cn = (row[0] or "").strip() if row else ""
            if cn:
                names.add(cn)
    return ",".join(sorted(names))
def _infer_classification_labels(db: Session, task_id: str,
                                 image_ids: List[str]) -> str:
    """Infer the list of training classes from whole-image classification labels"""
    rows = (db.query(ImageClassLabel.class_name)
            .filter(ImageClassLabel.task_id == task_id,
                    ImageClassLabel.image_id.in_(image_ids))
            .all())
    names = sorted({(r[0] or "").strip() for r in rows if r and (r[0] or "").strip()})
    return ",".join(names)
