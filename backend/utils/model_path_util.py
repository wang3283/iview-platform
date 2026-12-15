# AI model weight path resolution (data/models and static/ai_models)
# Supports nnUNet bundle directories and meta.json
# Restricts the path prefixes that may be registered/deleted; arbitrary absolute paths are rejected
"""Resolve model_version.file_path to an absolute path usable by the worker."""
import json
import os
from typing import Any, Dict, List, Optional

import config

_BACK_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _abs_media(rel: str) -> str:
    from utils.image_io import absolute_media_path
    return absolute_media_path(rel)


def _trusted_model_roots() -> List[str]:
    """Root directories under which model weights may be resolved/deleted"""
    roots = [
        os.path.abspath(os.path.join(config.DATA_DIR, "models")),
        os.path.abspath(os.path.join(_BACK_ROOT, config.AI_MODEL_DIR)),
    ]
    seen = set()
    ordered: List[str] = []
    for root in roots:
        norm = os.path.abspath(root)
        if norm not in seen:
            seen.add(norm)
            ordered.append(norm)
    return ordered


def _is_under(path: str, root: str) -> bool:
    """Check whether path is under the root directory"""
    p = os.path.abspath(path)
    base = os.path.abspath(root)
    prefix = base if base.endswith(os.sep) else base + os.sep
    return p == base or p.startswith(prefix)


def is_allowed_model_storage_path(rel_path: str) -> bool:
    """Relative data/ paths allowed when registering/deleting a model (upload or training output TR-*)"""
    from utils.image_io import normalize_media_rel_path

    try:
        rel = normalize_media_rel_path(rel_path)
    except ValueError:
        return False
    if not rel.startswith("models/"):
        return False
    parts = rel.split("/")
    if len(parts) >= 3 and parts[1] == "upload":
        return True
    if len(parts) >= 2 and parts[1].startswith("TR-"):
        return True
    return False


def _resolve_trusted_absolute(path: str) -> Optional[str]:
    """Return the path only if the absolute path is inside a trusted model directory"""
    if not path or not os.path.isabs(path):
        return None
    abs_norm = os.path.abspath(path)
    for root in _trusted_model_roots():
        if _is_under(abs_norm, root) and os.path.exists(abs_norm):
            return abs_norm
    return None


def resolve_model_weights(path: Optional[str]) -> Optional[str]:
    """Resolve the absolute path of model weights

    Lookup order:
      1. Relative to data/ (e.g. models/TR-xxx/best.pt)
      2. Absolute path inside a trusted directory (legacy static/ai_models)
      3. Relative to backend/static/ai_models

    Args:
        path: database model_version.file_path

    Returns:
        absolute path; None if it does not exist
    """
    if not path or not str(path).strip():
        return None
    rel = str(path).strip().replace("\\", "/")

    if os.path.isabs(rel):
        trusted = _resolve_trusted_absolute(rel)
        if trusted and os.path.isfile(trusted):
            return trusted
        return None

    try:
        data_candidate = _abs_media(rel)
    except ValueError:
        data_candidate = ""
    if data_candidate and os.path.isfile(data_candidate):
        return data_candidate

    for candidate in (
        os.path.join(_BACK_ROOT, rel),
        os.path.join(_BACK_ROOT, config.AI_MODEL_DIR, rel),
        os.path.join(_BACK_ROOT, config.AI_MODEL_DIR, os.path.basename(rel)),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def resolve_nnunet_bundle(path: Optional[str]) -> Optional[str]:
    """Resolve an nnUNet training bundle directory (with fold_* and checkpoint)

    Args:
        path: model_version.file_path (a bundle directory, .pth or a legacy path)

    Returns:
        absolute bundle path; None if it does not exist
    """
    if not path or not str(path).strip():
        return None
    rel = str(path).strip().replace("\\", "/")

    candidates = []
    if rel.endswith("nnunet_bundle"):
        try:
            candidates.append(_abs_media(rel))
        except ValueError:
            pass
    if os.path.isabs(rel):
        trusted = _resolve_trusted_absolute(rel)
        if trusted:
            candidates.append(trusted)
    try:
        data_candidate = _abs_media(rel)
    except ValueError:
        data_candidate = ""
    if data_candidate and os.path.isdir(data_candidate):
        candidates.append(data_candidate)
    if data_candidate and rel.endswith(".pth"):
        parent = os.path.dirname(data_candidate)
        candidates.append(os.path.join(parent, "nnunet_bundle"))
    if data_candidate:
        parent_guess = os.path.dirname(data_candidate)
        candidates.append(os.path.join(parent_guess, "nnunet_bundle"))

    seen = set()
    for cand in candidates:
        if not cand or cand in seen:
            continue
        seen.add(cand)
        if os.path.isdir(cand):
            return cand
    return None


def resolve_nnunet_meta(path: Optional[str]) -> Optional[Dict[str, Any]]:
    """Read models/{id}/nnunet_meta.json"""
    if not path or not str(path).strip():
        return None
    rel = str(path).strip().replace("\\", "/")
    meta_candidates = []
    if rel.endswith("nnunet_meta.json"):
        meta_candidates.append(_abs_media(rel))
    base = _abs_media(rel)
    if os.path.isfile(base) and base.endswith("nnunet_meta.json"):
        meta_candidates.append(base)
    parent = os.path.dirname(base if os.path.isfile(base) else base)
    meta_candidates.append(os.path.join(parent, "nnunet_meta.json"))
    if rel.endswith(".pth"):
        meta_candidates.append(os.path.join(os.path.dirname(_abs_media(rel)), "nnunet_meta.json"))
    if rel.endswith("nnunet_bundle"):
        meta_candidates.append(os.path.join(os.path.dirname(_abs_media(rel)), "nnunet_meta.json"))

    for mp in meta_candidates:
        if mp and os.path.isfile(mp):
            try:
                with open(mp, "r", encoding="utf-8") as fp:
                    return json.load(fp)
            except Exception:
                return None
    return None
