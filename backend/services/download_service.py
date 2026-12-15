import csv
import io
import json
import os
import re
import shutil
import tempfile
import uuid
import zipfile
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.analysis import DetectedObject
from models.mysql.image import Image
from models.mysql.project import Project
from models.mysql.upload_batch import UploadBatch
from services import research_group_service
from services.annotation_export import write_annotations_only
from utils.errors import BizError, ERR_NOT_FOUND, ERR_PARAM_INVALID, ERR_UNAUTHORIZED
from utils.image_io import absolute_media_path
from utils.log_util import get_logger


logger = get_logger("download_service")

DOWNLOAD_MAX_IMAGES = 2000
_SAFE_NAME_RE = re.compile(r"[^\w\-.]+", re.UNICODE)


def _resolve_bucket_key(rel_path: str) -> Optional[str]:
    """Resolve the MinIO bucket key from a path relative to data/"""
    from utils.image_io import _resolve_bucket_key as _rk
    return _rk(rel_path)


def _safe_filename(name: str, fallback: str = "file") -> str:
    """Sanitize a file name, keeping the extension"""
    base = os.path.basename(name or fallback)
    stem, ext = os.path.splitext(base)
    stem = _SAFE_NAME_RE.sub("_", stem).strip("._") or fallback
    return f"{stem}{ext}" if ext else stem


def _legacy_batch_id(img: Image) -> str:
    """Without upload_batch_id, aggregate by upload minute into a LEG batch ID"""
    if img.upload_batch_id:
        return img.upload_batch_id
    if img.upload_user and img.upload_time:
        return (
            f"LEG-{img.upload_user}-"
            f"{img.upload_time.strftime('%Y%m%d%H%M')}"
        )
    return "__unbatched__"


def ensure_user_can_access_project(db: Session, user: Optional[dict], project_id: str) -> Project:
    """Check whether the current user can access the given project"""
    proj = db.query(Project).filter(Project.project_id == project_id).first()
    if not proj:
        raise BizError(ERR_NOT_FOUND, "Project does not exist", http_status=404)
    if research_group_service.is_platform_operator(user):
        return proj
    uid = (user or {}).get("user_id") or ""
    gids = research_group_service.user_group_ids(db, uid)
    if not gids or (proj.research_group_id and proj.research_group_id not in gids):
        raise BizError(ERR_UNAUTHORIZED, "No permission to access this project", http_status=403)
    return proj


def _scoped_project_images(db: Session, user: Optional[dict], project_id: str) -> List[Image]:
    """Query all images in the project visible to the current user"""
    ensure_user_can_access_project(db, user, project_id)
    q = db.query(Image).filter(Image.project_id == project_id)
    q = research_group_service.apply_group_scope(q, db, user)
    return q.order_by(Image.upload_time.asc(), Image.id.asc()).all()


def list_download_projects(
    db: Session,
    user: Optional[dict],
    *,
    keyword: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """List downloadable projects with image/batch counts"""
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 50)))

    q = db.query(Project)
    gids = research_group_service.visible_group_ids(db, user)
    if gids is not None:
        if not gids:
            return {"items": [], "total": 0, "page": page, "page_size": page_size}
        q = q.filter(Project.research_group_id.in_(gids))

    kw = (keyword or "").strip()
    if kw:
        q = q.filter(Project.project_name.like(f"%{kw}%"))

    total = q.count()
    rows = (
        q.order_by(Project.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    gmap = research_group_service.group_name_map(
        db, {r.research_group_id for r in rows if r.research_group_id}
    )
    items: List[Dict[str, Any]] = []
    for proj in rows:
        imgs = _scoped_project_images(db, user, proj.project_id)
        batch_ids = {_legacy_batch_id(img) for img in imgs}
        items.append({
            "project_id": proj.project_id,
            "project_name": proj.project_name,
            "research_group_id": proj.research_group_id,
            "research_group_name": gmap.get(proj.research_group_id),
            "principal_investigator": proj.principal_investigator,
            "image_count": len(imgs),
            "batch_count": len(batch_ids),
            "created_at": proj.created_at.isoformat() if proj.created_at else None,
        })

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def _count_labeled_images(db: Session, image_ids: List[str]) -> int:
    """Count images with valid polygon annotations"""
    if not image_ids:
        return 0
    rows = (
        db.query(DetectedObject)
        .filter(DetectedObject.image_id.in_(image_ids))
        .filter(DetectedObject.included.is_(True))
        .filter(DetectedObject.review_status != "rejected")
        .all()
    )
    labeled: set = set()
    for obj in rows:
        if obj.polygon and len(obj.polygon) >= 3:
            labeled.add(obj.image_id)
    return len(labeled)


def _build_project_batches(db: Session, user: Optional[dict], project_id: str) -> Dict[str, Any]:
    """Build details of all batches in the project (in-memory aggregation for filtering and pagination)"""
    proj = ensure_user_can_access_project(db, user, project_id)
    imgs = _scoped_project_images(db, user, project_id)

    grouped: Dict[str, List[Image]] = defaultdict(list)
    for img in imgs:
        grouped[_legacy_batch_id(img)].append(img)

    batch_meta: Dict[str, UploadBatch] = {}
    bid_list = [b for b in grouped.keys() if not b.startswith("LEG-") and b != "__unbatched__"]
    if bid_list:
        for row in db.query(UploadBatch).filter(UploadBatch.batch_id.in_(bid_list)).all():
            batch_meta[row.batch_id] = row

    creator_ids = set()
    for bid in bid_list:
        meta = batch_meta.get(bid)
        if meta and meta.creator_id:
            creator_ids.add(meta.creator_id)
    creator_ids.update({img.upload_user for img in imgs if img.upload_user})
    from services.ingest_service import _resolve_upload_user_map
    umap = _resolve_upload_user_map(db, list(creator_ids))

    batches: List[Dict[str, Any]] = []
    for bid, group in grouped.items():
        group.sort(key=lambda x: x.upload_time or x.created_at or datetime.min)
        first = group[0]
        meta = batch_meta.get(bid)
        created_at = None
        if meta and meta.created_at:
            created_at = meta.created_at.isoformat()
        elif first.upload_time:
            created_at = first.upload_time.isoformat()

        creator_id = (meta.creator_id if meta else None) or first.upload_user
        cu = umap.get(creator_id or "") or {}
        label = bid
        if bid == "__unbatched__":
            label = "Unbatched"
        elif bid.startswith("LEG-"):
            label = f"Legacy batch {created_at[:16].replace('T', ' ') if created_at else bid}"

        image_ids = [img.image_id for img in group]
        labeled_count = _count_labeled_images(db, image_ids)
        batches.append({
            "batch_id": bid,
            "batch_label": label,
            "image_count": len(group),
            "labeled_count": labeled_count,
            "created_at": created_at,
            "creator_id": creator_id,
            "creator_username": cu.get("username"),
            "creator_full_name": cu.get("full_name"),
            "source_mode": (meta.source_mode if meta else "files"),
            "is_legacy": bid.startswith("LEG-") or bid == "__unbatched__",
            "has_labels": bool(meta.has_labels) if meta else labeled_count > 0,
        })

    gname = None
    if proj.research_group_id:
        gname = research_group_service.group_name_map(
            db, {proj.research_group_id}
        ).get(proj.research_group_id)

    return {
        "project_id": proj.project_id,
        "project_name": proj.project_name,
        "research_group_name": gname,
        "total_images": len(imgs),
        "batches": batches,
    }


def list_project_batches(
    db: Session,
    user: Optional[dict],
    project_id: str,
    *,
    keyword: Optional[str] = None,
    legacy: Optional[str] = None,
    has_labels: Optional[bool] = None,
    source_mode: Optional[str] = None,
    sort_by: str = "created_at",
    sort_order: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    """List upload batches in the project (filtering, sorting and pagination supported)"""
    base = _build_project_batches(db, user, project_id)
    batches = list(base.get("batches") or [])

    kw = (keyword or "").strip().lower()
    if kw:
        def _match(row: Dict[str, Any]) -> bool:
            fields = [
                row.get("batch_label") or "",
                row.get("batch_id") or "",
                row.get("creator_username") or "",
                row.get("creator_full_name") or "",
            ]
            return any(kw in str(f).lower() for f in fields)
        batches = [b for b in batches if _match(b)]

    legacy_key = (legacy or "all").lower()
    if legacy_key == "formal":
        batches = [b for b in batches if not b.get("is_legacy")]
    elif legacy_key == "legacy":
        batches = [b for b in batches if b.get("is_legacy")]

    if has_labels is True:
        batches = [b for b in batches if (b.get("labeled_count") or 0) > 0 or b.get("has_labels")]
    elif has_labels is False:
        batches = [b for b in batches if (b.get("labeled_count") or 0) <= 0 and not b.get("has_labels")]

    sm = (source_mode or "").strip().lower()
    if sm:
        batches = [b for b in batches if (b.get("source_mode") or "").lower() == sm]

    sort_key = (sort_by or "created_at").lower()
    reverse = (sort_order or "desc").lower() != "asc"

    def _sort_val(row: Dict[str, Any]):
        if sort_key == "image_count":
            return row.get("image_count") or 0
        if sort_key == "labeled_count":
            return row.get("labeled_count") or 0
        if sort_key == "batch_label":
            return (row.get("batch_label") or "").lower()
        return row.get("created_at") or ""

    batches.sort(key=_sort_val, reverse=reverse)

    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 20)))
    total = len(batches)
    start = (page - 1) * page_size
    page_items = batches[start:start + page_size]

    return {
        **base,
        "batches": page_items,
        "batch_total": total,
        "page": page,
        "page_size": page_size,
    }


def _resolve_image_file(img: Image) -> Optional[str]:
    """Resolve the local absolute path of an image, fetching it from MinIO when needed"""
    if not img or not img.file_path:
        return None
    abs_path = absolute_media_path(img.file_path)
    if os.path.isfile(abs_path):
        return abs_path
    bucket_key = _resolve_bucket_key(img.file_path)
    if not bucket_key:
        return None
    from utils.database.minio_db import download_object_file
    rel = img.file_path.replace(os.sep, "/")
    if download_object_file(bucket_key, rel, abs_path):
        return abs_path
    return None


def _unique_arc_name(used: set, image_name: str, image_id: str) -> str:
    """De-duplicate file names inside the ZIP"""
    base = _safe_filename(image_name or image_id, image_id)
    if base not in used:
        used.add(base)
        return base
    stem, ext = os.path.splitext(base)
    alt = f"{stem}_{image_id[-6:]}{ext}"
    if alt not in used:
        used.add(alt)
        return alt
    idx = 2
    while True:
        cand = f"{stem}_{image_id[-6:]}_{idx}{ext}"
        if cand not in used:
            used.add(cand)
            return cand
        idx += 1


def _batch_folder_name(batch_id: str, created_at: Optional[str]) -> str:
    """Batch directory name"""
    if batch_id == "__unbatched__":
        return "batch_unbatched"
    stamp = ""
    if created_at:
        stamp = created_at[:10].replace("-", "")
    safe_id = _SAFE_NAME_RE.sub("_", batch_id)[:48]
    return f"batch_{stamp}_{safe_id}" if stamp else f"batch_{safe_id}"


def _build_metadata_csv(images: List[Image]) -> str:
    """Generate the image metadata CSV"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "image_id", "image_name", "batch_id", "species", "organ", "tissue",
        "cell_level", "microscope_code", "sample_type_code", "magnification",
        "treatment", "operator", "status", "upload_time", "project_id",
    ])
    for img in images:
        writer.writerow([
            img.image_id,
            img.image_name,
            _legacy_batch_id(img),
            img.species or "",
            img.organ or "",
            img.tissue or "",
            img.cell_level or "",
            img.microscope_code or "",
            img.sample_type_code or "",
            img.magnification if img.magnification is not None else "",
            img.treatment or "",
            img.operator or "",
            img.status or "",
            img.upload_time.isoformat() if img.upload_time else "",
            img.project_id or "",
        ])
    return buf.getvalue()


def _zip_dir(src_dir: str, zip_path: str) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root, _, files in os.walk(src_dir):
            for filename in files:
                abs_path = os.path.join(root, filename)
                rel_path = os.path.relpath(abs_path, src_dir)
                zf.write(abs_path, rel_path)


def export_project_images(
    db: Session,
    user: Optional[dict],
    *,
    project_id: str,
    batch_ids: Optional[List[str]] = None,
    mode: str = "unified",
    include_metadata: bool = True,
    include_annotations: bool = False,
    annotation_format: str = "labelme",
) -> Dict[str, Any]:
    """Export project/batch images as a ZIP

    Args:
        project_id: project ID
        batch_ids: specified batches; if empty, export all visible batches in the project
        mode: unified (single directory) | by_batch (one subdirectory per batch)
        include_metadata: whether to include metadata.csv
        include_annotations: whether to include annotations (LabelMe/COCO/YOLO)
        annotation_format: labelme | coco | yolo
    """
    proj = ensure_user_can_access_project(db, user, project_id)
    all_images = _scoped_project_images(db, user, project_id)
    if not all_images:
        raise BizError(ERR_PARAM_INVALID, "No downloadable images in this project", http_status=400)

    selected_batches = [b.strip() for b in (batch_ids or []) if b and b.strip()]
    if selected_batches:
        batch_set = set(selected_batches)
        images = [img for img in all_images if _legacy_batch_id(img) in batch_set]
        if not images:
            raise BizError(ERR_PARAM_INVALID, "Selected batch does not exist or is not accessible", http_status=400)
    else:
        images = all_images

    if not images:
        raise BizError(ERR_PARAM_INVALID, "No downloadable images matched", http_status=400)
    if len(images) > DOWNLOAD_MAX_IMAGES:
        raise BizError(
            ERR_PARAM_INVALID,
            f"At most {DOWNLOAD_MAX_IMAGES} images per download, currently {len(images)} images; please download in batches",
            http_status=400,
        )

    mode = (mode or "unified").lower()
    if mode not in ("unified", "by_batch"):
        raise BizError(ERR_PARAM_INVALID, "mode only supports unified or by_batch", http_status=400)

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    short = uuid.uuid4().hex[:6]
    proj_slug = _SAFE_NAME_RE.sub("_", proj.project_name or proj.project_id)[:40]
    base_name = f"emview-{proj_slug}-{stamp}-{short}"
    tmp_root = tempfile.mkdtemp(prefix="emview-download-")
    work_dir = os.path.join(tmp_root, base_name)
    os.makedirs(work_dir, exist_ok=True)

    copied = 0
    skipped = 0
    batch_created: Dict[str, str] = {}
    annotation_summary: Dict[str, Any] = {}

    if mode == "unified":
        img_dir = os.path.join(work_dir, "images")
        os.makedirs(img_dir, exist_ok=True)
        used_names: set = set()
        for img in images:
            src = _resolve_image_file(img)
            if not src:
                skipped += 1
                continue
            arc_name = _unique_arc_name(used_names, img.image_name, img.image_id)
            shutil.copy2(src, os.path.join(img_dir, arc_name))
            copied += 1
        if include_annotations:
            annotation_summary = write_annotations_only(
                db,
                [img.image_id for img in images],
                work_dir,
                annotation_format,
            )
    else:
        grouped: Dict[str, List[Image]] = defaultdict(list)
        batch_times: Dict[str, Optional[str]] = {}
        for img in images:
            bid = _legacy_batch_id(img)
            grouped[bid].append(img)
            if bid not in batch_times and img.upload_time:
                batch_times[bid] = img.upload_time.isoformat()

        for bid, group in grouped.items():
            folder = _batch_folder_name(bid, batch_times.get(bid))
            batch_created[bid] = folder
            batch_dir = os.path.join(work_dir, folder)
            if include_annotations:
                img_dir = os.path.join(batch_dir, "images")
            else:
                img_dir = batch_dir
            os.makedirs(img_dir, exist_ok=True)
            used_names: set = set()
            copied_ids: List[str] = []
            for img in group:
                src = _resolve_image_file(img)
                if not src:
                    skipped += 1
                    continue
                arc_name = _unique_arc_name(used_names, img.image_name, img.image_id)
                shutil.copy2(src, os.path.join(img_dir, arc_name))
                copied += 1
                copied_ids.append(img.image_id)
            if include_annotations and copied_ids:
                ann = write_annotations_only(
                    db, copied_ids, batch_dir, annotation_format,
                )
                annotation_summary[bid] = ann

    if copied == 0:
        shutil.rmtree(tmp_root, ignore_errors=True)
        raise BizError(ERR_PARAM_INVALID, "No readable image files found", http_status=400)

    if include_metadata:
        csv_path = os.path.join(work_dir, "metadata.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as fp:
            fp.write(_build_metadata_csv(images))

    meta = {
        "project_id": project_id,
        "project_name": proj.project_name,
        "mode": mode,
        "batch_ids": selected_batches or list({_legacy_batch_id(i) for i in images}),
        "image_count": len(images),
        "copied_count": copied,
        "skipped_count": skipped,
        "include_metadata": include_metadata,
        "include_annotations": include_annotations,
        "annotation_format": annotation_format if include_annotations else None,
        "annotation_summary": annotation_summary if include_annotations else None,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "batch_folders": batch_created,
    }
    with open(os.path.join(work_dir, "export_meta.json"), "w", encoding="utf-8") as fp:
        json.dump(meta, fp, ensure_ascii=False, indent=2)

    zip_path = os.path.join(tmp_root, f"{base_name}.zip")
    _zip_dir(work_dir, zip_path)
    shutil.rmtree(work_dir, ignore_errors=True)

    logger.info(
        "Project data download project=%s mode=%s images=%d copied=%d skipped=%d zip=%s",
        project_id, mode, len(images), copied, skipped, zip_path,
    )
    return {
        "zip_path": zip_path,
        "filename": f"{base_name}.zip",
        "summary": meta,
    }
