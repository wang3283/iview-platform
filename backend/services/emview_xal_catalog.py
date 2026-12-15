"""Catalog of XAL whole-image detection models currently in use (written to model_version for selection in module 3)."""
from __future__ import annotations

import os
from typing import Any, Dict, List

import config

def emview_xal_model_entries() -> List[Dict[str, Any]]:
    """Return the XAL whole-image detection models that should appear in ModelHub"""
    return [
        {
            "model_id": "organelle7_instance__v1",
            "model_name": "Organelle instance segmentation",
            "version": "v1",
            "model_type": "yolo26_seg",
            "target_code": (
                "chloroplast,mitochondria,nucleus,starch_granule,"
                "thylakoid,endoplasmic_reticulum,plastoglobule"
            ),
            "microscope_code": "TEM",
            "sample_type_code": "PLANT,CELL",
            "file_path": os.path.join(config.XAL_WEIGHTS_DIR, "organelle7_yolo26m_1280.pt"),
            "xal_server_model_id": "organelle7_instance",
            "description": (
                "YOLO26m organelle instance segmentation (7 classes); inference via XAL-Server organelle7_instance"
            ),
        },
        {
            "model_id": "cell_wall_semantic__v1",
            "model_name": "Cell wall semantic segmentation",
            "version": "v1",
            "model_type": "yolo26_seg",
            "target_code": "cell_wall",
            "microscope_code": "TEM",
            "sample_type_code": "PLANT,CELL",
            "file_path": os.path.join(config.XAL_WEIGHTS_DIR, "cell_wall_yolo26m_1280.pt"),
            "xal_server_model_id": "cell_wall_semantic",
            "description": (
                "YOLO26m cell wall semantic segmentation; inference via XAL-Server cell_wall_semantic"
            ),
        },
    ]


def ensure_emview_xal_model_versions(db) -> Dict[str, int]:
    """Sync XAL whole-image models to model_version and retire deprecated ones; return change counts"""
    from models.mysql.analysis import ModelVersion

    added = 0
    updated = 0
    unpublished = 0

    for entry in emview_xal_model_entries():
        mid = entry["model_id"]
        row = db.query(ModelVersion).filter(ModelVersion.model_id == mid).first()
        if not row:
            db.add(ModelVersion(
                model_id=mid,
                model_name=entry["model_name"],
                version=entry["version"],
                model_type=entry["model_type"],
                target_code=entry.get("target_code"),
                microscope_code=entry.get("microscope_code"),
                sample_type_code=entry.get("sample_type_code"),
                file_path=entry.get("file_path"),
                xal_server_model_id=entry.get("xal_server_model_id"),
                published=True,
                visibility="public",
                description=entry.get("description"),
                created_by="system",
            ))
            added += 1
            continue
        dirty = False
        for key in (
            "model_name", "version", "model_type", "target_code",
            "microscope_code", "sample_type_code", "file_path",
            "xal_server_model_id", "description",
        ):
            val = entry.get(key)
            if val is not None and getattr(row, key, None) != val:
                setattr(row, key, val)
                dirty = True
        if not row.published:
            row.published = True
            dirty = True
        if (row.visibility or "") != "public":
            row.visibility = "public"
            dirty = True
        if dirty:
            updated += 1

    if added or updated or unpublished:
        db.commit()
    return {
        "added": added,
        "updated": updated,
        "unpublished": unpublished,
    }
