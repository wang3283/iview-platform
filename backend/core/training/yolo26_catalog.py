"""YOLO26 training catalog: task types, pretrained weights, default hyperparameters and capability notes.

Reference: https://docs.ultralytics.com/models/yolo26/
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

# Size tiers (consistent with official mAP / parameter-count trends; EM use is mainly segmentation)
SIZE_META: Dict[str, Dict[str, Any]] = {
    "n": {
        "label": "Nano",
        "speed": "Fastest",
        "params": "Fewest",
        "hint_zh": "Fastest, smallest; good for quick trials and CPU/edge.",
        "hint_en": "Fastest, smallest; good for quick trials and CPU/edge.",
    },
    "s": {
        "label": "Small",
        "speed": "Fast",
        "params": "Fewer",
        "hint_zh": "Balanced speed and accuracy.",
        "hint_en": "Balanced speed and accuracy.",
    },
    "m": {
        "label": "Medium",
        "speed": "Medium",
        "params": "Medium",
        "hint_zh": "Default EM training size; higher accuracy, suited to a dual-GPU server.",
        "hint_en": "Default EM training size; higher accuracy, suited to a dual-GPU server.",
    },
    "l": {
        "label": "Large",
        "speed": "Slower",
        "params": "More",
        "hint_zh": "High accuracy; needs more VRAM and time.",
        "hint_en": "High accuracy; needs more VRAM and time.",
    },
    "x": {
        "label": "XLarge",
        "speed": "Slowest",
        "params": "Most",
        "hint_zh": "Best accuracy; use with ample GPU resources.",
        "hint_en": "Best accuracy; use with ample GPU resources.",
    },
}

SIZES: List[str] = ["n", "s", "m", "l", "x"]

DEFAULT_TASK = "yolo26_seg"
DEFAULT_SIZE = "m"
DEFAULT_IMGSZ = 1280
DEFAULT_EPOCHS = 200
DEFAULT_BATCH = 8
DEFAULT_WORKERS = 8
DEFAULT_PATIENCE = 50
DEFAULT_LR = 0.01

# Ultralytics parameters set explicitly in the manual EM instance segmentation training.
# Unset ones (translate/scale/mixup etc.) keep the Ultralytics defaults.
EM_TRAIN_DEFAULTS: Dict[str, Any] = {
    "nbs": 64,
    "max_det": 500,
    "overlap_mask": False,
    "mask_ratio": 2,
    "hsv_h": 0.0,
    "hsv_s": 0.0,
    "hsv_v": 0.2,
    "degrees": 180.0,
    "flipud": 0.5,
    "fliplr": 0.5,
    "mosaic": 0.5,
    "close_mosaic": 20,
    "amp": True,
    "plots": True,
}

# Task definitions: code aligns with Ultralytics weight suffix, inference adapter and dataset export mode
TASKS: Dict[str, Dict[str, Any]] = {
    "yolo26_seg": {
        "code": "yolo26_seg",
        "infer_type": "yolo_seg",
        "ultra_suffix": "-seg",
        "export_mode": "seg",
        "label_zh": "Instance Segmentation",
        "label_en": "Instance Segmentation",
        "enabled": True,
        "default_imgsz": 1280,
        "desc_zh": "Polygon masks for organelle outlines (primary EM use case).",
        "desc_en": "Polygon masks for organelle outlines (primary EM use case).",
        "cli_example": "yolo train model=yolo26m-seg.pt data=data.yaml epochs=200 imgsz=1280 batch=8",
    },
    "yolo26_detect": {
        "code": "yolo26_detect",
        "infer_type": "yolo_seg",
        "ultra_suffix": "",
        "export_mode": "detect",
        "label_zh": "Object Detection",
        "label_en": "Object Detection",
        "enabled": True,
        "default_imgsz": 1280,
        "desc_zh": "Bounding-box detection; boxes derived from polygons.",
        "desc_en": "Bounding-box detection; boxes derived from polygons.",
        "cli_example": "yolo train model=yolo26s.pt data=data.yaml epochs=100 imgsz=1280",
    },
    "yolo26_cls": {
        "code": "yolo26_cls",
        "infer_type": "yolo_cls",
        "ultra_suffix": "-cls",
        "export_mode": "cls",
        "label_zh": "Classification",
        "label_en": "Classification",
        "enabled": True,
        "default_imgsz": 224,
        "desc_zh": "Whole-image class; folder layout by dominant class per image.",
        "desc_en": "Whole-image class; folder layout by dominant class per image.",
        "cli_example": "yolo train model=yolo26s-cls.pt data=path/to/cls data epochs=100 imgsz=224",
    },
    "yolo26_pose": {
        "code": "yolo26_pose",
        "infer_type": None,
        "ultra_suffix": "-pose",
        "export_mode": None,
        "label_zh": "Pose",
        "label_en": "Pose",
        "enabled": False,
        "default_imgsz": 640,
        "desc_zh": "Requires keypoint labels; online export not supported yet.",
        "desc_en": "Requires keypoint labels; online export not supported yet.",
        "cli_example": "yolo train model=yolo26s-pose.pt data=coco-pose.yaml epochs=100 imgsz=640",
    },
    "yolo26_obb": {
        "code": "yolo26_obb",
        "infer_type": None,
        "ultra_suffix": "-obb",
        "export_mode": None,
        "label_zh": "OBB",
        "label_en": "OBB",
        "enabled": False,
        "default_imgsz": 1024,
        "desc_zh": "Requires OBB labels; not supported in this release.",
        "desc_en": "Requires OBB labels; not supported in this release.",
        "cli_example": "yolo train model=yolo26s-obb.pt data=dota.yaml epochs=100 imgsz=1024",
    },
    "yolo26_sem": {
        "code": "yolo26_sem",
        "infer_type": None,
        "ultra_suffix": "-sem",
        "export_mode": None,
        "label_zh": "Semantic Segmentation",
        "label_en": "Semantic Segmentation",
        "enabled": False,
        "default_imgsz": 1024,
        "desc_zh": "Requires semantic masks; not supported in this release.",
        "desc_en": "Requires semantic masks; not supported in this release.",
        "cli_example": "yolo train model=yolo26s-sem.pt data=cityscapes.yaml epochs=100 imgsz=1024",
    },
}

# Legacy task types
LEGACY_TYPE_MAP = {
    "yolo_seg": "yolo26_seg",
    "yolo": "yolo26_detect",
    "yolov8_seg": "yolo26_seg",
}


def resolve_task_code(model_type: Optional[str]) -> str:
    """Normalize model_type to a catalog task code"""
    code = (model_type or DEFAULT_TASK).strip()
    return LEGACY_TYPE_MAP.get(code, code)


def weight_filename(task_code: str, size: str) -> str:
    """Ultralytics pretrained weights file name, e.g. yolo26s-seg.pt"""
    task = TASKS.get(task_code)
    if not task:
        raise ValueError(f"unknown task: {task_code}")
    sz = size if size in SIZES else DEFAULT_SIZE
    suffix = task.get("ultra_suffix") or ""
    return f"yolo26{sz}{suffix}.pt"


def _build_training_devices() -> tuple:
    """Training device options and default (Ultralytics device: cpu or GPU index 0/1/...)"""
    devices: List[Dict[str, Any]] = [{
        "value": "cpu",
        "label_zh": "CPU (slow; for debugging or no GPU)",
        "label_en": "CPU (slow; for debugging or no GPU)",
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
                devices.append({
                    "value": str(idx),
                    "label_zh": f"GPU {idx} ({name})",
                    "label_en": f"GPU {idx} ({name})",
                })
            default_device = "0"
            if count >= 2:
                devices.append({
                    "value": "0,1",
                    "label_zh": "GPU 0+1 (dual)",
                    "label_en": "GPU 0+1 (dual)",
                })
                default_device = "0,1"
    except Exception:
        pass
    return devices, default_device


def build_catalog() -> Dict[str, Any]:
    """Full catalog for the front end"""
    tasks: List[Dict[str, Any]] = []
    for code, meta in TASKS.items():
        sizes = []
        for sz in SIZES:
            sm = SIZE_META[sz]
            sizes.append({
                "size": sz,
                "label": sm["label"],
                "weight": weight_filename(code, sz),
                "hint_zh": sm["hint_zh"],
                "hint_en": sm["hint_en"],
            })
        tasks.append({
            "code": code,
            "label_zh": meta["label_zh"],
            "label_en": meta["label_en"],
            "enabled": meta["enabled"],
            "default_imgsz": meta["default_imgsz"],
            "desc_zh": meta["desc_zh"],
            "desc_en": meta["desc_en"],
            "cli_example": meta["cli_example"],
            "sizes": sizes,
        })
    devices, default_device = _build_training_devices()
    return {
        "default_task": DEFAULT_TASK,
        "default_size": DEFAULT_SIZE,
        "default_imgsz": DEFAULT_IMGSZ,
        "default_epochs": DEFAULT_EPOCHS,
        "default_batch": DEFAULT_BATCH,
        "default_workers": DEFAULT_WORKERS,
        "default_patience": DEFAULT_PATIENCE,
        "default_lr": DEFAULT_LR,
        "default_device": default_device,
        "em_train_defaults": EM_TRAIN_DEFAULTS,
        "devices": devices,
        "sizes_meta": SIZE_META,
        "tasks": tasks,
        "python_example": (
            'from ultralytics import YOLO\n'
            'model = YOLO("yolo26m-seg.pt")\n'
            'model.train(data="data.yaml", epochs=200, imgsz=1280, batch=8)'
        ),
    }


def normalize_train_params(
    task_code: str,
    size: str,
    parameter_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Merge default hyperparameters with user config"""
    task = TASKS.get(resolve_task_code(task_code))
    if not task:
        raise ValueError(f"unsupported task: {task_code}")
    if not task.get("enabled"):
        raise ValueError(f"task not enabled: {task_code}")
    params = dict(parameter_config or {})
    sz = (params.get("size") or size or DEFAULT_SIZE).lower()
    if sz not in SIZES:
        sz = DEFAULT_SIZE
    params["size"] = sz
    params.setdefault("epochs", DEFAULT_EPOCHS)
    params.setdefault("batch_size", DEFAULT_BATCH)
    params.setdefault("lr", DEFAULT_LR)
    params.setdefault("imgsz", task.get("default_imgsz") or DEFAULT_IMGSZ)
    params.setdefault("patience", DEFAULT_PATIENCE)
    params.setdefault("workers", DEFAULT_WORKERS)
    for key, val in EM_TRAIN_DEFAULTS.items():
        params.setdefault(key, val)
    params["task_code"] = task["code"]
    params["export_mode"] = task["export_mode"]
    params["infer_type"] = task["infer_type"]
    params["base_weights"] = weight_filename(task["code"], sz)
    return params
