from typing import List, Optional

from celery import shared_task

from utils.log_util import get_logger


logger = get_logger("ai_tasks")


def _mark_analysis_failed(task_id: str, message: str) -> None:
    from datetime import datetime
    from models.mysql.analysis import AnalysisTask
    from utils.database.mysql_db import SessionLocal

    db = SessionLocal()
    try:
        task = db.query(AnalysisTask).filter(AnalysisTask.task_id == task_id).first()
        if task:
            task.status = "failed"
            task.failed_count = task.image_count or task.failed_count or 0
            task.finished_time = datetime.now()
            task.remark = message[:1000]
            db.commit()
    finally:
        db.close()


@shared_task(bind=True, name="tasks.ai_tasks.run_inference")
def run_inference(self, task_id: str) -> dict:
    """Run inference on all images in the given analysis_task

    Args:
        task_id: AnalysisTask.task_id

    Returns:
        {status, task_id, success_count, failed_count}
    """
    from services.ai_service import execute_analysis_task
    try:
        result = execute_analysis_task(task_id, progress_cb=self.update_state)
        return {"status": "success", "task_id": task_id, **result}
    except Exception as exc:
        logger.exception("AI task failed %s", task_id)
        _mark_analysis_failed(task_id, str(exc))
        return {"status": "error", "task_id": task_id, "message": str(exc)}


@shared_task(bind=True, name="tasks.ai_tasks.run_prelabel")
def run_prelabel(self, annotation_task_id: str, model_id: str) -> dict:
    """Run AI pre-labeling for an annotation task (local YOLO)

    Args:
        annotation_task_id: annotation task ID
        model_id: model version ID
    """
    from services.annotation_service import run_ai_prelabel
    try:
        result = run_ai_prelabel(annotation_task_id, model_id, progress_cb=self.update_state)
        return {"status": "success", **result}
    except Exception as exc:
        logger.exception("AI pre-labeling failed %s", annotation_task_id)
        return {"status": "error", "message": str(exc)}


@shared_task(bind=True, name="tasks.ai_tasks.run_xal_server_prelabel")
def run_xal_server_prelabel(self,
                            annotation_task_id: str,
                            xal_model_id: Optional[str] = None,
                            conf: float = 0.3) -> dict:
    """Batch pre-label an annotation task through the model service (X-AnyLabeling-Server)

    Args:
        annotation_task_id: annotation task ID
        xal_model_id: XAL model ID
        conf: confidence threshold
    """
    import config
    from services.annotation_service import run_xal_server_prelabel
    from services import xal_server_client

    max_retries = int(getattr(config, "XAL_PRELABEL_MAX_RETRIES", 5) or 5)
    retry_delay = int(getattr(config, "XAL_PRELABEL_RETRY_DELAY_SEC", 60) or 60)
    try:
        result = run_xal_server_prelabel(
            annotation_task_id,
            xal_model_id=xal_model_id,
            conf=conf,
            progress_cb=self.update_state,
        )
        return {"status": "success", **result}
    except xal_server_client.XalServerBusyError as exc:
        if self.request.retries < max_retries:
            logger.warning(
                "XAL pre-labeling busy, retrying in %ss (%s/%s) task=%s",
                retry_delay, self.request.retries + 1, max_retries, annotation_task_id,
            )
            raise self.retry(exc=exc, countdown=retry_delay, max_retries=max_retries)
        logger.error("XAL pre-labeling retries exhausted %s", annotation_task_id)
        return {"status": "error", "message": str(exc), "retries_exhausted": True}
    except Exception as exc:
        logger.exception("XAL pre-labeling failed %s", annotation_task_id)
        return {"status": "error", "message": str(exc)}


# Full YOLO training can take days; the global CELERY_TASK_TIME_LIMIT=1800 would hard-kill the process without writing back failed
# Soft/hard limits are set to one week (soft limit 1 hour earlier so failed can be written)
@shared_task(
    bind=True,
    name="tasks.ai_tasks.run_training",
    soft_time_limit=7 * 24 * 3600 - 3600,
    time_limit=7 * 24 * 3600,
)
def run_training(self, training_id: str) -> dict:
    """Start model training

    Args:
        training_id: TrainingJob.training_id
    """
    from services.annotation_service import execute_training
    try:
        return execute_training(training_id, progress_cb=self.update_state)
    except Exception as exc:
        logger.exception("Model training failed %s", training_id)
        return {"status": "error", "message": str(exc)}
