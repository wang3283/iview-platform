"""volume_recon_package — split from volume_reconstruction_util (behavior unchanged)."""
from __future__ import annotations

from core.sbfsem.volume_recon_common import *  # noqa: F403
from core.sbfsem.volume_recon_label_volume import _apply_component_filter, _crop_volume_xy, analyze_connected_components, apply_z_sampling_to_measurements, bridge_label_volume_along_z, build_label_volume, describe_z_sampling, label_z_sampling, resolve_requested_layers, sparse_bridge_radius, cache_label_volume, crop_volume_to_foreground, get_cached_label_volume, solidify_label_volume, thicken_contour_label_volume
from core.sbfsem.volume_recon_mesh import _attach_preview_glb_file, _mesh_in_global_physical_coords, _write_reconstruction_statistics, compute_mesh_measurements, compute_volume_measurements, reconstruct_mesh, write_glb, write_ply, write_stl


def _relative_media_base(stack_id, target_dir):
    """Media path of the output directory relative to data/; falls back to the stack reconstruction/{name} on failure."""
    import os
    from pathlib import Path as _P
    data_root = _P(os.path.abspath(config.DATA_DIR))
    try:
        rel = _P(target_dir).resolve().relative_to(data_root)
        return str(rel).replace("\\", "/")
    except Exception:
        return f"{sbfsem_paths.reconstruction_rel_dir(stack_id)}/{_P(target_dir).name}"


def _load_label_volume_raw(
    label_id,
    slice_indices,
    meta=None,
    progress_state=None,
    use_cache=True,
    roi=None,
):
    """
    Load the raw label volume or read it from the cache (no connected-component filtering).

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice list
        meta (dict | None): segmentation metadata
        progress_state (dict | None): progress state
        use_cache (bool): whether to use the cache
        roi (dict | None): reconstruction ROI

    Returns:
        tuple: volume, indices, meta
    """
    effective_roi = resolve_reconstruction_roi(roi)
    if use_cache:
        cached = get_cached_label_volume(
            label_id, slice_indices, meta=meta, roi=effective_roi
        )
        if cached:
            return cached
    slice_progress = None
    if progress_state:
        slice_progress = lambda message: _report_reconstruction_progress(progress_state, message)
    volume, indices, data = build_label_volume(
        label_id,
        slice_indices,
        meta=meta,
        progress_callback=slice_progress,
        roi=effective_roi,
    )
    cache_label_volume(
        label_id, volume, indices, data, slice_indices=slice_indices, roi=effective_roi
    )
    return volume, indices, data
def _label_z_sampling(label_id, slice_indices, meta, roi):
    """
    Read the raw volume of this label (cache first) to detect alternate-slice annotation.

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice list
        meta (dict): segmentation metadata
        roi (dict | None): reconstruction ROI

    Returns:
        dict | None: describe_z_sampling result
    """
    volume, indices, _ = _load_label_volume_raw(label_id, slice_indices, meta=meta, roi=roi)
    return label_z_sampling(volume, indices)


def _prepare_label_volume(
    label_id,
    slice_indices,
    crop_to_foreground,
    crop_padding,
    component_min_fraction=1.0,
    component_keep_count=None,
    component_min_slices=0,
    solidify_volume=True,
    bridge_z_gaps=True,
    meta=None,
    progress_state=None,
    use_cache=True,
    roi=None,
):
    """
    Build the volume of a single label with cropping and connected-component filtering.

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice list
        crop_to_foreground (bool): whether to crop
        crop_padding (int): crop padding
        component_min_fraction (float): connected-component keep threshold (relative to the largest component volume; 0 disables filtering)
        component_keep_count (int | None): keep the top N connected components
        component_min_slices (int): minimum number of Z slices a connected component must span
        solidify_volume (bool): whether to fill holes slice by slice
        bridge_z_gaps (bool): whether to bridge inter-slice gaps in Z
        meta (dict | None): segmentation metadata
        progress_state (dict | None): progress state
        use_cache (bool): whether to use the raw volume cache

    Returns:
        tuple: volume, indices, meta, crop_bounds, component_count
    """
    volume, indices, data = _load_label_volume_raw(
        label_id,
        slice_indices,
        meta=meta,
        progress_state=progress_state,
        use_cache=use_cache,
        roi=roi,
    )
    _report_reconstruction_progress(
        progress_state,
        f"Processing {_label_name(data, label_id)} volume"
    )
    sampling = label_z_sampling(volume, indices)
    if not solidify_volume:
        volume = thicken_contour_label_volume(
            volume,
            label_id=label_id,
            slice_indices=indices,
            meta=data
        )
        _report_reconstruction_progress(
            progress_state,
            f"Thickening {_label_name(data, label_id)} contour wall"
        )
    if solidify_volume:
        volume = solidify_label_volume(
            volume,
            label_id=label_id,
            slice_indices=indices,
            meta=data
        )
    if bridge_z_gaps or sampling:
        _report_reconstruction_progress(
            progress_state,
            f"Bridging {_label_name(data, label_id)} inter-slice gaps"
        )
        volume = bridge_label_volume_along_z(volume, z_radius=sparse_bridge_radius(sampling))
    component_count = len(analyze_connected_components(volume))
    _report_reconstruction_progress(
        progress_state,
        f"Filtering {_label_name(data, label_id)} connected components"
    )
    volume = _apply_component_filter(
        volume,
        component_min_fraction=component_min_fraction,
        component_keep_count=component_keep_count,
        component_min_slices=component_min_slices
    )
    effective_roi = resolve_reconstruction_roi(roi)
    if effective_roi:
        volume = _crop_volume_xy(volume, effective_roi, data)
        if not np.any(volume):
            raise ValueError("No foreground pixels of this label within the reconstruction ROI")
    crop_bounds = None
    if crop_to_foreground:
        _report_reconstruction_progress(
            progress_state,
            f"Cropping {_label_name(data, label_id)} annotated region"
        )
        volume, crop_bounds = crop_volume_to_foreground(volume, padding=crop_padding)
    return volume, indices, data, crop_bounds, component_count
def _write_label_mesh_assets(
    output_dir,
    label_id,
    volume,
    indices,
    mesh,
    spacing_um,
    media_prefix,
    relative_base,
    use_default_names=True,
    generate_mesh=True,
    preview_mode=False
):
    """
    Write the mesh and volume data files of a single label.

    Args:
        output_dir (Path): output directory
        label_id (int): label ID
        volume (numpy.ndarray): volume data
        indices (list): slice indices
        mesh (dict): marching cubes result
        spacing_um (tuple): voxel spacing
        media_prefix (str): media URL prefix
        relative_base (str): relative path
        use_default_names (bool): whether to use the default mesh.ply file name

    Returns:
        dict: file URL mapping
    """
    suffix = "" if use_default_names else f"_label{int(label_id)}"
    files = {}
    if generate_mesh and mesh is not None:
        ply_path = write_ply(
            output_dir / f"mesh{suffix}.ply",
            mesh["vertices"],
            mesh["faces"],
            mesh["normals"]
        )
        stl_path = write_stl(output_dir / f"mesh{suffix}.stl", mesh["vertices"], mesh["faces"])
        files["meshPly"] = f"{media_prefix}/{relative_base}/{ply_path.name}"
        files["meshStl"] = f"{media_prefix}/{relative_base}/{stl_path.name}"
        decimate_ratio = (
            config.SBFSEM_GLB_PREVIEW_DECIMATE_RATIO
            if preview_mode
            else config.SBFSEM_GLB_FORMAL_DECIMATE_RATIO
        )
        glb_path = write_glb(
            output_dir / f"mesh{suffix}.glb",
            mesh["vertices"],
            mesh["faces"],
            decimate_ratio=decimate_ratio
        )
        if glb_path:
            files["meshGlb"] = f"{media_prefix}/{relative_base}/{glb_path.name}"
        if glb_path and preview_mode:
            decimated_ratio = max(0.12, float(config.SBFSEM_GLB_PREVIEW_DECIMATE_RATIO) * 0.45)
            preview_dec_path = write_glb(
                output_dir / f"preview_decimated{suffix}.glb",
                mesh["vertices"],
                mesh["faces"],
                decimate_ratio=decimated_ratio
            )
            if preview_dec_path:
                files["previewDecimatedGlb"] = (
                    f"{media_prefix}/{relative_base}/{preview_dec_path.name}"
                )
    npz_path = output_dir / f"label_volume{suffix}.npz"
    np.savez_compressed(
        npz_path,
        volume=volume.astype(np.uint8),
        slice_indices=np.asarray(indices, dtype=np.int32),
        spacing_um=np.asarray(spacing_um, dtype=np.float64),
        label_id=np.asarray(int(label_id), dtype=np.int32)
    )
    files["labelVolumeNpz"] = f"{media_prefix}/{relative_base}/{npz_path.name}"
    files["manifest"] = f"{media_prefix}/{relative_base}/manifest.json"
    return files
def _attach_label_volume_exports(
    target_dir,
    label_volume_items,
    spacing_um,
    slice_indices,
    label_meta,
    media_prefix,
    relative_base,
    manifest,
    progress_state=None,
):
    """
    Write label.tif / labels.ome.zarr and merge into manifest files.

    Args:
        target_dir (Path): job output directory
        label_volume_items (list): list of (labelId, volume)
        spacing_um (tuple): voxel spacing
        slice_indices (list): slice indices
        label_meta (list): label metadata
        media_prefix (str): media URL prefix
        relative_base (str): relative path
        manifest (dict): manifest to update
        progress_state (dict | None): progress state

    Returns:
        dict: manifest files increment
    """
    if not label_volume_items:
        return {}
    _report_reconstruction_progress(progress_state, "Exporting label.tif and labels.ome.zarr")
    try:
        file_updates = export_reconstruction_label_volume_files(
            target_dir,
            label_volume_items,
            spacing_um,
            slice_indices,
            label_meta,
            media_prefix,
            relative_base,
        )
        manifest.setdefault("files", {}).update(file_updates)
        return file_updates
    except Exception as error:
        logger.warning("label volume export failed: %s", error)
        return {}
def _attach_napari_export(
    target_dir,
    manifest,
    media_prefix,
    relative_base,
):
    """
    Write open_in_napari.py and merge into manifest files.

    Args:
        target_dir (Path): job output directory
        manifest (dict): manifest
        media_prefix (str): media URL prefix
        relative_base (str): relative path

    Returns:
        dict: files increment
    """
    try:
        from core.sbfsem.napari_export_util import attach_napari_export_files
        file_updates = attach_napari_export_files(
            target_dir,
            manifest,
            media_prefix,
            relative_base,
        )
        manifest.setdefault("files", {}).update(file_updates)
        return file_updates
    except Exception as error:
        logger.warning("napari script export failed: %s", error)
        return {}
def _build_single_label_reconstruction(
    label_id,
    slice_indices=None,
    crop_to_foreground=True,
    crop_padding=16,
    component_min_fraction=1.0,
    component_keep_count=None,
    component_min_slices=0,
    solidify_volume=True,
    bridge_z_gaps=True,
    generate_mesh=True,
    mesh_engine=None,
    stack_id="default",
    job_name=None,
    meta=None,
    progress_state=None,
    output_dir=None,
    preview_mode=False,
    roi=None,
):
    """
    Run the 3D reconstruction of a single annotation type.

    Args:
        label_id (int): label ID
        slice_indices (list | None): slice list
        crop_to_foreground (bool): whether to crop to the foreground
        crop_padding (int): crop padding
        component_min_fraction (float): connected-component keep threshold
        component_keep_count (int | None): keep the top N connected components
        solidify_volume (bool): whether to fill holes slice by slice
        generate_mesh (bool): whether to generate and export the mesh
        mesh_engine (str | None): mesh generation engine
        stack_id (str): stack ID
        job_name (str | None): job directory name
        meta (dict | None): segmentation metadata
        progress_state (dict | None): progress state
        output_dir (Path | None): output directory to use
        preview_mode (bool): whether in preview mode

    Returns:
        dict: reconstruction summary and file paths
    """
    effective_roi = resolve_reconstruction_roi(roi)
    volume, indices, data, crop_bounds, component_count = _prepare_label_volume(
        label_id,
        slice_indices,
        crop_to_foreground,
        crop_padding,
        component_min_fraction,
        component_keep_count=component_keep_count,
        component_min_slices=component_min_slices,
        solidify_volume=solidify_volume,
        bridge_z_gaps=bridge_z_gaps,
        meta=meta,
        progress_state=progress_state,
        use_cache=True,
        roi=effective_roi,
    )
    spacing_um = get_mask_voxel_spacing_um(data)
    resolved_mesh_engine = normalize_mesh_engine(mesh_engine)
    mesh = None
    if generate_mesh:
        _report_reconstruction_progress(
            progress_state,
            f"Generating {_label_name(data, label_id)} mesh"
        )
        mesh = reconstruct_mesh(volume, spacing_um, mesh_engine=resolved_mesh_engine)
        mesh = _mesh_in_global_physical_coords(mesh, crop_bounds, spacing_um)
        measurements = compute_mesh_measurements(volume, mesh, spacing_um)
        logger.info(
            "3D mesh label=%s vertices=%s faces=%s",
            label_id,
            measurements["vertexCount"],
            measurements["faceCount"]
        )
    else:
        measurements = compute_volume_measurements(volume, spacing_um)
    z_sampling = _label_z_sampling(label_id, slice_indices, data, effective_roi)
    apply_z_sampling_to_measurements(measurements, volume, z_sampling, indices, crop_bounds, spacing_um)
    calibration = spacing_calibration(data)
    mark_uncalibrated(measurements, calibration)

    if preview_mode:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        folder_name = job_name or f"preview_{timestamp}_label{int(label_id)}"
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        folder_name = job_name or f"{timestamp}_label{int(label_id)}"
    target_dir = output_dir or (get_reconstruction_root(stack_id) / folder_name)
    target_dir.mkdir(parents=True, exist_ok=True)
    if progress_state and isinstance(progress_state.get("job_context"), dict):
        progress_state["job_context"]["partialOutputDirName"] = target_dir.name

    media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
    relative_base = _relative_media_base(stack_id, target_dir)
    if generate_mesh:
        _report_reconstruction_progress(
            progress_state,
            f"Exporting {_label_name(data, label_id)} mesh file"
        )
    files = _write_label_mesh_assets(
        target_dir,
        label_id,
        volume,
        indices,
        mesh,
        spacing_um,
        media_prefix,
        relative_base,
        use_default_names=True,
        generate_mesh=generate_mesh,
        preview_mode=preview_mode
    )

    mesh_entry = {
        "labelId": int(label_id),
        "labelName": _label_name(data, label_id),
        "color": _label_color(data, label_id),
        "sliceIndices": indices,
        "sliceCount": len(indices),
        "cropBounds": crop_bounds,
        "componentCount": component_count,
        "keptComponentCount": len(analyze_connected_components(volume)),
        "meshEngine": resolved_mesh_engine,
        "measurements": measurements,
        "zSampling": z_sampling,
        "files": files
    }

    build_options = _manifest_build_options(
        solidify_volume=solidify_volume,
        bridge_z_gaps=bridge_z_gaps,
        mesh_engine=resolved_mesh_engine,
        component_min_slices=component_min_slices,
        component_keep_count=component_keep_count,
        crop_to_foreground=crop_to_foreground,
    )

    manifest = {
        "stackId": stack_id,
        "jobName": target_dir.name,
        "labelId": int(label_id),
        "labelIds": [int(label_id)],
        "labelName": mesh_entry["labelName"],
        "meshes": [mesh_entry],
        "sliceIndices": indices,
        "sliceCount": len(indices),
        "preview": preview_mode,
        "generateMesh": generate_mesh,
        "meshEngine": resolved_mesh_engine,
        "buildOptions": build_options,
        "componentKeepCount": component_keep_count,
        "componentMinFraction": component_min_fraction,
        "componentMinSlices": component_min_slices,
        "maskCoordinateSpace": data.get("maskCoordinateSpace", "native"),
        "spacingUm": {
            "z": spacing_um[0],
            "y": spacing_um[1],
            "x": spacing_um[2],
            "unit": "micrometer",
            "note": "Anisotropic SBF-SEM spacing; Z is much coarser than XY"
        },
        "cropBounds": crop_bounds,
        "measurements": measurements,
        "zSampling": z_sampling,
        "calibration": calibration,
        "files": files,
        "reconstructionRoi": effective_roi,
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "viewerHints": {
            "recommendedTools": ["MeshLab", "Blender", "napari"],
            # Vertices are already in physical µm; 1 is true scale
            "zExaggerationSuggested": 1.0
        }
    }
    manifest["methodSummary"] = _format_reconstruction_method_summary(manifest)
    attach_mask_version_to_manifest(manifest)
    manifest["files"].update(_write_reconstruction_statistics(
        target_dir, manifest, media_prefix, relative_base
    ))
    manifest["files"].update(_attach_preview_glb_file(
        target_dir, manifest, media_prefix, relative_base
    ))
    _attach_label_volume_exports(
        target_dir,
        [(int(label_id), volume)],
        spacing_um,
        indices,
        [{
            "labelId": int(label_id),
            "labelName": mesh_entry["labelName"],
            "color": mesh_entry.get("color"),
            "cropBounds": crop_bounds,
        }],
        media_prefix,
        relative_base,
        manifest,
        progress_state=progress_state,
    )
    _attach_napari_export(
        target_dir,
        manifest,
        media_prefix,
        relative_base,
    )

    manifest_path = target_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)

    _report_reconstruction_progress(
        progress_state,
        "Writing preview manifest" if preview_mode else "Writing reconstruction manifest"
    )

    manifest["outputDir"] = str(target_dir)
    manifest["localManifestPath"] = str(manifest_path)
    logger.info(
        "3D reconstruction finished label=%s slices=%s volume_um3=%s",
        label_id,
        len(indices),
        measurements["volumeUm3"]
    )
    return manifest
def _build_multi_label_reconstruction(
    label_ids,
    slice_indices=None,
    crop_to_foreground=True,
    crop_padding=16,
    component_min_fraction=1.0,
    component_keep_count=None,
    component_min_slices=0,
    solidify_volume=True,
    bridge_z_gaps=True,
    generate_mesh=True,
    mesh_engine=None,
    stack_id="default",
    job_name=None,
    progress_state=None,
    output_dir=None,
    preview_mode=False,
    roi=None,
):
    """
    Reconstruct several annotation types separately and return them in one job package.

    Args:
        label_ids (list[int]): list of label IDs
        slice_indices (list | None): slice list
        crop_to_foreground (bool): whether to crop to the foreground
        crop_padding (int): crop padding
        component_min_fraction (float): connected-component keep threshold
        component_keep_count (int | None): keep the top N connected components
        solidify_volume (bool): whether to fill holes slice by slice
        generate_mesh (bool): whether to generate and export the mesh
        mesh_engine (str | None): mesh generation engine
        stack_id (str): stack ID
        job_name (str | None): job directory name
        progress_state (dict | None): progress state
        output_dir (Path | None): output directory to use
        preview_mode (bool): whether in preview mode

    Returns:
        dict: multi-mesh reconstruction summary
    """
    meta = load_segmentation_meta()
    effective_roi = resolve_reconstruction_roi(roi)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    label_suffix = "_".join(str(int(item)) for item in label_ids)
    if preview_mode:
        folder_name = job_name or f"preview_{timestamp}_labels{label_suffix}"
    else:
        folder_name = job_name or f"{timestamp}_labels{label_suffix}"
    target_dir = output_dir or (get_reconstruction_root(stack_id) / folder_name)
    target_dir.mkdir(parents=True, exist_ok=True)
    if progress_state and isinstance(progress_state.get("job_context"), dict):
        progress_state["job_context"]["partialOutputDirName"] = target_dir.name

    media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
    relative_base = _relative_media_base(stack_id, target_dir)
    spacing_um = get_mask_voxel_spacing_um(meta)
    resolved_mesh_engine = normalize_mesh_engine(mesh_engine)
    mesh_entries = []
    label_volume_items = []

    for label_id in label_ids:
        volume, indices, data, crop_bounds, component_count = _prepare_label_volume(
            label_id,
            slice_indices,
            crop_to_foreground,
            crop_padding,
            component_min_fraction,
            component_keep_count=component_keep_count,
            component_min_slices=component_min_slices,
            solidify_volume=solidify_volume,
            bridge_z_gaps=bridge_z_gaps,
            meta=meta,
            progress_state=progress_state,
            use_cache=True,
            roi=effective_roi,
        )
        mesh = None
        if generate_mesh:
            _report_reconstruction_progress(
                progress_state,
                f"Generating {_label_name(data, label_id)} mesh"
            )
            mesh = reconstruct_mesh(volume, spacing_um, mesh_engine=resolved_mesh_engine)
            mesh = _mesh_in_global_physical_coords(mesh, crop_bounds, spacing_um)
            measurements = compute_mesh_measurements(volume, mesh, spacing_um)
            logger.info(
                "3D mesh label=%s vertices=%s faces=%s",
                label_id,
                measurements["vertexCount"],
                measurements["faceCount"]
            )
            _report_reconstruction_progress(
                progress_state,
                f"Exporting {_label_name(data, label_id)} mesh file"
            )
        else:
            measurements = compute_volume_measurements(volume, spacing_um)
        z_sampling = _label_z_sampling(label_id, slice_indices, data, effective_roi)
        apply_z_sampling_to_measurements(measurements, volume, z_sampling, indices, crop_bounds, spacing_um)
        mark_uncalibrated(measurements, spacing_calibration(meta))
        files = _write_label_mesh_assets(
            target_dir,
            label_id,
            volume,
            indices,
            mesh,
            spacing_um,
            media_prefix,
            relative_base,
            use_default_names=False,
            generate_mesh=generate_mesh,
            preview_mode=preview_mode
        )
        mesh_entries.append({
            "labelId": int(label_id),
            "labelName": _label_name(data, label_id),
            "color": _label_color(data, label_id),
            "sliceIndices": indices,
            "sliceCount": len(indices),
            "cropBounds": crop_bounds,
            "componentCount": component_count,
            "keptComponentCount": len(analyze_connected_components(volume)),
            "meshEngine": resolved_mesh_engine,
            "measurements": measurements,
            "zSampling": z_sampling,
            "files": files
        })
        label_volume_items.append((int(label_id), volume))
        logger.info(
            "3D reconstruction finished label=%s slices=%s volume_um3=%s",
            label_id,
            len(indices),
            measurements["volumeUm3"]
        )

    primary = mesh_entries[0]
    build_options = _manifest_build_options(
        solidify_volume=solidify_volume,
        bridge_z_gaps=bridge_z_gaps,
        mesh_engine=resolved_mesh_engine,
        component_min_slices=component_min_slices,
        component_keep_count=component_keep_count,
        crop_to_foreground=crop_to_foreground,
    )
    manifest = {
        "stackId": stack_id,
        "jobName": target_dir.name,
        "labelId": int(label_ids[0]),
        "labelIds": [int(item) for item in label_ids],
        "labelName": ", ".join(item["labelName"] for item in mesh_entries),
        "meshes": mesh_entries,
        "sliceIndices": primary["sliceIndices"],
        "sliceCount": primary["sliceCount"],
        "zSampling": primary.get("zSampling"),
        "calibration": spacing_calibration(meta),
        "preview": preview_mode,
        "generateMesh": generate_mesh,
        "meshEngine": resolved_mesh_engine,
        "buildOptions": build_options,
        "componentKeepCount": component_keep_count,
        "componentMinFraction": component_min_fraction,
        "componentMinSlices": component_min_slices,
        "maskCoordinateSpace": meta.get("maskCoordinateSpace", "native"),
        "spacingUm": {
            "z": spacing_um[0],
            "y": spacing_um[1],
            "x": spacing_um[2],
            "unit": "micrometer",
            "note": "Anisotropic SBF-SEM spacing; Z is much coarser than XY"
        },
        "measurements": primary["measurements"],
        "files": primary["files"],
        "reconstructionRoi": effective_roi,
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "viewerHints": {
            "recommendedTools": ["MeshLab", "Blender", "napari"],
            # Vertices are already in physical µm; 1 is true scale
            "zExaggerationSuggested": 1.0
        }
    }
    manifest["methodSummary"] = _format_reconstruction_method_summary(manifest)
    attach_mask_version_to_manifest(manifest)
    manifest["files"].update(_write_reconstruction_statistics(
        target_dir, manifest, media_prefix, relative_base
    ))
    manifest["files"].update(_attach_preview_glb_file(
        target_dir, manifest, media_prefix, relative_base
    ))
    label_meta = [{
        "labelId": int(item["labelId"]),
        "labelName": item.get("labelName"),
        "color": item.get("color"),
        "cropBounds": item.get("cropBounds"),
    } for item in mesh_entries]
    _attach_label_volume_exports(
        target_dir,
        label_volume_items,
        spacing_um,
        primary["sliceIndices"],
        label_meta,
        media_prefix,
        relative_base,
        manifest,
        progress_state=progress_state,
    )
    _attach_napari_export(
        target_dir,
        manifest,
        media_prefix,
        relative_base,
    )

    manifest_path = target_dir / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)

    _report_reconstruction_progress(
        progress_state,
        "Writing preview manifest" if preview_mode else "Writing reconstruction manifest"
    )

    manifest["outputDir"] = str(target_dir)
    manifest["localManifestPath"] = str(manifest_path)
    return manifest
def preview_reconstruction_package(
    label_id=None,
    label_ids=None,
    slice_indices=None,
    crop_to_foreground=True,
    crop_padding=16,
    component_min_fraction=0.0,
    component_keep_count=None,
    component_min_slices=0,
    solidify_volume=True,
    bridge_z_gaps=True,
    generate_mesh=True,
    mesh_engine=None,
    stack_id="default",
    progress_callback=None,
    roi=None,
    mask_version_id=None,
    job_context=None,
    output_dir=None,
):
    """
    Quick preview of the 3D reconstruction result, written to a temp directory for live front-end refresh.

    Args:
        label_id (int | None): single label ID
        label_ids (list | None): list of label IDs
        slice_indices (list | None): slice list
        crop_to_foreground (bool): whether to crop to the foreground
        crop_padding (int): crop padding
        component_min_fraction (float): connected-component keep ratio
        component_keep_count (int | None): keep the top N connected components
        solidify_volume (bool): whether to fill holes slice by slice
        generate_mesh (bool): whether to generate the preview mesh
        mesh_engine (str | None): mesh generation engine
        stack_id (str): stack ID
        progress_callback (callable | None): progress callback (current, total, message)

    Returns:
        dict: preview summary
    """
    from pathlib import Path as _P
    if output_dir is not None:
        preview_root = _P(output_dir)
    else:
        preview_root = get_reconstruction_root(stack_id) / "_preview"
    preview_root.mkdir(parents=True, exist_ok=True)
    return build_reconstruction_package(
            label_id=label_id,
            label_ids=label_ids,
            slice_indices=slice_indices,
            crop_to_foreground=crop_to_foreground,
            crop_padding=crop_padding,
            component_min_fraction=component_min_fraction,
            component_keep_count=component_keep_count,
            component_min_slices=component_min_slices,
            solidify_volume=solidify_volume,
            bridge_z_gaps=bridge_z_gaps,
            generate_mesh=generate_mesh,
            mesh_engine=mesh_engine,
            stack_id=stack_id,
            job_name="_preview",
            output_dir=preview_root,
            preview_mode=True,
            progress_callback=progress_callback,
            roi=roi,
        mask_version_id=mask_version_id,
        job_context=job_context,
    )
def _rewrite_reconstruction_media_urls(value, old_segment, new_segment):
    """
    Replace the preview directory segment of media URLs in the manifest with the final job directory segment.

    Args:
        value: original URL or nested structure
        old_segment (str): old directory name, e.g. _preview
        new_segment (str): new directory name

    Returns:
        value after replacement
    """
    if isinstance(value, str):
        return value.replace(f"/{old_segment}/", f"/{new_segment}/")
    if isinstance(value, dict):
        return {
            key: _rewrite_reconstruction_media_urls(item, old_segment, new_segment)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _rewrite_reconstruction_media_urls(item, old_segment, new_segment)
            for item in value
        ]
    return value
def save_preview_reconstruction_package(
    stack_id="default",
    generate_mesh=None,
    progress_callback=None
):
    """
    Promote the _preview directory to a final reconstruction job, avoiding repeated volume and mesh builds.

    Args:
        stack_id (str): stack ID
        generate_mesh (bool | None): whether to record the mesh option; None keeps the preview manifest value
        progress_callback (callable | None): progress callback (current, total, message)

    Returns:
        dict: final reconstruction summary
    """
    import shutil

    preview_dir = get_reconstruction_root(stack_id) / "_preview"
    manifest_path = preview_dir / "manifest.json"
    if not manifest_path.exists():
        raise ValueError("No preview available; update the preview first")

    with open(manifest_path, "r", encoding="utf-8") as file:
        manifest = json.load(file)

    label_ids = manifest.get("labelIds") or []
    if not label_ids and manifest.get("labelId") is not None:
        label_ids = [int(manifest["labelId"])]
    if not label_ids:
        raise ValueError("The preview manifest has no label information; regenerate the preview")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if len(label_ids) == 1:
        folder_name = f"{timestamp}_label{int(label_ids[0])}"
    else:
        label_suffix = "_".join(str(int(item)) for item in label_ids)
        folder_name = f"{timestamp}_labels{label_suffix}"

    target_dir = get_reconstruction_root(stack_id) / folder_name
    if target_dir.exists():
        shutil.rmtree(target_dir)
    shutil.copytree(preview_dir, target_dir)

    if progress_callback:
        progress_callback(1, 2, "Writing reconstruction manifest")

    old_segment = str(manifest.get("jobName") or "_preview")
    manifest = _rewrite_reconstruction_media_urls(manifest, old_segment, folder_name)
    manifest["preview"] = False
    manifest["jobName"] = folder_name
    manifest["createdAt"] = datetime.now().isoformat(timespec="seconds")
    if generate_mesh is not None:
        manifest["generateMesh"] = bool(generate_mesh)

    manifest_path_new = target_dir / "manifest.json"
    with open(manifest_path_new, "w", encoding="utf-8") as file:
        json.dump(manifest, file, ensure_ascii=False, indent=2)

    if progress_callback:
        progress_callback(2, 2, "Reconstruction result saved")

    manifest["outputDir"] = str(target_dir)
    manifest["localManifestPath"] = str(manifest_path_new)
    return manifest
def build_reconstruction_package(
    label_id=None,
    label_ids=None,
    slice_indices=None,
    crop_to_foreground=True,
    crop_padding=16,
    component_min_fraction=1.0,
    component_keep_count=None,
    component_min_slices=0,
    solidify_volume=True,
    bridge_z_gaps=True,
    generate_mesh=True,
    mesh_engine=None,
    largest_component_only=None,
    stack_id="default",
    job_name=None,
    progress_callback=None,
    output_dir=None,
    preview_mode=False,
    roi=None,
    mask_version_id=None,
    job_context=None,
):
    """
    Run the full 3D reconstruction and write a downloadable asset package.

    Args:
        label_id (int | None): single label ID (legacy)
        label_ids (list | None): list of label IDs
        slice_indices (list | None): slice list
        crop_to_foreground (bool): whether to crop to the foreground
        crop_padding (int): crop padding
        component_min_fraction (float): connected-component keep threshold (0-1)
        component_keep_count (int | None): keep the top N connected components
        solidify_volume (bool): whether to fill holes slice by slice
        generate_mesh (bool): whether to generate and export the mesh
        mesh_engine (str | None): mesh generation engine
        largest_component_only (bool | None): legacy boolean parameter
        stack_id (str): stack ID
        job_name (str | None): job directory name
        progress_callback (callable | None): progress callback (current, total, message)
        output_dir (Path | None): output directory to use
        preview_mode (bool): whether in preview mode
        job_context (dict | None): writable context that records partialOutputDirName for cancel cleanup

    Returns:
        dict: reconstruction summary and file paths
    """
    if largest_component_only is not None:
        component_min_fraction = 1.0 if largest_component_only else 0.0
    auto_snapshot = None
    if not preview_mode and not mask_version_id:
        from core.sbfsem.sbfsem_version_util import ensure_reconstruction_snapshot
        auto_snapshot = ensure_reconstruction_snapshot()
        mask_version_id = auto_snapshot["versionId"]
    with mask_version_read_context(mask_version_id, auto_snapshot=auto_snapshot):
        meta = load_segmentation_meta()
        resolved_mesh_engine = normalize_mesh_engine(mesh_engine)
        resolved_ids = _resolve_label_ids(meta, label_id=label_id, label_ids=label_ids)
        progress_state = None
        if progress_callback:
            progress_state = {
                "callback": progress_callback,
                "current": 0,
                "total": _estimate_reconstruction_total_steps(
                    resolved_ids,
                    slice_indices=slice_indices,
                    meta=meta
                ),
                "job_context": job_context if isinstance(job_context, dict) else None,
            }
            _report_reconstruction_progress(progress_state, "Preparing 3D reconstruction")
        if len(resolved_ids) == 1:
            return _build_single_label_reconstruction(
                resolved_ids[0],
                slice_indices=slice_indices,
                crop_to_foreground=crop_to_foreground,
                crop_padding=crop_padding,
                component_min_fraction=component_min_fraction,
                component_keep_count=component_keep_count,
                component_min_slices=component_min_slices,
                solidify_volume=solidify_volume,
                bridge_z_gaps=bridge_z_gaps,
                generate_mesh=generate_mesh,
                mesh_engine=resolved_mesh_engine,
                stack_id=stack_id,
                job_name=job_name,
                meta=meta,
                progress_state=progress_state,
                output_dir=output_dir,
                preview_mode=preview_mode,
                roi=roi,
            )
        return _build_multi_label_reconstruction(
            resolved_ids,
            slice_indices=slice_indices,
            crop_to_foreground=crop_to_foreground,
            crop_padding=crop_padding,
            component_min_fraction=component_min_fraction,
            component_keep_count=component_keep_count,
            component_min_slices=component_min_slices,
            solidify_volume=solidify_volume,
            bridge_z_gaps=bridge_z_gaps,
            generate_mesh=generate_mesh,
            mesh_engine=resolved_mesh_engine,
            stack_id=stack_id,
            job_name=job_name,
            progress_state=progress_state,
            output_dir=output_dir,
            preview_mode=preview_mode,
            roi=roi,
        )
