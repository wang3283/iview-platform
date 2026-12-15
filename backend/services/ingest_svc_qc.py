"""ingest_svc_qc — split from ingest_service (behavior unchanged)"""
import csv
import io
import json
import os
import re
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional
import unicodedata
import cv2
import numpy as np
from PIL import Image as PilImage
from sqlalchemy.orm import Session
from models.mysql.image import Image, ImageQuality, ImageScale, ImageVersion
from services.image_service import get_inference_image_abs
from utils.database.mysql_db import SessionLocal
from utils.errors import BizError, ERR_IMAGE_FORMAT, ERR_IMAGE_NOT_FOUND, ERR_IMAGE_TOO_LARGE, ERR_PARAM_INVALID
from utils.json_util import json_safe
from utils.image_io import (
    absolute_media_path,
    ensure_dir,
    gen_image_id,
    imread_bgr,
    imread_gray,
    make_thumbnail,
    normalize_raster_to_png,
    probe_image,
    save_uploaded,
    sync_media_to_minio,
    normalize_media_rel_path,
)
from utils.log_util import get_logger
from utils.scale_util import build_scale
from utils.scale_ocr import ocr_scale_label_from_path
from utils.sample_tags import build_sample_tags_from_metadata
try:
    import imagehash  # type: ignore
    _HAS_IMAGEHASH = True
except Exception:  # pragma: no cover
    _HAS_IMAGEHASH = False
import config

from services.ingest_svc_common import _hamming_distance

def run_iqa(db: Session, image_id: str,
            model_id: str = "iqa-baseline-v1") -> Dict[str, Any]:
    """Image quality IQA scoring (heuristic by default, optional deep learning weights)

    Args:
        db: Session
        image_id: image ID
        model_id: IQA model version to use
    Returns:
        {iqa_score, iqa_model_id, fallback, method, notes}
    """
    from sqlalchemy.exc import IntegrityError
    from utils.iqa_scorer import score_image

    img = db.query(Image).filter(Image.image_id == image_id).first()
    if not img:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Image not found", http_status=404)
    record = db.query(ImageQuality).filter(ImageQuality.image_id == image_id).first()
    if not record:
        record = ImageQuality(image_id=image_id)
        db.add(record)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            record = db.query(ImageQuality).filter(
                ImageQuality.image_id == image_id).first()
            if not record:
                raise
    metrics = {
        "sharpness_score": record.sharpness_score,
        "contrast_score": record.contrast_score,
        "brightness_score": record.brightness_score,
        "noise_score": record.noise_score,
    }
    result = score_image(absolute_media_path(img.file_path), metrics, model_id=model_id)
    if not any(v is not None for v in metrics.values()):
        from utils.iqa_scorer import _compute_metrics_from_image
        computed = _compute_metrics_from_image(absolute_media_path(img.file_path))
        record.sharpness_score = computed.get("sharpness_score")
        record.contrast_score = computed.get("contrast_score")
        record.brightness_score = computed.get("brightness_score")
        record.noise_score = computed.get("noise_score")
        result = score_image(absolute_media_path(img.file_path), computed, model_id=model_id)
    record.iqa_score = result["iqa_score"]
    record.iqa_model_id = result.get("iqa_model_id") or model_id
    db.commit()
    return result

def find_duplicates(db: Session, image_id: str,
                    threshold: int = 6) -> Dict[str, Any]:
    """Find images similar to the given image based on pHash.

    Args:
        db: Session
        image_id: image ID
        threshold: Hamming distance threshold
    Returns:
        {anchor, candidates: [{image_id, distance}]}
    """
    record = db.query(ImageQuality).filter(ImageQuality.image_id == image_id).first()
    if not record or not record.phash:
        return {"anchor": image_id, "candidates": []}
    others = (db.query(ImageQuality.image_id, ImageQuality.phash)
              .filter(ImageQuality.phash.isnot(None),
                      ImageQuality.image_id != image_id)
              .all())
    cands: List[Dict[str, Any]] = []
    for other_id, other_hash in others:
        dist = _hamming_distance(record.phash, other_hash)
        if dist <= threshold:
            cands.append({"image_id": other_id, "distance": dist})
    cands.sort(key=lambda x: x["distance"])
    return {"anchor": image_id, "phash": record.phash, "candidates": cands}

def get_qc_report(db: Session, image_ids: List[str]) -> Dict[str, Any]:
    """Generate a batch QC report

    Args:
        db: Session
        image_ids: list of image IDs

    Returns:
        {summary, items}
    """
    items = (db.query(Image, ImageQuality, ImageScale)
              .outerjoin(ImageQuality, ImageQuality.image_id == Image.image_id)
              .outerjoin(ImageScale, ImageScale.image_id == Image.image_id)
              .filter(Image.image_id.in_(image_ids))
              .all())
    rows = []
    pass_n = need_n = not_n = 0
    for img, q, s in items:
        status_label = q.quality_status if q else "pending"
        if status_label == "pass":
            pass_n += 1
        elif status_label == "need_check":
            need_n += 1
        elif status_label == "not_recommended":
            not_n += 1
        rows.append({
            "image_id": img.image_id,
            "image_name": img.image_name,
            "quality_status": status_label,
            "has_scale_bar": q.has_scale_bar if q else None,
            "metadata_complete": q.metadata_complete if q else None,
            "is_calibrated": bool(s and s.pixel_size_um),
        })
    return {
        "summary": {
            "total": len(rows),
            "pass": pass_n,
            "need_check": need_n,
            "not_recommended": not_n,
        },
        "items": rows,
    }

def export_qc_report_csv(db: Session, image_ids: List[str]) -> str:
    """Export a batch QC report as CSV

    Args:
        db: Session
        image_ids: list of image IDs

    Returns:
        path relative to data/
    """
    if not image_ids:
        raise BizError(ERR_IMAGE_NOT_FOUND, "Select at least one image", http_status=400)
    report = get_qc_report(db, image_ids)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    rel = os.path.join("exports", "qc", f"qc_report_{ts}.csv")
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    summary = report.get("summary") or {}
    with open(abs_path, "w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(["# QC Summary"])
        writer.writerow(["total", summary.get("total", 0)])
        writer.writerow(["pass", summary.get("pass", 0)])
        writer.writerow(["need_check", summary.get("need_check", 0)])
        writer.writerow(["not_recommended", summary.get("not_recommended", 0)])
        writer.writerow([])
        writer.writerow([
            "image_id", "image_name", "quality_status",
            "has_scale_bar", "metadata_complete", "is_calibrated",
        ])
        for row in report.get("items") or []:
            writer.writerow([
                row.get("image_id"),
                row.get("image_name"),
                row.get("quality_status"),
                row.get("has_scale_bar"),
                row.get("metadata_complete"),
                row.get("is_calibrated"),
            ])
    sync_media_to_minio(rel)
    return rel

