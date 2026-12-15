from typing import Any, Dict, List

from sqlalchemy.orm import Session

from models.mysql.dict_data import DictMicroscope, DictSampleType, DictTargetType


def export_all_dicts(db: Session) -> Dict[str, Any]:
    """Export all dictionaries as a JSON structure"""
    micro = db.query(DictMicroscope).order_by(DictMicroscope.sort_order.asc()).all()
    sample = db.query(DictSampleType).order_by(DictSampleType.sort_order.asc()).all()
    target = db.query(DictTargetType).order_by(DictTargetType.sort_order.asc()).all()
    return {
        "microscope": [
            {
                "code": r.code, "name_zh": r.name_zh, "name_en": r.name_en,
                "description": r.description, "sort_order": r.sort_order,
                "is_active": r.is_active,
            }
            for r in micro
        ],
        "sample_type": [
            {
                "code": r.code, "name_zh": r.name_zh, "name_en": r.name_en,
                "parent_code": r.parent_code, "sort_order": r.sort_order,
                "is_active": r.is_active,
            }
            for r in sample
        ],
        "target_type": [
            {
                "code": r.code, "name_zh": r.name_zh, "name_en": r.name_en,
                "color": r.color, "annotation_types": r.annotation_types,
                "metric_config": r.metric_config,
                "microscope_codes": r.microscope_codes,
                "sample_type_codes": r.sample_type_codes,
                "description": r.description, "sort_order": r.sort_order,
                "is_active": r.is_active,
            }
            for r in target
        ],
    }


def import_dicts(db: Session, payload: Dict[str, Any], merge: bool = True) -> Dict[str, Any]:
    """Import dictionaries (upsert when merge=True; otherwise skip existing codes)"""
    stats = {"microscope": 0, "sample_type": 0, "target_type": 0}

    for row in payload.get("microscope") or []:
        code = row.get("code")
        if not code:
            continue
        exists = db.query(DictMicroscope).filter(DictMicroscope.code == code).first()
        if exists and not merge:
            continue
        if not exists:
            db.add(DictMicroscope(code=code))
            stats["microscope"] += 1
            exists = db.query(DictMicroscope).filter(DictMicroscope.code == code).first()
        for k in ("name_zh", "name_en", "description", "sort_order", "is_active"):
            if k in row and row[k] is not None:
                setattr(exists, k, row[k])

    for row in payload.get("sample_type") or []:
        code = row.get("code")
        if not code:
            continue
        exists = db.query(DictSampleType).filter(DictSampleType.code == code).first()
        if exists and not merge:
            continue
        if not exists:
            db.add(DictSampleType(code=code))
            stats["sample_type"] += 1
            exists = db.query(DictSampleType).filter(DictSampleType.code == code).first()
        for k in ("name_zh", "name_en", "parent_code", "sort_order", "is_active"):
            if k in row and row[k] is not None:
                setattr(exists, k, row[k])

    for row in payload.get("target_type") or []:
        code = row.get("code")
        if not code:
            continue
        exists = db.query(DictTargetType).filter(DictTargetType.code == code).first()
        if exists and not merge:
            continue
        if not exists:
            db.add(DictTargetType(code=code))
            stats["target_type"] += 1
            exists = db.query(DictTargetType).filter(DictTargetType.code == code).first()
        for k in ("name_zh", "name_en", "color", "annotation_types", "metric_config",
                  "microscope_codes", "sample_type_codes", "description",
                  "sort_order", "is_active"):
            if k in row and row[k] is not None:
                setattr(exists, k, row[k])

    db.commit()
    return {"imported": stats}
