"""Unified inference device resolution: auto -> cuda:0 -> mps -> cpu."""
from typing import Optional


def resolve_torch_device(preferred: Optional[str] = None) -> str:
    """Choose the torch/ultralytics device string from config and hardware

    Args:
        preferred: auto / mps / cuda / cuda:0 / cpu; if empty, read config.AI_DEVICE

    Returns:
        device string for YOLO.predict(device=...) and similar
    """
    import config

    pref = (preferred or getattr(config, "AI_DEVICE", "auto") or "auto").strip().lower()

    try:
        import torch
    except Exception:
        return "cpu"

    def _cuda_ok() -> bool:
        return bool(torch.cuda.is_available())

    def _mps_ok() -> bool:
        mps = getattr(torch.backends, "mps", None)
        return bool(mps and mps.is_available())

    if pref != "auto":
        if pref == "mps":
            if not _mps_ok():
                raise RuntimeError("device=mps was specified, but MPS is not available in this environment")
            return "mps"
        if pref.startswith("cuda"):
            if not _cuda_ok():
                raise RuntimeError(f"device={pref} was specified, but CUDA is not available in this environment")
            return pref if ":" in pref else "cuda:0"
        if pref == "cpu":
            return "cpu"
        if pref.isdigit():
            if not _cuda_ok():
                raise RuntimeError(f"device={pref} was specified, but CUDA is not available in this environment")
            return pref
        raise ValueError(f"Unsupported AI_DEVICE: {preferred}")

    if _cuda_ok():
        return "cuda:0"
    if _mps_ok():
        return "mps"
    return "cpu"
