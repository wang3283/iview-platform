"""volume_recon_common — shared layer for reconstruction split."""
# Method summaries note interval-layer annotation and Cavalieri volume
# spacing_calibration: volume / exported annotations of uncalibrated stacks are marked "uncalibrated"

import json
import logging
import threading
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage
from skimage.measure import marching_cubes, mesh_surface_area
from skimage.morphology import disk

import config
from core.sbfsem import paths as sbfsem_paths
from core.sbfsem.image_util import get_slice_shift, load_alignment
from core.sbfsem.image_util import _translate_array
from core.sbfsem.segmentation_util import (
    get_mask_path,
    get_segmentation_dir,
    load_segmentation_meta,
    resolve_reconstruction_roi,
    _mask_for_display,
    _current_stack,
)
from core.sbfsem.label_volume_export_util import export_reconstruction_label_volume_files
from core.sbfsem.sbfsem_version_util import (
    attach_mask_version_to_analysis,
    attach_mask_version_to_manifest,
    mask_version_read_context,
)

logger = logging.getLogger("emview")

_RAW_VOLUME_CACHE = {}
_RAW_VOLUME_CACHE_LOCK = threading.Lock()
MESH_ENGINE_SKIMAGE = "skimage"
MESH_ENGINE_SURFACE_NETS = "surface_nets"
SUPPORTED_MESH_ENGINES = {MESH_ENGINE_SKIMAGE, MESH_ENGINE_SURFACE_NETS}



def normalize_mesh_engine(mesh_engine=None):
    """
    Normalize the 3D reconstruction mesh engine name.

    Args:
        mesh_engine (str | None): engine name in the request

    Returns:
        str: skimage / surface_nets
    """
    value = str(
        mesh_engine
        or getattr(config, "SBFSEM_MESH_ENGINE", MESH_ENGINE_SKIMAGE)
        or MESH_ENGINE_SKIMAGE
    ).strip().lower().replace("-", "_")
    aliases = {
        "marching_cubes": MESH_ENGINE_SKIMAGE,
        "mc": MESH_ENGINE_SKIMAGE,
        "vtk": MESH_ENGINE_SURFACE_NETS,
        "pyvista": MESH_ENGINE_SURFACE_NETS,
        "surfacenets": MESH_ENGINE_SURFACE_NETS,
        "surface_nets": MESH_ENGINE_SURFACE_NETS,
    }
    value = aliases.get(value, value)
    if value not in SUPPORTED_MESH_ENGINES:
        raise ValueError(f"Unsupported 3D mesh engine: {mesh_engine}")
    return value
def _format_reconstruction_method_summary(manifest):
    """
    Format the build parameters in the manifest as a readable summary.

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        str: method summary
    """
    opts = manifest.get("buildOptions") or {}
    engine = manifest.get("meshEngine") or opts.get("meshEngine") or "surface_nets"
    engine_label = "Surface Nets" if engine == "surface_nets" else "Marching Cubes"
    solidify = opts.get("solidifyVolume")
    if solidify is None:
        solidify = True
    fill_label = "layer-by-layer fill" if solidify else "hollow outline"
    bridge = opts.get("bridgeZGaps")
    if bridge is None:
        bridge = True
    bridge_label = "Z bridging" if bridge else "no Z bridging"
    min_slices = int(opts.get("componentMinSlices") or manifest.get("componentMinSlices") or 0)
    slice_filter = f"≥{min_slices} slices" if min_slices > 1 else "no slice-count filter"
    summary = f"{engine_label} · {fill_label} · {bridge_label} · {slice_filter}"
    sampling = manifest.get("zSampling")
    if sampling:
        summary += f" · interval-layer annotation (interval {sampling.get('intervalLayers'):g} layers, Cavalieri volume)"
    calibration = manifest.get("calibration")
    if calibration and not calibration.get("calibrated"):
        summary += " · uncalibrated"
    return summary
def _manifest_build_options(
    *,
    solidify_volume,
    bridge_z_gaps,
    mesh_engine,
    component_min_slices,
    component_keep_count,
    crop_to_foreground,
):
    """
    Assemble the build option fields in the manifest.

    Args:
        solidify_volume (bool): whether to fill layer by layer
        bridge_z_gaps (bool): whether to bridge Z gaps
        mesh_engine (str): mesh engine
        component_min_slices (int): minimum number of slices spanned
        component_keep_count (int | None): number of connected components to keep
        crop_to_foreground (bool): whether to crop

    Returns:
        dict: buildOptions
    """
    return {
        "solidifyVolume": bool(solidify_volume),
        "bridgeZGaps": bool(bridge_z_gaps),
        "meshEngine": normalize_mesh_engine(mesh_engine),
        "componentMinSlices": int(component_min_slices or 0),
        "componentKeepCount": component_keep_count,
        "cropToForeground": bool(crop_to_foreground),
    }
def get_reconstruction_root(stack_id="default"):
    """
    Get the reconstruction output root directory of the given stack.

    Args:
        stack_id (str): stack ID

    Returns:
        Path: output directory
    """
    target = Path(sbfsem_paths.reconstruction_dir(stack_id))
    target.mkdir(parents=True, exist_ok=True)
    return target
def get_mask_voxel_spacing_um(meta=None):
    """
    Compute the physical voxel size (micrometers) at the mask resolution.

    Args:
        meta (dict | None): segmentation metadata

    Returns:
        tuple[float, float, float]: (z_um, y_um, x_um)
    """
    data = meta or load_segmentation_meta()
    image_width = max(int(data.get("imageWidth") or 1), 1)
    mask_width = max(int(data.get("maskWidth") or image_width), 1)
    # Prefer the stack-level calibration in the segmentation meta (written by the reconstruction service from sbfsem_stack), fall back to the config defaults
    pixel_um = float(data.get("pixelUm") or getattr(config, "SBFSEM_IMAGE_PIXEL_UM", 0.01125))
    z_um = float(data.get("sliceZUm") or getattr(config, "SBFSEM_SLICE_Z_UM", 0.5))
    mask_pixel_um = pixel_um * image_width / mask_width
    return z_um, mask_pixel_um, mask_pixel_um
def spacing_calibration(meta=None):
    """
    Whether the voxel spacing comes from real calibration.

    meta.calibrated is written by the stack service; for old meta without this field,
    missing pixelUm / sliceZUm, or values equal to the system default with no calibration method, count as uncalibrated.

    Args:
        meta (dict | None): segmentation metadata

    Returns:
        dict: calibrated (bool), note (str)
    """
    data = meta or load_segmentation_meta()
    if "calibrated" in data:
        calibrated = bool(data.get("calibrated"))
        note = (data.get("stackCalibration") or {}).get("note") or ""
    else:
        default_xy = float(getattr(config, "SBFSEM_IMAGE_PIXEL_UM", 0.01125))
        default_z = float(getattr(config, "SBFSEM_SLICE_Z_UM", 0.5))
        pixel_um = data.get("pixelUm")
        slice_z_um = data.get("sliceZUm")
        method = (data.get("stackCalibration") or {}).get("calibrationMethod")
        xy_ok = bool(pixel_um) and (method or abs(float(pixel_um) - default_xy) > 1e-12)
        z_ok = bool(slice_z_um) and (
            (data.get("stackCalibration") or {}).get("zExtentUm")
            or abs(float(slice_z_um) - default_z) > 1e-12
        )
        calibrated = bool(xy_ok and z_ok)
        note = ""
    if not calibrated and not note:
        note = "Uncalibrated: voxel size uses the system default; physical size is not reliable"
    return {"calibrated": calibrated, "note": note if not calibrated else ""}


def mark_uncalibrated(measurements, calibration):
    """Mark measurement results when uncalibrated (modified in place and returned)"""
    if calibration and not calibration.get("calibrated"):
        measurements["calibrated"] = False
        measurements["calibrationNote"] = calibration.get("note") or "Uncalibrated"
    return measurements


def _apply_reconstruction_roi_to_indices(indices, roi):
    """
    Filter slice indices (0-based) by the zMin/zMax of the reconstruction ROI.

    Args:
        indices (list): list of slice indices
        roi (dict | None): reconstruction ROI

    Returns:
        list: filtered slice indices
    """
    if not roi or not indices:
        return list(indices or [])
    z_min = roi.get("zMin")
    z_max = roi.get("zMax")
    if z_min is None and z_max is None:
        return list(indices)
    filtered = []
    for item in indices:
        idx = int(item)
        if z_min is not None and idx < int(z_min):
            continue
        if z_max is not None and idx > int(z_max):
            continue
        filtered.append(idx)
    return filtered
def _label_name(meta, label_id):
    for item in meta.get("labels") or []:
        if int(item["id"]) == int(label_id):
            return str(item.get("name") or f"label_{label_id}")
    return f"label_{label_id}"
def _label_color(meta, label_id):
    """
    Get the display color of an annotation type.

    Args:
        meta (dict): segmentation metadata
        label_id (int): label ID

    Returns:
        str: hex color
    """
    for item in meta.get("labels") or []:
        if int(item["id"]) == int(label_id):
            return str(item.get("color") or "#22c55e")
    return "#22c55e"
def _resolve_label_ids(meta, label_id=None, label_ids=None):
    """
    Parse the label ID list in a reconstruction request.

    Args:
        meta (dict): segmentation metadata
        label_id (int | None): single label (legacy compatibility)
        label_ids (list | None): multiple labels

    Returns:
        list[int]: deduplicated, sorted label IDs
    """
    resolved = []
    if label_ids:
        resolved = sorted({int(item) for item in label_ids if item is not None})
    elif label_id is not None:
        resolved = [int(label_id)]
    else:
        resolved = [1]

    labels = meta.get("labels") or []
    for target_id in resolved:
        if not any(int(item["id"]) == target_id for item in labels):
            raise ValueError("Annotation type not found")
    if not resolved:
        raise ValueError("Select at least one annotation type")
    return resolved
RECONSTRUCTION_STAGE_RANGES = {
    "read_slices": (0, 15),
    "build_volume": (15, 35),
    "filter_cc": (35, 55),
    "mesh": (55, 75),
    "write_assets": (75, 90),
    "catalog": (90, 98),
    "done": (100, 100),
}
def _classify_reconstruction_stage(message: str) -> str:
    """
    Infer the 3D reconstruction stage key from the progress message.

    Args:
        message (str): description of the current step

    Returns:
        str: stage key
    """
    text = str(message or "").lower()
    if "complete" in text or "saved" in text:
        return "done"
    if "manifest" in text or "catalog" in text:
        return "catalog"
    if "mesh" in text:
        return "mesh" if "generating" in text else "write_assets"
    if "exporting" in text or "label.tif" in text or "ome.zarr" in text:
        return "write_assets"
    if any(token in text for token in ("connected component", "bridging", "thickening", "cropping", "filtering", "fill")):
        return "filter_cc"
    if "loading" in text and "slice" in text:
        return "read_slices"
    if "preparing" in text:
        return "read_slices"
    return "build_volume"
    if "load" in text and "slice" in text:
        return "read_slices"
    if "prepar" in text:
        return "read_slices"
    return "build_volume"
def _stage_percent_for_reconstruction(stage_key: str, fraction: float) -> int:
    """
    Map progress within a stage to a global percentage.

    Args:
        stage_key (str): stage key
        fraction (float): completion fraction within the stage, 0-1

    Returns:
        int: 0-100
    """
    start, end = RECONSTRUCTION_STAGE_RANGES.get(stage_key, (0, 100))
    safe_fraction = min(1.0, max(0.0, float(fraction)))
    if start >= end:
        return int(start)
    return int(round(start + (end - start) * safe_fraction))
def _estimate_reconstruction_total_steps(label_ids, slice_indices=None, meta=None):
    """
    Estimate the total number of steps of 3D reconstruction, used as the progress bar denominator.

    Args:
        label_ids (list[int]): list of label IDs
        slice_indices (list | None): list of slices
        meta (dict | None): segmentation metadata

    Returns:
        int: total number of steps
    """
    data = meta or load_segmentation_meta()
    indices = list(slice_indices if slice_indices is not None else data.get("maskedSlices") or [])
    slice_count = max(len(indices), 1)
    # Per label: load layers, process volume, filter/crop connected components, generate mesh, write assets;
    # plus extra steps reserved for the manifest and database status finish, so the UI does not sit at 100% long before completion.
    per_label = slice_count + 6
    return 2 + len(label_ids) * per_label + 3
def _report_reconstruction_progress(progress_state, message, step=1):
    """
    Report 3D reconstruction progress (stage mapping).

    Args:
        progress_state (dict | None): progress state, including callback/current/total/stage_counters
        message (str): description of the current step
        step (int): steps advanced this time

    Returns:
        None
    """
    if not progress_state or not progress_state.get("callback"):
        return
    stage_key = _classify_reconstruction_stage(message)
    counters = progress_state.setdefault("stage_counters", {})
    counters[stage_key] = int(counters.get(stage_key) or 0) + int(step)
    stage_total = max(int(progress_state.get("total") or 1), 1)
    # Estimate in-stage completion from global steps, so progress does not sit at the stage start for long
    global_current = min(stage_total, int(progress_state.get("current") or 0) + int(step))
    progress_state["current"] = global_current
    fraction = min(1.0, global_current / stage_total)
    percent = _stage_percent_for_reconstruction(stage_key, fraction)
    if stage_key == "done":
        percent = 100
    elif percent >= 98 and stage_key != "catalog":
        percent = min(97, percent)
    progress_state["stage_key"] = stage_key
    progress_state["callback"](percent, message, stage_key)

# star-import consumers rely on __all__ listing public names and _-prefixed helpers, otherwise NameError
__all__ = [
    "spacing_calibration",
    "mark_uncalibrated",
    "json",
    "logging",
    "threading",
    "datetime",
    "Path",
    "np",
    "Image",
    "ndimage",
    "marching_cubes",
    "mesh_surface_area",
    "disk",
    "config",
    "sbfsem_paths",
    "get_slice_shift",
    "load_alignment",
    "_translate_array",
    "get_mask_path",
    "get_segmentation_dir",
    "load_segmentation_meta",
    "resolve_reconstruction_roi",
    "_mask_for_display",
    "_current_stack",
    "export_reconstruction_label_volume_files",
    "attach_mask_version_to_analysis",
    "attach_mask_version_to_manifest",
    "mask_version_read_context",
    "logger",
    "_RAW_VOLUME_CACHE",
    "_RAW_VOLUME_CACHE_LOCK",
    "MESH_ENGINE_SKIMAGE",
    "MESH_ENGINE_SURFACE_NETS",
    "SUPPORTED_MESH_ENGINES",
    "normalize_mesh_engine",
    "_format_reconstruction_method_summary",
    "_manifest_build_options",
    "get_reconstruction_root",
    "get_mask_voxel_spacing_um",
    "_apply_reconstruction_roi_to_indices",
    "_label_name",
    "_label_color",
    "_resolve_label_ids",
    "RECONSTRUCTION_STAGE_RANGES",
    "_classify_reconstruction_stage",
    "_stage_percent_for_reconstruction",
    "_estimate_reconstruction_total_steps",
    "_report_reconstruction_progress",
]
