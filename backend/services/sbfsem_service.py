from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from core.sbfsem import paths as sbfsem_paths
from models.mysql.image import Image
from models.mysql.sbfsem import SbfsemStack
from services import research_group_service
from utils.errors import BizError, ERR_PARAM_INVALID, ERR_IMAGE_NOT_FOUND, ERR_UNAUTHORIZED
from utils.image_io import absolute_media_path
from utils.log_util import get_logger

logger = get_logger(__name__)

SBFSEM_MICROSCOPE_CODE = "SBFSEM"
# Prefix of the original-file marker written to ImageDescription when a non-TIFF slice is converted to TIFF
_SLICE_SRC_MARK = "emview_slice_src:"

# Set of devices that can reuse the slice-stack analysis / 3D reconstruction pipeline
#   SBFSEM (serial block-face SEM) and Micro-CT both produce serial-slice volume data,
#   and share the alignment / segmentation / 3D reconstruction flow, so they belong to one stack device set.
STACK_MICROSCOPE_CODES = (SBFSEM_MICROSCOPE_CODE,)


def is_sbfsem_microscope(microscope_code: Optional[str]) -> bool:
    """Whether the microscope is the serial block-face SEM (SBFSEM)"""
    return str(microscope_code or "").strip().upper() == SBFSEM_MICROSCOPE_CODE


def is_stack_microscope(microscope_code: Optional[str]) -> bool:
    """Whether the microscope is a slice-stack device (SBFSEM / Micro-CT) that can use the stack analysis pipeline"""
    return str(microscope_code or "").strip().upper() in STACK_MICROSCOPE_CODES


def normalize_stack_microscope_code(microscope_code: Optional[str]) -> Optional[str]:
    """Normalize a stack device code to the upper-case standard value; non-stack devices return the original value"""
    code = str(microscope_code or "").strip().upper()
    if code in STACK_MICROSCOPE_CODES:
        return code
    return microscope_code


def get_stack_microscope_code(db: Session, stack_id: str) -> Optional[str]:
    """Read the device code of the image belonging to a stack, to route the processing chain by device type."""
    sid = str(stack_id or "").strip()
    if not sid:
        return None
    row = (
        db.query(Image.microscope_code)
        .filter(Image.project_id == sid, Image.microscope_code.in_(STACK_MICROSCOPE_CODES))
        .order_by(Image.slice_index.asc(), Image.id.asc())
        .first()
    )
    return normalize_stack_microscope_code(row[0]) if row else None


def _parse_slice_order_key(name: str) -> tuple:
    """Extract a natural sort key from a file name.

    Prefer the leading consecutive digits of the file name (e.g. 2_P_affineOut.tif sorts before 10_),
    otherwise fall back to the trailing digits (compatible with slice_00010.tif).
    """
    base = os.path.basename(name or "")
    leading = re.match(r"^(\d+)", base)
    if leading:
        return (int(leading.group(1)), base.lower())
    nums = re.findall(r"\d+", base)
    if nums:
        return (int(nums[-1]), base.lower())
    return (0, base.lower())


def _remove_stale_slice_variants(dest_dir: str, slice_index: int, keep_abs: str) -> None:
    """Delete old slices with a different extension for the same slice number (e.g. an earlier linked slice_00001.png) so they do not coexist with .tif"""
    prefix = f"slice_{int(slice_index):05d}."
    try:
        names = os.listdir(dest_dir)
    except OSError:
        return
    for name in names:
        if not name.startswith(prefix):
            continue
        path = os.path.join(dest_dir, name)
        if os.path.abspath(path) == os.path.abspath(keep_abs):
            continue
        try:
            os.remove(path)
        except OSError:
            pass


def _convert_slice_to_tiff(abs_src: str, dest_abs: str) -> None:
    """Convert a non-TIFF slice (PNG/JPG/BMP) to a single-page TIFF (the stack pipeline only reads .tif/.tiff)

    Args:
        abs_src: absolute path of the original slice
        dest_abs: absolute path of the target slice_xxxxx.tif
    """
    from PIL import Image as PILImage

    with PILImage.open(abs_src) as img:
        img.load()
        if img.mode == "LA":
            img = img.convert("L")
        elif img.mode in ("P", "PA", "RGBA"):
            img = img.convert("RGB")
        tmp_abs = dest_abs + ".part"
        img.save(
            tmp_abs,
            format="TIFF",
            compression="tiff_deflate",
            tiffinfo={270: _SLICE_SRC_MARK + os.path.abspath(abs_src)},
        )
    os.replace(tmp_abs, dest_abs)


def _converted_slice_up_to_date(abs_src: str, dest_abs: str) -> bool:
    """Whether the converted TIFF comes from the same original file and is not older than it (avoids repeated conversion when reordering)"""
    if not os.path.isfile(dest_abs):
        return False
    try:
        if os.path.getmtime(dest_abs) < os.path.getmtime(abs_src):
            return False
        from PIL import Image as PILImage

        with PILImage.open(dest_abs) as img:
            desc = str(img.tag_v2.get(270) or "")
        return desc == _SLICE_SRC_MARK + os.path.abspath(abs_src)
    except Exception:
        return False


def _link_slice_file(abs_src: str, stack_id: str, slice_index: int) -> str:
    """Hard-link or copy the original slice file into the stack slices directory (slice_{index:05d}.tif)

    TIFF originals are hard-linked/copied; PNG/JPG etc. are converted to TIFF, otherwise stack browsing/alignment/candidate extraction would not list the slices.
    """
    dest_dir = sbfsem_paths.slices_dir(stack_id)
    ext = os.path.splitext(abs_src)[1].lower() or ".tif"
    if ext not in (".tif", ".tiff"):
        dest_abs = os.path.join(dest_dir, f"slice_{int(slice_index):05d}.tif")
        _remove_stale_slice_variants(dest_dir, slice_index, dest_abs)
        if not _converted_slice_up_to_date(abs_src, dest_abs):
            _convert_slice_to_tiff(abs_src, dest_abs)
        return dest_abs
    dest_name = f"slice_{int(slice_index):05d}{ext}"
    dest_abs = os.path.join(dest_dir, dest_name)
    _remove_stale_slice_variants(dest_dir, slice_index, dest_abs)
    if os.path.abspath(abs_src) == os.path.abspath(dest_abs):
        return dest_abs
    if os.path.exists(dest_abs):
        try:
            os.remove(dest_abs)
        except OSError:
            pass
    try:
        os.link(abs_src, dest_abs)
    except OSError:
        import shutil
        shutil.copy2(abs_src, dest_abs)
    return dest_abs


def _reindex_project_slices(db: Session, project_id: str) -> List[Image]:
    """Reorder slice indices of the same project by file name and sync the slices directory (shared by SBFSEM / Micro-CT)"""
    rows = (
        db.query(Image)
        .filter(
            Image.project_id == project_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
        )
        .all()
    )
    rows.sort(key=lambda r: _parse_slice_order_key(r.image_name or ""))
    total = len(rows)
    for idx, row in enumerate(rows):
        row.slice_index = idx
        row.slice_total = total
        abs_src = absolute_media_path(row.file_path)
        if os.path.isfile(abs_src):
            _link_slice_file(abs_src, project_id, idx)
    return rows


def stack_index_lock_reason(stack_id: str) -> Optional[str]:
    """Whether the stack slice numbers are referenced by masks / mask snapshots / alignment parameters (reordering after that would misalign them)

    Returns:
        str | None: name of the referenced data; None if not referenced
    """
    from pathlib import Path

    from core.sbfsem.image_util import load_alignment

    seg_dir = Path(sbfsem_paths.segmentation_dir(stack_id))
    reasons = []
    masks_dir = seg_dir / "masks"
    if masks_dir.is_dir() and any(masks_dir.glob("slice_*.png")):
        reasons.append("masks")
    versions_dir = seg_dir / "versions"
    if versions_dir.is_dir() and any(versions_dir.glob("MV-*")):
        reasons.append("mask snapshots")
    if load_alignment(stack_id).get("transforms"):
        reasons.append("alignment parameters")
    return ", ".join(reasons) or None


def assert_slice_file_change_keeps_indices(stack_id: str, file_name: str, action: str) -> None:
    """Before directly adding/removing files in the slices directory, check: when slice numbers are referenced, only appending at the end / deleting the last slice is allowed

    Args:
        stack_id: stack ID
        file_name: file name
        action: "add" or "delete"
    """
    lock_reason = stack_index_lock_reason(stack_id)
    if not lock_reason:
        return
    from pathlib import Path

    from core.sbfsem.image_util import list_tiff_files

    names = [path.name for path in list_tiff_files(Path(sbfsem_paths.slices_dir(stack_id)))]
    if not names:
        return
    if action == "add" and file_name <= names[-1]:
        raise BizError(
            ERR_PARAM_INVALID,
            f"The stack already has {lock_reason}; by file name '{file_name}' would be inserted between existing slices, misaligning slice numbers; "
            f"the file name must sort after '{names[-1]}'",
        )
    if action == "delete" and file_name != names[-1]:
        raise BizError(
            ERR_PARAM_INVALID,
            f"The stack already has {lock_reason}; deleting a middle slice would shift later slice numbers and misalign them with the {lock_reason}; only the last slice can be deleted",
        )


def _append_slice_to_locked_stack(db: Session, project_id: str, img: Image, lock_reason: str) -> List[Image]:
    """For a stack with locked slice numbers: a new slice may only sort after all existing slices by file name, otherwise it is not added to the stack and an error is raised

    Returns:
        list[Image]: numbered slices in the stack (including the newly appended one)
    """
    rows = (
        db.query(Image)
        .filter(
            Image.project_id == project_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
            Image.slice_index.isnot(None),
            Image.image_id != img.image_id,
        )
        .all()
    )
    rows.sort(key=lambda r: r.slice_index)
    new_key = _parse_slice_order_key(img.image_name or "")
    later = [r for r in rows if _parse_slice_order_key(r.image_name or "") > new_key]
    if later:
        img.slice_index = None
        img.slice_total = None
        first = min(later, key=lambda r: r.slice_index)
        raise BizError(
            ERR_PARAM_INVALID,
            f"The stack already has {lock_reason}; by file name the new slice '{img.image_name}' should be inserted before layer {first.slice_index + 1}, "
            f"and inserting it would shift all existing slice numbers and misalign them with the {lock_reason}. The slice was uploaded but not added to the stack; "
            "rename it so it sorts at the end and upload again, or clear the masks and alignment and then reorder everything.",
        )
    img.slice_index = (rows[-1].slice_index + 1) if rows else 0
    rows.append(img)
    total = len(rows)
    for row in rows:
        row.slice_total = total
    abs_src = absolute_media_path(img.file_path)
    if os.path.isfile(abs_src):
        _link_slice_file(abs_src, project_id, img.slice_index)
    return rows


def _pick_representative(rows: List[Image]) -> Optional[Image]:
    """Pick the slice with the smallest slice_index as the stack representative image"""
    if not rows:
        return None
    return min(rows, key=lambda r: (r.slice_index if r.slice_index is not None else 999999, r.id or 0))


def setup_sbfsem_after_upload(
    db: Session,
    img: Image,
    abs_src: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Register a slice stack after upload (SBFSEM / Micro-CT): parse the index, sync the slices directory, maintain sbfsem_stack

    Args:
        db: Session
        img: Image ORM
        abs_src: absolute path of the original file
        metadata: upload metadata

    Returns:
        stack summary fields or None (non-stack device)
    """
    metadata = metadata or {}
    micro = metadata.get("microscope_code") or getattr(img, "microscope_code", None)
    if not is_stack_microscope(micro):
        return None

    project_id = (metadata.get("project_id") or img.project_id or "").strip()
    if not project_id:
        raise BizError(ERR_PARAM_INVALID, "Slice stack uploads must select a project (one project corresponds to one stack)")

    stack_id = project_id
    img.project_id = project_id
    # Normalize the stack device code (keep Micro-CT, do not force SBFSEM)
    img.microscope_code = normalize_stack_microscope_code(micro)

    lock_reason = stack_index_lock_reason(stack_id)
    if lock_reason:
        rows = _append_slice_to_locked_stack(db, project_id, img, lock_reason)
    else:
        rows = _reindex_project_slices(db, project_id)
    rep = _pick_representative(rows)
    for row in rows:
        row.is_stack_representative = bool(rep and row.image_id == rep.image_id)

    stack = db.query(SbfsemStack).filter(SbfsemStack.stack_id == stack_id).first()
    if not stack:
        stack = SbfsemStack(
            stack_id=stack_id,
            project_id=project_id,
            name=metadata.get("stack_name") or project_id,
            research_group_id=img.research_group_id,
            created_by=img.upload_user,
        )
        db.add(stack)
    stack.slice_count = len(rows)
    if rep:
        stack.representative_image_id = rep.image_id
    if img.research_group_id:
        stack.research_group_id = img.research_group_id

    db.flush()
    return {
        "stack_id": stack_id,
        "slice_count": len(rows),
        "representative_image_id": stack.representative_image_id,
        "slice_index": img.slice_index,
    }


def assert_stack_access(
    db: Session,
    user: Optional[dict],
    stack_id: str,
    *,
    write: bool = False,
) -> SbfsemStack:
    """Check user access to a stack (project_id).

    write=False: readable (including is_shared / public projects)
    write=True: writable (research group members / platform roles only; public read-only is not writable)
    """
    sid = str(stack_id or "").strip()
    if not sid:
        raise BizError(ERR_PARAM_INVALID, "stack_id must not be empty")

    base = db.query(Image).filter(
        Image.project_id == sid,
        Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
    )
    if not base.first():
        raise BizError(ERR_IMAGE_NOT_FOUND, "Stack not found or access denied", http_status=404)

    q = research_group_service.apply_group_scope(
        base, db, user, include_public=not write,
    )
    if not q.first():
        if write:
            raise BizError(ERR_UNAUTHORIZED, "No permission to modify this stack (public/shared is read-only)", http_status=403)
        raise BizError(ERR_IMAGE_NOT_FOUND, "Stack not found or access denied", http_status=404)

    stack = db.query(SbfsemStack).filter(SbfsemStack.stack_id == sid).first()
    if not stack:
        stack = SbfsemStack(
            stack_id=sid,
            project_id=sid,
            name=sid,
            slice_count=base.count(),
        )
        db.add(stack)
        db.flush()
    return stack


def assert_stack_write_access(
    db: Session, user: Optional[dict], stack_id: str,
) -> SbfsemStack:
    """Stack write permission: alignment / annotation / deletion etc.; unavailable for public read-only"""
    return assert_stack_access(db, user, stack_id, write=True)


def persist_alignment_to_db(db: Session, stack_id: str, alignment: dict) -> None:
    """Sync alignment JSON into sbfsem_stack.alignment_json"""
    stack = db.query(SbfsemStack).filter(SbfsemStack.stack_id == stack_id).first()
    if stack:
        stack.alignment_json = json.dumps(alignment, ensure_ascii=False)
        db.flush()
