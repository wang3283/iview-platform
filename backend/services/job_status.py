"""Read-path status display for background jobs such as SBFSEM."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional, Tuple


def stale_running_label(
    status: Optional[str],
    *,
    updated_at: Any = None,
    created_at: Any = None,
    hours: int = 24,
) -> Tuple[str, Optional[str]]:
    """
    @return: (original status, status_display); display is "possibly interrupted" only when running with no update for more than hours
    """
    st = str(status or "")
    if st != "running":
        return st, None
    ref = updated_at or created_at
    if ref is None:
        return st, None
    try:
        if getattr(ref, "tzinfo", None) is not None:
            ref = ref.replace(tzinfo=None)
    except Exception:
        pass
    try:
        if datetime.utcnow() - ref > timedelta(hours=max(1, int(hours))):
            return st, "possibly interrupted"
    except Exception:
        return st, None
    return st, None


def attach_display(payload: dict, row: Any, hours: int = 24) -> dict:
    """Attach status_display to the job payload (status is unchanged)."""
    if not isinstance(payload, dict):
        return payload
    updated = getattr(row, "updated_at", None)
    created = getattr(row, "created_at", None)
    _st, display = stale_running_label(payload.get("status"), updated_at=updated, created_at=created, hours=hours)
    if display:
        payload["status_display"] = display
        payload["status_note"] = f"Job status is still running, but there has been no update for more than {hours} hours; the read path marks it as \"possibly interrupted\" (database unchanged)."
    return payload
