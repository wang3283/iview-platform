# JSON-serializable conversion for API responses (numpy/bytes, etc.)
from datetime import date, datetime
from typing import Any

import numpy as np


def json_safe(value: Any) -> Any:
    """Convert ORM / OpenCV / numpy fields to JSON-serializable native Python types

    Args:
        value: any value

    Returns:
        a value safe for json.dumps
    """
    if value is None:
        return None
    if isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return float(value)
    if isinstance(value, (np.floating, np.integer)):
        return float(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return str(value)


_SENSITIVE_VALIDATION_KEYS = frozenset({
    "password",
    "password_hash",
    "old_password",
    "new_password",
    "confirm_password",
    "secret",
    "token",
})


def _redact_validation_field(name: str, value: Any) -> Any:
    """Mask sensitive fields before writing to logs or responses"""
    if name in _SENSITIVE_VALIDATION_KEYS:
        return "***"
    return json_safe(value)


def json_safe_validation_errors(errors: list) -> list:
    """In Pydantic/FastAPI validation error lists, input may contain bytes; sanitize before returning"""
    cleaned = []
    for item in errors or []:
        row = dict(item)
        loc = row.get("loc") or ()
        field_name = str(loc[-1]) if loc else ""
        if "input" in row:
            row["input"] = _redact_validation_field(field_name, row["input"])
        if "ctx" in row and isinstance(row["ctx"], dict):
            row["ctx"] = json_safe(row["ctx"])
        cleaned.append(row)
    return cleaned


def validation_errors_for_log(errors: list) -> list:
    """Masked version of validation errors before logging (avoids writing passwords to disk)"""
    return json_safe_validation_errors(errors)
