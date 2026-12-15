"""volume_recon_mesh — split from volume_reconstruction_util (behavior unchanged)."""
from __future__ import annotations

from core.sbfsem.volume_recon_common import *  # noqa: F403
from core.sbfsem.volume_recon_label_volume import _crop_volume_xy, analyze_connected_components, bridge_label_volume_along_z, build_label_volume, cache_label_volume, label_z_sampling, resolve_requested_layers, solidify_label_volume, sparse_bridge_radius

def _refine_volume_xy_for_mesh(volume, factor=None):
    """
    Upsample the XY plane by an integer factor before marching cubes to reduce voxel staircasing (the number of Z slices is unchanged).

    Args:
        volume (numpy.ndarray): 3D binary volume (Z, Y, X)
        factor (int | None): upsampling factor; no processing when <= 1

    Returns:
        tuple: (refined_volume, applied_factor)
    """
    refine = max(1, int(factor if factor is not None else getattr(config, "SBFSEM_MESH_XY_REFINE", 1)))
    if refine <= 1:
        return volume, 1
    refined = ndimage.zoom(volume.astype(np.float32), (1, refine, refine), order=0)
    return refined.astype(np.uint8), refine
def _build_uniform_laplacian(n_vertices, faces):
    """
    Build the sparse uniform graph Laplacian matrix L = I - D^{-1}A.

    Args:
        n_vertices (int): number of vertices
        faces (numpy.ndarray): triangle face indices

    Returns:
        scipy.sparse.csr_matrix: Laplacian
    """
    from scipy.sparse import coo_matrix, diags, identity

    faces = np.asarray(faces, dtype=np.int64)
    if faces.size == 0 or n_vertices <= 0:
        return identity(max(n_vertices, 1), format="csr")

    edge_pairs = []
    for corner in range(3):
        a = faces[:, corner]
        b = faces[:, (corner + 1) % 3]
        edge_pairs.append(np.stack([a, b], axis=1))
        edge_pairs.append(np.stack([b, a], axis=1))
    pairs = np.concatenate(edge_pairs, axis=0)
    data = np.ones(pairs.shape[0], dtype=np.float64)
    adj = coo_matrix((data, (pairs[:, 0], pairs[:, 1])), shape=(n_vertices, n_vertices))
    adj = (adj > 0).astype(np.float64).tocsr()
    degree = np.asarray(adj.sum(axis=1)).reshape(-1)
    degree[degree <= 0] = 1.0
    inv_degree = diags(1.0 / degree)
    return identity(n_vertices, format="csr") - inv_degree @ adj
def _compute_vertex_normals(vertices, faces):
    """
    Compute vertex normals by accumulating triangle face normals.

    Args:
        vertices (numpy.ndarray): vertex coordinates
        faces (numpy.ndarray): triangle faces

    Returns:
        numpy.ndarray: vertex normals
    """
    faces = np.asarray(faces, dtype=np.int64)
    normals = np.zeros_like(vertices, dtype=np.float64)
    if faces.size == 0:
        return normals

    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    face_normals = np.cross(v1 - v0, v2 - v0)
    lengths = np.linalg.norm(face_normals, axis=1, keepdims=True)
    lengths[lengths == 0] = 1.0
    face_normals = face_normals / lengths

    for corner in range(3):
        np.add.at(normals, faces[:, corner], face_normals)

    vert_lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    vert_lengths[vert_lengths == 0] = 1.0
    return (normals / vert_lengths).astype(np.float32)
def _smooth_mesh_laplacian(vertices, faces, iterations=None, lam=None):
    """
    Apply Laplacian smoothing to mesh vertices to reduce the blocky staircase look of marching cubes.

    Args:
        vertices (numpy.ndarray): vertices (N, 3)
        faces (numpy.ndarray): triangle faces
        iterations (int | None): number of iterations
        lam (float | None): smoothing strength

    Returns:
        numpy.ndarray: smoothed vertices
    """
    smooth_iters = int(iterations if iterations is not None else getattr(config, "SBFSEM_MESH_SMOOTH_ITERATIONS", 0))
    if smooth_iters <= 0:
        return vertices

    smooth_lam = float(lam if lam is not None else getattr(config, "SBFSEM_MESH_SMOOTH_LAMBDA", 0.33))
    smooth_lam = min(0.8, max(0.05, smooth_lam))
    verts = np.asarray(vertices, dtype=np.float64)
    laplacian = _build_uniform_laplacian(verts.shape[0], faces)

    for _ in range(smooth_iters):
        for axis in range(3):
            delta = laplacian @ verts[:, axis]
            verts[:, axis] = verts[:, axis] - smooth_lam * delta

    return verts.astype(np.float32)
def analyze_reconstruction_components(
    label_ids=None,
    label_id=None,
    slice_indices=None,
    meta=None,
    roi=None,
    mask_version_id=None,
):
    """
    Analyze the number and volume distribution of connected components for each label involved in reconstruction.

    Args:
        label_ids (list | None): list of label IDs
        label_id (int | None): single label ID
        slice_indices (list | None): slice indices
        meta (dict | None): segmentation metadata
        roi (dict | None): reconstruction ROI
        mask_version_id (str | None): mask version snapshot ID

    Returns:
        dict: connected component statistics per label (all components included, up to 500 per label)
    """
    with mask_version_read_context(mask_version_id):
        component_limit = 500
        data = meta or load_segmentation_meta()
        effective_roi = resolve_reconstruction_roi(roi)
        spacing_um = get_mask_voxel_spacing_um(data)
        resolved_ids = _resolve_label_ids(data, label_id=label_id, label_ids=label_ids)
        labels = []
        for target_id in resolved_ids:
            volume, indices, label_meta = build_label_volume(
                target_id, slice_indices, meta=data, roi=effective_roi
            )
            # The cache must hold the unprocessed raw volume: the reconstruction flow fills / bridges / crops to the ROI after fetching it
            cache_label_volume(
                target_id, volume, indices, label_meta, slice_indices=slice_indices, roi=effective_roi
            )
            sampling = label_z_sampling(volume, indices)
            volume = solidify_label_volume(
                volume, label_id=target_id, slice_indices=indices, meta=data
            )
            if sampling:
                volume = bridge_label_volume_along_z(volume, z_radius=sparse_bridge_radius(sampling))
            if effective_roi:
                volume = _crop_volume_xy(volume, effective_roi, data)
            components = analyze_connected_components(
                volume, spacing_um=spacing_um, z_sampling=sampling, indices=indices)
            labels.append({
                "labelId": int(target_id),
                "labelName": _label_name(label_meta, target_id),
                "color": _label_color(label_meta, target_id),
                "sliceCount": len(indices),
                "zSampling": sampling,
                "volumeMethod": "cavalieri" if sampling else "voxel",
                "componentCount": len(components),
                "components": components[:component_limit],
                "componentsTruncated": len(components) > component_limit,
            })
        result = {
            "labels": labels,
            "maxComponentCount": max((item["componentCount"] for item in labels), default=0),
            "componentLimit": component_limit,
            "spacingUm": {
                "z": spacing_um[0],
                "y": spacing_um[1],
                "x": spacing_um[2],
            },
            "reconstructionRoi": effective_roi,
        }
        return attach_mask_version_to_analysis(result)
def compute_volume_measurements(volume, spacing_um):
    """
    Compute volume and size from voxels only, without using a mesh.

    Args:
        volume (numpy.ndarray): binary volume
        spacing_um (tuple): voxel spacing

    Returns:
        dict: measurement result
    """
    z_um, y_um, x_um = spacing_um
    voxel_um3 = z_um * y_um * x_um
    foreground_voxels = int(np.count_nonzero(volume))
    volume_um3 = foreground_voxels * voxel_um3
    if foreground_voxels <= 0:
        extent_um = {"z": 0.0, "y": 0.0, "x": 0.0}
    else:
        coords = np.argwhere(volume > 0)
        z0, y0, x0 = coords.min(axis=0)
        z1, y1, x1 = coords.max(axis=0)
        extent_um = {
            "z": float((z1 - z0 + 1) * z_um),
            "y": float((y1 - y0 + 1) * y_um),
            "x": float((x1 - x0 + 1) * x_um)
        }
    return {
        "foregroundVoxels": foreground_voxels,
        "volumeUm3": round(volume_um3, 3),
        "volumeUm3Formatted": f"{volume_um3:.3f}",
        "surfaceAreaUm2": 0,
        "surfaceAreaUm2Formatted": "0.000",
        "extentUm": extent_um,
        "vertexCount": 0,
        "faceCount": 0
    }
def _reconstruct_mesh_skimage(volume, spacing_um, level=0.5):
    """
    Run skimage marching cubes on a label volume and return a mesh in physical coordinates.

    Args:
        volume (numpy.ndarray): 3D binary volume
        spacing_um (tuple): (z, y, x) voxel spacing (micrometers)
        level (float): isosurface threshold

    Returns:
        dict: vertices, faces, normals, spacing
    """
    volume_for_mc, xy_refine = _refine_volume_xy_for_mesh(volume)
    z_um, y_um, x_um = spacing_um
    mc_spacing = (
        float(z_um),
        float(y_um) / float(xy_refine),
        float(x_um) / float(xy_refine),
    )

    verts, faces, normals, _ = marching_cubes(
        volume_for_mc.astype(np.float32),
        level=level,
        spacing=mc_spacing
    )

    smooth_iters = int(getattr(config, "SBFSEM_MESH_SMOOTH_ITERATIONS", 0))
    if smooth_iters > 0 and verts.shape[0] > 0:
        verts = _smooth_mesh_laplacian(verts, faces)
        normals = _compute_vertex_normals(verts, faces)

    return {
        "vertices": verts,
        "faces": faces,
        "normals": normals,
        "spacing_um": spacing_um,
        "engine": MESH_ENGINE_SKIMAGE,
        "engine_details": {
            "xy_refine": xy_refine,
            "smooth_iterations": smooth_iters,
        }
    }
def _reconstruct_mesh_surface_nets(volume, spacing_um):
    """
    Reconstruct the surface using the VTK/PyVista label-map contour algorithm.

    Args:
        volume (numpy.ndarray): 3D binary volume, axis order (Z, Y, X)
        spacing_um (tuple): (z, y, x) voxel spacing (micrometers)

    Returns:
        dict: vertices, faces, normals, spacing
    """
    try:
        import pyvista as pv
    except Exception as error:
        raise RuntimeError(
            "SurfaceNets reconstruction requires pyvista/vtk; run pip install pyvista vtk, "
            "or set mesh_engine to skimage"
        ) from error

    z_um, y_um, x_um = spacing_um
    label_volume = np.asarray(volume > 0, dtype=np.uint8).transpose(2, 1, 0)
    grid = pv.ImageData()
    grid.dimensions = label_volume.shape
    grid.spacing = (float(x_um), float(y_um), float(z_um))
    grid.origin = (0.0, 0.0, 0.0)
    grid.point_data["labels"] = label_volume.ravel(order="F")
    grid.set_active_scalars("labels")

    try:
        surface = grid.contour_labels(
            boundary_style="external",
            background_value=0,
            smoothing=True,
            output_mesh_type="triangles",
        )
    except TypeError:
        surface = grid.contour_labels()

    if surface.n_points <= 0 or surface.n_cells <= 0:
        raise ValueError("SurfaceNets did not produce a valid mesh")

    surface = surface.triangulate()
    points_xyz = np.asarray(surface.points, dtype=np.float32)
    faces_raw = np.asarray(surface.faces, dtype=np.int64)
    faces = faces_raw.reshape((-1, 4))[:, 1:4].astype(np.int32)

    # The existing iView PLY coordinate convention is X=slice depth, Y=image height, Z=image width;
    # PyVista points use real (x,y,z), so they are reordered to (z,y,x) to match the front-end stacked view.
    verts = points_xyz[:, [2, 1, 0]].astype(np.float32)
    normals = _compute_vertex_normals(verts, faces)
    return {
        "vertices": verts,
        "faces": faces,
        "normals": normals,
        "spacing_um": spacing_um,
        "engine": MESH_ENGINE_SURFACE_NETS,
        "engine_details": {
            "backend": "pyvista.contour_labels",
            "smoothing": True,
        }
    }
def reconstruct_mesh(volume, spacing_um, level=0.5, mesh_engine=None):
    """
    Run surface reconstruction on a label volume and return a mesh in physical coordinates.

    Args:
        volume (numpy.ndarray): 3D binary volume
        spacing_um (tuple): (z, y, x) voxel spacing (micrometers)
        level (float): skimage marching cubes isosurface threshold
        mesh_engine (str | None): skimage / surface_nets

    Returns:
        dict: vertices, faces, normals, spacing
    """
    if not np.any(volume):
        raise ValueError("Volume data is empty, cannot generate a mesh")

    engine = normalize_mesh_engine(mesh_engine)
    if engine == MESH_ENGINE_SURFACE_NETS:
        mesh = _reconstruct_mesh_surface_nets(volume, spacing_um)
    else:
        mesh = _reconstruct_mesh_skimage(volume, spacing_um, level=level)

    logger.info(
        "mesh generated engine=%s vertices=%s faces=%s details=%s",
        mesh.get("engine"),
        int(mesh["vertices"].shape[0]),
        int(mesh["faces"].shape[0]),
        mesh.get("engine_details") or {},
    )
    return mesh
def _mesh_in_global_physical_coords(mesh, crop_bounds, spacing_um):
    """
    Restore a cropped local-coordinate mesh to the unified physical coordinate system of the masks.

    In multi-label reconstruction each label is cropped to its own foreground bounding box, and marching cubes vertices
    start from the local (0,0,0) by default. Without compensating crop_bounds, multiple PLY files would be misaligned when overlaid.

    Args:
        mesh (dict): marching cubes result, vertex order (z, y, x)
        crop_bounds (dict | None): voxel index range in the full volume before cropping
        spacing_um (tuple): (z, y, x) voxel spacing (micrometers)

    Returns:
        dict: mesh with vertices translated into the unified physical coordinate system
    """
    if not crop_bounds:
        return mesh
    z_um, y_um, x_um = spacing_um
    offset = np.array([
        float(crop_bounds["z0"]) * z_um,
        float(crop_bounds["y0"]) * y_um,
        float(crop_bounds["x0"]) * x_um
    ], dtype=np.float64)
    return {
        **mesh,
        "vertices": mesh["vertices"] + offset
    }
def compute_mesh_measurements(volume, mesh, spacing_um):
    """
    Compute voxel volume and mesh surface area (physical units).

    Args:
        volume (numpy.ndarray): binary volume
        mesh (dict): marching cubes result
        spacing_um (tuple): voxel spacing

    Returns:
        dict: measurement result
    """
    z_um, y_um, x_um = spacing_um
    voxel_um3 = z_um * y_um * x_um
    foreground_voxels = int(np.count_nonzero(volume))
    volume_um3 = foreground_voxels * voxel_um3
    surface_um2 = float(mesh_surface_area(mesh["vertices"], mesh["faces"]))

    coords = np.argwhere(volume > 0)
    z0, y0, x0 = coords.min(axis=0)
    z1, y1, x1 = coords.max(axis=0)
    extent_um = {
        "z": float((z1 - z0 + 1) * z_um),
        "y": float((y1 - y0 + 1) * y_um),
        "x": float((x1 - x0 + 1) * x_um)
    }

    return {
        "foregroundVoxels": foreground_voxels,
        "volumeUm3": round(volume_um3, 3),
        "volumeUm3Formatted": f"{volume_um3:.3f}",
        "surfaceAreaUm2": round(surface_um2, 3),
        "surfaceAreaUm2Formatted": f"{surface_um2:.3f}",
        "extentUm": extent_um,
        "vertexCount": int(mesh["vertices"].shape[0]),
        "faceCount": int(mesh["faces"].shape[0])
    }
def write_ply(path, vertices, faces, normals=None):
    """
    Export an ASCII PLY mesh.

    Args:
        path (Path | str): output path
        vertices (numpy.ndarray): vertices
        faces (numpy.ndarray): triangle face indices
        normals (numpy.ndarray | None): vertex normals

    Returns:
        Path: output file
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with open(output, "w", encoding="utf-8") as file:
        file.write("ply\n")
        file.write("format ascii 1.0\n")
        file.write(f"element vertex {vertices.shape[0]}\n")
        file.write("property float x\n")
        file.write("property float y\n")
        file.write("property float z\n")
        if normals is not None:
            file.write("property float nx\n")
            file.write("property float ny\n")
            file.write("property float nz\n")
        file.write(f"element face {faces.shape[0]}\n")
        file.write("property list uchar int vertex_indices\n")
        file.write("end_header\n")
        for index, vertex in enumerate(vertices):
            if normals is not None:
                normal = normals[index]
                file.write(
                    f"{vertex[0]:.6f} {vertex[1]:.6f} {vertex[2]:.6f} "
                    f"{normal[0]:.6f} {normal[1]:.6f} {normal[2]:.6f}\n"
                )
            else:
                file.write(f"{vertex[0]:.6f} {vertex[1]:.6f} {vertex[2]:.6f}\n")
        for face in faces:
            file.write(f"3 {int(face[0])} {int(face[1])} {int(face[2])}\n")
    return output
def write_stl(path, vertices, faces, binary=True):
    """
    Export an STL mesh. Binary by default (fast, small); ASCII when binary=False.

    Args:
        path (Path | str): output path
        vertices (numpy.ndarray): vertices
        faces (numpy.ndarray): triangle faces
        binary (bool): True = binary STL (recommended for print drafts)

    Returns:
        Path: output file
    """
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    if tris.size < 3:
        output.write_bytes(b"")
        return output
    if binary:
        import struct
        n = int(tris.shape[0])
        with open(output, "wb") as file:
            file.write(b"sbfsem_reconstruction_bin".ljust(80, b"\0"))
            file.write(struct.pack("<I", n))
            chunk = 200000
            for start in range(0, n, chunk):
                end = min(n, start + chunk)
                tri = verts[tris[start:end]]
                a = tri[:, 1] - tri[:, 0]
                b = tri[:, 2] - tri[:, 0]
                nrm = np.cross(a, b)
                nn = np.linalg.norm(nrm, axis=1, keepdims=True)
                nn[nn == 0] = 1.0
                nrm = (nrm / nn).astype(np.float32)
                tri_f = tri.astype(np.float32)
                buf = bytearray()
                for i in range(end - start):
                    buf.extend(struct.pack("<3f", float(nrm[i, 0]), float(nrm[i, 1]), float(nrm[i, 2])))
                    for v in tri_f[i]:
                        buf.extend(struct.pack("<3f", float(v[0]), float(v[1]), float(v[2])))
                    buf.extend(struct.pack("<H", 0))
                file.write(buf)
        return output
    with open(output, "w", encoding="utf-8") as file:
        file.write("solid sbfsem_reconstruction\n")
        for face in tris:
            triangle = verts[face]
            edge1 = triangle[1] - triangle[0]
            edge2 = triangle[2] - triangle[0]
            normal = np.cross(edge1, edge2)
            norm = np.linalg.norm(normal)
            if norm > 0:
                normal = normal / norm
            else:
                normal = np.array([0.0, 0.0, 0.0])
            file.write(
                f"  facet normal {normal[0]:.6f} {normal[1]:.6f} {normal[2]:.6f}\n"
                "    outer loop\n"
            )
            for vertex in triangle:
                file.write(f"      vertex {vertex[0]:.6f} {vertex[1]:.6f} {vertex[2]:.6f}\n")
            file.write("    endloop\n  endfacet\n")
        file.write("endsolid sbfsem_reconstruction\n")
    return output
def write_glb(path, vertices, faces, decimate_ratio=1.0):
    """
    Export a GLB mesh (for fast Web preview); returns None on failure so the front end falls back to PLY.

    Args:
        path (Path | str): output path
        vertices (numpy.ndarray): vertices
        faces (numpy.ndarray): triangle face indices
        decimate_ratio (float): fraction of faces to keep (0-1)

    Returns:
        Path | None: output file
    """
    try:
        import pyvista as pv
    except ImportError:
        logger.warning("GLB export skipped: pyvista is not installed")
        return None
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)
    if tris.size < 3:
        return None
    faces_vtk = np.hstack([np.full((tris.shape[0], 1), 3, dtype=np.int64), tris]).ravel()
    poly = pv.PolyData(verts, faces_vtk)
    ratio = float(decimate_ratio or 1.0)
    face_count = int(getattr(poly, 'n_faces_strict', poly.n_cells))
    if ratio < 0.999 and face_count > 120:
        try:
            reduction = max(0.0, min(0.95, 1.0 - ratio))
            poly = poly.decimate_pro(reduction, progress_bar=False)
        except Exception as exc:
            logger.warning("GLB mesh simplification failed, using the original mesh: %s", exc)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    glb_path = output if output.suffix.lower() == '.glb' else output.with_suffix('.glb')
    try:
        plotter = pv.Plotter(off_screen=True)
        plotter.add_mesh(poly, color='white', show_edges=False, smooth_shading=True)
        plotter.export_gltf(
            str(glb_path),
            inline_data=True,
            save_normals=True,
            rotate_scene=True
        )
        plotter.close()
    except Exception as exc:
        logger.warning("GLB write failed: %s", exc)
        return None
    if not glb_path.exists() or glb_path.stat().st_size < 32:
        logger.warning("GLB export result is empty: %s", glb_path)
        return None
    return glb_path
def _write_reconstruction_statistics(target_dir, manifest, media_prefix, relative_base):
    """
    Write label-level statistics.json and statistics.csv.

    Args:
        target_dir (Path): output directory
        manifest (dict): reconstruction manifest (before writing)
        media_prefix (str): media URL prefix
        relative_base (str): relative path

    Returns:
        dict: statistics file URL mapping
    """
    entries = manifest.get("meshes") or []
    if not entries and manifest.get("labelId") is not None:
        entries = [{
            "labelId": manifest.get("labelId"),
            "labelName": manifest.get("labelName"),
            "sliceCount": manifest.get("sliceCount"),
            "measurements": manifest.get("measurements") or {},
        }]
    labels = []
    for entry in entries:
        measurements = entry.get("measurements") or {}
        labels.append({
            "labelId": entry.get("labelId"),
            "labelName": entry.get("labelName"),
            "sliceCount": entry.get("sliceCount"),
            "volumeUm3": measurements.get("volumeUm3"),
            "surfaceAreaUm2": measurements.get("surfaceAreaUm2"),
            "foregroundVoxels": measurements.get("foregroundVoxels"),
            "vertexCount": measurements.get("vertexCount"),
            "faceCount": measurements.get("faceCount"),
            "extentUm": measurements.get("extentUm"),
            "volumeMethod": measurements.get("volumeMethod") or "voxel",
        })
    calibration = manifest.get("calibration") or {"calibrated": True}
    calibration_text = "calibrated" if calibration.get("calibrated") else "uncalibrated"
    stats = {
        "stackId": manifest.get("stackId"),
        "jobName": manifest.get("jobName"),
        "preview": bool(manifest.get("preview")),
        "spacingUm": manifest.get("spacingUm"),
        "maskVersion": manifest.get("maskVersion"),
        "calibration": calibration,
        "labels": labels,
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
    }
    stats_path = target_dir / "statistics.json"
    with open(stats_path, "w", encoding="utf-8") as file:
        json.dump(stats, file, ensure_ascii=False, indent=2)
    csv_path = target_dir / "statistics.csv"
    headers = [
        "label_id", "label_name", "slice_count",
        "volume_um3", "surface_area_um2", "foreground_voxels",
        "vertex_count", "face_count", "volume_method", "calibration"
    ]
    with open(csv_path, "w", encoding="utf-8") as file:
        file.write(",".join(headers) + "\n")
        for row in labels:
            label_name = str(row.get("labelName") or "").replace('"', '""')
            file.write(",".join([
                str(row.get("labelId") or ""),
                f"\"{label_name}\"",
                str(row.get("sliceCount") or ""),
                str(row.get("volumeUm3") if row.get("volumeUm3") is not None else ""),
                str(row.get("surfaceAreaUm2") if row.get("surfaceAreaUm2") is not None else ""),
                str(row.get("foregroundVoxels") if row.get("foregroundVoxels") is not None else ""),
                str(row.get("vertexCount") if row.get("vertexCount") is not None else ""),
                str(row.get("faceCount") if row.get("faceCount") is not None else ""),
                row["volumeMethod"],
                calibration_text,
            ]) + "\n")

    xlsx_path = target_dir / "statistics.xlsx"
    try:
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "labels"
        sheet.append(headers)
        for row in labels:
            sheet.append([
                row.get("labelId"),
                row.get("labelName"),
                row.get("sliceCount"),
                row.get("volumeUm3"),
                row.get("surfaceAreaUm2"),
                row.get("foregroundVoxels"),
                row.get("vertexCount"),
                row.get("faceCount"),
                row["volumeMethod"],
                calibration_text,
            ])
        workbook.save(xlsx_path)
    except Exception as exc:
        logger.warning("statistics.xlsx export failed: %s", exc)
        xlsx_path = None

    result = {
        "statisticsJson": f"{media_prefix}/{relative_base}/{stats_path.name}",
        "statisticsCsv": f"{media_prefix}/{relative_base}/{csv_path.name}",
    }
    if xlsx_path and xlsx_path.exists():
        result["statisticsXlsx"] = f"{media_prefix}/{relative_base}/{xlsx_path.name}"
    return result
def _attach_preview_glb_file(target_dir, manifest, media_prefix, relative_base):
    """
    Copy the first available GLB to preview.glb so the Web front end loads it first.

    Args:
        target_dir (Path): output directory
        manifest (dict): reconstruction manifest
        media_prefix (str): media URL prefix
        relative_base (str): relative path

    Returns:
        dict: preview GLB URL mapping
    """
    source_path = None
    for entry in manifest.get("meshes") or []:
        files = entry.get("files") or {}
        glb_name = None
        for key in ("meshGlb",):
            url = files.get(key)
            if not url:
                continue
            glb_name = Path(str(url)).name
            candidate = target_dir / glb_name
            if candidate.exists():
                source_path = candidate
                break
        if source_path:
            break
    if not source_path:
        return {}
    preview_path = target_dir / "preview.glb"
    if preview_path.resolve() != source_path.resolve():
        preview_path.write_bytes(source_path.read_bytes())
    result = {
        "previewGlb": f"{media_prefix}/{relative_base}/{preview_path.name}",
    }
    decimated_path = target_dir / "preview_decimated.glb"
    if not decimated_path.exists():
        alt_decimated = None
        for entry in manifest.get("meshes") or []:
            dec_url = (entry.get("files") or {}).get("previewDecimatedGlb")
            if dec_url:
                alt_decimated = target_dir / Path(str(dec_url)).name
                break
        if alt_decimated and alt_decimated.exists():
            decimated_path = alt_decimated
    if decimated_path.exists():
        result["previewDecimatedGlb"] = (
            f"{media_prefix}/{relative_base}/{decimated_path.name}"
        )
    return result
