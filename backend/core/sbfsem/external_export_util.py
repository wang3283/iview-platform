"""
Export package compatible with Fiji/ImageJ, Blender and Imaris.
"""

import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path

import config


def _build_fiji_macro(manifest):
    """
    Generate an ImageJ/Fiji macro script that opens label.tif and the statistics.

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        str: .ijm macro content
    """
    spacing = manifest.get("spacingUm") or {}
    z_um = spacing.get("z", 0.5)
    y_um = spacing.get("y", 0.01125)
    x_um = spacing.get("x", 0.01125)
    job_name = manifest.get("jobName") or "reconstruction"
    return f"""// iView SBF-SEM reconstruction — Fiji/ImageJ macro
// Job: {job_name}
// Run in Fiji: Plugins > Macros > Run...

macroDir = getDirectory("image");
if (macroDir == "") exit("Run this macro from the export package folder.");

labelPath = macroDir + "label.tif";
if (File.exists(labelPath)) {{
  open(labelPath);
  run("Properties...", "channels=1 slices=1 frames=1 pixel_width={x_um} pixel_height={y_um} voxel_depth={z_um} unit=um");
  rename("labels");
}} else {{
  print("label.tif not found in: " + macroDir);
}}

statsPath = macroDir + "statistics.csv";
if (File.exists(statsPath)) {{
  open(statsPath);
}}
print("iView export loaded for {job_name}");
"""


def _build_blender_script(manifest):
    """
    Generate a Blender import script (GLB/PLY).

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        str: Python script content
    """
    job_name = manifest.get("jobName") or "reconstruction"
    files = manifest.get("files") or {}
    mesh_hint = files.get("previewGlb") or files.get("meshGlb") or "mesh.glb"
    mesh_file = Path(str(mesh_hint).split("/")[-1]).name if mesh_hint else "preview.glb"
    return f'''#!/usr/bin/env python3
"""
iView SBF-SEM — Blender import helper
Job: {job_name}

Usage (Blender 3.x+):
  blender --python import_to_blender.py

Or open Blender Scripting tab and run this file from the export folder.
"""
import bpy
from pathlib import Path

HERE = Path(__file__).resolve().parent
MESH_CANDIDATES = [
    HERE / "preview.glb",
    HERE / "{mesh_file}",
    HERE / "mesh.glb",
    HERE / "mesh.ply",
]


def import_mesh(path):
    suffix = path.suffix.lower()
    if suffix == ".glb":
        bpy.ops.import_scene.gltf(filepath=str(path))
    elif suffix == ".ply":
        bpy.ops.import_mesh.ply(filepath=str(path))
    elif suffix == ".stl":
        bpy.ops.import_mesh.stl(filepath=str(path))
    else:
        raise ValueError(f"Unsupported mesh: {{path}}")


def main():
    for candidate in MESH_CANDIDATES:
        if candidate.is_file():
            import_mesh(candidate)
            print(f"Imported {{candidate.name}}")
            return
    raise FileNotFoundError("No GLB/PLY/STL mesh found in export folder")


if __name__ == "__main__":
    main()
'''


def _build_imaris_readme(manifest):
    """
    Generate Imaris import instructions.

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        str: text instructions
    """
    spacing = manifest.get("spacingUm") or {}
    job_name = manifest.get("jobName") or "reconstruction"
    return f"""iView SBF-SEM — Imaris import notes
Job: {job_name}

Recommended workflow:
1. Import label.tif as Surpass Volume (File > Import > Image Sequence / TIFF stack).
2. Set voxel size (um): X={spacing.get('x', '?')}, Y={spacing.get('y', '?')}, Z={spacing.get('z', '?')}.
3. Import mesh (preview.glb / mesh.ply) via File > Import if surface rendering is needed.
4. Use statistics.csv for object measurements in spreadsheets or Imaris Statistics.

Files in this package:
- label.tif — label volume stack
- preview.glb / mesh.ply / mesh.stl — surface meshes
- statistics.csv — per-label metrics
- manifest.json — full iView reconstruction metadata
"""


def _collect_job_export_files(job_dir, manifest):
    """
    Collect the core files of a job directory that go into the external tool package.

    Args:
        job_dir (Path): job directory
        manifest (dict): manifest

    Returns:
        list[tuple]: (source path, arcname)
    """
    entries = []
    seen = set()

    def add_file(path, arcname=None):
        file_path = Path(path)
        if not file_path.is_file():
            return
        name = arcname or file_path.name
        if name in seen:
            return
        seen.add(name)
        entries.append((file_path, name))

    add_file(job_dir / "manifest.json")
    add_file(job_dir / "statistics.csv")
    add_file(job_dir / "statistics.json")
    add_file(job_dir / "label.tif")
    add_file(job_dir / "label_export_meta.json")
    add_file(job_dir / "open_in_napari.py")

    for pattern in ("preview.glb", "preview_decimated.glb", "mesh.glb", "mesh.ply", "mesh.stl"):
        add_file(job_dir / pattern)

    meshes = manifest.get("meshes") or []
    for mesh_item in meshes:
        mesh_files = mesh_item.get("files") or {}
        for key in ("meshGlb", "meshPly", "meshStl"):
            url = mesh_files.get(key)
            if not url:
                continue
            add_file(job_dir / Path(str(url).split("/")[-1]))

    labels_zarr = job_dir / "labels.ome.zarr"
    if labels_zarr.is_dir():
        for file_path in labels_zarr.rglob("*"):
            if file_path.is_file():
                rel = file_path.relative_to(job_dir).as_posix()
                if rel not in seen:
                    seen.add(rel)
                    entries.append((file_path, rel))

    return entries


def export_external_tools_package(stack_id, job_name):
    """
    Pack a Fiji/ImageJ, Blender and Imaris compatible export ZIP.

    Args:
        stack_id (str): stack ID
        job_name (str): job directory name

    Returns:
        tuple: (absolute zip path, download file name)
    """
    from core.sbfsem import paths as sbfsem_paths
    from core.sbfsem.label_volume_export_util import export_reconstruction_job_label_volumes
    from core.sbfsem.napari_export_util import attach_napari_export_files
    from core.sbfsem.volume_reconstruction_util import get_reconstruction_job_manifest

    name = str(job_name or "").strip()
    if not name:
        raise ValueError("Please specify a reconstruction job name")

    manifest = get_reconstruction_job_manifest(stack_id, name)
    job_dir = Path(sbfsem_paths.reconstruction_dir(stack_id)) / name
    if not job_dir.is_dir():
        raise ValueError("Reconstruction job directory not found")

    if not (job_dir / "label.tif").is_file():
        try:
            manifest = export_reconstruction_job_label_volumes(stack_id, name)
        except Exception:
            pass

    media_prefix = str(config.MEDIA_PREFIX).rstrip("/")
    relative_base = f"{sbfsem_paths.reconstruction_rel_dir(stack_id)}/{name}"
    try:
        attach_napari_export_files(job_dir, manifest, media_prefix, relative_base)
    except Exception:
        pass

    manifest = get_reconstruction_job_manifest(stack_id, name)
    scripts_dir = job_dir / "_external_scripts"
    scripts_dir.mkdir(parents=True, exist_ok=True)
    fiji_path = scripts_dir / "open_in_fiji.ijm"
    blender_path = scripts_dir / "import_to_blender.py"
    imaris_path = scripts_dir / "imaris_import.txt"
    fiji_path.write_text(_build_fiji_macro(manifest), encoding="utf-8")
    blender_path.write_text(_build_blender_script(manifest), encoding="utf-8")
    imaris_path.write_text(_build_imaris_readme(manifest), encoding="utf-8")

    exports_dir = job_dir.parent / "_exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"external_{name}_{timestamp}.zip"
    zip_path = exports_dir / zip_filename

    packed = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path, arcname in _collect_job_export_files(job_dir, manifest):
            zf.write(file_path, arcname)
            packed += 1
        for script_file in (fiji_path, blender_path, imaris_path):
            zf.write(script_file, script_file.name)
            packed += 1

    shutil.rmtree(scripts_dir, ignore_errors=True)

    if packed <= 0:
        if zip_path.exists():
            zip_path.unlink()
        raise ValueError("No external tool files to pack")

    return str(zip_path), zip_filename
