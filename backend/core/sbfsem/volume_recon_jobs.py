"""volume_recon_jobs — split from volume_reconstruction_util (behavior unchanged)."""
# Stacked preview ROI size converted to mask coordinates
from __future__ import annotations

from core.sbfsem.volume_recon_common import *  # noqa: F403

def list_reconstruction_jobs(
    stack_id="default",
    page=1,
    page_size=10,
    keyword=None,
    label_id=None,
    include_preview=False,
    sort_by="created_at",
    sort_order="desc",
):
    """
    List reconstruction tasks, with filtering, sorting and pagination.

    Args:
        stack_id (str): stack ID
        page (int): page number, starting at 1
        page_size (int): items per page
        keyword (str | None): keyword, matched against task name or label name
        label_id (int | None): keep only tasks containing this label ID
        include_preview (bool): whether to include _preview directory tasks
        sort_by (str): sort field created_at|volume_um3|slice_count|label_name|job_name
        sort_order (str): asc or desc

    Returns:
        dict: items, total, page, pageSize
    """
    root = get_reconstruction_root(stack_id)
    jobs = []
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if child.name == "latest":
            continue
        # Hide only the temporary _preview directory. Some tasks were wrongly marked preview=True,
        # so filtering by manifest.preview would leave only old density_bands in the history and prevent returning to the fine mesh.
        if child.name == "_preview" and not include_preview:
            continue
        manifest_path = child / "manifest.json"
        if not manifest_path.exists():
            continue
        with open(manifest_path, "r", encoding="utf-8") as file:
            manifest = json.load(file)
        is_preview = child.name == "_preview"
        label_ids = manifest.get("labelIds") or [manifest.get("labelId")]
        label_ids = [int(item) for item in label_ids if item is not None]
        relative_base = f"{sbfsem_paths.reconstruction_rel_dir(stack_id)}/{child.name}"
        media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
        manifest_url = manifest.get("files", {}).get("manifest")
        if not manifest_url:
            manifest_url = f"{media_prefix}/{relative_base}/manifest.json"
        mesh_ply_url = manifest.get("files", {}).get("meshPly")
        if not mesh_ply_url and manifest.get("meshes"):
            first_mesh = manifest["meshes"][0].get("files") or {}
            mesh_ply_url = first_mesh.get("meshPly")
        method_summary = manifest.get("methodSummary") or _format_reconstruction_method_summary(manifest)
        jobs.append({
            "jobName": child.name,
            "labelName": manifest.get("labelName"),
            "labelIds": label_ids,
            "sliceCount": manifest.get("sliceCount"),
            "volumeUm3": manifest.get("measurements", {}).get("volumeUm3"),
            "createdAt": manifest.get("createdAt"),
            "meshPlyUrl": mesh_ply_url,
            "manifestUrl": manifest_url,
            "preview": is_preview,
            "meshCount": len(manifest.get("meshes") or []),
            "meshEngine": manifest.get("meshEngine"),
            "methodSummary": method_summary,
            "buildOptions": manifest.get("buildOptions") or {},
            "maskVersionId": manifest.get("maskVersionId"),
            "maskFingerprint": manifest.get("maskFingerprint"),
        })

    keyword_text = str(keyword or "").strip().lower()
    if keyword_text:
        jobs = [
            item for item in jobs
            if keyword_text in str(item.get("jobName") or "").lower()
            or keyword_text in str(item.get("labelName") or "").lower()
        ]

    if label_id is not None:
        target_id = int(label_id)
        jobs = [
            item for item in jobs
            if target_id in (item.get("labelIds") or [])
        ]

    sort_key = str(sort_by or "created_at").lower()
    reverse = str(sort_order or "desc").lower() != "asc"

    def _sort_value(item):
        if sort_key == "volume_um3":
            return float(item.get("volumeUm3") or 0)
        if sort_key == "slice_count":
            return int(item.get("sliceCount") or 0)
        if sort_key == "label_name":
            return str(item.get("labelName") or "").lower()
        if sort_key == "job_name":
            return str(item.get("jobName") or "").lower()
        created = item.get("createdAt") or ""
        try:
            return datetime.fromisoformat(str(created))
        except ValueError:
            return datetime.min

    jobs.sort(key=_sort_value, reverse=reverse)

    total = len(jobs)
    page = max(1, int(page or 1))
    page_size = max(1, min(100, int(page_size or 10)))
    start = (page - 1) * page_size
    items = jobs[start:start + page_size]

    return {
        "items": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
    }
def delete_reconstruction_jobs(stack_id="default", job_names=None):
    """
    Delete the given reconstruction task directories (_preview cannot be deleted).

    Args:
        stack_id (str): stack ID
        job_names (list | None): list of task directory names

    Returns:
        dict: deleted, skipped
    """
    import shutil

    names = [str(item).strip() for item in (job_names or []) if str(item).strip()]
    if not names:
        return {"deleted": [], "skipped": []}

    root = get_reconstruction_root(stack_id)
    deleted = []
    skipped = []
    protected = {"_preview", "latest"}
    for name in names:
        if name in protected:
            skipped.append({"jobName": name, "reason": "protected"})
            continue
        target = root / name
        if not target.is_dir():
            skipped.append({"jobName": name, "reason": "not_found"})
            continue
        shutil.rmtree(target)
        deleted.append(name)
    return {"deleted": deleted, "skipped": skipped}
def purge_stack_3d_results(stack_id="default", restore_volume=False, preview_mode=True):
    """
    Completely clear the 3D results of this stack (dedicated entry, unlike "restore original volume", which only rebuilds volume bricks).

    Deletes:
      - all surface meshes / task directories containing a manifest such as _preview

    Args:
        stack_id: stack ID
        restore_volume: kept for compatibility with old calls, no longer used
        preview_mode: kept for compatibility with old calls, no longer used

    Returns:
        dict: deletedJobs / deletedFiles / volumeRestored etc.
    """
    import shutil

    root = get_reconstruction_root(stack_id)
    root.mkdir(parents=True, exist_ok=True)
    # Keep the volume rendering cache directory itself; every other task directory may be deleted
    keep_dirs = {"latest"}
    deleted_jobs = []
    skipped = []
    for child in list(root.iterdir()):
        if not child.is_dir():
            continue
        name = child.name
        if name in keep_dirs:
            skipped.append({"jobName": name, "reason": "kept_for_volume"})
            continue
        # Delete anything with a manifest, or named like surface mesh/density/_preview/microct_cache
        has_manifest = (child / "manifest.json").exists()
        name_hit = (
            name == "_preview"
            or "surface_mesh" in name
            or name.startswith("202")
        )
        if not (has_manifest or name_hit):
            skipped.append({"jobName": name, "reason": "not_mesh_job"})
            continue
        try:
            shutil.rmtree(child)
            deleted_jobs.append(name)
        except Exception as error:
            skipped.append({"jobName": name, "reason": str(error)})

    deleted_files = []
    volume_result = None

    return {
        "purged": True,
        "deletedJobs": deleted_jobs,
        "deletedJobCount": len(deleted_jobs),
        "deletedFiles": deleted_files,
        "skipped": skipped,
        "volumeRestored": bool(volume_result),
        "volume": volume_result,
    }
def get_reconstruction_job_manifest(stack_id="default", job_name=None):
    """
    Read the manifest.json of a single reconstruction task (public interface).

    Args:
        stack_id (str): stack ID
        job_name (str): task directory name

    Returns:
        dict: manifest content
    """
    name = str(job_name or "").strip()
    if not name:
        raise ValueError("job_name must not be empty")
    root = get_reconstruction_root(stack_id)
    manifest_path = root / name / "manifest.json"
    if not manifest_path.exists():
        raise ValueError(f"Reconstruction task not found: {name}")
    with open(manifest_path, "r", encoding="utf-8") as file:
        return json.load(file)
def _load_reconstruction_job_manifest(stack_id, job_name):
    """
    Read the manifest.json of a single reconstruction task (internal compatibility alias).

    Args:
        stack_id (str): stack ID
        job_name (str): task directory name

    Returns:
        dict: manifest content
    """
    return get_reconstruction_job_manifest(stack_id, job_name)
def export_reconstruction_jobs_zip(stack_id="default", job_names=None, allow_preview=False):
    """
    Package multiple reconstruction task directories into a ZIP.

    Args:
        stack_id (str): stack ID
        job_names (list | None): list of task directory names
        allow_preview (bool): whether to allow exporting the _preview directory

    Returns:
        tuple: (absolute zip path, download file name)
    """
    import zipfile

    from core.sbfsem.paths import safe_stack_id as _safe_stack_id

    names = [str(item).strip() for item in (job_names or []) if str(item).strip()]
    if not names:
        raise ValueError("Select at least one reconstruction task")

    root = get_reconstruction_root(stack_id)
    protected = {"_preview", "latest", "_exports"}
    exports_dir = root / "_exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"recon_{_safe_stack_id(stack_id)}_{timestamp}.zip"
    zip_path = exports_dir / zip_filename

    packed = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in names:
            if name in protected:
                if name == "_preview" and allow_preview:
                    pass
                else:
                    continue
            job_dir = root / name
            if not job_dir.is_dir():
                continue
            for file_path in job_dir.rglob("*"):
                if not file_path.is_file():
                    continue
                arcname = f"{name}/{file_path.relative_to(job_dir).as_posix()}"
                zf.write(file_path, arcname)
                packed += 1

    if packed <= 0:
        if zip_path.exists():
            zip_path.unlink()
        raise ValueError("No exportable reconstruction files found")

    return str(zip_path), zip_filename
def export_reconstruction_job_zip(stack_id="default", job_name=None):
    """
    Package a single reconstruction task directory into a ZIP (including the _preview directory).

    Args:
        stack_id (str): stack ID
        job_name (str): task directory name

    Returns:
        tuple: (absolute zip path, download file name)
    """
    name = str(job_name or "").strip()
    if not name:
        raise ValueError("Specify a reconstruction task name")
    allow_preview = name == "_preview"
    return export_reconstruction_jobs_zip(
        stack_id,
        job_names=[name],
        allow_preview=allow_preview,
    )
def compare_reconstruction_jobs(stack_id="default", job_names=None):
    """
    Compare the manifest metrics of two reconstruction history records.

    Args:
        stack_id (str): stack ID
        job_names (list | None): exactly 2 task directory names

    Returns:
        dict: comparison result
    """
    names = [str(item).strip() for item in (job_names or []) if str(item).strip()]
    if len(names) != 2:
        raise ValueError("Comparison requires exactly 2 history records")

    manifest_a = _load_reconstruction_job_manifest(stack_id, names[0])
    manifest_b = _load_reconstruction_job_manifest(stack_id, names[1])

    def _job_summary(job_name, manifest):
        meshes = manifest.get("meshes") or []
        if not meshes and manifest.get("labelId") is not None:
            meshes = [{
                "labelId": manifest.get("labelId"),
                "labelName": manifest.get("labelName"),
                "sliceCount": manifest.get("sliceCount"),
                "measurements": manifest.get("measurements") or {},
            }]
        return {
            "jobName": job_name,
            "labelName": manifest.get("labelName"),
            "labelIds": manifest.get("labelIds") or [manifest.get("labelId")],
            "createdAt": manifest.get("createdAt"),
            "sliceCount": manifest.get("sliceCount"),
            "meshEngine": manifest.get("meshEngine"),
            "volumeUm3": (manifest.get("measurements") or {}).get("volumeUm3"),
            "surfaceAreaUm2": (manifest.get("measurements") or {}).get("surfaceAreaUm2"),
            "meshCount": len(meshes),
            "meshes": [
                {
                    "labelId": item.get("labelId"),
                    "labelName": item.get("labelName"),
                    "sliceCount": item.get("sliceCount"),
                    "volumeUm3": (item.get("measurements") or {}).get("volumeUm3"),
                    "surfaceAreaUm2": (item.get("measurements") or {}).get("surfaceAreaUm2"),
                    "faceCount": (item.get("measurements") or {}).get("faceCount"),
                    "vertexCount": (item.get("measurements") or {}).get("vertexCount"),
                }
                for item in meshes
            ],
        }

    summary_a = _job_summary(names[0], manifest_a)
    summary_b = _job_summary(names[1], manifest_b)

    label_map_a = {int(item["labelId"]): item for item in summary_a["meshes"] if item.get("labelId") is not None}
    label_map_b = {int(item["labelId"]): item for item in summary_b["meshes"] if item.get("labelId") is not None}
    all_label_ids = sorted(set(label_map_a.keys()) | set(label_map_b.keys()))
    label_diffs = []
    for label_id in all_label_ids:
        mesh_a = label_map_a.get(label_id) or {}
        mesh_b = label_map_b.get(label_id) or {}
        vol_a = float(mesh_a.get("volumeUm3") or 0)
        vol_b = float(mesh_b.get("volumeUm3") or 0)
        label_diffs.append({
            "labelId": label_id,
            "labelName": mesh_a.get("labelName") or mesh_b.get("labelName") or f"label_{label_id}",
            "jobA": mesh_a,
            "jobB": mesh_b,
            "volumeDeltaUm3": round(vol_b - vol_a, 3) if mesh_a and mesh_b else None,
            "volumeDeltaPercent": round((vol_b - vol_a) / vol_a * 100, 2) if vol_a > 0 and mesh_a and mesh_b else None,
        })

    return {
        "jobA": summary_a,
        "jobB": summary_b,
        "labelDiffs": label_diffs,
    }
def get_layer_stack_info(
    label_ids=None,
    label_id=None,
    slice_indices=None,
    meta=None,
    roi=None,
    mask_version_id=None,
):
    """
    Get the slices and voxel parameters needed by the stacked animation preview.

    Args:
        label_ids (list | None): list of label IDs
        label_id (int | None): single label ID
        slice_indices (list | None): slice indices
        meta (dict | None): segmentation metadata
        roi (dict | None): reconstruction ROI
        mask_version_id (str | None): mask version snapshot ID

    Returns:
        dict: stacked preview metadata
    """
    with mask_version_read_context(mask_version_id):
        data = meta or load_segmentation_meta()
        effective_roi = resolve_reconstruction_roi(roi)
        resolved_ids = _resolve_label_ids(data, label_id=label_id, label_ids=label_ids)
        indices = list(slice_indices if slice_indices is not None else data.get("maskedSlices") or [])
        indices = sorted({int(item) for item in indices})
        indices = _apply_reconstruction_roi_to_indices(indices, effective_roi)
        z_um, y_um, x_um = get_mask_voxel_spacing_um(data)
        mask_width = int(data.get("maskWidth") or 0)
        mask_height = int(data.get("maskHeight") or 0)
        # Full mask size + ROI (mask coordinates) + first slice index, so the front end places the annotation plane in the same coordinate system as the mesh
        full_mask_width = mask_width
        full_mask_height = mask_height
        mask_roi_out = None
        if effective_roi:
            from core.sbfsem.coord_util import roi_original_to_mask
            mask_roi = roi_original_to_mask(effective_roi, data)
            mask_width = int(mask_roi.get("width") or mask_width)
            mask_height = int(mask_roi.get("height") or mask_height)
            mask_roi_out = {
                "x": int(mask_roi.get("x") or 0),
                "y": int(mask_roi.get("y") or 0),
                "width": mask_width,
                "height": mask_height,
            }
        labels = []
        for target_id in resolved_ids:
            labels.append({
                "labelId": int(target_id),
                "labelName": _label_name(data, target_id),
                "color": _label_color(data, target_id)
            })
        return {
            "sliceIndices": indices,
            "sliceCount": len(indices),
            "spacingUm": {"z": z_um, "y": y_um, "x": x_um},
            "maskWidth": mask_width,
            "maskHeight": mask_height,
            "fullMaskWidth": full_mask_width,
            "fullMaskHeight": full_mask_height,
            "maskRoi": mask_roi_out,
            "zStartIndex": int(indices[0]) if indices else 0,
            "labels": labels,
            "reconstructionRoi": effective_roi,
        }
