from __future__ import annotations

import os
import shutil
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from services import xal_server_client
from services.sam2_variants import load_sam2_manifest, sam2_default_model_id
from utils.errors import BizError, ERR_ANNOTATION_INVALID, ERR_TASK_FAILED
from utils.log_util import get_logger


logger = get_logger("sam2_variant_admin")


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _sam2_weights_dir() -> Path:
    return _xal_root() / "weights" / "sam2"


def _xal_root() -> Path:
    import config

    return Path(str(config.XANYLABELING_SERVER_ROOT))


def _template_dir() -> Path:
    """Model-service overlay in this repository (installed by model-server/install.sh)"""
    return _project_root() / "model-server" / "overlay"


def _variant_rows() -> List[Dict[str, Any]]:
    return list(load_sam2_manifest().get("variants") or [])


def _variant_by_key() -> Dict[str, Dict[str, Any]]:
    return {str(v["key"]): v for v in _variant_rows()}


def _all_sam2_model_ids() -> List[str]:
    return [str(v["model_id"]) for v in _variant_rows()]


def _yaml_name(variant: Dict[str, Any]) -> str:
    model_id = str(variant.get("model_id") or "")
    mapping = {
        "sam2_hiera_tiny": "sam2_hiera_tiny.yaml",
        "sam2_hiera_small": "sam2_hiera_small.yaml",
        "sam2_hiera_base_plus": "sam2_hiera_base_plus.yaml",
        "sam2_hiera_large": "sam2_hiera_large.yaml",
    }
    return mapping.get(model_id, f"{model_id}.yaml")


def _models_yaml_path() -> Path:
    return _xal_root() / "configs" / "models.yaml"


def read_enabled_models() -> List[str]:
    """Read enabled_models from the model service models.yaml"""
    path = _models_yaml_path()
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("enabled_models") or [])


def write_enabled_models(enabled: List[str]) -> None:
    """Write enabled_models to the model service models.yaml"""
    path = _models_yaml_path()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else {}
    data = data or {}
    data["enabled_models"] = enabled
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )


def _download_file(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "iView/sam2_variant_admin"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        dest.write_bytes(resp.read())


def ensure_variant_assets(variant: Dict[str, Any], download: bool = True) -> Path:
    """Ensure local weights and the Hydra config exist; with download=False only check"""
    sam2_dir = _sam2_weights_dir()
    weights = sam2_dir / str(variant["weights_file"])
    cfg_path = sam2_dir / "configs" / "sam2.1" / str(variant["cfg_file"])
    if download:
        if not weights.is_file():
            _download_file(str(variant["weights_url"]), weights)
        if not cfg_path.is_file():
            _download_file(str(variant["cfg_url"]), cfg_path)
    if not weights.is_file():
        raise BizError(ERR_ANNOTATION_INVALID, f"Missing weights: {weights.name}; download them first")
    return weights.resolve()


def sync_variant_yaml(variant: Dict[str, Any], weights_abs: Path) -> None:
    """Write a single SAM2 variant yaml into the model service configs"""
    src = _template_dir() / "configs" / "auto_labeling" / _yaml_name(variant)
    dest_dir = _xal_root() / "configs" / "auto_labeling"
    if not src.is_file():
        if (dest_dir / src.name).is_file():
            return
        raise BizError(ERR_TASK_FAILED, f"Missing model config: {src.name}")
    text = src.read_text(encoding="utf-8").replace("__SAM2_WEIGHTS__", str(weights_abs))
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / src.name).write_text(text, encoding="utf-8")


def sync_register_patch() -> None:
    """Copy the SAM2 multi-scale registration patch to the model service"""
    src = _template_dir() / "app" / "models" / "emview_sam2_variants.py"
    dest = _xal_root() / "app" / "models" / "emview_sam2_variants.py"
    if not src.is_file():
        if dest.is_file():
            return
        raise BizError(ERR_TASK_FAILED, "Missing emview_sam2_variants.py in the model service")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def normalize_variant_keys(raw_keys: Optional[List[str]]) -> List[str]:
    """Validate and sort the variant key list"""
    by_key = _variant_by_key()
    if not raw_keys:
        default = load_sam2_manifest().get("default_enable_keys") or ["tiny"]
        raw_keys = list(default)
    keys: List[str] = []
    for key in raw_keys:
        k = str(key or "").strip().lower()
        if not k:
            continue
        if k not in by_key:
            raise BizError(ERR_ANNOTATION_INVALID, f"Unknown SAM2 variant: {k}")
        if k not in keys:
            keys.append(k)
    keys.sort(key=lambda x: int(by_key[x].get("rank") or 0))
    return keys


def _weights_info(variant: Dict[str, Any]) -> Dict[str, Any]:
    weights = _sam2_weights_dir() / str(variant["weights_file"])
    if not weights.is_file():
        return {"downloaded": False, "size_mb": 0}
    size_mb = round(weights.stat().st_size / (1024 * 1024), 1)
    return {"downloaded": True, "size_mb": size_mb}


def build_admin_status() -> Dict[str, Any]:
    """SAM2 admin page status: weights / enabled / loaded / GPU"""
    enabled = read_enabled_models()
    loaded = set(xal_server_client.probe_status().get("model_ids") or [])
    default_id = sam2_default_model_id()
    rows = []
    enabled_keys = []
    estimated_vram = 0.0
    for variant in sorted(_variant_rows(), key=lambda v: int(v.get("rank") or 0)):
        key = str(variant["key"])
        model_id = str(variant["model_id"])
        wi = _weights_info(variant)
        in_enabled = model_id in enabled
        if in_enabled:
            enabled_keys.append(key)
            estimated_vram += float(variant.get("estimated_vram_gb") or 0)
        rows.append({
            "key": key,
            "model_id": model_id,
            "display_name": variant.get("display_name") or model_id,
            "rank": variant.get("rank"),
            "estimated_vram_gb": variant.get("estimated_vram_gb"),
            "weights_downloaded": wi["downloaded"],
            "weights_size_mb": wi["size_mb"],
            "in_enabled_list": in_enabled,
            "loaded_on_server": model_id in loaded,
            "is_default": model_id == default_id,
        })
    gpus = xal_server_client.query_gpu_summary()
    xal = xal_server_client.probe_status()
    return {
        "variants": rows,
        "enabled_keys": enabled_keys,
        "default_model_id": default_id,
        "loaded_sam2_model_ids": [mid for mid in _all_sam2_model_ids() if mid in loaded],
        "estimated_sam2_vram_gb": round(estimated_vram, 1),
        "xal_reachable": bool(xal.get("reachable")),
        "xal_models_loaded": int(xal.get("models_loaded") or 0),
        "gpus": gpus,
        "economy_presets": [
            {
                "id": "minimal",
                "label": "Economy mode (recommended for standby)",
                "keys": ["tiny"],
                "note": "Tiny interactive segmentation only; about 1-2 GB of GPU memory together with plant_organelle + yolo11n",
            },
            {
                "id": "balanced",
                "label": "Balanced mode",
                "keys": ["tiny", "small"],
                "note": "Use Tiny for routine labeling, switch to Small temporarily for fine contours",
            },
            {
                "id": "quality",
                "label": "High-accuracy mode",
                "keys": ["tiny", "small", "base_plus"],
                "note": "Suited to complex boundaries; GPU memory use rises noticeably, switch back to economy mode when done",
            },
        ],
        "economy_tip": (
            "The model service keeps all models in enabled_models loaded after startup. "
            "Recommended for standby: plant_organelle_seg + sam2_hiera_tiny + yolo11n_seg (without SAM3 and other SAM2 scales)."
        ),
    }


def economy_standby_model_ids() -> List[str]:
    """Economy standby enabled_models: dedicated detection + SAM2 Tiny + general YOLO"""
    return [
        "plant_organelle_seg",
        sam2_default_model_id(),
        "yolo11n_seg",
    ]


def apply_economy_standby(*, restart_server: bool = True) -> Dict[str, Any]:
    """Write the economy standby enabled_models (SAM2 Tiny only, SAM3 not started) and optionally restart the model service"""
    if not _xal_root().is_dir():
        raise BizError(ERR_TASK_FAILED, f"Model service directory does not exist: {_xal_root()}")

    # Ensure the Tiny SAM2 config and weights are ready
    keys = normalize_variant_keys(["tiny"])
    by_key = _variant_by_key()
    for key in keys:
        variant = by_key[key]
        weights_abs = ensure_variant_assets(variant, download=False)
        sync_variant_yaml(variant, weights_abs)
    sync_register_patch()

    target = economy_standby_model_ids()
    enabled = read_enabled_models()
    sam2_ids = set(_all_sam2_model_ids())
    heavy_optional = {"segment_anything_3", "qwen3vl_grounding_transformers"}
    kept = [mid for mid in enabled if mid not in sam2_ids and mid not in heavy_optional]
    for mid in target:
        if mid not in kept:
            kept.append(mid)
    write_enabled_models(kept)

    reloaded = False
    if restart_server:
        from services.xal_model_sync import _reload_xal_server

        reloaded = _reload_xal_server()

    status = build_admin_status()
    return {
        "enabled_model_ids": kept,
        "reloaded": reloaded,
        "status": status,
    }


SAM3_MODEL_ID = "segment_anything_3"


def _sam3_weights_path() -> Path:
    return _xal_root() / "weights" / "sam3" / "sam3.pt"


def build_sam3_status() -> Dict[str, Any]:
    """SAM3 weights / enabled / loaded status (for the system settings page)"""
    weights = _sam3_weights_path()
    enabled = read_enabled_models()
    xal = xal_server_client.probe_status()
    loaded_ids = set(xal.get("model_ids") or [])
    size_mb = 0.0
    if weights.is_file():
        size_mb = round(weights.stat().st_size / (1024 * 1024), 1)
    yaml_path = _xal_root() / "configs" / "auto_labeling" / "segment_anything_3.yaml"
    return {
        "model_id": SAM3_MODEL_ID,
        "weights_downloaded": weights.is_file(),
        "weights_size_mb": size_mb,
        "weights_path": str(weights),
        "config_synced": yaml_path.is_file(),
        "in_enabled_list": SAM3_MODEL_ID in enabled,
        "loaded_on_server": SAM3_MODEL_ID in loaded_ids,
        "xal_reachable": bool(xal.get("reachable")),
        "xal_models_loaded": int(xal.get("models_loaded") or 0),
        "loaded_model_ids": list(loaded_ids),
        "gpus": xal_server_client.query_gpu_summary(),
        "note": (
            "SAM3 requires segment_anything_3 in enabled_models and a model service restart at Tier C (>=35GB free GPU memory). "
            "Economy standby removes SAM3; the weights path is weights/sam3/sam3.pt in the model service folder."
        ),
    }


def apply_sam3(
    *,
    download_weights: bool = True,
    restart_server: bool = True,
    gpu_tier: str = "C",
) -> Dict[str, Any]:
    """Enable SAM3: check the weights, write enabled_models, restart the model service at Tier C.

    SAM 3 weights are gated; download them yourself (see model-server/README.md).
    """
    weights = _sam3_weights_path()
    if not weights.is_file():
        raise BizError(
            ERR_ANNOTATION_INVALID,
            f"Missing SAM3 weights: {weights}; see model-server/README.md",
        )

    enabled = read_enabled_models()
    if SAM3_MODEL_ID not in enabled:
        enabled.append(SAM3_MODEL_ID)
        write_enabled_models(enabled)

    reloaded = False
    if restart_server:
        from services.xal_model_sync import _reload_xal_server

        reloaded = _reload_xal_server(gpu_tier=gpu_tier or "C")

    status = build_sam3_status()
    return {
        "enabled_model_ids": enabled,
        "reloaded": reloaded,
        "status": status,
    }


def disable_sam3(*, restart_server: bool = True) -> Dict[str, Any]:
    """Disable SAM3: remove segment_anything_3 from enabled_models and optionally restart the model service (frees GPU memory)"""
    enabled = read_enabled_models()
    changed = SAM3_MODEL_ID in enabled
    if changed:
        kept = [mid for mid in enabled if mid != SAM3_MODEL_ID]
        write_enabled_models(kept)
        enabled = kept

    reloaded = False
    if restart_server and changed:
        from services.xal_model_sync import _reload_xal_server

        reloaded = _reload_xal_server()

    status = build_sam3_status()
    return {
        "enabled_model_ids": enabled,
        "reloaded": reloaded,
        "changed": changed,
        "status": status,
    }


def apply_variants(
    variant_keys: List[str],
    *,
    download_missing: bool = True,
    restart_server: bool = True,
) -> Dict[str, Any]:
    """Apply SAM2 variant switches: download weights, write yaml, update enabled_models, optionally restart the model service"""
    if not _xal_root().is_dir():
        raise BizError(ERR_TASK_FAILED, f"Model service directory does not exist: {_xal_root()}")
    keys = normalize_variant_keys(variant_keys)
    by_key = _variant_by_key()
    selected_ids = [str(by_key[k]["model_id"]) for k in keys]

    downloaded: List[str] = []
    for key in keys:
        variant = by_key[key]
        weights_abs = ensure_variant_assets(variant, download=download_missing)
        sync_variant_yaml(variant, weights_abs)
        downloaded.append(str(variant["weights_file"]))

    sync_register_patch()

    enabled = read_enabled_models()
    sam2_ids = set(_all_sam2_model_ids())
    kept = [mid for mid in enabled if mid not in sam2_ids]
    for mid in selected_ids:
        if mid not in kept:
            kept.append(mid)
    write_enabled_models(kept)

    reloaded = False
    if restart_server:
        from services.xal_model_sync import _reload_xal_server

        reloaded = _reload_xal_server()

    status = build_admin_status()
    return {
        "applied_keys": keys,
        "enabled_model_ids": selected_ids,
        "downloaded_weights": downloaded,
        "reloaded": reloaded,
        "status": status,
    }
