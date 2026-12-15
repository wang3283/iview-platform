"""Annotation class display color utilities.

Global: dict_target_type.color
Task: overridden by annotation_task.class_colors_json (including custom classes)
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from models.mysql.annotation import AnnotationTask
from models.mysql.dict_data import DictTargetType
from utils.class_name_util import sanitize_class_code
from utils.errors import BizError, ERR_PARAM_INVALID, ERR_TASK_FAILED

_HEX_RE = re.compile(r"^#?[0-9A-Fa-f]{6}$")

# Fallback palette when the dictionary has no color (stable, distinguishable)
_FALLBACK_PALETTE = [
    "#10B981",
    "#3B82F6",
    "#F59E0B",
    "#EF4444",
    "#8B5CF6",
    "#14B8A6",
    "#F97316",
    "#06B6D4",
    "#84CC16",
    "#EC4899",
    "#64748B",
    "#0EA5E9",
]


def normalize_hex_color(raw: Any, default: str = "#64748B") -> str:
    """Normalize to #RRGGBB; return default if invalid."""
    text = str(raw or "").strip()
    if not text:
        return default
    if not text.startswith("#"):
        text = f"#{text}"
    if not _HEX_RE.match(text):
        return default
    return "#" + text[1:].upper()


def fallback_color_for_code(code: str) -> str:
    """Deterministic fallback color for custom classes / classes without a dictionary color."""
    key = sanitize_class_code(code) or str(code or "")
    if not key:
        return _FALLBACK_PALETTE[-1]
    acc = 0
    for ch in key:
        acc = (acc * 31 + ord(ch)) & 0xFFFFFFFF
    return _FALLBACK_PALETTE[acc % len(_FALLBACK_PALETTE)]


def parse_class_colors_json(raw: Any) -> Dict[str, str]:
    """Parse the task class_colors_json into {code: #RRGGBB}."""
    if not raw:
        return {}
    data = raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}
    out: Dict[str, str] = {}
    for key, val in data.items():
        code = sanitize_class_code(str(key or ""))
        if not code:
            continue
        out[code] = normalize_hex_color(val, fallback_color_for_code(code))
    return out


def load_dict_target_colors(db: Session, codes: Optional[List[str]] = None) -> Dict[str, str]:
    """Read global dictionary colors.

    Args:
        db: Session
        codes: if given, query only these codes; otherwise return all colored entries
    """
    q = db.query(DictTargetType.code, DictTargetType.color)
    if codes is not None:
        cleaned = [sanitize_class_code(c) for c in codes if sanitize_class_code(c)]
        if not cleaned:
            return {}
        q = q.filter(DictTargetType.code.in_(cleaned))
    out: Dict[str, str] = {}
    for code, color in q.all():
        if not code or not color:
            continue
        probe = color if str(color).startswith("#") else f"#{color}"
        if _HEX_RE.match(probe):
            out[str(code)] = normalize_hex_color(color)
    return out


def resolve_task_class_colors(
    db: Session,
    task: AnnotationTask,
    extra_codes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Merge global default colors with task overrides.

    Returns:
        {
          overrides: {code: color},
          resolved: {code: color},
          dict_defaults: {code: color}
        }
    """
    overrides = parse_class_colors_json(getattr(task, "class_colors_json", None))
    codes: List[str] = []
    for part in str(task.target_codes or "").split(","):
        c = sanitize_class_code(part.strip())
        if c:
            codes.append(c)
    for c in (extra_codes or []):
        cc = sanitize_class_code(c)
        if cc:
            codes.append(cc)
    codes.extend(overrides.keys())
    seen = set()
    uniq: List[str] = []
    for c in codes:
        if c in seen:
            continue
        seen.add(c)
        uniq.append(c)

    dict_defaults = load_dict_target_colors(db, uniq if uniq else None)
    if not uniq:
        dict_defaults = load_dict_target_colors(db, None)

    resolved: Dict[str, str] = {}
    for code in uniq:
        if code in overrides:
            resolved[code] = overrides[code]
        elif code in dict_defaults:
            resolved[code] = dict_defaults[code]
        else:
            resolved[code] = fallback_color_for_code(code)

    for code, color in dict_defaults.items():
        if code not in resolved:
            resolved[code] = color

    return {
        "overrides": overrides,
        "resolved": resolved,
        "dict_defaults": dict_defaults,
    }


def update_task_class_color(
    db: Session,
    task_id: str,
    class_name: str,
    color: str,
) -> Dict[str, Any]:
    """Update the display color of one class in the task.

    Args:
        db: Session
        task_id: annotation task ID
        class_name: class code
        color: #RRGGBB
    """
    task = db.query(AnnotationTask).filter(AnnotationTask.task_id == task_id).first()
    if not task:
        raise BizError(ERR_TASK_FAILED, "Annotation task does not exist", http_status=404)
    code = sanitize_class_code(class_name)
    if not code:
        raise BizError(ERR_PARAM_INVALID, "Invalid class code", http_status=400)
    clean = normalize_hex_color(color, "")
    if not clean or clean == "#" or len(clean) != 7:
        raise BizError(ERR_PARAM_INVALID, "Color must be #RRGGBB", http_status=400)

    overrides = parse_class_colors_json(getattr(task, "class_colors_json", None))
    overrides[code] = clean
    task.class_colors_json = overrides
    db.commit()
    db.refresh(task)
    bundle = resolve_task_class_colors(db, task, extra_codes=[code])
    return {
        "task_id": task_id,
        "class_name": code,
        "color": clean,
        "overrides": bundle["overrides"],
        "resolved": bundle["resolved"],
    }
