"""
Export label.tif and labels.ome.zarr for reconstruction jobs
"""

import json
import logging
import shutil
from pathlib import Path

import numpy as np

import config
from core.sbfsem import paths as sbfsem_paths

logger = logging.getLogger("emview")

LABEL_TIF_NAME = "label.tif"
LABELS_OME_ZARR_NAME = "labels.ome.zarr"


def _load_npz_volume(npz_path):
    """
    Read a single label_volume NPZ file.

    Args:
        npz_path (Path): NPZ path

    Returns:
        tuple: volume (Z,Y,X), slice_indices, spacing_um, label_id
    """
    data = np.load(npz_path, allow_pickle=False)
    volume = np.asarray(data["volume"], dtype=np.uint8)
    slice_indices = np.asarray(data["slice_indices"], dtype=np.int32).tolist()
    spacing_raw = np.asarray(data["spacing_um"], dtype=np.float64).reshape(-1)
    spacing_um = (
        float(spacing_raw[0]),
        float(spacing_raw[1]),
        float(spacing_raw[2]),
    )
    label_id = int(np.asarray(data["label_id"]).reshape(-1)[0])
    return volume, slice_indices, spacing_um, label_id


def _collect_label_volume_npz_files(job_dir):
    """
    List the label_volume*.npz files in a job directory.

    Args:
        job_dir (Path): job directory

    Returns:
        list[Path]: NPZ paths sorted by file name
    """
    paths = sorted(job_dir.glob("label_volume*.npz"))
    return [item for item in paths if item.is_file()]


def _merge_label_volume_entries(entries):
    """
    Merge several label volumes into a single label map (pixel value = labelId, background = 0).

    Args:
        entries (list[dict]): labelId, volume, cropBounds (optional)

    Returns:
        tuple: label_map, slice_indices, spacing_um
    """
    if not entries:
        raise ValueError("No label volumes to merge")

    slice_indices = entries[0].get("sliceIndices")
    spacing_um = entries[0].get("spacingUm")
    same_shape = all(
        np.asarray(entry["volume"]).shape == np.asarray(entries[0]["volume"]).shape
        for entry in entries
    )
    has_bounds = all(entry.get("cropBounds") for entry in entries)

    if len(entries) == 1 or (same_shape and not has_bounds):
        entry = entries[0]
        label_map = np.zeros(np.asarray(entry["volume"]).shape, dtype=np.uint16)
        for item in entries:
            volume = np.asarray(item["volume"])
            mask = volume > 0
            if np.any(label_map[mask]):
                logger.warning("Overlapping pixels of multiple label volumes kept the label ID written first: %s", item["labelId"])
            label_map[mask] = int(item["labelId"])
        return label_map, slice_indices, spacing_um

    bounds_list = []
    for entry in entries:
        bounds = entry.get("cropBounds") or {"z0": 0, "y0": 0, "x0": 0}
        volume = np.asarray(entry["volume"])
        z0_item = int(bounds.get("z0", 0))
        y0_item = int(bounds.get("y0", 0))
        x0_item = int(bounds.get("x0", 0))
        bounds_list.append({
            "z0": z0_item,
            "y0": y0_item,
            "x0": x0_item,
            "z1": z0_item + volume.shape[0],
            "y1": y0_item + volume.shape[1],
            "x1": x0_item + volume.shape[2],
        })
        entry["cropBounds"] = bounds_list[-1]

    z0 = min(int(item["z0"]) for item in bounds_list)
    y0 = min(int(item["y0"]) for item in bounds_list)
    x0 = min(int(item["x0"]) for item in bounds_list)
    z1 = max(int(item["z1"]) for item in bounds_list)
    y1 = max(int(item["y1"]) for item in bounds_list)
    x1 = max(int(item["x1"]) for item in bounds_list)

    label_map = np.zeros((z1 - z0, y1 - y0, x1 - x0), dtype=np.uint16)
    for item in entries:
        bounds = item["cropBounds"]
        volume = np.asarray(item["volume"])
        label_id = int(item["labelId"])
        dz = int(bounds["z0"]) - z0
        dy = int(bounds["y0"]) - y0
        dx = int(bounds["x0"]) - x0
        target = label_map[
            dz:dz + volume.shape[0],
            dy:dy + volume.shape[1],
            dx:dx + volume.shape[2],
        ]
        if target.shape != volume.shape:
            raise ValueError(
                f"Label {label_id} volume data is inconsistent with the cropBounds offset: "
                f"{volume.shape} vs {target.shape}"
            )
        mask = volume > 0
        if np.any(target[mask]):
            logger.warning("Overlapping pixels of multiple label volumes kept the label ID written first: %s", label_id)
        target[mask] = label_id
        if spacing_um is None and item.get("spacingUm"):
            spacing_um = item["spacingUm"]
    return label_map, slice_indices, spacing_um


def _merge_label_volumes(npz_files, manifest=None):
    """
    Merge label volumes from NPZ files; with several labels and different crop boxes, use the cropBounds of the manifest meshes.

    Args:
        npz_files (list[Path]): list of NPZ paths
        manifest (dict | None): reconstruction manifest

    Returns:
        tuple: label_map, slice_indices, spacing_um
    """
    if not npz_files:
        raise ValueError("No label_volume NPZ files found")

    meshes = (manifest or {}).get("meshes") or []
    mesh_by_label = {
        int(item.get("labelId")): item
        for item in meshes
        if item.get("labelId") is not None
    }
    entries = []
    for npz_path in npz_files:
        volume, indices, spacing, label_id = _load_npz_volume(npz_path)
        mesh = mesh_by_label.get(int(label_id), {})
        entries.append({
            "labelId": int(label_id),
            "volume": volume,
            "sliceIndices": indices,
            "spacingUm": spacing,
            "cropBounds": mesh.get("cropBounds") or (manifest or {}).get("cropBounds"),
        })
    return _merge_label_volume_entries(entries)


def _spacing_from_manifest(manifest):
    """
    Read spacingUm from the manifest.

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        tuple[float, float, float] | None: (z, y, x) in micrometers
    """
    spacing = manifest.get("spacingUm") or {}
    try:
        return (
            float(spacing.get("z")),
            float(spacing.get("y")),
            float(spacing.get("x")),
        )
    except (TypeError, ValueError):
        return None


def _label_tif_dtype(label_map):
    """
    Choose the dtype for writing label.tif by the maximum label ID (uint32 when > 65535).

    Args:
        label_map (numpy.ndarray): label volume

    Returns:
        numpy.dtype: uint16 or uint32
    """
    max_label = int(np.max(label_map)) if label_map.size else 0
    if max_label > 65535:
        return np.uint32
    return np.uint16


def write_label_tif(output_path, label_map, spacing_um):
    """
    Write a multi-page label.tif (Z,Y,X, ImageJ hyperstack compatible).

    Args:
        output_path (Path): output path
        label_map (numpy.ndarray): label volume, shape (Z,Y,X)
        spacing_um (tuple): (z, y, x) voxel size in micrometers

    Returns:
        Path: output file path
    """
    import tifffile

    z_um, y_um, x_um = spacing_um
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    label_array = np.asarray(label_map)
    tif_dtype = _label_tif_dtype(label_array)
    tifffile.imwrite(
        str(output_path),
        label_array.astype(tif_dtype),
        imagej=True,
        metadata={
            "axes": "ZYX",
            "spacing": float(z_um),
            "unit": "um",
        },
        resolution=(
            max(1.0 / max(x_um, 1e-9), 1e-6),
            max(1.0 / max(y_um, 1e-9), 1e-6),
        ),
    )
    return output_path


def write_labels_ome_zarr(output_dir, label_map, spacing_um):
    """
    Write the labels.ome.zarr directory (OME-NGFF v0.4, axes=zyx).

    Args:
        output_dir (Path): output directory (labels.ome.zarr)
        label_map (numpy.ndarray): label volume
        spacing_um (tuple): (z, y, x) voxel size in micrometers

    Returns:
        Path: zarr root directory
    """
    import zarr
    from ome_zarr.scale import Scaler
    from ome_zarr.writer import write_image

    output_dir = Path(output_dir)
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    z_um, y_um, x_um = spacing_um
    y_size = max(int(label_map.shape[1]), 1)
    x_size = max(int(label_map.shape[2]), 1)
    chunk_y = min(256, y_size)
    chunk_x = min(256, x_size)

    store = zarr.DirectoryStore(str(output_dir))
    root = zarr.group(store=store)
    write_image(
        np.asarray(label_map, dtype=np.uint16),
        group=root,
        axes="zyx",
        scaler=Scaler(max_layer=0, labeled=True),
        storage_options={"chunks": (1, chunk_y, chunk_x)},
        coordinate_transformations=[[
            {
                "type": "scale",
                "scale": [float(z_um), float(y_um), float(x_um)],
            }
        ]],
    )
    return output_dir


def _normalize_label_volume_items(label_volume_items, label_meta=None):
    """
    Normalize (labelId, volume) or dict entries into the structure needed for merging.

    Args:
        label_volume_items (list): label volume entries
        label_meta (list | None): label metadata (including cropBounds)

    Returns:
        list[dict]: normalized entries
    """
    meta_by_label = {}
    for item in label_meta or []:
        label_id = item.get("labelId")
        if label_id is not None:
            meta_by_label[int(label_id)] = item

    entries = []
    for item in label_volume_items:
        if isinstance(item, dict):
            entries.append({
                "labelId": int(item["labelId"]),
                "volume": item["volume"],
                "cropBounds": item.get("cropBounds") or meta_by_label.get(int(item["labelId"]), {}).get("cropBounds"),
            })
            continue
        label_id, volume = item
        meta = meta_by_label.get(int(label_id), {})
        entries.append({
            "labelId": int(label_id),
            "volume": volume,
            "cropBounds": meta.get("cropBounds"),
        })
    return entries


def export_reconstruction_label_volume_files(
    target_dir,
    label_volume_items,
    spacing_um,
    slice_indices,
    label_meta,
    media_prefix,
    relative_base,
):
    """
    Write label.tif and labels.ome.zarr directly inside the reconstruction flow (using in-memory volumes).

    Args:
        target_dir (Path): job output directory
        label_volume_items (list): list of (labelId, volume)
        spacing_um (tuple): (z, y, x) voxel spacing
        slice_indices (list): slice indices
        label_meta (list): label metadata
        media_prefix (str): media URL prefix
        relative_base (str): relative path

    Returns:
        dict: incremental files entries
    """
    target_dir = Path(target_dir)
    entries = _normalize_label_volume_items(label_volume_items, label_meta)
    label_map, _, _spacing = _merge_label_volume_entries([
        {
            "labelId": item["labelId"],
            "volume": item["volume"],
            "cropBounds": item.get("cropBounds"),
            "spacingUm": spacing_um,
        }
        for item in entries
    ])
    files = {}
    tif_path = target_dir / LABEL_TIF_NAME
    write_label_tif(tif_path, label_map, spacing_um)
    files["labelTif"] = f"{media_prefix}/{relative_base}/{LABEL_TIF_NAME}"

    zarr_path = target_dir / LABELS_OME_ZARR_NAME
    try:
        write_labels_ome_zarr(zarr_path, label_map, spacing_um)
        files["labelsOmeZarr"] = f"{media_prefix}/{relative_base}/{LABELS_OME_ZARR_NAME}"
    except ImportError:
        logger.warning("ome-zarr is not installed, skipping labels.ome.zarr export")
    except Exception as error:
        logger.warning("labels.ome.zarr export failed: %s", error)

    meta_sidecar = {
        "sliceIndices": list(slice_indices or []),
        "spacingUm": {
            "z": float(spacing_um[0]),
            "y": float(spacing_um[1]),
            "x": float(spacing_um[2]),
            "unit": "micrometer",
        },
        "shapeZyx": list(label_map.shape),
        "dtype": "uint16",
        "labels": label_meta or [],
    }
    sidecar_path = target_dir / "label_export_meta.json"
    with open(sidecar_path, "w", encoding="utf-8") as handle:
        json.dump(meta_sidecar, handle, ensure_ascii=False, indent=2)
    files["labelExportMeta"] = f"{media_prefix}/{relative_base}/{sidecar_path.name}"
    return files


def export_label_volume_formats_for_job_dir(
    job_dir,
    media_prefix,
    relative_base,
    manifest=None,
):
    """
    Generate label.tif and labels.ome.zarr in the reconstruction job directory and return the incremental files entries.

    Args:
        job_dir (Path): job directory
        media_prefix (str): media URL prefix
        relative_base (str): relative path (without media_prefix)
        manifest (dict | None): optional manifest, used as spacing fallback

    Returns:
        dict: incremental files entries (labelTif, labelsOmeZarr)
    """
    job_dir = Path(job_dir)
    npz_files = _collect_label_volume_npz_files(job_dir)
    if not npz_files:
        logger.info("Skipping label export: no NPZ in directory %s", job_dir)
        return {}

    label_map, slice_indices, spacing_um = _merge_label_volumes(npz_files, manifest=manifest)
    if manifest:
        manifest_spacing = _spacing_from_manifest(manifest)
        if manifest_spacing:
            spacing_um = manifest_spacing

    files = {}
    tif_path = job_dir / LABEL_TIF_NAME
    write_label_tif(tif_path, label_map, spacing_um)
    files["labelTif"] = f"{media_prefix}/{relative_base}/{LABEL_TIF_NAME}"

    zarr_path = job_dir / LABELS_OME_ZARR_NAME
    try:
        write_labels_ome_zarr(zarr_path, label_map, spacing_um)
        files["labelsOmeZarr"] = f"{media_prefix}/{relative_base}/{LABELS_OME_ZARR_NAME}"
    except ImportError:
        logger.warning("ome-zarr is not installed, skipping labels.ome.zarr export")
    except Exception as error:
        logger.warning("labels.ome.zarr export failed: %s", error)

    meta_sidecar = {
        "sliceIndices": slice_indices,
        "spacingUm": {
            "z": spacing_um[0],
            "y": spacing_um[1],
            "x": spacing_um[2],
            "unit": "micrometer",
        },
        "shapeZyx": list(label_map.shape),
        "dtype": "uint16",
    }
    sidecar_path = job_dir / "label_export_meta.json"
    with open(sidecar_path, "w", encoding="utf-8") as handle:
        json.dump(meta_sidecar, handle, ensure_ascii=False, indent=2)
    files["labelExportMeta"] = f"{media_prefix}/{relative_base}/{sidecar_path.name}"

    return files


def export_reconstruction_job_label_formats(stack_id, job_name):
    """
    Generate label.tif / labels.ome.zarr for an existing reconstruction job and write back manifest.json.

    Args:
        stack_id (str): stack ID
        job_name (str): job directory name

    Returns:
        dict: updated manifest
    """
    from core.sbfsem.volume_reconstruction_util import get_reconstruction_job_manifest

    name = str(job_name or "").strip()
    if not name:
        raise ValueError("Please specify the reconstruction job name")

    manifest = get_reconstruction_job_manifest(stack_id, name)
    job_dir = Path(sbfsem_paths.reconstruction_dir(stack_id)) / name
    if not job_dir.is_dir():
        raise ValueError("Reconstruction job directory does not exist")

    media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
    relative_base = f"{sbfsem_paths.reconstruction_rel_dir(stack_id)}/{name}"
    extra_files = export_label_volume_formats_for_job_dir(
        job_dir,
        media_prefix,
        relative_base,
        manifest=manifest,
    )
    if not extra_files:
        raise ValueError("No exportable label_volume NPZ in the job directory")

    manifest.setdefault("files", {})
    manifest["files"].update(extra_files)
    try:
        from core.sbfsem.napari_export_util import attach_napari_export_files
        manifest["files"].update(attach_napari_export_files(
            job_dir,
            manifest,
            media_prefix,
            relative_base,
        ))
    except Exception as error:
        logger.warning("Failed to back-fill the napari script: %s", error)
    manifest_path = job_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
    manifest["localManifestPath"] = str(manifest_path)
    return manifest


def export_reconstruction_job_label_volumes(stack_id, job_name):
    """
    Compatibility alias: back-fill label.tif / labels.ome.zarr for an existing reconstruction job.

    Args:
        stack_id (str): stack ID
        job_name (str): job directory name

    Returns:
        dict: updated manifest
    """
    return export_reconstruction_job_label_formats(stack_id, job_name)
