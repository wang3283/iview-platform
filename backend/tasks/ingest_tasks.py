# Ingest tasks: automatic scale bar detection, QC, normalized copy, thumbnail
from typing import Optional

from celery import shared_task

from utils.log_util import get_logger


logger = get_logger("ingest_tasks")


@shared_task(bind=True, name="tasks.ingest_tasks.run_quality_check")
def run_quality_check(self, image_id: str) -> dict:
    """Run QC on the given image (sharpness/contrast/noise/brightness/scale bar/MD5 duplicate)

    Args:
        image_id: image ID

    Returns:
        {status, image_id, quality_status}
    """
    from services.ingest_service import quality_check_image
    try:
        status_label = quality_check_image(image_id)
        return {"status": "success", "image_id": image_id, "quality_status": status_label}
    except Exception as exc:
        logger.exception("QC failed %s", image_id)
        return {"status": "error", "image_id": image_id, "message": str(exc)}


@shared_task(bind=True, name="tasks.ingest_tasks.detect_scale_bar")
def detect_scale_bar(self, image_id: str) -> dict:
    """Automatically detect the scale bar of the given image and attempt OCR

    Args:
        image_id: image ID

    Returns:
        {status, image_id, calibrated}
    """
    from services.ingest_service import auto_detect_scale
    try:
        result = auto_detect_scale(image_id)
        return {
            "status": "success",
            "image_id": image_id,
            "calibrated": result.get("is_calibrated", False),
            "scale": result,
        }
    except Exception as exc:
        logger.exception("Scale bar detection failed %s", image_id)
        return {"status": "error", "image_id": image_id, "message": str(exc)}


@shared_task(bind=True, name="tasks.ingest_tasks.batch_post_upload")
def batch_post_upload(self, image_ids: list, options: Optional[dict] = None) -> dict:
    """Run post-processing in batch after one upload (thumbnail + scale bar + QC)

    Args:
        image_ids: list of image IDs
        options: optional settings

    Returns:
        summary result
    """
    from services.ingest_service import post_upload_for_image
    options = options or {}
    results = []
    total = len(image_ids)
    for idx, image_id in enumerate(image_ids):
        try:
            r = post_upload_for_image(image_id, options)
            results.append({"image_id": image_id, "status": "success", **r})
        except Exception as exc:
            logger.exception("Post-processing failed %s", image_id)
            results.append({"image_id": image_id, "status": "error", "message": str(exc)})
        self.update_state(state="PROGRESS",
                          meta={"progress": int(100 * (idx + 1) / max(total, 1))})
    ok = sum(1 for r in results if r["status"] == "success")
    preview_jobs = []
    try:
        from services.sbfsem_preview_service import finalize_ingest_batch_preview_cache

        preview_jobs = finalize_ingest_batch_preview_cache(image_ids, options)
    except Exception as exc:
        logger.warning("Failed to enqueue SBFSEM preview cache: %s", exc)
    return {
        "total": total,
        "success": ok,
        "results": results,
        "sbfsem_preview_jobs": preview_jobs,
    }
