from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Any, Dict, List, Optional


# Shipped inside backend/ so that Docker images and plain installs both find it
_MANIFEST_REL = os.path.join("manifests", "sam2_variants.manifest.json")


@lru_cache(maxsize=1)
def load_sam2_manifest() -> Dict[str, Any]:
    """Read the SAM2 variant manifest"""
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.normpath(os.path.join(base, _MANIFEST_REL))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def sam2_default_model_id() -> str:
    """Default interactive SAM2 model ID (Tiny)"""
    manifest = load_sam2_manifest()
    return str(manifest.get("default_model_id") or "sam2_hiera_tiny")


def sam2_variant_catalog() -> List[Dict[str, Any]]:
    """Return the SAM2 variant catalog (for the API / front-end display)"""
    manifest = load_sam2_manifest()
    items = []
    for row in manifest.get("variants") or []:
        items.append({
            "key": row.get("key"),
            "model_id": row.get("model_id"),
            "display_name": row.get("display_name"),
            "rank": int(row.get("rank") or 0),
        })
    items.sort(key=lambda x: x.get("rank") or 0)
    return items


def sam2_model_rank(model_id: str) -> int:
    """Sort weight from the manifest; unknown SAM2 models return 999"""
    mid = (model_id or "").lower()
    for row in load_sam2_manifest().get("variants") or []:
        if str(row.get("model_id") or "").lower() == mid:
            return int(row.get("rank") or 999)
    return 999


def is_sam2_interactive_model(model_id: str) -> bool:
    """Whether this is an interactive SAM2 model registered in the manifest"""
    mid = (model_id or "").lower()
    for row in load_sam2_manifest().get("variants") or []:
        if str(row.get("model_id") or "").lower() == mid:
            return True
    return "sam2_hiera" in mid or mid.startswith("sam2_")


def prefer_interactive_model_id(model_ids: Optional[List[str]]) -> str:
    """Prefer the default Tiny among loaded models, otherwise order by scale from small to large"""
    ids = [str(x) for x in (model_ids or []) if x]
    if not ids:
        return ""
    default_id = sam2_default_model_id()
    if default_id in ids:
        return default_id
    sam2_ids = [mid for mid in ids if is_sam2_interactive_model(mid)]
    if sam2_ids:
        sam2_ids.sort(key=sam2_model_rank)
        return sam2_ids[0]
    for mid in ids:
        if "sam2" in mid.lower():
            return mid
    return ids[0]


def sort_interactive_model_ids(model_ids: Optional[List[str]]) -> List[str]:
    """Sort interactive models: SAM2 by scale, the rest keep their original order after them"""
    ids = [str(x) for x in (model_ids or []) if x]
    sam2_ids = sorted(
        [mid for mid in ids if is_sam2_interactive_model(mid)],
        key=sam2_model_rank,
    )
    other_ids = [mid for mid in ids if mid not in sam2_ids]
    return sam2_ids + other_ids
