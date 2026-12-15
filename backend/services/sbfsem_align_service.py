from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy.orm import Session

import config
from core.sbfsem.image_util import (
    apply_alignment_offset,
    compute_translation_alignment,
    list_tiff_files,
    load_alignment,
    reset_alignment,
    save_alignment,
    set_alignment_enabled,
    update_slice_alignment_shift,
)
from models.mysql.sbfsem import SbfsemReconJob
from services.sbfsem_service import assert_stack_access, persist_alignment_to_db
from services.sbfsem_stack_service import get_slices_dir
from utils.log_util import get_logger

logger = get_logger(__name__)

ALIGNMENT_JOB_TYPE = "stack_alignment"
ALIGNMENT_JOBS: Dict[str, dict] = {}


def get_alignment(db: Session, user: dict, stack_id: str) -> dict:
    """Read stack alignment parameters"""
    assert_stack_access(db, user, stack_id)
    return load_alignment(stack_id)


def compute_alignment(
    db: Session,
    user: dict,
    stack_id: str,
    target_width: int,
    roi: Optional[dict],
    method: str = "smart",
    progress_callback: Optional[Callable] = None,
) -> dict:
    """Compute and save the translation alignment (synchronous, for debugging or as a fallback when Celery is unavailable)"""
    assert_stack_access(db, user, stack_id, write=True)
    alignment = run_stack_alignment_job(
        db,
        stack_id,
        target_width,
        roi,
        method,
        progress_callback,
    )
    return alignment


def run_stack_alignment_job(
    db: Session,
    stack_id: str,
    target_width: int,
    roi: Optional[dict],
    method: str = "smart",
    progress_callback: Optional[Callable] = None,
) -> dict:
    """
    Run the alignment computation and persist it (no user authentication; only for authorized background tasks).

    Args:
        db: database session
        stack_id: stack ID
        target_width: registration thumbnail width
        roi: optional ROI
        method: alignment strategy
        progress_callback: (current, total, message) progress callback

    Returns:
        dict: alignment result
    """
    alignment = compute_translation_alignment(
        get_slices_dir(stack_id),
        target_width,
        roi,
        method,
        progress_callback,
        stack_id=stack_id,
    )
    save_alignment(stack_id, alignment)
    persist_alignment_to_db(db, stack_id, alignment)
    db.commit()
    try:
        from services.sbfsem_preview_service import schedule_aligned_stack_preview_cache

        schedule_aligned_stack_preview_cache(stack_id)
    except Exception as preview_exc:
        logger.warning(
            "Failed to queue preview cache after saving alignment stack=%s: %s",
            stack_id,
            preview_exc,
        )
    return alignment


def set_enabled(db: Session, user: dict, stack_id: str, enabled: bool) -> dict:
    """Enable/disable alignment"""
    assert_stack_access(db, user, stack_id, write=True)
    alignment = set_alignment_enabled(stack_id, enabled)
    persist_alignment_to_db(db, stack_id, alignment)
    db.commit()
    return alignment


def clear_alignment(db: Session, user: dict, stack_id: str) -> dict:
    """Reset alignment"""
    assert_stack_access(db, user, stack_id, write=True)
    alignment = reset_alignment(stack_id)
    persist_alignment_to_db(db, stack_id, alignment)
    db.commit()
    return alignment


def update_shift(
    db: Session,
    user: dict,
    stack_id: str,
    slice_index: int,
    shift_x: int,
    shift_y: int,
) -> dict:
    """Manually update the translation of a single slice"""
    assert_stack_access(db, user, stack_id, write=True)
    alignment = update_slice_alignment_shift(stack_id, slice_index, shift_x, shift_y)
    persist_alignment_to_db(db, stack_id, alignment)
    db.commit()
    return alignment


def apply_offset(db: Session, user: dict, stack_id: str, offset_x: int, offset_y: int) -> dict:
    """Offset all slices together"""
    assert_stack_access(db, user, stack_id, write=True)
    alignment = apply_alignment_offset(stack_id, offset_x, offset_y)
    persist_alignment_to_db(db, stack_id, alignment)
    db.commit()
    return alignment


def _alignment_job_payload(row: SbfsemReconJob, stack_id: str) -> dict:
    """Convert a database row to the alignment task API status"""
    params = dict(row.params_json or {})
    alignment = None
    if row.status == "completed":
        alignment = load_alignment(stack_id)
    current = int(params.get("progressCurrent") or 0)
    total = max(1, int(params.get("progressTotal") or 1))
    from services.job_status import attach_display
    out = {
        "jobId": row.job_id,
        "stackId": stack_id,
        "jobType": ALIGNMENT_JOB_TYPE,
        "status": row.status,
        "current": current,
        "total": total,
        "percent": int(row.progress or 0),
        "message": params.get("progressMessage") or "",
        "method": params.get("method"),
        "alignmentJobType": params.get("alignmentJobType") or params.get("method"),
        "alignment": alignment,
        "error": row.error_message,
        "celeryTaskId": params.get("celeryTaskId"),
        "createdAt": row.created_at.isoformat() + "Z" if row.created_at else None,
    }
    return attach_display(out, row)


def _find_running_alignment_job(db: Session, stack_id: str) -> Optional[SbfsemReconJob]:
    """Find an in-progress alignment task in the stack"""
    return (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type == ALIGNMENT_JOB_TYPE,
            SbfsemReconJob.status.in_(("pending", "running")),
        )
        .order_by(SbfsemReconJob.created_at.desc())
        .first()
    )


def list_alignment_jobs(
    db: Session,
    stack_id: str,
    limit: int = 5,
) -> List[dict]:
    """List recent alignment tasks in the stack"""
    rows = (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type == ALIGNMENT_JOB_TYPE,
        )
        .order_by(SbfsemReconJob.created_at.desc())
        .limit(max(1, int(limit)))
        .all()
    )
    return [_alignment_job_payload(row, stack_id) for row in rows]


def start_alignment_job(
    db: Session,
    user: dict,
    stack_id: str,
    target_width: int,
    roi: Optional[dict],
    method: str,
) -> dict:
    """Start an asynchronous alignment task (Celery background by default)"""
    assert_stack_access(db, user, stack_id, write=True)

    existing = _find_running_alignment_job(db, stack_id)
    if existing:
        logger.info(
            "Stack %s already has an in-progress alignment job=%s, returning the existing task",
            stack_id,
            existing.job_id,
        )
        return _alignment_job_payload(existing, stack_id)

    slice_count = len(list_tiff_files(get_slices_dir(stack_id)))
    if slice_count <= 0:
        raise ValueError("The image stack has no usable slices")

    job_id = str(uuid.uuid4())
    stored_params = {
        "targetWidth": int(target_width),
        "method": method,
        "roi": roi,
        "progressCurrent": 0,
        "progressTotal": slice_count,
        "progressMessage": "Preparing",
        "alignmentJobType": method,
    }
    job = {
        "jobId": job_id,
        "stackId": stack_id,
        "jobType": ALIGNMENT_JOB_TYPE,
        "status": "running",
        "current": 0,
        "total": slice_count,
        "percent": 0,
        "message": stored_params["progressMessage"],
        "method": method,
        "alignmentJobType": method,
        "alignment": None,
        "error": None,
    }
    ALIGNMENT_JOBS[job_id] = job

    db_row = SbfsemReconJob(
        job_id=job_id,
        stack_id=stack_id,
        job_type=ALIGNMENT_JOB_TYPE,
        params_json=stored_params,
        status="running",
        progress=0,
        created_by=(user or {}).get("user_id"),
    )
    db.add(db_row)
    db.commit()

    use_async = bool(getattr(config, "SBFSEM_ALIGNMENT_ASYNC", True))
    if use_async:
        try:
            from tasks.sbfsem_alignment_tasks import run_stack_alignment_task

            async_result = run_stack_alignment_task.delay(job_id, stack_id)
            stored_params["celeryTaskId"] = async_result.id
            db_row.params_json = stored_params
            db.commit()
            job["celeryTaskId"] = async_result.id
            return job
        except Exception as exc:
            logger.warning("Celery unavailable, alignment falls back to a synchronous thread: %s", exc)

    return _run_alignment_job_sync(db, user, job_id, stack_id, target_width, roi, method)


def _run_alignment_job_sync(
    db: Session,
    user: dict,
    job_id: str,
    stack_id: str,
    target_width: int,
    roi: Optional[dict],
    method: str,
) -> dict:
    """Synchronous fallback when Celery is unavailable (database state is still written)"""
    import threading

    def _run() -> None:
        from utils.database.mysql_db import SessionLocal

        session = SessionLocal()
        try:
            row = (
                session.query(SbfsemReconJob)
                .filter(SbfsemReconJob.job_id == job_id)
                .first()
            )
            if not row:
                return

            def update_progress(current, total, message):
                session.refresh(row)
                safe_total = max(1, int(total))
                percent = int(round(min(100, max(0, current / safe_total * 100))))
                stored = dict(row.params_json or {})
                stored["progressCurrent"] = int(current)
                stored["progressTotal"] = safe_total
                stored["progressMessage"] = message or ""
                row.params_json = stored
                row.progress = percent
                row.status = "running"
                session.commit()
                payload = _alignment_job_payload(row, stack_id)
                ALIGNMENT_JOBS[job_id] = payload

            run_stack_alignment_job(
                session,
                stack_id,
                target_width,
                roi,
                method,
                update_progress,
            )
            session.refresh(row)
            row.status = "completed"
            row.progress = 100
            row.completed_at = datetime.utcnow()
            stored = dict(row.params_json or {})
            stored["progressMessage"] = "Alignment complete"
            row.params_json = stored
            session.commit()
            ALIGNMENT_JOBS[job_id] = _alignment_job_payload(row, stack_id)
        except Exception as error:
            session.rollback()
            row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
            if row:
                row.status = "failed"
                row.error_message = str(error)
                stored = dict(row.params_json or {})
                stored["progressMessage"] = "Alignment failed"
                row.params_json = stored
                row.completed_at = datetime.utcnow()
                session.commit()
                ALIGNMENT_JOBS[job_id] = _alignment_job_payload(row, stack_id)
        finally:
            session.close()

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    return ALIGNMENT_JOBS[job_id]


def get_alignment_job(db: Session, stack_id: str, job_id: str) -> Optional[dict]:
    """Query alignment task status (database first)"""
    row = (
        db.query(SbfsemReconJob)
        .filter(
            SbfsemReconJob.job_id == job_id,
            SbfsemReconJob.stack_id == stack_id,
            SbfsemReconJob.job_type == ALIGNMENT_JOB_TYPE,
        )
        .first()
    )
    if row:
        payload = _alignment_job_payload(row, stack_id)
        ALIGNMENT_JOBS[job_id] = payload
        return payload
    return ALIGNMENT_JOBS.get(job_id)
