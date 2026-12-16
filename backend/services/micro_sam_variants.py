# μSAM variants and XAL model list (kept in sync with services/manifests/micro_sam.manifest.json)
from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional


# Shipped inside backend/ so that Docker images and plain installs both find it
_MANIFEST_REL = os.path.join("manifests", "micro_sam.manifest.json")


@lru_cache(maxsize=1)
def load_micro_sam_manifest() -> Dict[str, Any]:
    """Read the μSAM manifest"""
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.normpath(os.path.join(base, _MANIFEST_REL))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def micro_sam_package_version() -> str:
    """Pinned PyPI version (must match setup_xal_micro_sam.sh)"""
    return str(load_micro_sam_manifest().get("package_version") or "1.8.2")


def micro_sam_default_model_id() -> str:
    """Default μSAM XAL model_id"""
    return str(
        load_micro_sam_manifest().get("default_model_id")
        or "micro_sam_vit_b_em_organelles"
    )


def micro_sam_variant_catalog() -> List[Dict[str, Any]]:
    """μSAM variant catalog (for API / system page display)"""
    manifest = load_micro_sam_manifest()
    items = []
    for row in manifest.get("variants") or []:
        items.append({
            "key": row.get("key"),
            "model_id": row.get("model_id"),
            "display_name": row.get("display_name"),
            "micro_sam_model_type": row.get("micro_sam_model_type"),
            "rank": int(row.get("rank") or 0),
        })
    items.sort(key=lambda x: x.get("rank") or 0)
    return items


def is_micro_sam_model(model_id: str) -> bool:
    """Whether the model is a μSAM model registered in the manifest"""
    mid = (model_id or "").lower()
    if mid.startswith("micro_sam_"):
        return True
    for row in load_micro_sam_manifest().get("variants") or []:
        if str(row.get("model_id") or "").lower() == mid:
            return True
    return False


def micro_sam_model_rank(model_id: str) -> int:
    """Sort weight"""
    mid = (model_id or "").lower()
    for row in load_micro_sam_manifest().get("variants") or []:
        if str(row.get("model_id") or "").lower() == mid:
            return int(row.get("rank") or 999)
    return 999 if is_micro_sam_model(mid) else 1000


def resolve_interactive_model_choices(
    loaded_model_ids: Optional[List[str]],
    configured_choices: Optional[List[str]],
) -> List[str]:
    """Filter the loaded models for the interactive list on the annotation page (keeps the configured order)"""
    loaded = {str(x) for x in (loaded_model_ids or []) if x}
    if not loaded:
        return []
    if not configured_choices:
        return [mid for mid in loaded if mid]
    out: List[str] = []
    for mid in configured_choices:
        s = str(mid).strip()
        if s and s in loaded and s not in out:
            out.append(s)
    return out


def resolve_default_interactive_model_id(
    curated_ids: Optional[List[str]],
    configured_default: str,
) -> str:
    """Resolve the default interactive model: configured_default first, else sam2 tiny, else the first item"""
    ids = [str(x) for x in (curated_ids or []) if x]
    default = (configured_default or "sam2_hiera_tiny").strip()
    if default and default in ids:
        return default
    from services.sam2_variants import prefer_interactive_model_id, sam2_default_model_id

    tiny = sam2_default_model_id()
    if tiny in ids:
        return tiny
    return prefer_interactive_model_id(ids)
