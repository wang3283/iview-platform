# SBFSEM 3D reconstruction Celery tasks (async preview / full reconstruction, plus async volume_brick build)
from datetime import datetime
from typing import Any, Dict, Optional

from celery import shared_task

from utils.log_util import get_logger

logger = get_logger("sbfsem_recon_tasks")

RECONSTRUCTION_JOB_TYPES = ("preview_reconstruction", "formal_reconstruction", "volume_brick")


def _manifest_path_from_result(result: dict) -> Optional[str]:
    """Extract the manifest path from the reconstruction result."""
    if not isinstance(result, dict):
        return None
    manifest = result.get("manifest") if isinstance(result.get("manifest"), dict) else result
    return (
        manifest.get("localManifestPath")
        or manifest.get("path")
        or manifest.get("manifestPath")
    )


def _mask_version_from_kwargs_and_result(kwargs: dict, result: dict) -> Optional[str]:
    """Extract the mask version ID from request params or the manifest."""
    if not isinstance(result, dict):
        result = {}
    return (
        kwargs.get("mask_version_id")
        or kwargs.get("maskVersionId")
        or result.get("maskVersionId")
        or result.get("maskVersion")
    )


def _is_job_canceled(session, job_id: str) -> bool:
    """Check whether the reconstruction job has been canceled."""
    from models.mysql.sbfsem import SbfsemReconJob

    session.expire_all()
    row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
    return bool(row and row.status == "canceled")


@shared_task(bind=True, name="tasks.sbfsem_recon_tasks.run_reconstruction")
def run_reconstruction_task(
    self,
    job_id: str,
    stack_id: str,
    preview_mode: bool = False,
    params: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Run 3D reconstruction (preview or full) asynchronously in Celery.

    Args:
        job_id (str): business job ID (SbfsemReconJob.job_id)
        stack_id (str): stack ID
        preview_mode (bool): whether this is a preview reconstruction
        params (dict | None): reconstruction parameters

    Returns:
        dict: reconstruction result summary
    """
    from core.sbfsem.volume_reconstruction_util import (
        build_reconstruction_package,
        preview_reconstruction_package,
    )
    from models.mysql.sbfsem import SbfsemReconJob
    from services.sbfsem_segment_service import stack_segmentation_context
    from utils.database.mysql_db import SessionLocal

    session = SessionLocal()
    task_params = dict(params or {})
    task_params.pop("preview", None)
    job_context = {}

    def _persist_job_context():
        """Write the partial output directory into the job params for cancel cleanup."""
        if not job_context:
            return
        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if not row:
            return
        stored = dict(row.params_json or {})
        output_name = job_context.get("partialOutputDirName")
        if output_name and stored.get("partialOutputDirName") != output_name:
            stored["partialOutputDirName"] = output_name
            row.params_json = stored
            session.commit()

    def update_progress(*args):
        """
        Update job progress in the database, with cooperative cancellation.

        Supports both (percent, message, stage_key) and (current, total, message) callbacks.
        """
        if _is_job_canceled(session, job_id):
            raise RuntimeError("Job canceled")
        if len(args) >= 3 and isinstance(args[0], (int, float)) and isinstance(args[1], (int, float)):
            current, total, message = args[0], args[1], args[2]
            safe_total = max(1, int(total))
            display_percent = min(98, int(round(min(100, max(0, current / safe_total * 100)))))
            stage_key = None
        else:
            display_percent = min(98, max(0, int(args[0])))
            message = str(args[1] if len(args) > 1 else "")
            stage_key = args[2] if len(args) > 2 else None
            current = display_percent
            safe_total = 100
        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row:
            row.status = "running"
            row.progress = display_percent
            stored = dict(row.params_json or {})
            if stage_key:
                stored["progressStage"] = stage_key
            stored["progressMessage"] = message
            if job_context.get("partialOutputDirName"):
                stored["partialOutputDirName"] = job_context["partialOutputDirName"]
            row.params_json = stored
            session.commit()
        self.update_state(
            state="PROGRESS",
            meta={
                "job_id": job_id,
                "stack_id": stack_id,
                "percent": display_percent,
                "message": message,
                "stage": stage_key,
                "current": int(current),
                "total": safe_total,
            },
        )

    try:
        if _is_job_canceled(session, job_id):
            return {"status": "canceled", "job_id": job_id}

        update_progress(0, "Preparing reconstruction", "read_slices")
        with stack_segmentation_context(stack_id):
            builder = preview_reconstruction_package if preview_mode else build_reconstruction_package
            result = builder(
                stack_id=stack_id,
                progress_callback=update_progress,
                job_context=job_context,
                **task_params,
            )
        _persist_job_context()

        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row and row.status == "canceled":
            return {"status": "canceled", "job_id": job_id}

        if row:
            row.status = "completed"
            row.progress = 100
            row.manifest_path = _manifest_path_from_result(result)
            row.mask_version_id = _mask_version_from_kwargs_and_result(task_params, result)
            stored = dict(row.params_json or {})
            stored["progressStage"] = "done"
            stored["progressMessage"] = "3D reconstruction complete"
            row.params_json = stored
            row.completed_at = datetime.utcnow()
            session.commit()

        self.update_state(
            state="SUCCESS",
            meta={"job_id": job_id, "percent": 100, "stage": "done"},
        )
        return result
    except Exception as error:
        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row:
            if row.status == "canceled" or "canceled" in str(error):
                row.error_message = str(error)
                session.commit()
                from core.sbfsem.sbfsem_job_cleanup_util import cleanup_canceled_reconstruction_job
                with stack_segmentation_context(stack_id):
                    cleanup_canceled_reconstruction_job(
                        stack_id,
                        row.params_json,
                        preview_mode=preview_mode,
                    )
                return {"status": "canceled", "job_id": job_id}
            row.status = "failed"
            row.error_message = str(error)
            session.commit()
        logger.exception(
            "3D reconstruction failed job_id=%s stack=%s preview=%s",
            job_id,
            stack_id,
            preview_mode,
        )
        raise
    finally:
        session.close()



@shared_task(bind=True, name="tasks.sbfsem_recon_tasks.run_volume_brick")
def run_volume_brick_task(
    self,
    job_id: str,
    stack_id: str,
    preview_mode: bool = True,
    force_rebuild: bool = False,
    roi: Optional[Dict[str, Any]] = None,
    stack_calibration: Optional[Dict[str, Any]] = None,
) -> dict:
    """
    Build the volume brick (block-face downsampled volume) asynchronously in Celery.

    A first synchronous GET on a large stack would hit the gateway timeout; this task builds
    and writes the brick in the worker while the front end polls the volume-brick endpoint until the cache is ready.
    """
    from core.sbfsem import volume_brick
    from models.mysql.sbfsem import SbfsemReconJob
    from services.sbfsem_segment_service import stack_segmentation_context
    from utils.database.mysql_db import SessionLocal

    session = SessionLocal()

    def update_progress(percent, message="", stage_key=None):
        """Write job progress for front-end polling."""
        if _is_job_canceled(session, job_id):
            raise RuntimeError("Job canceled")
        display_percent = min(98, max(0, int(percent)))
        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row:
            row.status = "running"
            row.progress = display_percent
            stored = dict(row.params_json or {})
            if stage_key:
                stored["progressStage"] = stage_key
            stored["progressMessage"] = str(message or "")
            row.params_json = stored
            session.commit()
        self.update_state(
            state="PROGRESS",
            meta={
                "job_id": job_id,
                "stack_id": stack_id,
                "percent": display_percent,
                "message": message,
                "stage": stage_key,
            },
        )

    try:
        if _is_job_canceled(session, job_id):
            return {"status": "canceled", "job_id": job_id}

        update_progress(0, "Preparing block-face data...", "read_slices")
        with stack_segmentation_context(stack_id):
            meta = volume_brick.get_volume_brick_meta(
                stack_id,
                roi=roi,
                preview_mode=bool(preview_mode),
                force_rebuild=bool(force_rebuild),
                stack_calibration=stack_calibration or {},
                progress_callback=update_progress,
            )

        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row and row.status == "canceled":
            return {"status": "canceled", "job_id": job_id}

        if row:
            row.status = "completed"
            row.progress = 100
            stored = dict(row.params_json or {})
            stored["progressStage"] = "done"
            stored["progressMessage"] = "Block-face data ready"
            stored["fingerprint"] = (meta or {}).get("fingerprint")
            stored["rawUrl"] = (meta or {}).get("rawUrl")
            row.params_json = stored
            row.completed_at = datetime.utcnow()
            session.commit()

        self.update_state(
            state="SUCCESS",
            meta={"job_id": job_id, "percent": 100, "stage": "done"},
        )
        return {
            "status": "completed",
            "job_id": job_id,
            "fingerprint": (meta or {}).get("fingerprint"),
            "rawUrl": (meta or {}).get("rawUrl"),
            "shapeZyx": (meta or {}).get("shapeZyx"),
            "byteLength": (meta or {}).get("byteLength"),
        }
    except Exception as error:
        row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
        if row:
            if row.status == "canceled" or "canceled" in str(error):
                row.error_message = str(error)
                session.commit()
                return {"status": "canceled", "job_id": job_id}
            row.status = "failed"
            row.error_message = str(error)
            session.commit()
        logger.exception("volume brick build failed job_id=%s stack=%s", job_id, stack_id)
        raise
    finally:
        session.close()
