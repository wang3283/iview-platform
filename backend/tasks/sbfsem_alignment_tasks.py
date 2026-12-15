from datetime import datetime

from celery import shared_task

from utils.log_util import get_logger

logger = get_logger("sbfsem_alignment_tasks")


@shared_task(
    bind=True,
    name="tasks.sbfsem_alignment_tasks.run_stack_alignment",
    acks_late=True,
    reject_on_worker_lost=True,
    track_started=True,
)
def run_stack_alignment_task(self, job_id: str, stack_id: str) -> dict:
    """
    Run SBFSEM stack translation alignment asynchronously.

    Args:
        job_id (str): business job ID
        stack_id (str): stack ID

    Returns:
        dict: completion summary or error information
    """
    from models.mysql.sbfsem import SbfsemReconJob
    from services.sbfsem_align_service import run_stack_alignment_job
    from utils.database.mysql_db import SessionLocal

    session = SessionLocal()
    try:
        row = (
            session.query(SbfsemReconJob)
            .filter(SbfsemReconJob.job_id == job_id, SbfsemReconJob.stack_id == stack_id)
            .first()
        )
        if not row:
            return {"status": "error", "message": "Job does not exist"}
        if row.status in ("failed", "completed", "canceled"):
            return {"status": row.status, "job_id": job_id}
        if row.status != "running":
            row.status = "running"
            session.commit()

        def _progress(current: int, total: int, message: str) -> None:
            session.refresh(row)
            if row.status == "canceled":
                return
            safe_total = max(1, int(total))
            percent = int(round(min(100, max(0, int(current) / safe_total * 100))))
            stored = dict(row.params_json or {})
            stored["progressCurrent"] = int(current)
            stored["progressTotal"] = safe_total
            stored["progressMessage"] = message or ""
            row.params_json = stored
            row.progress = percent
            row.status = "running"
            session.commit()
            self.update_state(
                state="PROGRESS",
                meta={
                    "percent": percent,
                    "current": int(current),
                    "total": safe_total,
                    "message": message,
                    "job_id": job_id,
                },
            )

        params = dict(row.params_json or {})
        alignment = run_stack_alignment_job(
            session,
            stack_id,
            int(params.get("targetWidth") or 512),
            params.get("roi"),
            str(params.get("method") or "smart"),
            _progress,
        )
        session.refresh(row)
        if row.status == "canceled":
            return {"status": "canceled", "job_id": job_id}
        row.status = "completed"
        row.progress = 100
        row.completed_at = datetime.utcnow()
        stored = dict(row.params_json or {})
        stored["progressCurrent"] = stored.get("progressTotal") or len(
            alignment.get("transforms") or []
        )
        stored["progressMessage"] = "Alignment complete"
        row.params_json = stored
        session.commit()
        return {
            "status": "completed",
            "job_id": job_id,
            "transformCount": len(alignment.get("transforms") or []),
        }
    except Exception as exc:
        logger.exception("SBFSEM stack alignment failed job=%s stack=%s", job_id, stack_id)
        try:
            row = session.query(SbfsemReconJob).filter(SbfsemReconJob.job_id == job_id).first()
            if row and row.status not in ("canceled", "completed"):
                row.status = "failed"
                row.error_message = str(exc)
                stored = dict(row.params_json or {})
                stored["progressMessage"] = "Alignment failed"
                row.params_json = stored
                row.completed_at = datetime.utcnow()
                session.commit()
        except Exception:
            session.rollback()
        return {"status": "error", "job_id": job_id, "message": str(exc)}
    finally:
        session.close()
