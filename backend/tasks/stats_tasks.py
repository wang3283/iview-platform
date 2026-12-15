from celery import shared_task

from utils.log_util import get_logger


logger = get_logger("stats_tasks")


def _mark_statistics_failed(statistics_task_id: str) -> None:
    from models.mysql.statistics import StatisticsTask
    from utils.database.mysql_db import SessionLocal

    db = SessionLocal()
    try:
        task = db.query(StatisticsTask).filter(
            StatisticsTask.statistics_task_id == statistics_task_id).first()
        if task:
            task.status = "failed"
            db.commit()
    finally:
        db.close()


@shared_task(bind=True, name="tasks.stats_tasks.run_statistics")
def run_statistics(self, statistics_task_id: str) -> dict:
    """Run a statistics task (four-level summary: object -> image -> sample -> group)

    Args:
        statistics_task_id: StatisticsTask.statistics_task_id
    """
    from services.stats_service import execute_statistics
    try:
        return execute_statistics(statistics_task_id, progress_cb=self.update_state)
    except Exception as exc:
        logger.exception("Statistics task failed %s", statistics_task_id)
        _mark_statistics_failed(statistics_task_id)
        return {"status": "error", "message": str(exc)}


@shared_task(bind=True, name="tasks.stats_tasks.export_excel")
def export_excel(self, statistics_task_id: str, level: str = "all") -> dict:
    """Export statistics to Excel

    Args:
        statistics_task_id: statistics task ID
        level: object/image/sample/group/all
    """
    from services.stats_service import export_statistics_excel
    try:
        path = export_statistics_excel(statistics_task_id, level)
        return {"status": "success", "file_path": path}
    except Exception as exc:
        logger.exception("Excel export failed %s", statistics_task_id)
        return {"status": "error", "message": str(exc)}
