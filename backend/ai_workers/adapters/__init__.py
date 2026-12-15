from .base import BaseSegmenter, ObjectDict
from .mock import MockSegmenter
from .nnunet_seg import NnunetSegSegmenter
from .sam2 import Sam2Segmenter
from .yolo_seg import YoloSegSegmenter

ADAPTER_REGISTRY = {
    "mock": MockSegmenter,
    "yolo_seg": YoloSegSegmenter,
    "nnunet_seg": NnunetSegSegmenter,
    "sam2": Sam2Segmenter,
}


def mock_allowed() -> bool:
    """Mock inference is only available in the test environment (TRAINING_ALLOW_MOCK=True)"""
    import config
    return bool(getattr(config, "TRAINING_ALLOW_MOCK", False))


def segmentation_infer_type(model_type: str) -> str:
    """Model type -> segmentation inference adapter key; raises ValueError when segmentation inference is not supported

    Args:
        model_type: model_version.model_type
    """
    from core.training.nnunetv2_catalog import is_nnunet_task
    from core.training.yolo26_catalog import TASKS, resolve_task_code

    raw = (model_type or "").strip()
    if not raw:
        raise ValueError("Model type is empty, cannot run inference")
    if is_nnunet_task(raw):
        return "nnunet_seg"
    if raw == "mock":
        if not mock_allowed():
            raise ValueError("Mock inference is only available in the test environment")
        return "mock"
    code = resolve_task_code(raw)
    task = TASKS.get(code)
    if task is not None:
        infer_type = task.get("infer_type")
        if infer_type == "yolo_cls":
            raise ValueError(f"Classification model ({raw}) outputs whole-image classes and is not available for segmentation inference")
        if not infer_type:
            raise ValueError(f"Model type {raw} has no inference adapter yet")
        return infer_type
    if raw in ADAPTER_REGISTRY and raw != "mock":
        return raw
    raise ValueError(f"Unknown model type: {raw}")


def supports_segmentation_inference(model_type: str) -> bool:
    """Whether the model type can be used for segmentation inference (for filtering the model list)"""
    try:
        segmentation_infer_type(model_type)
        return True
    except ValueError:
        return False


def _build_local_segmenter(model_type: str,
                           weights_path: str = None,
                           conf: float = 0.3,
                           **kwargs) -> BaseSegmenter:
    """Create a local PyTorch / mock segmenter (not through Triton)"""
    infer_type = segmentation_infer_type(model_type)
    return ADAPTER_REGISTRY[infer_type](weights_path=weights_path, conf=conf)


def build_segmenter(model_type: str, weights_path: str = None, conf: float = 0.3,
                    **kwargs) -> BaseSegmenter:
    """Create a segmenter from the model type; Triton wrapping is preferred in auto/triton mode

    Args:
        model_type: model type code
        weights_path: weights path
        conf: confidence threshold
        **kwargs: passed through to specific adapters (e.g. pixel_size_nm of QuantEM)

    Returns:
        BaseSegmenter subclass instance
    """
    from core.training.nnunetv2_catalog import is_nnunet_task

    segmentation_infer_type(model_type)
    if is_nnunet_task(model_type):
        return _build_local_segmenter(model_type, weights_path=weights_path, conf=conf)
    return _build_local_segmenter(model_type, weights_path=weights_path, conf=conf, **kwargs)


__all__ = [
    "BaseSegmenter",
    "ObjectDict",
    "build_segmenter",
    "_build_local_segmenter",
    "mock_allowed",
    "segmentation_infer_type",
    "supports_segmentation_inference",
    "ADAPTER_REGISTRY",
]
