# Safe cleanup after a canceled SBFSEM async job
"""
Clean up incomplete output directories after cooperative cancellation; completed results are never deleted.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Optional

from utils.log_util import get_logger

logger = get_logger("sbfsem_job_cleanup")


def is_candidate_version_complete(version_id: str) -> bool:
    """
    Check whether the candidate version directory is completely written.

    Args:
        version_id (str): CV version ID

    Returns:
        bool: True if complete
    """
    from core.sbfsem import sbfsem_version_util as version_util

    safe_id = str(version_id or "").strip()
    if not safe_id.startswith("CV-"):
        return False
    version_dir = version_util._candidate_version_dir(safe_id)
    required = ("version.json", "components.json", "label_volume.npz", "meta.json")
    return version_dir.is_dir() and all((version_dir / name).is_file() for name in required)


def _remove_candidate_catalog_entry(version_id: str) -> bool:
    """
    Remove the given version entry from the live meta candidate catalog.

    Args:
        version_id (str): CV version ID

    Returns:
        bool: whether anything changed
    """
    from core.sbfsem.segmentation_util import load_segmentation_meta, save_segmentation_meta
    from core.sbfsem.sbfsem_version_util import ensure_version_meta_fields

    meta = ensure_version_meta_fields(load_segmentation_meta())
    catalog = list(meta.get("candidateVersionCatalog") or [])
    filtered = [item for item in catalog if item.get("versionId") != version_id]
    if len(filtered) == len(catalog):
        return False
    meta["candidateVersionCatalog"] = filtered
    save_segmentation_meta(meta)
    return True


def cleanup_incomplete_candidate_version(version_id: str) -> bool:
    """
    Delete an incomplete CV version directory and its leftover catalog entry (completed versions are kept).

    Args:
        version_id (str): CV version ID

    Returns:
        bool: whether cleanup was performed
    """
    from core.sbfsem import sbfsem_version_util as version_util

    safe_id = str(version_id or "").strip()
    if not safe_id.startswith("CV-"):
        return False
    if is_candidate_version_complete(safe_id):
        logger.info("Skipped cleanup of completed candidate version version_id=%s", safe_id)
        return False

    version_dir = version_util._candidate_version_dir(safe_id)
    removed_dir = False
    if version_dir.exists():
        shutil.rmtree(version_dir, ignore_errors=True)
        removed_dir = True
        logger.info("Cleaned incomplete candidate version directory %s", version_dir)

    removed_catalog = _remove_candidate_catalog_entry(safe_id)
    return removed_dir or removed_catalog


def is_reconstruction_manifest_complete(manifest_path: Path) -> bool:
    """
    Check whether the reconstruction manifest indicates a complete write.

    Args:
        manifest_path (Path): path to manifest.json

    Returns:
        bool: True if complete
    """
    if not manifest_path.is_file():
        return False
    try:
        with open(manifest_path, "r", encoding="utf-8") as file:
            manifest = json.load(file)
    except Exception:
        return False
    meshes = manifest.get("meshes")
    if isinstance(meshes, list) and meshes:
        return True
    if manifest.get("labelId") is not None and manifest.get("measurements"):
        return True
    return False


def cleanup_incomplete_reconstruction_output(
    stack_id: str,
    output_dir_name: str,
    *,
    preview_mode: bool = False,
) -> bool:
    """
    Delete an incomplete reconstruction output directory (manifest missing or incomplete).

    Args:
        stack_id (str): stack ID
        output_dir_name (str): subdirectory name under the reconstruction root, e.g. _preview or a job directory
        preview_mode (bool): whether this is a preview directory (allows cleaning _preview)

    Returns:
        bool: whether cleanup was performed
    """
    from core.sbfsem.volume_reconstruction_util import get_reconstruction_root

    safe_name = str(output_dir_name or "").strip()
    if not safe_name:
        return False
    if safe_name in ("latest", "_exports"):
        return False
    if safe_name == "_preview" and not preview_mode:
        return False

    target_dir = get_reconstruction_root(stack_id) / safe_name
    if not target_dir.exists():
        return False

    manifest_path = target_dir / "manifest.json"
    if is_reconstruction_manifest_complete(manifest_path):
        logger.info("Skipped cleanup of completed reconstruction directory stack=%s dir=%s", stack_id, safe_name)
        return False

    shutil.rmtree(target_dir, ignore_errors=True)
    logger.info("Cleaned incomplete reconstruction directory stack=%s dir=%s", stack_id, safe_name)
    return True


def cleanup_canceled_candidate_job(stack_id: str, params: Optional[dict]) -> None:
    """
    Clean up the directory of partialVersionId after a candidate extraction job is canceled.

    Args:
        stack_id (str): stack ID (reserved for tracing)
        params (dict | None): job params_json
    """
    _ = stack_id
    version_id = (params or {}).get("partialVersionId")
    if version_id:
        cleanup_incomplete_candidate_version(str(version_id))


def cleanup_canceled_reconstruction_job(
    stack_id: str,
    params: Optional[dict],
    *,
    preview_mode: bool = False,
) -> None:
    """
    Clean up the partial output directory after a reconstruction job is canceled.

    Args:
        stack_id (str): stack ID
        params (dict | None): job params_json
        preview_mode (bool): whether this is a preview job
    """
    params = params or {}
    output_name = params.get("partialOutputDirName")
    if output_name:
        cleanup_incomplete_reconstruction_output(
            stack_id,
            str(output_name),
            preview_mode=preview_mode or output_name == "_preview",
        )
        return
    if preview_mode:
        cleanup_incomplete_reconstruction_output(stack_id, "_preview", preview_mode=True)
