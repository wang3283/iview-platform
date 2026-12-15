"""ingest_svc_history — split from ingest_service (behavior unchanged)"""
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

from services.ingest_svc_meta import build_upload_filename_map
from services.ingest_svc_labels import import_labels_after_upload

def gen_upload_batch_id() -> str:
    """Generate an upload batch ID"""
    return f"UB-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:8]}"

_LEGACY_BATCH_ID_RE = re.compile(r"^LEG-(.+)-(\d{12})$")

def parse_legacy_batch_id(batch_id: str) -> Optional[tuple]:
    """Parse a LEG-{user_id}-{YYYYMMDDHHmm} batch ID

    user_id may itself contain '-' (e.g. U-admin-0001), so a plain split is not enough.
    """
    m = _LEGACY_BATCH_ID_RE.match((batch_id or "").strip())
    if not m:
        return None
    return m.group(1), m.group(2)

def _distinct_csv(values: List[str]) -> str:
    """Join distinct values with commas"""
    seen: List[str] = []
    for raw in values or []:
        text = (raw or "").strip()
        if text and text not in seen:
            seen.append(text)
    return ",".join(seen)

def _infer_upload_source_mode(raw_payload: List[tuple]) -> str:
    """Infer the source type from the raw uploaded files"""
    names = [(n or "").lower() for n, _ in raw_payload or []]
    if not names:
        return "files"
    zip_cnt = sum(1 for n in names if n.endswith(".zip"))
    if zip_cnt == len(names):
        return "zip"
    if zip_cnt > 0:
        return "mixed"
    return "files"

def record_upload_batch(
    db: Session,
    *,
    batch_id: str,
    creator_id: str,
    image_ids: List[str],
    raw_payload: List[tuple],
    expanded_files: List[tuple],
    metadata: Dict[str, Any],
    inline_label_count: int = 0,
    label_import: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Record summary info of one bulk upload"""
    from models.mysql.upload_batch import UploadBatch

    exts: List[str] = []
    micros: List[str] = []
    samples: List[str] = []
    species_list: List[str] = []
    organ_list: List[str] = []
    tissues: List[str] = []
    for iid in image_ids or []:
        img = db.query(Image).filter(Image.image_id == iid).first()
        if not img:
            continue
        if img.image_name and "." in img.image_name:
            exts.append(os.path.splitext(img.image_name)[1].lower().lstrip("."))
        if img.microscope_code:
            micros.append(img.microscope_code)
        if img.sample_type_code:
            samples.append(img.sample_type_code)
        if img.species:
            species_list.append(img.species)
        if img.organ:
            organ_list.append(img.organ)
        if img.tissue:
            tissues.append(img.tissue)

    has_labels = False
    labeled_image_count = 0
    label_object_count = 0
    label_task_id = None
    label_task_name = None
    if label_import and not label_import.get("error"):
        has_labels = True
        labeled_image_count = int(label_import.get("matched_images") or 0)
        label_object_count = int(label_import.get("imported") or 0)
        label_task_id = label_import.get("task_id")
        label_task_name = metadata.get("label_task_name")

    row = UploadBatch(
        batch_id=batch_id,
        creator_id=creator_id or "unknown",
        research_group_id=(metadata.get("research_group_id") or None),
        project_id=(metadata.get("project_id") or None),
        image_count=len(image_ids or []),
        raw_file_count=len(raw_payload or []),
        expanded_image_count=len(expanded_files or []),
        microscope_codes=_distinct_csv(micros),
        sample_type_codes=_distinct_csv(samples),
        file_extensions=_distinct_csv(exts),
        species=_distinct_csv(species_list).replace(",", ", "),
        organ=_distinct_csv(organ_list).replace(",", ", "),
        tissue=_distinct_csv(tissues).replace(",", ", "),
        source_mode=_infer_upload_source_mode(raw_payload),
        has_labels=has_labels,
        labeled_image_count=labeled_image_count,
        label_object_count=label_object_count,
        label_task_id=label_task_id,
        label_task_name=label_task_name,
        inline_label_count=int(inline_label_count or 0),
        image_ids_json=image_ids or [],
    )
    db.add(row)
    db.commit()
    return {"batch_id": batch_id}

def update_upload_batch_labels(
    db: Session,
    batch_id: Optional[str],
    label_result: Dict[str, Any],
    task_name: Optional[str] = None,
) -> None:
    """Write back the batch annotation status after annotation import succeeds"""
    if not batch_id or not label_result or label_result.get("error"):
        return
    from models.mysql.upload_batch import UploadBatch

    row = db.query(UploadBatch).filter(
        UploadBatch.batch_id == batch_id).first()
    if not row:
        return
    row.has_labels = True
    row.labeled_image_count = max(
        int(row.labeled_image_count or 0),
        int(label_result.get("matched_images") or 0),
    )
    row.label_object_count = max(
        int(row.label_object_count or 0),
        int(label_result.get("imported") or 0),
    )
    row.label_task_id = label_result.get("task_id") or row.label_task_id
    if task_name:
        row.label_task_name = task_name
    db.commit()

def _resolve_upload_user_map(db: Session, user_ids: List[str]) -> Dict[str, Dict[str, str]]:
    """Resolve display names of uploaders in bulk"""
    from models.mysql.user import User

    ids = [u for u in set(user_ids or []) if u]
    if not ids:
        return {}
    rows = db.query(User).filter(User.user_id.in_(ids)).all()
    out: Dict[str, Dict[str, str]] = {}
    for u in rows:
        out[u.user_id] = {
            "username": u.username,
            "full_name": u.full_name,
        }
    return out

def _upload_history_row(
    *,
    batch_id: str,
    creator_id: str,
    image_count: int,
    created_at,
    microscope_codes: str = "",
    sample_type_codes: str = "",
    file_extensions: str = "",
    species: str = "",
    organ: str = "",
    tissue: str = "",
    source_mode: str = "files",
    has_labels: bool = False,
    labeled_image_count: int = 0,
    label_object_count: int = 0,
    label_task_id: Optional[str] = None,
    label_task_name: Optional[str] = None,
    raw_file_count: int = 0,
    expanded_image_count: int = 0,
    inline_label_count: int = 0,
    is_legacy: bool = False,
    project_id: Optional[str] = None,
    project_name: Optional[str] = None,
) -> Dict[str, Any]:
    """Unify the history upload entry structure"""
    created_iso = None
    if created_at:
        created_iso = created_at.isoformat() if hasattr(
            created_at, "isoformat") else str(created_at)
    label_status = "none"
    if has_labels or labeled_image_count > 0:
        if labeled_image_count >= image_count and image_count > 0:
            label_status = "full"
        else:
            label_status = "partial"
    return {
        "batch_id": batch_id,
        "creator_id": creator_id,
        "image_count": int(image_count or 0),
        "created_at": created_iso,
        "microscope_codes": microscope_codes or "",
        "sample_type_codes": sample_type_codes or "",
        "file_extensions": file_extensions or "",
        "species": species or "",
        "organ": organ or "",
        "tissue": tissue or "",
        "source_mode": source_mode or "files",
        "has_labels": bool(has_labels or labeled_image_count > 0),
        "labeled_image_count": int(labeled_image_count or 0),
        "label_object_count": int(label_object_count or 0),
        "label_task_id": label_task_id,
        "label_task_name": label_task_name,
        "raw_file_count": int(raw_file_count or 0),
        "expanded_image_count": int(expanded_image_count or image_count or 0),
        "inline_label_count": int(inline_label_count or 0),
        "is_legacy": bool(is_legacy),
        "label_status": label_status,
        "project_id": project_id,
        "project_name": project_name,
    }

def _fetch_legacy_upload_sessions(
    db: Session,
    creator_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Aggregate legacy uploads from the image table (records without upload_batch_id)"""
    from sqlalchemy import text

    params: Dict[str, Any] = {}
    creator_clause = ""
    if creator_id:
        creator_clause = " AND i.upload_user = :creator_id "
        params["creator_id"] = creator_id

    sql = text(f"""
        SELECT
          CONCAT('LEG-', g.upload_user, '-', DATE_FORMAT(g.created_at, '%Y%m%d%H%i')) AS batch_id,
          g.upload_user AS creator_id,
          g.image_count,
          g.created_at,
          g.microscope_codes,
          g.sample_type_codes,
          g.file_extensions,
          g.species,
          g.organ,
          g.tissue,
          COALESCE(l.labeled_image_count, 0) AS labeled_image_count
        FROM (
            SELECT
              i.upload_user,
              DATE_FORMAT(i.upload_time, '%Y-%m-%d %H:%i') AS time_bucket,
              COUNT(*) AS image_count,
              MIN(i.upload_time) AS created_at,
              GROUP_CONCAT(DISTINCT i.microscope_code ORDER BY i.microscope_code) AS microscope_codes,
              GROUP_CONCAT(DISTINCT i.sample_type_code ORDER BY i.sample_type_code) AS sample_type_codes,
              GROUP_CONCAT(DISTINCT LOWER(SUBSTRING_INDEX(i.image_name, '.', -1)) ORDER BY 1) AS file_extensions,
              GROUP_CONCAT(DISTINCT NULLIF(i.species, '') ORDER BY i.species SEPARATOR ', ') AS species,
              GROUP_CONCAT(DISTINCT NULLIF(i.organ, '') ORDER BY i.organ SEPARATOR ', ') AS organ,
              GROUP_CONCAT(DISTINCT NULLIF(i.tissue, '') ORDER BY i.tissue SEPARATOR ', ') AS tissue
            FROM image i
            WHERE (i.upload_batch_id IS NULL OR i.upload_batch_id = '')
              {creator_clause}
            GROUP BY i.upload_user, DATE_FORMAT(i.upload_time, '%Y-%m-%d %H:%i')
        ) g
        LEFT JOIN (
            SELECT
              i2.upload_user,
              DATE_FORMAT(i2.upload_time, '%Y-%m-%d %H:%i') AS time_bucket,
              COUNT(DISTINCT d.image_id) AS labeled_image_count
            FROM image i2
            JOIN detected_object d ON d.image_id = i2.image_id
            WHERE (i2.upload_batch_id IS NULL OR i2.upload_batch_id = '')
            GROUP BY i2.upload_user, DATE_FORMAT(i2.upload_time, '%Y-%m-%d %H:%i')
        ) l ON l.upload_user = g.upload_user AND l.time_bucket = g.time_bucket
        ORDER BY g.created_at DESC
        LIMIT 300
    """)
    rows = db.execute(sql, params).fetchall()
    items: List[Dict[str, Any]] = []
    for row in rows:
        labeled = int(row.labeled_image_count or 0)
        items.append(_upload_history_row(
            batch_id=row.batch_id,
            creator_id=row.creator_id,
            image_count=int(row.image_count or 0),
            created_at=row.created_at,
            microscope_codes=row.microscope_codes or "",
            sample_type_codes=row.sample_type_codes or "",
            file_extensions=row.file_extensions or "",
            species=row.species or "",
            organ=getattr(row, "organ", None) or "",
            tissue=row.tissue or "",
            source_mode="files",
            has_labels=labeled > 0,
            labeled_image_count=labeled,
            is_legacy=True,
        ))
    return items

def list_upload_history(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    creator_id: Optional[str] = None,
    scope: str = "all",
    current_user_id: Optional[str] = None,
    keyword: Optional[str] = None,
    label_status: Optional[str] = None,
    source_mode: Optional[str] = None,
    microscope: Optional[str] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> Dict[str, Any]:
    """Page through upload batch history (legacy data aggregated by minute), with filtering and sorting"""
    from models.mysql.upload_batch import UploadBatch

    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    filter_creator = creator_id
    if scope == "mine" and current_user_id:
        filter_creator = current_user_id

    items: List[Dict[str, Any]] = []
    q = db.query(UploadBatch).order_by(UploadBatch.created_at.desc())
    if filter_creator:
        q = q.filter(UploadBatch.creator_id == filter_creator)
    for row in q.limit(500).all():
        items.append(_upload_history_row(
            batch_id=row.batch_id,
            creator_id=row.creator_id,
            image_count=row.image_count or 0,
            created_at=row.created_at,
            microscope_codes=row.microscope_codes or "",
            sample_type_codes=row.sample_type_codes or "",
            file_extensions=row.file_extensions or "",
            species=row.species or "",
            organ=getattr(row, "organ", None) or "",
            tissue=row.tissue or "",
            source_mode=row.source_mode or "files",
            has_labels=bool(row.has_labels),
            labeled_image_count=row.labeled_image_count or 0,
            label_object_count=row.label_object_count or 0,
            label_task_id=row.label_task_id,
            label_task_name=row.label_task_name,
            raw_file_count=row.raw_file_count or 0,
            expanded_image_count=row.expanded_image_count or row.image_count or 0,
            inline_label_count=row.inline_label_count or 0,
            is_legacy=False,
            project_id=getattr(row, "project_id", None),
        ))

    items.extend(_fetch_legacy_upload_sessions(db, filter_creator))
    dismissed = _dismissed_batch_id_set(db)
    if dismissed:
        items = [i for i in items if i.get("batch_id") not in dismissed]

    user_map = _resolve_upload_user_map(
        db, [r.get("creator_id") for r in items if r.get("creator_id")])
    from services import research_group_service
    project_ids = {r.get("project_id") for r in items if r.get("project_id")}
    project_map = research_group_service.project_name_map(db, project_ids)
    for row in items:
        u = user_map.get(row.get("creator_id")) or {}
        row["creator_username"] = u.get("username")
        row["creator_full_name"] = u.get("full_name")
        pid = row.get("project_id")
        if pid:
            row["project_name"] = project_map.get(pid)

    kw = (keyword or "").strip().lower()
    if kw:
        def _match_keyword(row: Dict[str, Any]) -> bool:
            parts = [
                row.get("batch_id") or "",
                row.get("creator_id") or "",
                row.get("creator_username") or "",
                row.get("creator_full_name") or "",
                row.get("species") or "",
                row.get("organ") or "",
                row.get("tissue") or "",
                row.get("microscope_codes") or "",
                row.get("sample_type_codes") or "",
            ]
            blob = " ".join(parts).lower()
            return kw in blob

        items = [i for i in items if _match_keyword(i)]

    ls = (label_status or "").strip().lower()
    if ls in ("none", "partial", "full"):
        items = [i for i in items if (i.get("label_status") or "none") == ls]

    sm = (source_mode or "").strip().lower()
    if sm in ("files", "zip", "mixed"):
        items = [i for i in items if (i.get("source_mode") or "files") == sm]

    mc = (microscope or "").strip().lower()
    if mc:
        items = [
            i for i in items
            if mc in (i.get("microscope_codes") or "").lower()
        ]

    reverse = (sort_order or "desc").lower() != "asc"
    sort_key = (sort_by or "created_at").strip().lower()
    if sort_key == "image_count":
        items.sort(key=lambda x: int(x.get("image_count") or 0), reverse=reverse)
    elif sort_key == "uploader":
        items.sort(
            key=lambda x: (
                (x.get("creator_full_name") or x.get("creator_username") or x.get("creator_id") or "")
            ).lower(),
            reverse=reverse,
        )
    elif sort_key == "label_status":
        order_map = {"none": 0, "partial": 1, "full": 2}
        items.sort(
            key=lambda x: order_map.get(x.get("label_status") or "none", 0),
            reverse=reverse,
        )
    else:
        items.sort(key=lambda x: x.get("created_at") or "", reverse=reverse)

    total = len(items)
    start = (page - 1) * page_size
    page_items = items[start:start + page_size]

    return {
        "items": page_items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }

def get_upload_history_detail(
    db: Session,
    batch_id: str,
) -> Dict[str, Any]:
    """Query details of a single upload batch"""
    from models.mysql.upload_batch import UploadBatch
    from sqlalchemy import text

    if batch_id.startswith("LEG-"):
        parsed = parse_legacy_batch_id(batch_id)
        if not parsed:
            raise BizError(ERR_PARAM_INVALID, "Invalid batch ID", http_status=400)
        creator, minute_key = parsed
        dt = datetime.strptime(minute_key, "%Y%m%d%H%M")
        bucket = dt.strftime("%Y-%m-%d %H:%M")
        rows = db.execute(text("""
            SELECT image_id, image_name, upload_time, microscope_code, sample_type_code, status
            FROM image
            WHERE upload_user = :uid
              AND DATE_FORMAT(upload_time, '%Y-%m-%d %H:%i') = :bucket
              AND (upload_batch_id IS NULL OR upload_batch_id = '')
            ORDER BY upload_time
        """), {"uid": creator, "bucket": bucket}).fetchall()
        if not rows:
            raise BizError(ERR_PARAM_INVALID, "Batch not found", http_status=404)
        summary = _fetch_legacy_upload_sessions(db, creator)
        hit = next((s for s in summary if s["batch_id"] == batch_id), None)
        if not hit:
            hit = _upload_history_row(
                batch_id=batch_id,
                creator_id=creator,
                image_count=len(rows),
                created_at=rows[0].upload_time,
                is_legacy=True,
            )
        user_map = _resolve_upload_user_map(db, [creator])
        u = user_map.get(creator) or {}
        hit["creator_username"] = u.get("username")
        hit["creator_full_name"] = u.get("full_name")
        hit["images"] = [{
            "image_id": r.image_id,
            "image_name": r.image_name,
            "upload_time": r.upload_time.isoformat() if r.upload_time else None,
            "microscope_code": r.microscope_code,
            "sample_type_code": r.sample_type_code,
            "status": r.status,
        } for r in rows]
        return hit

    row = db.query(UploadBatch).filter(
        UploadBatch.batch_id == batch_id).first()
    if not row:
        raise BizError(ERR_PARAM_INVALID, "Batch not found", http_status=404)
    data = _upload_history_row(
        batch_id=row.batch_id,
        creator_id=row.creator_id,
        image_count=row.image_count or 0,
        created_at=row.created_at,
        microscope_codes=row.microscope_codes or "",
        sample_type_codes=row.sample_type_codes or "",
        file_extensions=row.file_extensions or "",
        species=row.species or "",
        organ=getattr(row, "organ", None) or "",
        tissue=row.tissue or "",
        source_mode=row.source_mode or "files",
        has_labels=bool(row.has_labels),
        labeled_image_count=row.labeled_image_count or 0,
        label_object_count=row.label_object_count or 0,
        label_task_id=row.label_task_id,
        label_task_name=row.label_task_name,
        raw_file_count=row.raw_file_count or 0,
        expanded_image_count=row.expanded_image_count or row.image_count or 0,
        inline_label_count=row.inline_label_count or 0,
        is_legacy=False,
        project_id=getattr(row, "project_id", None),
    )
    user_map = _resolve_upload_user_map(db, [row.creator_id])
    u = user_map.get(row.creator_id) or {}
    data["creator_username"] = u.get("username")
    data["creator_full_name"] = u.get("full_name")
    if data.get("project_id"):
        from services import research_group_service
        pmap = research_group_service.project_name_map(db, {data["project_id"]})
        data["project_name"] = pmap.get(data["project_id"])
    image_ids = row.image_ids_json or []
    if image_ids:
        imgs = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
        id_order = {iid: idx for idx, iid in enumerate(image_ids)}
        imgs.sort(key=lambda x: id_order.get(x.image_id, 9999))
        data["images"] = [{
            "image_id": img.image_id,
            "image_name": img.image_name,
            "upload_time": img.upload_time.isoformat() if img.upload_time else None,
            "microscope_code": img.microscope_code,
            "sample_type_code": img.sample_type_code,
            "status": img.status,
            "project_id": img.project_id,
        } for img in imgs]
    else:
        data["images"] = []
    return data

def collect_batch_image_pairs(
    db: Session,
    batch_ids: List[str],
) -> List[tuple]:
    """Collect (image_name, image_id) pairs across several upload batches"""
    pairs: List[tuple] = []
    seen: set = set()
    for batch_id in batch_ids or []:
        bid = (batch_id or "").strip()
        if not bid:
            continue
        detail = get_upload_history_detail(db, bid)
        for img in detail.get("images") or []:
            image_id = (img.get("image_id") or "").strip()
            image_name = (img.get("image_name") or "").strip()
            if not image_id or image_id in seen:
                continue
            seen.add(image_id)
            pairs.append((image_name, image_id))
    return pairs

def import_labels_for_batches(
    db: Session,
    *,
    batch_ids: List[str],
    label_filename: str,
    label_content: bytes,
    task_id: Optional[str] = None,
    task_name: str = "Upload batch annotations",
    target_codes: str = "",
    creator_id: str = "unknown",
) -> Dict[str, Any]:
    """Import LabelMe JSON / ZIP separately for already uploaded history batches"""
    ids = [(b or "").strip() for b in (batch_ids or []) if (b or "").strip()]
    if not ids:
        raise BizError(ERR_PARAM_INVALID, "Select at least one upload batch", http_status=400)
    pairs = collect_batch_image_pairs(db, ids)
    if not pairs:
        raise BizError(ERR_PARAM_INVALID, "The selected batches contain no images", http_status=400)
    filename_map = build_upload_filename_map(pairs)
    upload_batch_id = None
    if len(ids) == 1 and not ids[0].startswith("LEG-"):
        upload_batch_id = ids[0]
    return import_labels_after_upload(
        db,
        label_filename=label_filename or "labels.json",
        label_content=label_content,
        filename_map=filename_map,
        task_id=task_id,
        task_name=task_name,
        target_codes=target_codes,
        creator_id=creator_id,
        upload_batch_id=upload_batch_id,
        batch_ids=ids,
    )

def _dismissed_batch_id_set(db: Session) -> set:
    """Set of hidden upload batch IDs"""
    from models.mysql.upload_batch_dismiss import UploadBatchDismiss

    rows = db.query(UploadBatchDismiss.batch_id).all()
    return {str(r[0]) for r in rows if r and r[0]}

def _can_manage_upload_batch(
    creator_id: Optional[str],
    operator_id: str,
    is_admin: bool = False,
) -> bool:
    """Whether managing upload history records is allowed"""
    if is_admin:
        return True
    return bool(creator_id and operator_id and creator_id == operator_id)

def delete_upload_history_records(
    db: Session,
    *,
    batch_ids: List[str],
    operator_id: str,
    is_admin: bool = False,
) -> Dict[str, Any]:
    """Delete/hide history upload records (images in the image library are kept)"""
    from models.mysql.upload_batch import UploadBatch
    from models.mysql.upload_batch_dismiss import UploadBatchDismiss

    removed: List[str] = []
    skipped: List[Dict[str, str]] = []
    for raw in batch_ids or []:
        batch_id = (raw or "").strip()
        if not batch_id:
            continue
        creator_id = None
        if batch_id.startswith("LEG-"):
            parsed = parse_legacy_batch_id(batch_id)
            if parsed:
                creator_id = parsed[0]
        else:
            row = db.query(UploadBatch).filter(
                UploadBatch.batch_id == batch_id).first()
            creator_id = row.creator_id if row else None
        if not _can_manage_upload_batch(creator_id, operator_id, is_admin):
            skipped.append({"batch_id": batch_id, "reason": "forbidden"})
            continue
        if batch_id.startswith("LEG-"):
            hit = db.query(UploadBatchDismiss).filter(
                UploadBatchDismiss.batch_id == batch_id).first()
            if not hit:
                db.add(UploadBatchDismiss(
                    batch_id=batch_id,
                    dismissed_by=operator_id,
                ))
            removed.append(batch_id)
            continue
        row = db.query(UploadBatch).filter(
            UploadBatch.batch_id == batch_id).first()
        if not row:
            skipped.append({"batch_id": batch_id, "reason": "not_found"})
            continue
        db.query(Image).filter(Image.upload_batch_id == batch_id).update(
            {Image.upload_batch_id: None},
            synchronize_session=False,
        )
        db.delete(row)
        removed.append(batch_id)
    db.commit()
    return {"removed": removed, "skipped": skipped, "removed_count": len(removed)}

