from typing import List, Optional

from celery import shared_task

from utils.log_util import get_logger

logger = get_logger("sbfsem_tasks")


@shared_task(bind=True, name="tasks.sbfsem_tasks.build_stack_preview_cache")
def build_stack_preview_cache_task(
    self,
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    clear_first: bool = False,
    max_width: Optional[int] = None,
) -> dict:
    """
    Asynchronously generate the L1 browse preview JPEG cache of an SBFSEM stack.

    Args:
        stack_id (str): stack ID (= project_id)
        slice_indices (list[int] | None): slices to process; None means the whole stack
        clear_first (bool): clear the previews directory cache before generating
        max_width (int | None): cache width

    Returns:
        dict: generation statistics
    """
    from services.sbfsem_preview_service import _run_preview_build

    try:
        total = len(slice_indices) if slice_indices is not None else 0
        self.update_state(state="PROGRESS", meta={"progress": 0, "stack_id": stack_id, "total": total})
        result = _run_preview_build(
            stack_id,
            slice_indices=slice_indices,
            clear_first=clear_first,
            max_width=max_width,
        )
        self.update_state(state="PROGRESS", meta={"progress": 100, "stack_id": stack_id})
        return result
    except Exception as exc:
        logger.exception("SBFSEM preview cache failed stack=%s", stack_id)
        return {"status": "error", "stack_id": stack_id, "message": str(exc)}


@shared_task(bind=True, name="tasks.sbfsem_tasks.build_aligned_stack_preview_cache")
def build_aligned_stack_preview_cache_task(
    self,
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    max_width: Optional[int] = None,
) -> dict:
    """
    Asynchronously generate the aligned browse preview JPEG cache (*_aln.jpg) of an SBFSEM stack.

    Args:
        stack_id (str): stack ID
        slice_indices (list[int] | None): slices to process; None means the whole stack
        max_width (int | None): cache width

    Returns:
        dict: generation statistics
    """
    from services.sbfsem_preview_service import _run_aligned_preview_build

    sid = str(stack_id or "").strip()

    def _progress(current: int, total: int, message: str) -> None:
        percent = int(round(min(100, max(0, current / max(1, total) * 100))))
        self.update_state(
            state="PROGRESS",
            meta={
                "progress": percent,
                "stack_id": sid,
                "current": current,
                "total": total,
                "message": message,
            },
        )

    try:
        result = _run_aligned_preview_build(
            sid,
            slice_indices=slice_indices,
            max_width=max_width,
            progress_callback=_progress,
        )
        return result
    except Exception as exc:
        logger.exception("SBFSEM aligned preview cache failed stack=%s", sid)
        return {"status": "error", "stack_id": sid, "message": str(exc)}
