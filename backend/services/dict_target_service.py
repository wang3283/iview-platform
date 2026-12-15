from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from utils.class_name_util import merge_target_code_lists
from utils.log_util import get_logger


logger = get_logger("dict_target_service")

_LEGACY_AUTO_DESC = "User-defined target category (auto-registered by the system)"


def ensure_target_types(db: Session, codes: List[str],
                        user_id: Optional[str] = None) -> Dict[str, Any]:
    """Register target category codes

    With a user_id, write to dict_user_proposal (pending administrator review); without one, only log and skip,
    so annotation/AI flows cannot bypass review and pollute the global dictionary.

    Args:
        db: Session
        codes: list of category codes to register
        user_id: submitting user ID (creator / owner of the task)

    Returns:
        {created, existing, all, mode}
    """
    merged = merge_target_code_lists(codes)
    if not merged:
        return {"created": [], "existing": [], "all": [], "mode": "none"}

    uid = (user_id or "").strip()
    if not uid or uid == "unknown":
        logger.warning("ensure_target_types skipped registration (no valid user_id): %s", ",".join(merged))
        return {"created": [], "existing": merged, "all": merged, "mode": "skipped"}

    from services import dict_proposal_service
    result = dict_proposal_service.propose_target_types(db, uid, merged)
    created = result.get("created") or []
    return {
        "created": created,
        "existing": [c for c in merged if c not in created],
        "all": merged,
        "mode": "proposal",
    }


def normalize_target_codes_input(raw_codes: List[str]) -> str:
    """Normalize the target_codes list from the front end into a comma-separated string"""
    merged = merge_target_code_lists(raw_codes)
    return ",".join(merged)


def sanitize_target_codes_string(raw: str) -> str:
    """Normalize a comma-separated target_codes string"""
    parts = [p.strip() for p in (raw or "").split(",") if p.strip()]
    return normalize_target_codes_input(parts)


def legacy_auto_registered_description() -> str:
    """Marker for the legacy auto-registration description (used by review back-fill)"""
    return _LEGACY_AUTO_DESC
