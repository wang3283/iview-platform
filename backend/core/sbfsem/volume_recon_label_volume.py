"""volume_recon_label_volume — split from volume_reconstruction_util (behavior unchanged)."""
from __future__ import annotations

from core.sbfsem.volume_recon_common import *  # noqa: F403

def _volume_uses_aligned_masks(meta=None):
    """
    Decide whether 3D reconstruction should use masks in aligned-preview coordinates (consistent with the segmentation canvas).

    Args:
        meta (dict | None): segmentation metadata

    Returns:
        bool: whether to use aligned coordinates
    """
    data = meta or load_segmentation_meta()
    if data.get("maskCoordinateSpace", "native") != "native":
        return False
    alignment = load_alignment(_current_stack())
    transforms = alignment.get("transforms") or []
    return bool(alignment.get("enabled")) and len(transforms) > 0
def _load_binary_mask(slice_index, label_id, meta):
    """
    Read the binary mask of one label on one slice.

    Args:
        slice_index (int): slice index
        label_id (int): label ID
        meta (dict): segmentation metadata

    Returns:
        numpy.ndarray: binary array
    """
    mask_path = get_mask_path(slice_index)
    if not mask_path.exists():
        return np.zeros((meta["maskHeight"], meta["maskWidth"]), dtype=np.uint8)

    with Image.open(mask_path) as image:
        array = np.asarray(image, dtype=np.uint8)
    if array.ndim == 3:
        array = array[:, :, 0]
    if _volume_uses_aligned_masks(meta):
        array = _mask_for_display(array, slice_index, aligned=True)
    return (array == int(label_id)).astype(np.uint8)
def _crop_volume_xy(volume, roi, meta=None):
    """
    Crop the XY plane of the volume to the reconstruction ROI rectangle.

    Args:
        volume (numpy.ndarray): 3D mask volume (Z, Y, X) at mask resolution
        roi (dict | None): reconstruction ROI (original-image pixel coordinates)
        meta (dict | None): segmentation metadata (original and mask sizes); read from the current session when None

    Returns:
        numpy.ndarray: cropped volume
    """
    if not roi or volume is None or volume.size == 0:
        return volume
    if roi.get("coordinateSpace") != "mask":
        from core.sbfsem.coord_util import roi_original_to_mask
        roi = roi_original_to_mask(roi, meta or load_segmentation_meta())
    x = int(roi.get("x") or 0)
    y = int(roi.get("y") or 0)
    width = int(roi.get("width") or 0)
    height = int(roi.get("height") or 0)
    if width <= 0 or height <= 0:
        return volume
    _, img_height, img_width = volume.shape
    x0 = max(0, min(x, img_width - 1))
    y0 = max(0, min(y, img_height - 1))
    x1 = min(img_width, x0 + width)
    y1 = min(img_height, y0 + height)
    if x0 >= x1 or y0 >= y1:
        raise ValueError("Reconstruction ROI is outside the image")
    return volume[:, y0:y1, x0:x1].copy()
def resolve_requested_layers(slice_indices=None, meta=None, roi=None):
    """
    Resolve the annotated slice indices used for reconstruction (ascending, filtered by ROI zMin/zMax).

    Args:
        slice_indices (list | None): slice indices; None means all annotated slices
        meta (dict | None): segmentation metadata
        roi (dict | None): reconstruction ROI

    Returns:
        list[int]: annotated slice indices
    """
    data = meta or load_segmentation_meta()
    indices = list(slice_indices if slice_indices is not None else data.get("maskedSlices") or [])
    indices = sorted({int(item) for item in indices})
    return _apply_reconstruction_roi_to_indices(indices, resolve_reconstruction_roi(roi))


def describe_z_sampling(layers):
    """
    Describe how annotated slices sample Z; returns None for consecutive slice-by-slice annotation.

    Args:
        layers (list[int]): ascending annotated slice indices

    Returns:
        dict | None: sparse, annotatedSliceIndices, intervalLayers (median interval), maxGapLayers, note
    """
    layers = sorted({int(item) for item in layers or []})
    if len(layers) < 2:
        return None
    gaps = np.diff(np.asarray(layers, dtype=np.int64))
    # Only a median interval > 1 counts as sparse annotation; an occasional missing slice (object break) in slice-by-slice annotation is not treated as sparse
    if float(np.median(gaps)) <= 1:
        return None
    return {
        "sparse": True,
        "annotatedSliceIndices": layers,
        "annotatedCount": len(layers),
        "intervalLayers": float(np.median(gaps)),
        "maxGapLayers": int(gaps.max()),
        "note": "sparse annotation",
    }


def label_z_sampling(volume, indices):
    """
    Judge sparse annotation by the slices where this label actually has foreground (the stack's maskedSlices include slice-by-slice annotations of other labels and cannot represent this label).

    Args:
        volume (numpy.ndarray): raw label volume returned by build_label_volume (not filled or bridged)
        indices (list[int]): slice index of each layer of the volume

    Returns:
        dict | None: result of describe_z_sampling
    """
    if volume is None or not len(indices or []):
        return None
    has_fg = np.asarray(volume.reshape(volume.shape[0], -1).any(axis=1))
    layers = [int(indices[pos]) for pos in range(min(len(indices), volume.shape[0])) if has_fg[pos]]
    return describe_z_sampling(layers)


def sparse_bridge_radius(sampling, default_radius=2):
    """
    With sparse annotation the Z closing radius must cover the largest gap between slices (a gap of gap-1 empty slices needs radius ceil((gap-1)/2)).
    """
    if not sampling:
        return int(default_radius)
    return max(int(default_radius), int(np.ceil((int(sampling["maxGapLayers"]) - 1) / 2.0)))


def cavalieri_volume_um3(volume, sampling, first_index, crop_bounds, spacing_um):
    """
    Cavalieri volume: sum of annotated-slice area x representative thickness of that slice (half the sum of the distances to adjacent annotated slices; one-sided distance at both ends).

    Args:
        volume (numpy.ndarray): full Z-axis volume (possibly cropped to foreground)
        sampling (dict): result of describe_z_sampling
        first_index (int): slice index of layer 0 of the volume (before cropping)
        crop_bounds (dict | None): crop bounds from crop_volume_to_foreground
        spacing_um (tuple): (z, y, x)

    Returns:
        float: volume (um^3)
    """
    layers = sampling["annotatedSliceIndices"]
    z_um, y_um, x_um = spacing_um
    z_offset = int(first_index) + int((crop_bounds or {}).get("z0") or 0)
    total = 0.0
    for position, slice_index in enumerate(layers):
        local = int(slice_index) - z_offset
        if local < 0 or local >= volume.shape[0]:
            continue
        lower = layers[position - 1] if position > 0 else None
        upper = layers[position + 1] if position + 1 < len(layers) else None
        if lower is None:
            thickness = upper - slice_index
        elif upper is None:
            thickness = slice_index - lower
        else:
            thickness = (upper - lower) / 2.0
        total += float(np.count_nonzero(volume[local])) * y_um * x_um * thickness * z_um
    return total


def apply_z_sampling_to_measurements(measurements, volume, sampling, indices, crop_bounds, spacing_um):
    """
    With sparse annotation, replace the measured volume with the Cavalieri estimate and keep the voxel volume for comparison.

    Args:
        measurements (dict): result of compute_*_measurements (modified in place)
        volume (numpy.ndarray): final volume
        sampling (dict | None): result of describe_z_sampling
        indices (list): slice index of each layer of the volume (before cropping)
        crop_bounds (dict | None): foreground crop bounds
        spacing_um (tuple): (z, y, x)

    Returns:
        dict: measurements
    """
    if not sampling or not indices:
        return measurements
    cavalieri = cavalieri_volume_um3(volume, sampling, indices[0], crop_bounds, spacing_um)
    measurements["voxelVolumeUm3"] = measurements.get("volumeUm3")
    measurements["volumeUm3"] = round(cavalieri, 3)
    measurements["volumeUm3Formatted"] = f"{cavalieri:.3f}"
    measurements["volumeMethod"] = "cavalieri"
    measurements["zSampling"] = sampling
    return measurements


def build_label_volume(label_id, slice_indices=None, meta=None, progress_callback=None, roi=None):
    """
    Stack multi-slice label masks into a 3D volume (Z, Y, X).

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice indices; None means all annotated slices
        meta (dict | None): segmentation metadata
        progress_callback (callable | None): progress callback (current, total, message)
        roi (dict | None): optional reconstruction ROI limiting Z slices and XY range

    Returns:
        tuple: volume, slice_indices, meta
        volume covers the full Z axis between the first and last annotated slices, with unannotated slices empty; slice_indices gives the index of each slice
    """
    data = meta or load_segmentation_meta()
    if not data.get("initialized"):
        raise ValueError("Segmentation session is not initialized")

    annotated = resolve_requested_layers(slice_indices, data, roi)
    indices = list(range(annotated[0], annotated[-1] + 1)) if annotated else []
    if not indices:
        raise ValueError("No annotated slices available for reconstruction")

    label_defs = data.get("labels") or []
    if not any(int(item["id"]) == int(label_id) for item in label_defs):
        raise ValueError("Annotation type does not exist")

    height = int(data["maskHeight"])
    width = int(data["maskWidth"])
    volume = np.zeros((len(indices), height, width), dtype=np.uint8)
    label_name = _label_name(data, label_id)
    for position, slice_index in enumerate(annotated):
        volume[slice_index - indices[0]] = _load_binary_mask(slice_index, label_id, data)
        if progress_callback:
            progress_callback(
                f"Loading '{label_name}' slice {slice_index + 1} ({position + 1}/{len(annotated)})"
            )

    if not np.any(volume):
        raise ValueError("No foreground pixels of this label in the selected range")

    return volume, indices, data
def crop_volume_to_foreground(volume, padding=16):
    """
    Crop the volume to the foreground bounding box to reduce mesh noise and file size.

    Args:
        volume (numpy.ndarray): 3D binary volume
        padding (int): border padding in pixels

    Returns:
        tuple: cropped_volume, crop_bounds
    """
    coords = np.argwhere(volume > 0)
    if coords.size == 0:
        return volume, {
            "z0": 0, "z1": volume.shape[0],
            "y0": 0, "y1": volume.shape[1],
            "x0": 0, "x1": volume.shape[2]
        }

    z0, y0, x0 = coords.min(axis=0)
    z1, y1, x1 = coords.max(axis=0) + 1
    z0 = max(0, int(z0) - padding)
    y0 = max(0, int(y0) - padding)
    x0 = max(0, int(x0) - padding)
    z1 = min(volume.shape[0], int(z1) + padding)
    y1 = min(volume.shape[1], int(y1) + padding)
    x1 = min(volume.shape[2], int(x1) + padding)

    cropped = volume[z0:z1, y0:y1, x0:x1].copy()
    bounds = {"z0": z0, "z1": z1, "y0": y0, "y1": y1, "x0": x0, "x1": x1}
    return cropped, bounds
def keep_largest_component(volume):
    """
    Keep only the largest connected component so stray noise does not enter the mesh.

    Args:
        volume (numpy.ndarray): 3D binary volume

    Returns:
        numpy.ndarray: cleaned volume
    """
    return filter_components_by_min_fraction(volume, 1.0)
def filter_components_by_min_fraction(volume, min_fraction=1.0):
    """
    Keep connected components above a relative volume threshold.

    Args:
        volume (numpy.ndarray): 3D binary volume
        min_fraction (float): threshold as a fraction of the largest component volume (0 = no filtering, 1 = largest only)

    Returns:
        numpy.ndarray: filtered volume
    """
    fraction = float(min_fraction)
    if fraction <= 0:
        return volume
    labeled, count = ndimage.label(volume > 0)
    if count <= 1:
        return volume
    sizes = np.bincount(labeled.ravel())
    sizes[0] = 0
    largest_size = int(sizes.max())
    if largest_size <= 0:
        return volume
    threshold = largest_size * min(1.0, max(0.0, fraction))
    keep_labels = np.where(sizes >= threshold)[0]
    if keep_labels.size == 0:
        return keep_largest_component(volume)
    mask = np.isin(labeled, keep_labels)
    return mask.astype(np.uint8)
def _component_layer_thickness(sampling):
    """
    Representative thickness (in slices) of each annotated slice under sparse annotation, same as cavalieri_volume_um3: half the sum of adjacent distances for middle slices, one-sided distance at both ends.

    Args:
        sampling (dict): result of describe_z_sampling

    Returns:
        dict[int, float]: slice index -> representative thickness (slices)
    """
    layers = sampling["annotatedSliceIndices"]
    out = {}
    for position, slice_index in enumerate(layers):
        lower = layers[position - 1] if position > 0 else None
        upper = layers[position + 1] if position + 1 < len(layers) else None
        if lower is None:
            out[int(slice_index)] = float(upper - slice_index)
        elif upper is None:
            out[int(slice_index)] = float(slice_index - lower)
        else:
            out[int(slice_index)] = (upper - lower) / 2.0
    return out


def analyze_connected_components(volume, spacing_um=None, z_sampling=None, indices=None):
    """
    Analyze connected components in a 3D volume and return them sorted by volume, descending.

    Args:
        volume (numpy.ndarray): 3D binary volume
        spacing_um (tuple | None): voxel spacing (z, y, x) in micrometers, used to compute physical volume
        z_sampling (dict | None): sparse-annotation description; when given, component volumes use Cavalieri (consistent with reconstruction),
            and the voxel volume is stored separately as voxelVolumeUm3
        indices (list | None): slice index of each layer of the volume (required with z_sampling)

    Returns:
        list[dict]: component list with componentId/rank/voxelCount/volumeFraction/zSpan/bbox/centroid
    """
    labeled, count = ndimage.label(volume > 0)
    if count <= 0:
        return []
    cavalieri_um3 = None
    if z_sampling and indices and spacing_um:
        z_um, y_um, x_um = spacing_um
        position_of = {int(s): pos for pos, s in enumerate(indices)}
        cavalieri_um3 = np.zeros(count + 1, dtype=np.float64)
        for slice_index, thickness in _component_layer_thickness(z_sampling).items():
            pos = position_of.get(slice_index)
            if pos is None or pos >= labeled.shape[0]:
                continue
            layer_counts = np.bincount(labeled[pos].ravel(), minlength=count + 1)
            cavalieri_um3 += layer_counts[:count + 1] * float(y_um) * float(x_um) * thickness * float(z_um)
    sizes = np.bincount(labeled.ravel())
    sizes[0] = 0
    total = int(sizes.sum())
    if total <= 0:
        return []
    object_slices = ndimage.find_objects(labeled)
    z_um = y_um = x_um = None
    voxel_um3 = None
    if spacing_um:
        z_um, y_um, x_um = spacing_um
        voxel_um3 = float(z_um) * float(y_um) * float(x_um)
    ranked = []
    for label_index in range(1, len(sizes)):
        voxel_count = int(sizes[label_index])
        if voxel_count <= 0:
            continue
        component_id = int(label_index)
        item = {
            "componentIndex": component_id,
            "componentId": component_id,
            "voxelCount": voxel_count,
            "volumeFraction": round(voxel_count / total, 4),
        }
        slice_tuple = object_slices[label_index - 1] if object_slices else None
        if slice_tuple:
            z_min = int(slice_tuple[0].start)
            z_max = int(slice_tuple[0].stop - 1)
            y_min = int(slice_tuple[1].start)
            y_max = int(slice_tuple[1].stop - 1)
            x_min = int(slice_tuple[2].start)
            x_max = int(slice_tuple[2].stop - 1)
            item["zMin"] = z_min
            item["zMax"] = z_max
            item["zSpan"] = int(z_max - z_min + 1)
            item["bbox"] = {
                "zMin": z_min,
                "zMax": z_max,
                "yMin": y_min,
                "yMax": y_max,
                "xMin": x_min,
                "xMax": x_max,
            }
        else:
            item["zMin"] = 0
            item["zMax"] = 0
            item["zSpan"] = 0
            item["bbox"] = {
                "zMin": 0,
                "zMax": 0,
                "yMin": 0,
                "yMax": 0,
                "xMin": 0,
                "xMax": 0,
            }
        try:
            centroid = ndimage.center_of_mass(volume, labeled, label_index)
            item["centroid"] = {
                "z": round(float(centroid[0]), 3),
                "y": round(float(centroid[1]), 3),
                "x": round(float(centroid[2]), 3),
            }
        except (TypeError, ValueError, IndexError):
            item["centroid"] = {"z": 0.0, "y": 0.0, "x": 0.0}
        if voxel_um3 is not None:
            item["volumeUm3"] = round(voxel_count * voxel_um3, 3)
            if cavalieri_um3 is not None:
                item["voxelVolumeUm3"] = item["volumeUm3"]
                item["volumeUm3"] = round(float(cavalieri_um3[label_index]), 3)
                item["volumeMethod"] = "cavalieri"
        ranked.append(item)
    ranked.sort(key=lambda item: item["voxelCount"], reverse=True)
    for rank, item in enumerate(ranked, start=1):
        item["rank"] = rank
    return ranked
def filter_components_by_count(volume, keep_count=1):
    """
    Keep only the N largest connected components by volume.

    Args:
        volume (numpy.ndarray): 3D binary volume
        keep_count (int): number to keep; <=0 means no filtering

    Returns:
        numpy.ndarray: filtered volume
    """
    count = int(keep_count or 0)
    if count <= 0:
        return volume
    labeled, component_count = ndimage.label(volume > 0)
    if component_count <= count:
        return volume
    sizes = np.bincount(labeled.ravel())
    sizes[0] = 0
    ranked_labels = np.argsort(sizes)[::-1]
    keep_labels = [int(label) for label in ranked_labels[:count] if sizes[label] > 0]
    if not keep_labels:
        return volume
    mask = np.isin(labeled, keep_labels)
    return mask.astype(np.uint8)
def _load_slice_mask_array(slice_index, meta):
    """
    Read the full multi-label mask of one slice (consistent with segmentation preview coordinates).

    Args:
        slice_index (int): slice index
        meta (dict): segmentation metadata

    Returns:
        numpy.ndarray: grayscale mask array
    """
    mask_path = get_mask_path(slice_index)
    height = int(meta["maskHeight"])
    width = int(meta["maskWidth"])
    if not mask_path.exists():
        return np.zeros((height, width), dtype=np.uint8)

    with Image.open(mask_path) as image:
        array = np.asarray(image, dtype=np.uint8)
    if array.ndim == 3:
        array = array[:, :, 0]
    if _volume_uses_aligned_masks(meta):
        array = _mask_for_display(array, slice_index, aligned=True)
    return array
def _is_contour_like_slice(slice_mask):
    """
    Judge whether a single-slice annotation is mainly an outline (thin ring); such slices should not get full hole filling.

    Args:
        slice_mask (numpy.ndarray): binary mask of one slice

    Returns:
        bool: whether it is an outline-type annotation
    """
    foreground = slice_mask.astype(bool)
    count = int(np.count_nonzero(foreground))
    if count <= 0:
        return False
    eroded = ndimage.binary_erosion(foreground, iterations=2)
    if np.count_nonzero(eroded) / count < 0.22:
        return True
    coords = np.argwhere(foreground)
    y0, x0 = coords.min(axis=0)
    y1, x1 = coords.max(axis=0)
    bbox_area = max(int(y1 - y0 + 1) * int(x1 - x0 + 1), 1)
    return count / bbox_area < 0.34
CONTOUR_WALL_ITERATIONS = 3
def _circular_structure_2d(radius):
    """
    Create a circular 2D structuring element for isotropic dilation (a square kernel would stretch an elliptical outline into a block).

    Args:
        radius (int): disk radius (pixels)

    Returns:
        numpy.ndarray: boolean structuring element
    """
    return disk(max(1, int(radius)))
def _circular_xy_structure_3d(radius):
    """
    Create a 3D structuring element whose middle Z slice is a disk, for isotropic dilation in the XY plane only.

    Args:
        radius (int): disk radius (pixels)

    Returns:
        numpy.ndarray: boolean structuring element of shape (3, H, W)
    """
    footprint = _circular_structure_2d(radius)
    structure = np.zeros((3, footprint.shape[0], footprint.shape[1]), dtype=bool)
    structure[1] = footprint
    return structure
def _thicken_slice_mask(slice_mask, iterations=None, full_mask=None, label_id=None):
    """
    Give thin outlines a little wall thickness so marching cubes can produce a wall surface (not just edge lines).

    Args:
        slice_mask (numpy.ndarray): binary mask of one slice
        iterations (int): number of dilation iterations (pixels)
        full_mask (numpy.ndarray | None): full multi-label mask, used to avoid encroaching on other labels
        label_id (int | None): current label ID

    Returns:
        numpy.ndarray: thickened single-slice mask
    """
    foreground = slice_mask.astype(bool)
    if not np.any(foreground):
        return slice_mask.astype(np.uint8)
    wall_iters = max(1, int(iterations if iterations is not None else CONTOUR_WALL_ITERATIONS))
    # Repeated dilation with a disk equals one dilation with a larger disk; edges stay circular rather than square/octagonal
    structure = _circular_structure_2d(1)
    thickened = ndimage.binary_dilation(
        foreground,
        structure=structure,
        iterations=wall_iters
    )
    if full_mask is not None and label_id is not None:
        occupied_by_others = (full_mask > 0) & (full_mask != int(label_id))
        thickened = thickened & ~occupied_by_others
    return thickened.astype(np.uint8)
def solidify_label_volume(volume, label_id=None, slice_indices=None, meta=None):
    """
    Fill internal holes of annotations slice by slice (including outline rings such as lumens), as in the original SBFSEM;
    filling never encroaches on pixels of other labels.

    Args:
        volume (numpy.ndarray): 3D binary volume
        label_id (int | None): label ID
        slice_indices (list | None): slice indices corresponding to the layers of volume
        meta (dict | None): segmentation metadata

    Returns:
        numpy.ndarray: solidified volume
    """
    result = volume.copy()
    data = meta or load_segmentation_meta()
    indices = list(slice_indices if slice_indices is not None else range(result.shape[0]))
    for axis_index, slice_index in enumerate(indices):
        if axis_index >= result.shape[0]:
            break
        slice_mask = result[axis_index] > 0
        if not np.any(slice_mask):
            continue
        full_mask = _load_slice_mask_array(slice_index, data)
        filled = ndimage.binary_fill_holes(slice_mask.astype(bool))
        if label_id is not None and full_mask is not None:
            occupied_by_others = (full_mask > 0) & (full_mask != int(label_id))
            filled = filled & ~occupied_by_others
        result[axis_index] = filled.astype(np.uint8)
    return result
def _needs_contour_wall_thicken(slice_mask):
    """
    Judge whether a slice needs wall thickening (thin outline or ring annotation).

    Args:
        slice_mask (numpy.ndarray): binary mask of one slice

    Returns:
        bool: whether thickening is needed
    """
    if not np.any(slice_mask):
        return False
    if _is_contour_like_slice(slice_mask):
        return True
    foreground = slice_mask.astype(bool)
    eroded = ndimage.binary_erosion(foreground, iterations=1)
    ratio = np.count_nonzero(eroded) / max(np.count_nonzero(foreground), 1)
    return ratio < 0.45
def _volume_has_contour_slices(volume):
    """
    Judge whether a 3D volume contains outline-type slices that need wall thickening.

    Args:
        volume (numpy.ndarray): 3D binary volume

    Returns:
        bool: whether outline-type slices exist
    """
    for axis_index in range(volume.shape[0]):
        slice_mask = volume[axis_index] > 0
        if np.any(slice_mask) and _needs_contour_wall_thicken(slice_mask):
            return True
    return False
def thicken_contour_label_volume(volume, label_id=None, slice_indices=None, meta=None):
    """
    Thicken outline-type thin-wall annotations (the wall stays meshable with faces even when solidify is off).

    Args:
        volume (numpy.ndarray): 3D binary volume
        label_id (int | None): label ID
        slice_indices (list | None): list of slice indices
        meta (dict | None): segmentation metadata

    Returns:
        numpy.ndarray: thickened volume
    """
    result = volume.copy()
    data = meta or load_segmentation_meta()
    indices = list(slice_indices if slice_indices is not None else range(result.shape[0]))
    for axis_index, slice_index in enumerate(indices):
        if axis_index >= result.shape[0]:
            break
        slice_mask = result[axis_index] > 0
        if not np.any(slice_mask) or not _needs_contour_wall_thicken(slice_mask):
            continue
        full_mask = _load_slice_mask_array(slice_index, data)
        result[axis_index] = _thicken_slice_mask(
            slice_mask.astype(np.uint8),
            full_mask=full_mask,
            label_id=label_id
        )
    if not np.any(result):
        return result
    # Second XY smoothing: a disk kernel keeps the lumen cross-section close to an ellipse, avoiding a 5x5 square kernel that flattens arcs
    xy_structure = _circular_xy_structure_3d(2)
    result = ndimage.binary_dilation(result > 0, structure=xy_structure, iterations=1).astype(np.uint8)
    if _volume_has_contour_slices(result):
        # Slight Z thickening joins ring bands on adjacent slices so marching cubes does not produce only an edge skeleton
        z_structure = np.ones((3, 1, 1), dtype=bool)
        result = ndimage.binary_dilation(result > 0, structure=z_structure, iterations=1).astype(np.uint8)
        result = ndimage.binary_dilation(result > 0, structure=xy_structure, iterations=1).astype(np.uint8)
    return result
def bridge_label_volume_along_z(volume, z_radius=2):
    """
    Morphological closing along Z to join small breaks between adjacent slices so lumens and similar structures run through.

    Args:
        volume (numpy.ndarray): 3D binary volume
        z_radius (int): bridging radius along Z (slices)

    Returns:
        numpy.ndarray: bridged volume
    """
    if volume is None or not np.any(volume):
        return volume
    z_radius = max(1, int(z_radius))
    # Bridge along Z only, so a 3x3 closing does not dilate outlines in XY
    structure = np.ones((z_radius * 2 + 1, 1, 1), dtype=bool)
    # Erosion in closing treats outside the array as 0 and would trim the first and last slices; pad empty slices at both ends, then crop back
    pad = max(2, z_radius)
    padded = np.pad(volume > 0, ((pad, pad), (0, 0), (0, 0)), mode="constant")
    closed = ndimage.binary_closing(padded, structure=structure)[pad:-pad]
    return closed.astype(np.uint8)
def filter_components_by_min_z_span(volume, min_slices=3):
    """
    Discard components spanning fewer than min_slices along Z (removes scattered thin-sheet noise).

    Args:
        volume (numpy.ndarray): 3D binary volume
        min_slices (int): minimum number of slices spanned; <=1 means no filtering

    Returns:
        numpy.ndarray: filtered volume
    """
    min_slices = int(min_slices or 0)
    if min_slices <= 1:
        return volume
    labeled, count = ndimage.label(volume > 0)
    if count <= 0:
        return volume
    keep_labels = []
    for label_index in range(1, count + 1):
        z_indices = np.unique(np.where(labeled == label_index)[0])
        if len(z_indices) >= min_slices:
            keep_labels.append(label_index)
    if not keep_labels:
        return np.zeros_like(volume, dtype=np.uint8)
    return np.isin(labeled, keep_labels).astype(np.uint8)
def _apply_component_filter(
    volume,
    component_min_fraction=1.0,
    component_keep_count=None,
    component_min_slices=0
):
    """
    Filter a 3D volume by component count, volume fraction or Z span.

    Args:
        volume (numpy.ndarray): 3D binary volume
        component_min_fraction (float): volume fraction relative to the largest component
        component_keep_count (int | None): keep the top N components, takes precedence over the fraction
        component_min_slices (int): minimum number of Z slices a component spans; 0 means no filtering

    Returns:
        numpy.ndarray: filtered volume
    """
    keep_count = component_keep_count
    if keep_count is not None and int(keep_count) > 0:
        volume = filter_components_by_count(volume, int(keep_count))
    elif float(component_min_fraction) > 0:
        volume = filter_components_by_min_fraction(volume, component_min_fraction)
    if int(component_min_slices or 0) > 1:
        volume = filter_components_by_min_z_span(volume, int(component_min_slices))
    return volume
def _volume_cache_key(label_id, slice_indices, meta=None, roi=None):
    """
    Build the cache key of a label volume.

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice indices
        meta (dict | None): segmentation metadata
        roi (dict | None): reconstruction ROI

    Returns:
        tuple: cache key
    """
    data = meta or load_segmentation_meta()
    indices = slice_indices if slice_indices is not None else data.get("maskedSlices") or []
    effective_roi = resolve_reconstruction_roi(roi)
    roi_key = None
    if effective_roi:
        roi_key = (
            int(effective_roi.get("x") or 0),
            int(effective_roi.get("y") or 0),
            int(effective_roi.get("width") or 0),
            int(effective_roi.get("height") or 0),
            effective_roi.get("zMin"),
            effective_roi.get("zMax"),
        )
    from core.sbfsem.sbfsem_version_util import current_read_fingerprint
    return (
        _current_stack(),
        current_read_fingerprint(),
        int(label_id),
        tuple(sorted(int(item) for item in indices)),
        _volume_uses_aligned_masks(data),
        roi_key,
        "mesh_v11",
    )
def cache_label_volume(label_id, volume, indices, meta, slice_indices=None, roi=None):
    """
    Cache the unfiltered raw label volume so previews can be recomputed quickly.

    Args:
        label_id (int): label ID
        volume (numpy.ndarray): raw volume
        indices (list): slice indices
        meta (dict): segmentation metadata
        slice_indices (list | None): participating slices
        roi (dict | None): reconstruction ROI

    Returns:
        None
    """
    key = _volume_cache_key(label_id, slice_indices, meta=meta, roi=roi)
    with _RAW_VOLUME_CACHE_LOCK:
        _RAW_VOLUME_CACHE[key] = {
            "volume": volume.copy(),
            "indices": list(indices),
            "meta": meta
        }
def get_cached_label_volume(label_id, slice_indices=None, meta=None, roi=None):
    """
    Read the cached raw label volume.

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice indices
        meta (dict | None): segmentation metadata
        roi (dict | None): reconstruction ROI

    Returns:
        tuple | None: volume, indices, meta
    """
    key = _volume_cache_key(label_id, slice_indices, meta=meta, roi=roi)
    with _RAW_VOLUME_CACHE_LOCK:
        cached = _RAW_VOLUME_CACHE.get(key)
    if not cached:
        return None
    # The cache only reuses the mask volume; voxel size and calibration state follow the current meta (stale values from cache time are not reused after calibration)
    cached_meta = dict(cached["meta"] or {})
    current = meta or load_segmentation_meta() or {}
    from core.sbfsem.sbfsem_version_util import CALIBRATION_META_KEYS
    for key_name in CALIBRATION_META_KEYS:
        if key_name in current:
            cached_meta[key_name] = current[key_name]
        else:
            cached_meta.pop(key_name, None)
    return cached["volume"].copy(), list(cached["indices"]), cached_meta
def clear_reconstruction_volume_cache():
    """
    Clear the reconstruction volume cache.

    Args:
        None

    Returns:
        None
    """
    with _RAW_VOLUME_CACHE_LOCK:
        _RAW_VOLUME_CACHE.clear()
