from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from sqlalchemy.orm import Session

from models.mysql.user import UserMicroscopeScope
from utils.errors import BizError, ERR_ANNOTATION_INVALID


# Visibility scope category codes (consistent with the front-end checkboxes)
SCOPE_SEM = "SEM"
SCOPE_TEM = "TEM"
VALID_SCOPE_CODES = {SCOPE_SEM, SCOPE_TEM}

# Category -> actual microscope_code (dictionary table code)
# STEM has both scanning and transmission properties, so engineers of both categories can view it
SCOPE_TO_MICROSCOPE_CODES: Dict[str, Set[str]] = {
    SCOPE_SEM: {"SEM", "FIB_SEM", "SBFSEM", "STEM"},
    SCOPE_TEM: {"TEM", "CRYO_EM", "STEM"},
}


def normalize_scope_codes(scope_codes: Optional[List[str]]) -> List[str]:
    """Deduplicate, normalize and validate the scope_code list"""
    result: List[str] = []
    seen: Set[str] = set()
    for raw in scope_codes or []:
        code = str(raw or "").strip().upper()
        if not code:
            continue
        if code not in VALID_SCOPE_CODES:
            raise BizError(ERR_ANNOTATION_INVALID, f"Invalid microscope scope: {code}")
        if code in seen:
            continue
        seen.add(code)
        result.append(code)
    return result


def expand_scope_to_microscope_codes(scope_codes: List[str]) -> Set[str]:
    """Expand SEM/TEM categories into a set of concrete microscope_code values"""
    codes: Set[str] = set()
    for scope in scope_codes or []:
        codes |= SCOPE_TO_MICROSCOPE_CODES.get(scope, set())
    return codes


def list_user_microscope_scopes(db: Session, user_id: str) -> List[str]:
    """Read the user's microscope scope category codes (empty = unrestricted)"""
    uid = (user_id or "").strip()
    if not uid:
        return []
    rows = (
        db.query(UserMicroscopeScope.scope_code)
        .filter(UserMicroscopeScope.user_id == uid)
        .order_by(UserMicroscopeScope.scope_code.asc())
        .all()
    )
    return [r[0] for r in rows if r and r[0]]


def set_user_microscope_scopes(
    db: Session,
    user_id: str,
    scope_codes: Optional[List[str]],
    *,
    commit: bool = True,
) -> Dict[str, Any]:
    """
    Overwrite the user's microscope visibility scope.

    Args:
        db: database session
        user_id: user business ID
        scope_codes: SEM / TEM list; an empty list means unrestricted (clears the records)
        commit: whether to commit immediately
    """
    uid = (user_id or "").strip()
    if not uid:
        raise BizError(ERR_ANNOTATION_INVALID, "Invalid user ID")
    normalized = normalize_scope_codes(scope_codes)
    db.query(UserMicroscopeScope).filter(
        UserMicroscopeScope.user_id == uid
    ).delete(synchronize_session=False)
    for code in normalized:
        db.add(UserMicroscopeScope(user_id=uid, scope_code=code))
    if commit:
        db.commit()
    return {"user_id": uid, "microscope_scopes": normalized}


def delete_user_microscope_scopes(db: Session, user_id: str,
                                  *, commit: bool = False) -> None:
    """Delete the user's microscope scope records (called when users are deleted in batch)"""
    uid = (user_id or "").strip()
    if not uid:
        return
    db.query(UserMicroscopeScope).filter(
        UserMicroscopeScope.user_id == uid
    ).delete(synchronize_session=False)
    if commit:
        db.commit()


def allowed_microscope_codes_for_user(
    db: Session,
    user: Optional[dict],
) -> Optional[Set[str]]:
    """
    Return the set of microscope_code values the current user may view.

    Returns:
        None  — unrestricted (admin / tech / regular user / engineer with no scope configured)
        set   — only the instrument types in the set are allowed (engineer with SEM/TEM configured)
    """
    if not user:
        return set()
    role = str(user.get("role") or "").strip()
    if role != "engineer":
        return None
    scopes = list_user_microscope_scopes(db, user.get("user_id") or "")
    if not scopes:
        return None
    return expand_scope_to_microscope_codes(scopes)


def is_microscope_code_allowed(
    db: Session,
    user: Optional[dict],
    microscope_code: Optional[str],
) -> bool:
    """Judge whether the microscope_code of an image is visible to the current user"""
    allowed = allowed_microscope_codes_for_user(db, user)
    if allowed is None:
        return True
    code = str(microscope_code or "").strip().upper()
    if not code:
        return False
    return code in allowed


def apply_microscope_scope(q, db: Session, user: Optional[dict]):
    """
    Apply the microscope scope filter on top of an image query.

    Takes effect only for engineers with SEM/TEM configured; unrestricted otherwise.
    """
    from models.mysql.image import Image

    allowed = allowed_microscope_codes_for_user(db, user)
    if allowed is None:
        return q
    if not allowed:
        return q.filter(Image.image_id == "__none__")
    return q.filter(Image.microscope_code.in_(sorted(allowed)))


def scope_catalog() -> List[Dict[str, str]]:
    """Catalog for the front-end checkboxes"""
    return [
        {
            "code": SCOPE_SEM,
            "label_zh": "Scanning EM (SEM)",
            "label_en": "Scanning EM (SEM)",
            "microscope_codes": sorted(SCOPE_TO_MICROSCOPE_CODES[SCOPE_SEM]),
        },
        {
            "code": SCOPE_TEM,
            "label_zh": "Transmission EM (TEM)",
            "label_en": "Transmission EM (TEM)",
            "microscope_codes": sorted(SCOPE_TO_MICROSCOPE_CODES[SCOPE_TEM]),
        },
    ]
