from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import list_tiff_files
from core.sbfsem.preview_cache import (
    clear_stack_preview_cache,
    generate_aligned_stack_preview_cache,
    generate_stack_preview_cache,
    get_aligned_preview_cache_info,
)
from utils.log_util import get_logger

logger = get_logger(__name__)

ALIGNED_BUILD_STATUS_FILE = "aligned_build_status.json"


def preview_cache_auto_enabled() -> bool:
    """Whether to generate the L1 preview cache automatically after upload/import"""
    return bool(getattr(config, "SBFSEM_PREVIEW_CACHE_AUTO", True))


def preview_cache_async_enabled() -> bool:
    """Whether to prefer generating the preview cache asynchronously through Celery"""
    return bool(getattr(config, "SBFSEM_PREVIEW_CACHE_ASYNC", True))


def resolve_slice_index_for_file(stack_id: str, file_name: str) -> Optional[int]:
    """
    Resolve the slice index from a file name in the slices directory (index after list_tiff_files sorting).

    Args:
        stack_id (str): stack ID
        file_name (str): TIFF file name

    Returns:
        int | None: slice index, None if not found
    """
    base_name = (file_name or "").strip()
    if not base_name:
        return None
    stack_dir = sbfsem_paths.slices_dir(stack_id)
    for idx, path in enumerate(list_tiff_files(stack_dir)):
        if path.name == base_name:
            return idx
    return None


def _run_preview_build(
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    *,
    clear_first: bool = False,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Generate the preview cache synchronously.

    Args:
        stack_id (str): stack ID
        slice_indices (list[int] | None): specified slices; None means the whole stack
        clear_first (bool): whether to clear the stack cache before generating
        max_width (int | None): cache width

    Returns:
        dict: result of generate_stack_preview_cache
    """
    sid = str(stack_id or "").strip()
    if not sid:
        return {"status": "skipped", "reason": "empty_stack_id"}
    if clear_first:
        clear_stack_preview_cache(sid)
    width = max_width or getattr(config, "SBFSEM_PREVIEW_CACHE_WIDTH", 1024)
    result = generate_stack_preview_cache(sid, max_width=width, slice_indices=slice_indices)
    result["status"] = "success"
    return result


def schedule_stack_preview_cache(
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    *,
    clear_first: bool = False,
    max_width: Optional[int] = None,
    force_sync: bool = False,
) -> Dict[str, Any]:
    """
    Schedule L1 preview cache generation for a stack (asynchronous via Celery by default; falls back to synchronous on failure).

    Args:
        stack_id (str): stack ID
        slice_indices (list[int] | None): specified slices; None means the whole stack
        clear_first (bool): clear the disk cache before generating
        max_width (int | None): cache width
        force_sync (bool): force synchronous execution

    Returns:
        dict: {mode, celery_task_id?, result?}
    """
    if not preview_cache_auto_enabled():
        return {"mode": "disabled"}

    sid = str(stack_id or "").strip()
    if not sid:
        return {"mode": "skipped", "reason": "empty_stack_id"}

    use_async = preview_cache_async_enabled() and not force_sync
    if use_async:
        try:
            from tasks.sbfsem_tasks import build_stack_preview_cache_task

            async_result = build_stack_preview_cache_task.delay(
                sid,
                slice_indices=slice_indices,
                clear_first=clear_first,
                max_width=max_width,
            )
            logger.info(
                "Queued SBFSEM preview cache stack=%s slices=%s task=%s",
                sid,
                slice_indices,
                async_result.id,
            )
            return {"mode": "async", "celery_task_id": async_result.id, "stack_id": sid}
        except Exception as exc:
            logger.warning("Celery unavailable, SBFSEM preview cache falls back to synchronous: %s", exc)

    result = _run_preview_build(
        sid,
        slice_indices=slice_indices,
        clear_first=clear_first,
        max_width=max_width,
    )
    return {"mode": "sync", "stack_id": sid, "result": result}


def _aligned_build_status_path(stack_id: str) -> Path:
    """Path of the aligned-preview build status sidecar."""
    preview_dir = Path(sbfsem_paths.previews_dir(stack_id))
    preview_dir.mkdir(parents=True, exist_ok=True)
    return preview_dir / ALIGNED_BUILD_STATUS_FILE


def _read_aligned_build_status(stack_id: str) -> Dict[str, Any]:
    """Read the aligned-preview build status JSON."""
    path = _aligned_build_status_path(stack_id)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_aligned_build_status(stack_id: str, payload: Dict[str, Any]) -> None:
    """Write the aligned-preview build status JSON."""
    path = _aligned_build_status_path(stack_id)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _celery_task_running(task_id: str) -> bool:
    """Whether the Celery task is still running or queued."""
    if not task_id:
        return False
    try:
        from celery.result import AsyncResult

        state = str(AsyncResult(task_id).state or "")
        return state in ("PENDING", "STARTED", "PROGRESS", "RETRY", "RECEIVED")
    except Exception:
        return False


def get_aligned_preview_cache_status(stack_id: str) -> Dict[str, Any]:
    """
    Aligned-preview cache + background build job status (polled by the front end).

    Args:
        stack_id (str): stack ID

    Returns:
        dict: cachedSlices, sliceCount, complete, building, percent, message, etc.
    """
    sid = str(stack_id or "").strip()
    cache_info = get_aligned_preview_cache_info(sid)
    status = _read_aligned_build_status(sid)
    celery_task_id = str(status.get("celeryTaskId") or "")
    building = False
    if status.get("status") == "running" and not cache_info.get("complete"):
        if celery_task_id:
            building = _celery_task_running(celery_task_id)
            if not building:
                status = dict(status)
                status["status"] = "interrupted"
                status["message"] = status.get("message") or "Background job interrupted; it will be queued again"
                _write_aligned_build_status(sid, status)
        else:
            building = True
    return {
        **cache_info,
        "stackId": sid,
        "building": building,
        "buildStatus": status.get("status") or ("complete" if cache_info.get("complete") else "idle"),
        "percent": int(status.get("percent") or 0),
        "current": int(status.get("current") or 0),
        "buildTotal": int(status.get("total") or cache_info.get("sliceCount") or 0),
        "message": status.get("message") or "",
        "celeryTaskId": celery_task_id or None,
        "startedAt": status.get("startedAt"),
        "finishedAt": status.get("finishedAt"),
    }


def _run_aligned_preview_build(
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    *,
    max_width: Optional[int] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """
    Generate the aligned-preview cache synchronously.

    Args:
        stack_id (str): stack ID
        slice_indices (list[int] | None): specified slices
        max_width (int | None): cache width
        progress_callback: progress callback

    Returns:
        dict: result of generate_aligned_stack_preview_cache
    """
    sid = str(stack_id or "").strip()
    if not sid:
        return {"status": "skipped", "reason": "empty_stack_id"}
    width = max_width or getattr(config, "SBFSEM_PREVIEW_CACHE_WIDTH", 1024)

    def _progress(current: int, total: int, message: str) -> None:
        percent = int(round(min(100, max(0, current / max(1, total) * 100))))
        prev = _read_aligned_build_status(sid)
        _write_aligned_build_status(
            sid,
            {
                **prev,
                "status": "running",
                "percent": percent,
                "current": int(current),
                "total": int(total),
                "message": message,
                "startedAt": prev.get("startedAt") or datetime.utcnow().isoformat() + "Z",
            },
        )
        if progress_callback:
            progress_callback(current, total, message)

    _write_aligned_build_status(
        sid,
        {
            "status": "running",
            "percent": 0,
            "current": 0,
            "total": 0,
            "message": "Preparing aligned preview generation",
            "startedAt": datetime.utcnow().isoformat() + "Z",
        },
    )
    try:
        result = generate_aligned_stack_preview_cache(
            sid,
            max_width=width,
            slice_indices=slice_indices,
            progress_callback=_progress,
        )
        finished = datetime.utcnow().isoformat() + "Z"
        if result.get("status") == "skipped":
            _write_aligned_build_status(
                sid,
                {
                    "status": "skipped",
                    "percent": 0,
                    "message": result.get("reason") or "skipped",
                    "finishedAt": finished,
                },
            )
        else:
            _write_aligned_build_status(
                sid,
                {
                    "status": "completed",
                    "percent": 100,
                    "current": result.get("total") or 0,
                    "total": result.get("total") or 0,
                    "message": "Aligned preview cache complete",
                    "finishedAt": finished,
                    "generated": result.get("generated"),
                    "skipped": result.get("skipped"),
                    "failed": result.get("failed"),
                },
            )
        result["buildStatus"] = _read_aligned_build_status(sid).get("status")
        return result
    except Exception as exc:
        _write_aligned_build_status(
            sid,
            {
                "status": "failed",
                "percent": 0,
                "message": str(exc),
                "finishedAt": datetime.utcnow().isoformat() + "Z",
            },
        )
        raise


def schedule_aligned_stack_preview_cache(
    stack_id: str,
    slice_indices: Optional[List[int]] = None,
    *,
    max_width: Optional[int] = None,
    force_sync: bool = False,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Schedule batch generation of the aligned-preview L1 cache (asynchronous via Celery by default).

    Args:
        stack_id (str): stack ID
        slice_indices (list[int] | None): specified slices; None means the whole stack
        max_width (int | None): cache width
        force_sync (bool): force synchronous execution
        force (bool): rebuild even if already complete

    Returns:
        dict: {mode, celery_task_id?, result?, reason?}
    """
    if not preview_cache_auto_enabled():
        return {"mode": "disabled"}

    sid = str(stack_id or "").strip()
    if not sid:
        return {"mode": "skipped", "reason": "empty_stack_id"}

    cache_info = get_aligned_preview_cache_info(sid)
    if cache_info.get("complete") and not force:
        return {"mode": "skipped", "reason": "already_complete", "stack_id": sid}

    status = get_aligned_preview_cache_status(sid)
    if status.get("building") and not force:
        return {
            "mode": "already_running",
            "stack_id": sid,
            "celery_task_id": status.get("celeryTaskId"),
        }

    use_async = preview_cache_async_enabled() and not force_sync
    if use_async:
        try:
            from tasks.sbfsem_tasks import build_aligned_stack_preview_cache_task

            async_result = build_aligned_stack_preview_cache_task.delay(
                sid,
                slice_indices=slice_indices,
                max_width=max_width,
            )
            _write_aligned_build_status(
                sid,
                {
                    "status": "running",
                    "percent": 0,
                    "current": 0,
                    "total": cache_info.get("sliceCount") or 0,
                    "message": "Aligned preview generation queued",
                    "celeryTaskId": async_result.id,
                    "startedAt": datetime.utcnow().isoformat() + "Z",
                },
            )
            logger.info(
                "Queued SBFSEM aligned preview cache stack=%s task=%s",
                sid,
                async_result.id,
            )
            return {"mode": "async", "celery_task_id": async_result.id, "stack_id": sid}
        except Exception as exc:
            logger.warning("Celery unavailable, aligned preview cache falls back to synchronous: %s", exc)

    result = _run_aligned_preview_build(
        sid,
        slice_indices=slice_indices,
        max_width=max_width,
    )
    return {"mode": "sync", "stack_id": sid, "result": result}


def ensure_aligned_preview_cache_scheduled(stack_id: str) -> Dict[str, Any]:
    """
    If alignment results exist but the cache is incomplete, queue background generation automatically (idempotent).

    Args:
        stack_id (str): stack ID

    Returns:
        dict: scheduling result
    """
    sid = str(stack_id or "").strip()
    if not sid:
        return {"mode": "skipped", "reason": "empty_stack_id"}
    from core.sbfsem.image_util import load_alignment

    alignment = load_alignment(sid)
    if not alignment.get("transforms"):
        return {"mode": "skipped", "reason": "no_alignment"}
    cache_info = get_aligned_preview_cache_info(sid)
    if cache_info.get("complete"):
        return {"mode": "skipped", "reason": "already_complete"}
    return schedule_aligned_stack_preview_cache(sid)


def schedule_slice_preview_cache(
    stack_id: str,
    slice_index: int,
    *,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Schedule rebuilding of a single-slice preview cache (slices uploaded directly to the slices directory).

    Args:
        stack_id (str): stack ID
        slice_index (int): slice index
        max_width (int | None): cache width

    Returns:
        dict: return value of schedule_stack_preview_cache
    """
    return schedule_stack_preview_cache(
        stack_id,
        slice_indices=[int(slice_index)],
        clear_first=False,
        max_width=max_width,
    )


def schedule_slice_preview_for_file(
    stack_id: str,
    file_name: str,
    *,
    max_width: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Schedule a single-slice preview cache by file name.

    Args:
        stack_id (str): stack ID
        file_name (str): TIFF file name in the slices directory
        max_width (int | None): cache width

    Returns:
        dict: scheduling result; skipped when the index cannot be resolved
    """
    slice_index = resolve_slice_index_for_file(stack_id, file_name)
    if slice_index is None:
        logger.warning("Slice index not found stack=%s file=%s", stack_id, file_name)
        return {"mode": "skipped", "reason": "slice_not_found", "file_name": file_name}
    return schedule_slice_preview_cache(stack_id, slice_index, max_width=max_width)


def collect_sbfsem_stack_ids_from_batch(
    image_ids: List[str],
    upload_metadata: Optional[Dict[str, Any]] = None,
) -> Set[str]:
    """
    Infer the SBFSEM stack IDs (project_id) involved from the image_id list of a batch upload.

    Args:
        image_ids (list[str]): image IDs of this batch
        upload_metadata (dict | None): upload metadata (including microscope_code / project_id)

    Returns:
        set[str]: set of stack IDs
    """
    from services.sbfsem_service import is_stack_microscope

    meta = upload_metadata or {}
    stack_ids: Set[str] = set()
    micro = str(meta.get("microscope_code") or "").strip()
    project_id = str(meta.get("project_id") or "").strip()
    if is_stack_microscope(micro) and project_id:
        stack_ids.add(project_id)
    if not image_ids:
        return stack_ids

    from utils.database.mysql_db import SessionLocal
    from models.mysql.image import Image

    db = SessionLocal()
    try:
        rows = db.query(Image).filter(Image.image_id.in_(image_ids)).all()
        for row in rows:
            if is_stack_microscope(row.microscope_code) and row.project_id:
                stack_ids.add(str(row.project_id).strip())
    finally:
        db.close()
    return {sid for sid in stack_ids if sid}


def finalize_ingest_batch_preview_cache(
    image_ids: List[str],
    upload_metadata: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    At the end of batch ingest post-processing: queue a whole-stack L1 preview cache for the SBFSEM stacks involved.

    Old caches become invalid after slices are reordered, so clear + whole-stack generation runs once at the end of the batch.

    Args:
        image_ids (list[str]): image_ids of this batch
        upload_metadata (dict | None): upload metadata

    Returns:
        list[dict]: scheduling result for each stack
    """
    if not preview_cache_auto_enabled():
        return []
    stack_ids = collect_sbfsem_stack_ids_from_batch(image_ids, upload_metadata)
    results: List[Dict[str, Any]] = []
    for stack_id in sorted(stack_ids):
        item = schedule_stack_preview_cache(stack_id, slice_indices=None, clear_first=True)
        results.append(item)
    return results
