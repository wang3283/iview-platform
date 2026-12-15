"""
SBFSEM mask version snapshots and reconstruction traceability utilities.
Handles mask version directories, fingerprints, snapshot creation and read-only resolution; does not touch the live masks/ editing path.
"""

import hashlib
import json
import secrets
import shutil
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from core.sbfsem import segmentation_util as seg_util
from core.sbfsem.segmentation_util import (
    _current_stack,
    _list_masked_slices_from_disk,
    _sync_segmentation_meta_from_disk,
    get_segmentation_dir,
    load_segmentation_meta,
    save_segmentation_meta,
)

_VERSION_MANIFEST_CTX = threading.local()
RECONSTRUCTION_VERSION_POLICY = "bind_to_mask_snapshot"

_CANDIDATE_VERSION_SCHEMA = {
    "versionId": "",
    "kind": "candidate",
    "name": "",
    "note": "",
    "createdAt": "",
    "parentMaskVersionId": "",
    "labelIds": [],
}


# Calibration fields written into meta at stack level (sbfsem_stack_service.sync_stack_calibration_to_segmentation_meta)
CALIBRATION_META_KEYS = ("pixelUm", "sliceZUm", "calibrated", "stackCalibration")


def _versions_root():
    """
    Get the mask version root directory segmentation/versions/ of the current stack.

    Args:
        None

    Returns:
        Path: version root directory
    """
    path = get_segmentation_dir() / "versions"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _version_dir(version_id):
    """
    Get the directory path of the given version ID.

    Args:
        version_id (str): version ID, e.g. MV-20260702-143000-a1b2

    Returns:
        Path: version directory
    """
    safe_id = str(version_id or "").strip()
    if not safe_id.startswith("MV-"):
        raise ValueError("Invalid mask version ID")
    return _versions_root() / safe_id


def _generate_version_id():
    """
    Generate a new mask version ID.

    Args:
        None

    Returns:
        str: MV-YYYYMMDD-HHMMSS-xxxx
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = secrets.token_hex(2)
    return f"MV-{stamp}-{suffix}"


def _generate_candidate_version_id():
    """
    Generate a new candidate structure version ID.

    Args:
        None

    Returns:
        str: CV-YYYYMMDD-HHMMSS-xxxx
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    suffix = secrets.token_hex(2)
    return f"CV-{stamp}-{suffix}"


def _candidate_version_dir(version_id):
    """
    Get the directory path of the given candidate version ID.

    Args:
        version_id (str): version ID, e.g. CV-20260703-143000-a1b2

    Returns:
        Path: version directory
    """
    safe_id = str(version_id or "").strip()
    if not safe_id.startswith("CV-"):
        raise ValueError("Invalid candidate version ID")
    return _versions_root() / safe_id


def _read_candidate_version_json(version_id):
    """
    Read version.json from the candidate version directory.

    Args:
        version_id (str): version ID

    Returns:
        dict: version description
    """
    version_path = _candidate_version_dir(version_id) / "version.json"
    if not version_path.exists():
        raise ValueError("Candidate version does not exist")
    with open(version_path, "r", encoding="utf-8") as file:
        return json.load(file)


def _catalog_entry_from_candidate(version_doc):
    """
    Convert a candidate version.json into a catalog summary item.

    Args:
        version_doc (dict): content of version.json

    Returns:
        dict: catalog item
    """
    return {
        "versionId": version_doc.get("versionId"),
        "kind": "candidate",
        "name": version_doc.get("name") or "",
        "note": version_doc.get("note") or "",
        "createdAt": version_doc.get("createdAt"),
        "parentMaskVersionId": version_doc.get("parentMaskVersionId"),
        "preset": version_doc.get("preset"),
        "sliceCount": version_doc.get("sliceCount"),
        "componentCount": version_doc.get("componentCount"),
        "keptComponentCount": version_doc.get("keptComponentCount"),
        "writeBackMaskVersionId": version_doc.get("writeBackMaskVersionId"),
    }


def list_candidate_versions():
    """
    List all candidate structure versions of the current stack.

    Args:
        None

    Returns:
        dict: stackId and versions list
    """
    meta = load_segmentation_meta()
    meta = ensure_version_meta_fields(meta)
    catalog = list(meta.get("candidateVersionCatalog") or [])
    versions = []
    seen = set()
    for entry in catalog:
        version_id = str(entry.get("versionId") or "").strip()
        if not version_id or version_id in seen:
            continue
        seen.add(version_id)
        versions.append(entry)

    versions_root = _versions_root()
    for child in sorted(versions_root.iterdir()):
        if not child.is_dir() or not child.name.startswith("CV-"):
            continue
        if child.name in seen:
            continue
        version_path = child / "version.json"
        if not version_path.exists():
            continue
        with open(version_path, "r", encoding="utf-8") as file:
            version_doc = json.load(file)
        versions.append(_catalog_entry_from_candidate(version_doc))
        seen.add(child.name)

    versions.sort(key=lambda item: str(item.get("createdAt") or ""), reverse=True)
    return {
        "stackId": _current_stack(),
        "versions": versions,
        "candidateVersionSchema": _CANDIDATE_VERSION_SCHEMA,
    }


def get_candidate_version(version_id):
    """
    Read the details of a single candidate version (including a components summary).

    Args:
        version_id (str): version ID

    Returns:
        dict: version details
    """
    version_doc = _read_candidate_version_json(version_id)
    version_dir = _candidate_version_dir(version_id)
    meta_path = version_dir / "meta.json"
    trace_meta = None
    if meta_path.exists():
        with open(meta_path, "r", encoding="utf-8") as file:
            trace_meta = json.load(file)
    components = []
    components_path = version_dir / "components.json"
    if components_path.exists():
        with open(components_path, "r", encoding="utf-8") as file:
            components_doc = json.load(file)
        components = components_doc.get("components") or []
    return {
        "version": version_doc,
        "traceMeta": trace_meta,
        "components": components,
        "componentCount": len(components),
        "keptComponentCount": sum(
            1 for item in components
            if not item.get("removed") and item.get("keep", True) is not False
        ),
        "files": {
            "versionJson": str(version_dir / "version.json"),
            "componentsJson": str(components_path) if components_path.exists() else None,
            "statisticsCsv": str(version_dir / "statistics.csv"),
            "labelVolumeNpz": str(version_dir / "label_volume.npz"),
        },
    }


def create_candidate_version(version_id, version_doc, version_dir=None):
    """
    Register a CV directory already written to disk in the live meta candidateVersionCatalog (does not overwrite masks/).

    Args:
        version_id (str): version ID
        version_doc (dict): content of version.json
        version_dir (Path | None): version directory

    Returns:
        dict: catalog summary item
    """
    _ = version_dir or _candidate_version_dir(version_id)
    meta = load_segmentation_meta()
    meta = ensure_version_meta_fields(meta)
    catalog_entry = _catalog_entry_from_candidate(version_doc)
    catalog = list(meta.get("candidateVersionCatalog") or [])
    catalog = [item for item in catalog if item.get("versionId") != version_id]
    catalog.append(catalog_entry)
    meta["candidateVersionCatalog"] = catalog
    save_segmentation_meta(meta)
    return catalog_entry


def resolve_candidate_label_volume(version_id):
    """
    Resolve the candidate label volume NPZ path and metadata (for preview/3D).

    Args:
        version_id (str): candidate version ID

    Returns:
        dict: npzPath, versionId, spacing, indices
    """
    version_doc = _read_candidate_version_json(version_id)
    version_dir = _candidate_version_dir(version_id)
    npz_path = version_dir / "label_volume.npz"
    if not npz_path.exists():
        raise ValueError("Candidate label volume does not exist")
    spacing = version_doc.get("spacingUm") or {}
    return {
        "versionId": version_id,
        "npzPath": str(npz_path),
        "readOnly": True,
        "spacingUm": spacing,
        "sliceIndices": version_doc.get("sliceIndices") or [],
        "componentCount": version_doc.get("componentCount"),
        "keptComponentCount": version_doc.get("keptComponentCount"),
    }


def _fingerprint_auto_version_id(fingerprint):
    """
    Generate a traceable automatic version identifier from the live mask fingerprint.

    Args:
        fingerprint (str): mask fingerprint

    Returns:
        str: FP-{fingerprint}
    """
    return f"FP-{fingerprint}"


def ensure_version_meta_fields(meta):
    """
    Ensure the segmentation meta contains the mask/candidate version directory fields (does not overwrite an existing catalog).

    Args:
        meta (dict): segmentation metadata

    Returns:
        dict: metadata with the fields filled in
    """
    meta.setdefault("activeMaskVersionId", None)
    meta.setdefault("maskVersionCatalog", [])
    meta.setdefault("candidateVersionCatalog", [])
    meta.setdefault("reconstructionVersionPolicy", RECONSTRUCTION_VERSION_POLICY)
    return meta


def compute_mask_fingerprint(meta=None, masks_dir=None):
    """
    Compute the fingerprint from maskedSlices and the mtime/size of each mask file.

    Args:
        meta (dict | None): segmentation metadata
        masks_dir (Path | None): mask directory, defaults to live masks/

    Returns:
        str: 16-digit hexadecimal fingerprint
    """
    data = meta or load_segmentation_meta()
    target_dir = Path(masks_dir) if masks_dir else (get_segmentation_dir() / "masks")
    parts = []
    for slice_index in sorted(int(item) for item in (data.get("maskedSlices") or [])):
        mask_path = target_dir / f"slice_{slice_index:05d}.png"
        if not mask_path.exists():
            continue
        stat = mask_path.stat()
        parts.append(f"{slice_index}:{stat.st_mtime_ns}:{stat.st_size}")
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
    return digest[:16]


def _label_ids_from_meta(meta):
    """
    Extract the label ID list from meta.

    Args:
        meta (dict): segmentation metadata

    Returns:
        list[int]: label IDs
    """
    labels = meta.get("labels") or []
    return sorted({int(item["id"]) for item in labels if item.get("id") is not None})


def _read_version_json(version_id):
    """
    Read version.json from the version directory.

    Args:
        version_id (str): version ID

    Returns:
        dict: version description
    """
    version_path = _version_dir(version_id) / "version.json"
    if not version_path.exists():
        raise ValueError("Mask version does not exist")
    with open(version_path, "r", encoding="utf-8") as file:
        return json.load(file)


def _catalog_entry_from_version(version_doc):
    """
    Convert version.json into a catalog summary item.

    Args:
        version_doc (dict): content of version.json

    Returns:
        dict: catalog item
    """
    return {
        "versionId": version_doc.get("versionId"),
        "kind": version_doc.get("kind") or "manual",
        "name": version_doc.get("name") or "",
        "note": version_doc.get("note") or "",
        "createdAt": version_doc.get("createdAt"),
        "maskedSlices": version_doc.get("maskedSlices") or [],
        "labelIds": version_doc.get("labelIds") or [],
        "parentVersionId": version_doc.get("parentVersionId"),
        "fingerprint": version_doc.get("fingerprint"),
    }


def list_mask_versions():
    """
    List all mask versions of the current stack and the live fingerprint.

    Args:
        None

    Returns:
        dict: activeVersionId, fingerprint, versions, etc.
    """
    meta = load_segmentation_meta()
    if _sync_segmentation_meta_from_disk(meta):
        meta = save_segmentation_meta(ensure_version_meta_fields(meta))
    else:
        meta = ensure_version_meta_fields(meta)

    fingerprint = compute_mask_fingerprint(meta)
    catalog = list(meta.get("maskVersionCatalog") or [])
    versions = []
    seen = set()
    for entry in catalog:
        version_id = str(entry.get("versionId") or "").strip()
        if not version_id or version_id in seen:
            continue
        seen.add(version_id)
        versions.append(entry)

    versions_root = _versions_root()
    for child in sorted(versions_root.iterdir()):
        if not child.is_dir() or not child.name.startswith("MV-"):
            continue
        if child.name in seen:
            continue
        version_path = child / "version.json"
        if not version_path.exists():
            continue
        with open(version_path, "r", encoding="utf-8") as file:
            version_doc = json.load(file)
        versions.append(_catalog_entry_from_version(version_doc))
        seen.add(child.name)

    versions.sort(key=lambda item: str(item.get("createdAt") or ""), reverse=True)
    return {
        "stackId": _current_stack(),
        "activeMaskVersionId": meta.get("activeMaskVersionId"),
        "fingerprint": fingerprint,
        "liveFingerprint": fingerprint,
        "maskedSliceCount": len(meta.get("maskedSlices") or []),
        "reconstructionVersionPolicy": meta.get(
            "reconstructionVersionPolicy", RECONSTRUCTION_VERSION_POLICY
        ),
        "candidateVersionCatalog": meta.get("candidateVersionCatalog") or [],
        "candidateVersionSchema": _CANDIDATE_VERSION_SCHEMA,
        "versions": versions,
    }


def get_mask_version(version_id):
    """
    Read the details of a single mask version.

    Args:
        version_id (str): version ID

    Returns:
        dict: version details
    """
    version_doc = _read_version_json(version_id)
    version_dir = _version_dir(version_id)
    meta_path = version_dir / "meta.json"
    snapshot_meta = None
    if meta_path.exists():
        with open(meta_path, "r", encoding="utf-8") as file:
            snapshot_meta = json.load(file)
    masks_dir = version_dir / "masks"
    mask_files = sorted(path.name for path in masks_dir.glob("slice_*.png")) if masks_dir.exists() else []
    return {
        "version": version_doc,
        "snapshotMeta": snapshot_meta,
        "maskFileCount": len(mask_files),
        "maskFiles": mask_files[:50],
    }


def create_mask_version_snapshot(name, note="", kind="manual", parent_version_id=None, activate=True):
    """
    Copy the current live masks and meta into an immutable snapshot and update the catalog.

    Args:
        name (str): version name
        note (str): note
        kind (str): manual / auto_backup / auto_recon, etc.
        parent_version_id (str | None): parent version ID
        activate (bool): whether to set it as the active version (automatic snapshots do not change the active version)

    Returns:
        dict: summary of the new version
    """
    meta = load_segmentation_meta()
    if _sync_segmentation_meta_from_disk(meta):
        meta = save_segmentation_meta(meta)
    meta = ensure_version_meta_fields(meta)

    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Please enter a version name")

    version_id = _generate_version_id()
    version_dir = _version_dir(version_id)
    version_dir.mkdir(parents=True, exist_ok=True)
    masks_dst = version_dir / "masks"
    masks_dst.mkdir(parents=True, exist_ok=True)

    masks_src = get_segmentation_dir() / "masks"
    for mask_path in sorted(masks_src.glob("slice_*.png")):
        shutil.copy2(mask_path, masks_dst / mask_path.name)

    meta_path = get_segmentation_dir() / "meta.json"
    if meta_path.exists():
        shutil.copy2(meta_path, version_dir / "meta.json")

    fingerprint = compute_mask_fingerprint(meta, masks_dir=masks_dst)
    masked_slices = _list_masked_slices_from_disk()
    if masks_dst.exists():
        masked_slices = []
        for mask_path in sorted(masks_dst.glob("slice_*.png")):
            try:
                masked_slices.append(int(mask_path.stem.split("_")[1]))
            except (ValueError, IndexError):
                continue
        masked_slices = sorted(masked_slices)

    version_doc = {
        "versionId": version_id,
        "kind": str(kind or "manual"),
        "name": clean_name,
        "note": str(note or "").strip(),
        "createdAt": datetime.now().isoformat(timespec="seconds"),
        "maskedSlices": masked_slices,
        "labelIds": _label_ids_from_meta(meta),
        "parentVersionId": parent_version_id,
        "fingerprint": fingerprint,
        "stackId": _current_stack(),
    }
    with open(version_dir / "version.json", "w", encoding="utf-8") as file:
        json.dump(version_doc, file, ensure_ascii=False, indent=2)

    catalog_entry = _catalog_entry_from_version(version_doc)
    catalog = list(meta.get("maskVersionCatalog") or [])
    catalog = [item for item in catalog if item.get("versionId") != version_id]
    catalog.append(catalog_entry)
    meta["maskVersionCatalog"] = catalog
    if activate:
        meta["activeMaskVersionId"] = version_id
    save_segmentation_meta(meta)

    return {
        "version": catalog_entry,
        "activeMaskVersionId": meta.get("activeMaskVersionId"),
        "fingerprint": fingerprint,
    }


def ensure_reconstruction_snapshot():
    """
    Pin the live masks before formal reconstruction: reuse an existing snapshot with the same fingerprint, otherwise create a new auto_recon snapshot (the active version is unchanged).

    Returns:
        dict: versionId, fingerprint, reused (bool)
    """
    meta = load_segmentation_meta()
    if _sync_segmentation_meta_from_disk(meta):
        meta = save_segmentation_meta(meta)
    meta = ensure_version_meta_fields(meta)
    fingerprint = compute_mask_fingerprint(meta)
    for entry in reversed(meta.get("maskVersionCatalog") or []):
        version_id = entry.get("versionId")
        if entry.get("fingerprint") == fingerprint and version_id and (_version_dir(version_id) / "masks").exists():
            return {"versionId": version_id, "fingerprint": fingerprint, "reused": True}
    created = create_mask_version_snapshot(
        f"Auto snapshot before reconstruction {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        note="Saved automatically before formal 3D reconstruction, for result traceability",
        kind="auto_recon",
        parent_version_id=meta.get("activeMaskVersionId"),
        activate=False,
    )
    return {
        "versionId": created["version"]["versionId"],
        "fingerprint": created["fingerprint"],
        "reused": False,
    }


def current_read_fingerprint():
    """Mask fingerprint of the current mask_version_read_context (None when not inside the context)"""
    info = getattr(_VERSION_MANIFEST_CTX, "info", None) or {}
    return info.get("fingerprint")


def activate_mask_version(version_id):
    """
    Restore the given snapshot as the live masks; a backup snapshot is created automatically before restoring.

    Args:
        version_id (str): ID of the version to activate

    Returns:
        dict: activation result
    """
    version_doc = _read_version_json(version_id)
    version_dir = _version_dir(version_id)
    masks_src = version_dir / "masks"
    if not masks_src.exists():
        raise ValueError("Version snapshot is missing the masks directory")

    backup = create_mask_version_snapshot(
        name=f"Auto backup before restore {version_id}",
        note="Live masks backed up automatically before activate",
        kind="auto_backup",
        parent_version_id=version_id,
    )

    live_masks = get_segmentation_dir() / "masks"
    live_masks.mkdir(parents=True, exist_ok=True)
    for existing in live_masks.glob("slice_*.png"):
        existing.unlink()
    for mask_path in sorted(masks_src.glob("slice_*.png")):
        shutil.copy2(mask_path, live_masks / mask_path.name)

    snapshot_meta_path = version_dir / "meta.json"
    live_meta = load_segmentation_meta()
    catalog = live_meta.get("maskVersionCatalog") or []
    candidate_catalog = live_meta.get("candidateVersionCatalog") or []
    policy = live_meta.get("reconstructionVersionPolicy", RECONSTRUCTION_VERSION_POLICY)

    if snapshot_meta_path.exists():
        with open(snapshot_meta_path, "r", encoding="utf-8") as file:
            restored = json.load(file)
        for key in (
            "maskedSlices", "maskWidth", "maskHeight", "labels",
            "activeLabelId", "nextLabelId", "labelValue",
            "maskCoordinateSpace", "sam3Roi", "reconstructionRoi",
        ):
            if key in restored:
                live_meta[key] = restored[key]
    else:
        live_meta["maskedSlices"] = version_doc.get("maskedSlices") or []

    live_meta["maskVersionCatalog"] = catalog
    live_meta["candidateVersionCatalog"] = candidate_catalog
    live_meta["reconstructionVersionPolicy"] = policy
    live_meta["activeMaskVersionId"] = version_id
    save_segmentation_meta(live_meta)

    return {
        "activatedVersionId": version_id,
        "backupVersionId": backup.get("activeMaskVersionId"),
        "fingerprint": compute_mask_fingerprint(live_meta),
    }


def resolve_mask_version_for_read(version_id=None):
    """
    Resolve the mask directory and meta used for reconstruction reads; None means live masks/.

    Args:
        version_id (str | None): snapshot ID; if omitted, read live

    Returns:
        dict: masksDir, meta, versionId, fingerprint, readOnly
    """
    if version_id:
        version_doc = _read_version_json(version_id)
        version_dir = _version_dir(version_id)
        masks_dir = version_dir / "masks"
        meta_path = version_dir / "meta.json"
        if meta_path.exists():
            with open(meta_path, "r", encoding="utf-8") as file:
                snapshot_meta = json.load(file)
        else:
            snapshot_meta = load_segmentation_meta()
            snapshot_meta["maskedSlices"] = version_doc.get("maskedSlices") or []
        fingerprint = version_doc.get("fingerprint") or compute_mask_fingerprint(
            snapshot_meta, masks_dir=masks_dir
        )
        # A snapshot only pins mask content; voxel size and calibration status always come from the stack's current calibration (a reused old snapshot no longer keeps the default size after calibration)
        live_meta = load_segmentation_meta() or {}
        for key in CALIBRATION_META_KEYS:
            if key in live_meta:
                snapshot_meta[key] = live_meta[key]
            else:
                snapshot_meta.pop(key, None)
        return {
            "masksDir": str(masks_dir),
            "meta": snapshot_meta,
            "versionId": version_id,
            "fingerprint": fingerprint,
            "readOnly": True,
        }

    meta = load_segmentation_meta()
    if _sync_segmentation_meta_from_disk(meta):
        meta = save_segmentation_meta(meta)
    meta = ensure_version_meta_fields(meta)
    masks_dir = get_segmentation_dir() / "masks"
    fingerprint = compute_mask_fingerprint(meta, masks_dir=masks_dir)
    active_id = meta.get("activeMaskVersionId")
    resolved_id = active_id or _fingerprint_auto_version_id(fingerprint)
    return {
        "masksDir": str(masks_dir),
        "meta": meta,
        "versionId": resolved_id,
        "fingerprint": fingerprint,
        "readOnly": False,
    }


@contextmanager
def mask_version_read_context(version_id=None, auto_snapshot=None):
    """
    Temporarily switch the mask read directory and meta override during reconstruction/analysis.

    Args:
        version_id (str | None): snapshot ID; None means live
        auto_snapshot (dict | None): result of ensure_reconstruction_snapshot, written to the manifest for traceability

    Returns:
        contextmanager: resolved version information
    """
    resolved = resolve_mask_version_for_read(version_id)
    if auto_snapshot:
        resolved["autoSnapshot"] = auto_snapshot
    seg_util.set_mask_read_masks_dir(resolved["masksDir"])
    seg_util.set_mask_read_meta(resolved["meta"])
    _VERSION_MANIFEST_CTX.info = resolved
    try:
        yield resolved
    finally:
        seg_util.clear_mask_read_masks_dir()
        seg_util.clear_mask_read_meta()
        _VERSION_MANIFEST_CTX.info = None


def attach_mask_version_to_manifest(manifest):
    """
    Write the current mask version traceability fields into the reconstruction manifest.

    Args:
        manifest (dict): reconstruction manifest

    Returns:
        dict: updated manifest
    """
    info = getattr(_VERSION_MANIFEST_CTX, "info", None) or {}
    version_id = info.get("versionId")
    fingerprint = info.get("fingerprint")
    if version_id:
        manifest["maskVersionId"] = version_id
        manifest["maskVersion"] = version_id
    if fingerprint:
        manifest["maskFingerprint"] = fingerprint
    manifest["maskSnapshot"] = {
        "versionId": version_id if info.get("readOnly") else None,
        "auto": bool(info.get("autoSnapshot")),
        "reused": bool((info.get("autoSnapshot") or {}).get("reused")),
        "note": "" if info.get("readOnly") else "Reads live masks, no snapshot pinned (preview)",
    }
    return manifest


def attach_mask_version_to_analysis(result):
    """
    Write the mask version traceability fields into the connected component analysis result.

    Args:
        result (dict): analysis result

    Returns:
        dict: updated result
    """
    info = getattr(_VERSION_MANIFEST_CTX, "info", None) or {}
    if info.get("versionId"):
        result["maskVersionId"] = info["versionId"]
        result["maskVersion"] = info["versionId"]
    if info.get("fingerprint"):
        result["maskFingerprint"] = info["fingerprint"]
    return result
