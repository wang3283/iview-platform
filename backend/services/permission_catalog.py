from __future__ import annotations

from typing import Any, Dict, List

# Permission keys: key / label / group
PERMISSION_CATALOG: List[Dict[str, str]] = [
    {"key": "system_settings", "label_zh": "System settings", "group_zh": "System"},
    {"key": "user_manage", "label_zh": "Users and permissions", "group_zh": "System"},
    {"key": "inference_manage", "label_zh": "Inference service configuration", "group_zh": "System"},
    {"key": "dict_review", "label_zh": "Dictionary review", "group_zh": "Data governance"},
    {"key": "meta_review", "label_zh": "Metadata review", "group_zh": "Data governance"},
    {"key": "image_upload", "label_zh": "Image upload", "group_zh": "Images"},
    {"key": "image_edit", "label_zh": "Image editing (own research group)", "group_zh": "Images"},
    {"key": "image_edit_all", "label_zh": "Image editing (all research groups)", "group_zh": "Images"},
    {"key": "image_archive", "label_zh": "Archive management", "group_zh": "Images"},
    {"key": "annotation", "label_zh": "Annotation tasks", "group_zh": "Analysis"},
    {"key": "ai_analysis", "label_zh": "AI analysis", "group_zh": "Analysis"},
    {"key": "statistics", "label_zh": "Statistical comparison", "group_zh": "Analysis"},
    {"key": "report_export", "label_zh": "Report export", "group_zh": "Analysis"},
]

VALID_PERMISSION_KEYS = {item["key"] for item in PERMISSION_CATALOG}

ROLE_CODES = ["admin", "engineer", "tech", "user", "reviewer"]

USER_STATUS_ACTIVE = "active"
USER_STATUS_PENDING = "pending"
USER_STATUS_INACTIVE = "inactive"
USER_STATUS_BANNED = "banned"


def default_role_permissions() -> Dict[str, Dict[str, bool]]:
    """Default role permissions (consistent with 16-update-role-refactor.sql / 54-update-role-reviewer.sql)"""
    all_keys = list(VALID_PERMISSION_KEYS)

    def _all_true():
        return {k: True for k in all_keys}

    def _map(pairs):
        base = {k: False for k in all_keys}
        base.update(pairs)
        return base

    # reviewer has the same view permissions as user; write requests are rejected by utils.demo_readonly
    user_like = _map({
        "image_upload": True, "image_edit": True,
        "annotation": True, "ai_analysis": True,
        "statistics": True, "report_export": True,
    })

    return {
        "admin": _all_true(),
        "engineer": _map({
            "dict_review": True, "meta_review": True,
            "image_upload": True, "image_edit": True, "image_edit_all": True,
            "image_archive": True,
            "annotation": True, "ai_analysis": True,
            "statistics": True, "report_export": True,
        }),
        "tech": _map({
            "inference_manage": True,
            "image_upload": True, "image_edit": True,
            "annotation": True, "ai_analysis": True, "statistics": True,
        }),
        "user": user_like,
        "reviewer": {**user_like, "image_upload": False, "image_edit": False},
    }
