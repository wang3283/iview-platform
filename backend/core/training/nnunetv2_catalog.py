"""nnUNet v2 training catalog: semantic segmentation tasks, 2D configurations, cross-validation folds.

Reference: https://github.com/mic-dkfz/nnUNet
"""
from __future__ import annotations

import shutil
from typing import Any, Dict, List, Optional

DEFAULT_TASK = "nnunetv2_seg"
DEFAULT_CONFIGURATION = "2d"
DEFAULT_FOLD = 0

# nnUNet v2 preset trainers (-tr argument), mapped from num_epochs
EPOCH_TRAINER_TIERS = (1, 5, 10, 20, 50, 100, 250, 500, 750, 2000, 4000, 8000)

# nnUNet v2 configurations (2D is the main one for 2D EM images)
CONFIGURATIONS: Dict[str, Dict[str, Any]] = {
    "2d": {
        "code": "2d",
        "label_zh": "2D U-Net (recommended)",
        "label_en": "2D U-Net (recommended)",
        "enabled": True,
        "desc_zh": "Semantic segmentation on 2D EM slices; best match for iView.",
        "desc_en": "Semantic segmentation on 2D EM slices; best match for iView.",
        "cli_example": (
            "nnUNetv2_plan_and_preprocess -d 901 --verify_dataset_integrity\n"
            "nnUNetv2_train 901 2d 0"
        ),
    },
    "3d_fullres": {
        "code": "3d_fullres",
        "label_zh": "3D full resolution",
        "label_en": "3D full resolution",
        "enabled": False,
        "desc_zh": "Requires volumetric stacks; iView exports 2D only.",
        "desc_en": "Requires volumetric stacks; iView exports 2D only.",
        "cli_example": "nnUNetv2_train 901 3d_fullres 0",
    },
}

TASKS: Dict[str, Dict[str, Any]] = {
    "nnunetv2_seg": {
        "code": "nnunetv2_seg",
        "infer_type": "nnunet_seg",
        "label_zh": "Semantic Segmentation",
        "label_en": "Semantic Segmentation",
        "enabled": True,
        "default_configuration": "2d",
        "desc_zh": "Multi-class pixel masks rasterized from polygon annotations.",
        "desc_en": "Multi-class pixel masks rasterized from polygon annotations.",
    },
}

NNUNET_PREFIX = "nnunetv2_"


def is_nnunet_task(model_type: Optional[str]) -> bool:
    """Whether model_type belongs to the nnUNet v2 training pipeline"""
    code = (model_type or "").strip()
    return code.startswith(NNUNET_PREFIX) or code in TASKS


def resolve_task_code(model_type: Optional[str]) -> str:
    """Normalize model_type to an nnUNet catalog task code"""
    code = (model_type or DEFAULT_TASK).strip()
    if code in TASKS:
        return code
    if code.startswith(NNUNET_PREFIX):
        return code
    return DEFAULT_TASK


def allocate_dataset_id(training_id: str) -> int:
    """Allocate an nnUNet dataset ID for one training job (900-989, avoiding clashes with manually created datasets)"""
    import hashlib
    digest = hashlib.md5(training_id.encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 90
    return 900 + bucket


def dataset_folder_name(dataset_id: int, suffix: str = "EMview") -> str:
    """nnUNet dataset folder name DatasetXXX_Name"""
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in suffix)[:40]
    return f"Dataset{dataset_id:03d}_{safe or 'EMview'}"


def check_nnunet_cli_available() -> Dict[str, Any]:
    """Check whether the nnUNet v2 CLI is available (does not run training)"""
    plan_bin = shutil.which("nnUNetv2_plan_and_preprocess")
    train_bin = shutil.which("nnUNetv2_train")
    available = bool(plan_bin and train_bin)
    return {
        "available": available,
        "plan_preprocess_bin": plan_bin,
        "train_bin": train_bin,
        "hint_zh": (
            "nnUNet v2 CLI detected."
            if available else
            "nnUNet v2 not installed. pip install nnunetv2 on the training server."
        ),
        "hint_en": (
            "nnUNet v2 CLI detected."
            if available else
            "nnUNet v2 not installed. pip install nnunetv2 on the training server."
        ),
    }


def patch_nnunet_compile_env(env: Dict[str, str]) -> Dict[str, str]:
    """Inject the nnUNet_compile environment variable from config.NNUNET_COMPILE

    nnUNet v2 uses torch.compile by default; set it to f to disable when gcc/triton misbehave on the server.
    """
    import config

    compile_enabled = bool(getattr(config, "NNUNET_COMPILE", False))
    if not compile_enabled:
        env["nnUNet_compile"] = "f"
    return env


def _build_training_devices() -> tuple:
    """Training device options (nnUNet -device: cpu / cuda / cuda:0)"""
    devices: List[Dict[str, Any]] = [{
        "value": "cpu",
        "label_zh": "CPU (debug / no GPU)",
        "label_en": "CPU (debug / no GPU)",
    }]
    default_device = "cpu"
    try:
        import torch
        if torch.cuda.is_available():
            count = int(torch.cuda.device_count())
            for idx in range(count):
                try:
                    name = torch.cuda.get_device_name(idx)
                except Exception:
                    name = f"CUDA:{idx}"
                val = "cuda" if idx == 0 else f"cuda:{idx}"
                devices.append({
                    "value": val,
                    "label_zh": f"GPU {idx} ({name})",
                    "label_en": f"GPU {idx} ({name})",
                })
            default_device = "cuda"
    except Exception:
        pass
    return devices, default_device


def resolve_trainer_for_epochs(num_epochs: Optional[Any]) -> Optional[str]:
    """Map the desired epoch count to an nnUNet -tr trainer class name (v2.7 has no -num_epochs argument)"""
    if num_epochs is None:
        return None
    try:
        ne = int(num_epochs)
    except (TypeError, ValueError):
        return None
    if ne <= 0:
        return None
    for tier in EPOCH_TRAINER_TIERS:
        if tier >= ne:
            return f"nnUNetTrainer_{tier}epochs"
    return f"nnUNetTrainer_{EPOCH_TRAINER_TIERS[-1]}epochs"


def build_catalog() -> Dict[str, Any]:
    """nnUNet v2 training catalog for the front end"""
    tasks: List[Dict[str, Any]] = []
    for code, meta in TASKS.items():
        configs = []
        for cfg_code, cfg in CONFIGURATIONS.items():
            configs.append({
                "code": cfg_code,
                "label_zh": cfg["label_zh"],
                "label_en": cfg["label_en"],
                "enabled": cfg["enabled"],
                "desc_zh": cfg["desc_zh"],
                "desc_en": cfg["desc_en"],
                "cli_example": cfg.get("cli_example"),
            })
        tasks.append({
            "code": code,
            "label_zh": meta["label_zh"],
            "label_en": meta["label_en"],
            "enabled": meta["enabled"],
            "default_configuration": meta.get("default_configuration", DEFAULT_CONFIGURATION),
            "desc_zh": meta["desc_zh"],
            "desc_en": meta["desc_en"],
            "configurations": configs,
        })
    devices, default_device = _build_training_devices()
    cli = check_nnunet_cli_available()
    folds = [{"value": i, "label_zh": f"Fold {i}", "label_en": f"Fold {i}"} for i in range(5)]
    folds.append({"value": "all", "label_zh": "All folds", "label_en": "All folds"})
    return {
        "framework": "nnunetv2",
        "default_task": DEFAULT_TASK,
        "default_configuration": DEFAULT_CONFIGURATION,
        "default_fold": DEFAULT_FOLD,
        "default_device": default_device,
        "devices": devices,
        "folds": folds,
        "tasks": tasks,
        "cli_status": cli,
        "python_example": (
            "# Typical nnUNet v2 workflow\n"
            "export nnUNet_raw=/path/to/nnUNet_raw\n"
            "export nnUNet_preprocessed=/path/to/nnUNet_preprocessed\n"
            "export nnUNet_results=/path/to/nnUNet_results\n"
            "nnUNetv2_plan_and_preprocess -d 901 --verify_dataset_integrity\n"
            "nnUNetv2_train 901 2d 0"
        ),
    }


def normalize_train_params(
    task_code: str,
    parameter_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge nnUNet v2 default hyperparameters with the user config"""
    code = resolve_task_code(task_code)
    task = TASKS.get(code)
    if not task:
        raise ValueError(f"unsupported nnUNet task: {task_code}")
    if not task.get("enabled"):
        raise ValueError(f"task not enabled: {task_code}")
    params = dict(parameter_config or {})
    params["framework"] = "nnunetv2"
    params["task_code"] = code
    cfg = (params.get("configuration") or DEFAULT_CONFIGURATION).strip()
    if cfg not in CONFIGURATIONS or not CONFIGURATIONS[cfg].get("enabled"):
        cfg = DEFAULT_CONFIGURATION
    params["configuration"] = cfg
    fold = params.get("fold", DEFAULT_FOLD)
    if fold != "all":
        try:
            fold = int(fold)
        except (TypeError, ValueError):
            fold = DEFAULT_FOLD
        fold = max(0, min(4, fold))
    params["fold"] = fold
    params.setdefault("num_epochs", None)
    trainer = params.get("trainer") or resolve_trainer_for_epochs(params.get("num_epochs"))
    if trainer:
        params["trainer"] = trainer
    params.setdefault("verify_dataset_integrity", True)
    params.setdefault("continue_training", False)
    params["infer_type"] = task.get("infer_type")
    return params
