import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from models.mysql.dict_data import DictOrgan, DictSampleType, DictTargetType, DictUserProposal
from utils.class_name_util import merge_target_code_lists, sanitize_class_code
from utils.errors import BizError, ERR_PARAM_INVALID
from utils.log_util import get_logger

# Front-end "Other" sentinel value; cannot be registered as an organ type
ORGAN_OTHER_SENTINEL = "__OTHER__"
ORGAN_OTHER_LABELS = {"other", "Other", "OTHER"}


logger = get_logger("dict_proposal_service")


def _user_id(user: Any) -> Optional[str]:
    if isinstance(user, dict):
        return user.get("user_id")
    return None


def _normalize_code(raw: str) -> str:
    code = sanitize_class_code(raw) or (raw or "").strip().upper().replace(" ", "_")
    if not code:
        raise BizError(ERR_PARAM_INVALID, "Code must not be empty", http_status=400)
    if len(code) > 60:
        raise BizError(ERR_PARAM_INVALID, "Code is too long", http_status=400)
    return code


def _row_to_option(row: DictUserProposal) -> Dict[str, Any]:
    return {
        "code": row.code,
        "name_zh": row.name_zh,
        "name_en": row.name_en,
        "scope": "user",
        "status": row.status,
        "owner_user_id": row.owner_user_id,
        "proposal_id": row.proposal_id,
    }


def _global_sample_rows(db: Session) -> List[Dict[str, Any]]:
    rows = db.query(DictSampleType).filter(
        DictSampleType.is_active.is_(True)).order_by(
        DictSampleType.sort_order.asc(), DictSampleType.id.asc()).all()
    return [{
        "code": r.code,
        "name_zh": r.name_zh,
        "name_en": r.name_en,
        "parent_code": r.parent_code,
        "scope": "global",
        "status": "approved",
    } for r in rows]


def _global_target_rows(db: Session,
                        microscope_code: Optional[str] = None,
                        sample_type_code: Optional[str] = None) -> List[Dict[str, Any]]:
    rows = db.query(DictTargetType).filter(
        DictTargetType.is_active.is_(True)).order_by(
        DictTargetType.sort_order.asc(), DictTargetType.id.asc()).all()

    def applicable(r: DictTargetType) -> bool:
        if microscope_code and r.microscope_codes:
            if microscope_code not in [c.strip() for c in r.microscope_codes.split(",")]:
                return False
        if sample_type_code and r.sample_type_codes:
            if sample_type_code not in [c.strip() for c in r.sample_type_codes.split(",")]:
                return False
        return True

    return [{
        "code": r.code,
        "name_zh": r.name_zh,
        "name_en": r.name_en,
        "color": r.color,
        "annotation_types": r.annotation_types,
        "microscope_codes": r.microscope_codes,
        "sample_type_codes": r.sample_type_codes,
        "description": r.description,
        "scope": "global",
        "status": "approved",
    } for r in rows if applicable(r)]


def list_sample_type_options(db: Session, user: Any = None) -> List[Dict[str, Any]]:
    """Global sample types + the current user's custom ones (including pending review)"""
    merged: Dict[str, Dict[str, Any]] = {}
    for item in _global_sample_rows(db):
        merged[item["code"]] = item
    uid = _user_id(user)
    if uid:
        rows = db.query(DictUserProposal).filter(
            DictUserProposal.dict_type == "sample_type",
            DictUserProposal.owner_user_id == uid,
            DictUserProposal.status.in_(("pending", "approved")),
        ).all()
        for row in rows:
            merged[row.code] = _row_to_option(row)
    return list(merged.values())


def list_target_type_options(db: Session,
                             user: Any = None,
                             microscope_code: Optional[str] = None,
                             sample_type_code: Optional[str] = None) -> List[Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for item in _global_target_rows(db, microscope_code, sample_type_code):
        merged[item["code"]] = item
    uid = _user_id(user)
    if uid:
        rows = db.query(DictUserProposal).filter(
            DictUserProposal.dict_type == "target_type",
            DictUserProposal.owner_user_id == uid,
            DictUserProposal.status.in_(("pending", "approved")),
        ).all()
        for row in rows:
            merged[row.code] = _row_to_option(row)
    return list(merged.values())


def _normalize_organ_label(raw: str) -> str:
    """Normalize the organ display name (original text kept, used as code and image.organ)"""
    name = (raw or "").strip()
    name = " ".join(name.split())
    if not name:
        raise BizError(ERR_PARAM_INVALID, "Organ name must not be empty", http_status=400)
    if len(name) > 80:
        raise BizError(ERR_PARAM_INVALID, "Organ name is too long", http_status=400)
    if name in ORGAN_OTHER_LABELS or name == ORGAN_OTHER_SENTINEL:
        raise BizError(ERR_PARAM_INVALID, "Enter a specific organ name; \"Other\" alone is not allowed", http_status=400)
    return name


def list_organ_options(db: Session) -> List[Dict[str, Any]]:
    """Global organ dictionary list (sorted)"""
    rows = db.query(DictOrgan).filter(
        DictOrgan.is_active.is_(True)
    ).order_by(DictOrgan.sort_order.asc(), DictOrgan.id.asc()).all()
    return [{
        "code": r.code,
        "name_zh": r.name_zh,
        "name_en": r.name_en,
        "scope": "global",
        "status": "approved",
    } for r in rows]


def ensure_organ(db: Session, user_id: str, name_zh: str) -> Dict[str, Any]:
    """Register a custom organ: written to the global dictionary immediately for later upload dropdowns (idempotent)"""
    name = _normalize_organ_label(name_zh)
    code = name
    existing = db.query(DictOrgan).filter(DictOrgan.code == code).first()
    if existing:
        changed = False
        if not existing.is_active:
            existing.is_active = True
            changed = True
        if (existing.name_zh or "") != name:
            existing.name_zh = name
            changed = True
        if changed:
            db.commit()
        return {
            "code": existing.code,
            "name_zh": existing.name_zh,
            "scope": "global",
            "status": "approved",
            "created": False,
        }
    max_sort = db.query(sa_func.max(DictOrgan.sort_order)).scalar() or 200
    db.add(DictOrgan(
        code=code,
        name_zh=name,
        name_en=None,
        sort_order=int(max_sort) + 1,
        is_active=True,
        created_by=(user_id or "")[:50] or None,
    ))
    db.commit()
    logger.info("User %s registered a new organ type: %s", user_id, name)
    return {
        "code": code,
        "name_zh": name,
        "scope": "global",
        "status": "approved",
        "created": True,
    }


def propose_sample_type(db: Session, user_id: str,
                        code: str, name_zh: Optional[str] = None) -> Dict[str, Any]:
    norm = _normalize_code(code)
    name = (name_zh or code).strip()[:80]
    global_row = db.query(DictSampleType).filter(DictSampleType.code == norm).first()
    if global_row and global_row.is_active:
        return {"code": norm, "scope": "global", "status": "approved", "created": False}
    existing = db.query(DictUserProposal).filter(
        DictUserProposal.dict_type == "sample_type",
        DictUserProposal.code == norm,
        DictUserProposal.owner_user_id == user_id,
        DictUserProposal.status.in_(("pending", "approved")),
    ).first()
    if existing:
        return {"code": norm, "scope": "user", "status": existing.status, "created": False}
    pid = f"DUP-{uuid.uuid4().hex[:10]}"
    db.add(DictUserProposal(
        proposal_id=pid,
        dict_type="sample_type",
        code=norm,
        name_zh=name,
        name_en=norm,
        owner_user_id=user_id,
        status="pending",
    ))
    db.commit()
    logger.info("User %s submitted sample type %s pending_review", user_id, norm)
    return {"code": norm, "scope": "user", "status": "pending", "created": True, "proposal_id": pid}


def propose_target_types(db: Session, user_id: str,
                         codes: List[str]) -> Dict[str, Any]:
    merged = merge_target_code_lists(codes)
    created: List[str] = []
    for raw in merged:
        norm = _normalize_code(raw)
        global_row = db.query(DictTargetType).filter(DictTargetType.code == norm).first()
        if global_row and global_row.is_active:
            continue
        existing = db.query(DictUserProposal).filter(
            DictUserProposal.dict_type == "target_type",
            DictUserProposal.code == norm,
            DictUserProposal.owner_user_id == user_id,
            DictUserProposal.status.in_(("pending", "approved")),
        ).first()
        if existing:
            continue
        pid = f"DUP-{uuid.uuid4().hex[:10]}"
        db.add(DictUserProposal(
            proposal_id=pid,
            dict_type="target_type",
            code=norm,
            name_zh=norm,
            name_en=norm,
            owner_user_id=user_id,
            status="pending",
        ))
        created.append(norm)
    if created:
        db.commit()
        logger.info("User %s submitted observation targets pending review: %s", user_id, ",".join(created))
    return {"created": created, "codes": merged}


def list_pending_proposals(db: Session, page: int = 1,
                           page_size: int = 50) -> Dict[str, Any]:
    """Pending-review dictionary proposals (including back-filled legacy auto-registrations)"""
    _backfill_legacy_auto_target_proposals(db)
    q = db.query(DictUserProposal).filter(DictUserProposal.status == "pending")
    total = q.count()
    rows = q.order_by(DictUserProposal.id.desc()).offset(
        (page - 1) * page_size).limit(page_size).all()
    owner_ids = list({r.owner_user_id for r in rows if r.owner_user_id})
    from models.mysql.user import User
    user_map = {}
    if owner_ids:
        for u in db.query(User).filter(User.user_id.in_(owner_ids)).all():
            user_map[u.user_id] = {
                "username": u.username,
                "full_name": u.full_name,
            }
    return {
        "total": total,
        "items": [{
            "proposal_id": r.proposal_id,
            "dict_type": r.dict_type,
            "code": r.code,
            "name_zh": r.name_zh,
            "name_en": r.name_en,
            "owner_user_id": r.owner_user_id,
            "owner_username": (user_map.get(r.owner_user_id) or {}).get("username"),
            "owner_full_name": (user_map.get(r.owner_user_id) or {}).get("full_name"),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in rows],
    }


def _backfill_legacy_auto_target_proposals(db: Session) -> None:
    """Back-fill legacy global observation targets auto-registered by the system as pending-review proposals (idempotent)"""
    legacy_rows = db.query(DictTargetType).filter(
        DictTargetType.description.like("%auto-registered by the system%"),
        DictTargetType.is_active.is_(True),
    ).all()
    if not legacy_rows:
        return
    added = False
    for row in legacy_rows:
        exists = db.query(DictUserProposal).filter(
            DictUserProposal.dict_type == "target_type",
            DictUserProposal.code == row.code,
        ).first()
        if exists:
            continue
        pid = f"DUP-LEG-{uuid.uuid4().hex[:8]}"
        db.add(DictUserProposal(
            proposal_id=pid,
            dict_type="target_type",
            code=row.code,
            name_zh=row.name_zh or row.code,
            name_en=row.name_en or row.code,
            owner_user_id="system",
            status="pending",
        ))
        added = True
    if added:
        db.commit()
        logger.info("Back-filled %d legacy auto-registered observation targets into the dictionary review queue", len(legacy_rows))


def _promote_to_global(db: Session, row: DictUserProposal) -> None:
    if row.dict_type == "sample_type":
        exists = db.query(DictSampleType).filter(DictSampleType.code == row.code).first()
        if not exists:
            max_sort = db.query(sa_func.max(DictSampleType.sort_order)).scalar() or 100
            db.add(DictSampleType(
                code=row.code,
                name_zh=row.name_zh,
                name_en=row.name_en or row.code,
                sort_order=int(max_sort) + 1,
                is_active=True,
            ))
        elif not exists.is_active:
            exists.is_active = True
            exists.name_zh = row.name_zh
        return
    if row.dict_type == "target_type":
        exists = db.query(DictTargetType).filter(DictTargetType.code == row.code).first()
        if not exists:
            max_sort = db.query(sa_func.max(DictTargetType.sort_order)).scalar() or 100
            db.add(DictTargetType(
                code=row.code,
                name_zh=row.name_zh,
                name_en=row.name_en or row.code,
                microscope_codes="TEM,SEM",
                annotation_types="polygon,mask",
                color="#64748b",
                description="User-defined category approved by the administrator",
                sort_order=int(max_sort) + 1,
                is_active=True,
            ))
        elif not exists.is_active:
            exists.is_active = True
            exists.name_zh = row.name_zh
        else:
            exists.description = "User-defined category approved by the administrator"
        return
    if row.dict_type == "organ":
        exists = db.query(DictOrgan).filter(DictOrgan.code == row.code).first()
        if not exists:
            max_sort = db.query(sa_func.max(DictOrgan.sort_order)).scalar() or 200
            db.add(DictOrgan(
                code=row.code,
                name_zh=row.name_zh,
                name_en=row.name_en,
                sort_order=int(max_sort) + 1,
                is_active=True,
                created_by=row.owner_user_id,
            ))
        elif not exists.is_active:
            exists.is_active = True
            exists.name_zh = row.name_zh
        return


def review_proposal(db: Session, proposal_id: str, reviewer_id: str,
                    approved: bool, note: str = "") -> Dict[str, Any]:
    row = db.query(DictUserProposal).filter(
        DictUserProposal.proposal_id == proposal_id).first()
    if not row:
        raise BizError(ERR_PARAM_INVALID, "Proposal does not exist", http_status=404)
    if row.status != "pending":
        raise BizError(ERR_PARAM_INVALID, f"Proposal already handled: {row.status}", http_status=400)
    row.status = "approved" if approved else "rejected"
    row.reviewed_by = reviewer_id
    row.reviewed_at = datetime.utcnow()
    row.review_note = (note or "")[:255]
    if approved:
        _promote_to_global(db, row)
    elif row.dict_type == "target_type":
        global_row = db.query(DictTargetType).filter(DictTargetType.code == row.code).first()
        if global_row and global_row.is_active:
            global_row.is_active = False
            global_row.description = (note or "Rejected by administrator")[:255]
    db.commit()
    return {
        "proposal_id": proposal_id,
        "status": row.status,
        "code": row.code,
        "dict_type": row.dict_type,
    }
