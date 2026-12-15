from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from core.sbfsem import segmentation_util as seg_util
from core.sbfsem import sbfsem_version_util as version_util
from models.mysql.image import Image
from models.mysql.sbfsem import SbfsemLabel, SbfsemSliceMask
from services.sbfsem_service import STACK_MICROSCOPE_CODES, assert_stack_access
from services.sbfsem_stack_service import get_slices_dir, sync_stack_calibration_to_segmentation_meta
from utils.image_io import normalize_media_rel_path


@contextmanager
def stack_segmentation_context(stack_id: str):
    """Set the active stack and clean up the thread-local context on exit"""
    seg_util.set_active_stack(stack_id)
    try:
        yield
    finally:
        seg_util.set_active_stack("default")


def _sync_label_to_db(db: Session, stack_id: str, meta: dict) -> None:
    """Sync labels in meta.json to the sbfsem_label table (lightweight index)"""
    labels = meta.get("labels") or []
    existing = {
        row.label_id: row
        for row in db.query(SbfsemLabel).filter(SbfsemLabel.stack_id == stack_id).all()
    }
    seen = set()
    for i, item in enumerate(labels):
        lid = int(item.get("id") or item.get("labelId") or 0)
        if lid <= 0:
            continue
        seen.add(lid)
        row = existing.get(lid)
        if not row:
            row = SbfsemLabel(stack_id=stack_id, label_id=lid)
            db.add(row)
        row.name = str(item.get("name") or f"Label {lid}")
        row.color = item.get("color")
        row.display_mode = item.get("displayMode") or item.get("display_mode") or "both"
        row.sort_order = i
    for lid, row in existing.items():
        if lid not in seen:
            db.delete(row)


def _register_mask_db(
    db: Session,
    stack_id: str,
    slice_index: int,
    coverage: Optional[float] = None,
) -> None:
    """Register slice masks in sbfsem_slice_mask (paths follow the segmentation/masks files)"""
    img = (
        db.query(Image)
        .filter(
            Image.project_id == stack_id,
            Image.microscope_code.in_(STACK_MICROSCOPE_CODES),
            Image.slice_index == slice_index,
        )
        .first()
    )
    if not img:
        return
    rel = f"sbfsem/{stack_id}/segmentation/masks/slice_{int(slice_index):05d}.png"
    rel = normalize_media_rel_path(rel)
    row = (
        db.query(SbfsemSliceMask)
        .filter(SbfsemSliceMask.stack_id == stack_id, SbfsemSliceMask.slice_index == slice_index)
        .first()
    )
    if not row:
        row = SbfsemSliceMask(stack_id=stack_id, image_id=img.image_id, slice_index=slice_index)
        db.add(row)
    row.mask_path = rel
    if coverage is not None:
        row.coverage_percent = coverage


def get_segmentation_summary(db: Session, user: dict, stack_id: str) -> dict:
    """Get the segmentation session summary"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return seg_util.build_segmentation_summary()


def init_segmentation(db: Session, user: dict, stack_id: str, slice_index: int = 0) -> dict:
    """Initialize the segmentation session"""
    stack = assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        meta = seg_util.init_segmentation(get_slices_dir(stack_id), slice_index)
    _sync_label_to_db(db, stack_id, meta)
    db.commit()
    # A newly created meta has no stack-level calibration; sync it here (same function as when calibration is changed)
    sync_stack_calibration_to_segmentation_meta(stack_id, stack)
    with stack_segmentation_context(stack_id):
        saved = seg_util.load_segmentation_meta() or {}
    meta = dict(meta or {})
    for key in ("pixelUm", "sliceZUm", "calibrated", "stackCalibration"):
        if key in saved:
            meta[key] = saved[key]
    return meta


def run_with_stack(
    db: Session,
    user: dict,
    stack_id: str,
    fn,
    *args,
    sync_labels=False,
    write: bool = True,
    commit: Optional[bool] = None,
    **kwargs,
):
    """Run a segmentation utility function in the stack context.

    write=False: read-only access (e.g. object list); no commit by default.
    write=True: write access; commits by default.
    """
    assert_stack_access(db, user, stack_id, write=bool(write))
    with stack_segmentation_context(stack_id):
        result = fn(*args, **kwargs)
    if sync_labels and isinstance(result, dict):
        _sync_label_to_db(db, stack_id, result)
    do_commit = bool(write) if commit is None else bool(commit)
    if do_commit:
        db.commit()
    return result


def list_mask_versions(db: Session, user: dict, stack_id: str) -> dict:
    """List mask version snapshots and the current fingerprint"""
    from core.sbfsem import sbfsem_version_util as version_util

    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return version_util.list_mask_versions()


def get_mask_version(db: Session, user: dict, stack_id: str, version_id: str) -> dict:
    """Read the details of a single mask version"""
    from core.sbfsem import sbfsem_version_util as version_util

    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return version_util.get_mask_version(version_id)


def create_mask_version_snapshot(
    db: Session,
    user: dict,
    stack_id: str,
    name: str,
    note: str = "",
) -> dict:
    """Create a mask version snapshot"""
    from core.sbfsem import sbfsem_version_util as version_util

    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return version_util.create_mask_version_snapshot(name=name, note=note)


def activate_mask_version(db: Session, user: dict, stack_id: str, version_id: str) -> dict:
    """Restore a snapshot as the live mask (automatic backup before restoring)"""
    from core.sbfsem import sbfsem_version_util as version_util

    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        result = version_util.activate_mask_version(version_id)
    db.commit()
    return result


def list_mask_versions(db: Session, user: dict, stack_id: str) -> dict:
    """List mask version snapshots and the current fingerprint"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return version_util.list_mask_versions()


def get_mask_version(db: Session, user: dict, stack_id: str, version_id: str) -> dict:
    """Read the details of a single mask version"""
    assert_stack_access(db, user, stack_id)
    with stack_segmentation_context(stack_id):
        return version_util.get_mask_version(version_id)


def create_mask_version(db: Session, user: dict, stack_id: str, name: str, note: str = "") -> dict:
    """Create a mask version snapshot"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return version_util.create_mask_version_snapshot(name=name, note=note)


def activate_mask_version(db: Session, user: dict, stack_id: str, version_id: str) -> dict:
    """Restore a snapshot as the live mask (the current live mask is backed up automatically)"""
    assert_stack_access(db, user, stack_id, write=True)
    with stack_segmentation_context(stack_id):
        return version_util.activate_mask_version(version_id)

