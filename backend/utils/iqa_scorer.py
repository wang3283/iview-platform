# Image quality IQA scoring (heuristic + optional weights)
# JSON calibration weights supported
# Metric MLP deep learning forward pass
"""Image quality scoring: heuristic / JSON calibration / PyTorch MLP."""
import json
import os
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

import config
from utils.image_io import imread_bgr
from utils.log_util import get_logger

logger = get_logger("iqa_scorer")

_BACK_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_MLP_CACHE: Dict[str, Any] = {}


def _resolve_iqa_path(path: Optional[str]) -> Optional[str]:
    """Resolve the IQA weights/calibration file path"""
    rel = path or ""
    if not rel:
        return None
    if os.path.isabs(rel) and os.path.isfile(rel):
        return rel
    candidate = os.path.join(_BACK_ROOT, rel)
    if os.path.isfile(candidate):
        return candidate
    return None


def _heuristic_score(metrics: Dict[str, float],
                     weights: Optional[Dict[str, float]] = None,
                     bias: float = 0.0) -> float:
    """Empirically weighted IQA score based on QC metrics"""
    w = weights or {
        "sharpness_score": 0.5,
        "contrast_score": 0.25,
        "brightness_score": 0.15,
        "noise_score": 0.1,
    }
    total = 0.0
    weight_sum = 0.0
    for key, coef in w.items():
        val = metrics.get(key)
        if val is None:
            continue
        total += float(val) * float(coef)
        weight_sum += float(coef)
    if weight_sum <= 0:
        return 0.0
    raw = total / weight_sum + float(bias)
    return max(0.0, min(1.0, raw))


def _compute_metrics_from_image(abs_path: str) -> Dict[str, float]:
    """Compute QC metrics directly from the image (when no ImageQuality record exists)"""
    bgr = imread_bgr(abs_path)
    if bgr is None:
        return {}
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast = float(gray.std())
    brightness = float(gray.mean())
    denoised = cv2.fastNlMeansDenoising(gray, None, 3, 7, 21)
    noise = float(denoised.std() - contrast)
    return {
        "sharpness_score": min(1.0, laplacian_var / 500.0),
        "contrast_score": min(1.0, contrast / 80.0),
        "brightness_score": 1.0 - abs(brightness - 127) / 127,
        "noise_score": max(0.0, 1.0 - abs(noise) / 20.0),
    }


def _load_iqa_spec(abs_path: str) -> Optional[Dict[str, Any]]:
    """Load the IQA calibration JSON or PyTorch weights bundle"""
    if abs_path.lower().endswith(".json"):
        with open(abs_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            return data
        return None
    try:
        import torch
        state = torch.load(abs_path, map_location="cpu", weights_only=False)
        if isinstance(state, dict):
            return state
    except TypeError:
        import torch
        state = torch.load(abs_path, map_location="cpu")
        if isinstance(state, dict):
            return state
    except Exception as exc:
        logger.warning("Failed to load IQA weights: %s", exc)
    return None


def _metrics_vector(metrics: Dict[str, float],
                    keys: List[str]) -> Optional[np.ndarray]:
    """Convert the metrics dict into a model input vector"""
    vals = []
    for key in keys:
        if metrics.get(key) is None:
            return None
        vals.append(float(metrics[key]))
    return np.asarray(vals, dtype=np.float32)


def _run_mlp_score(metrics: Dict[str, float],
                   spec: Dict[str, Any],
                   cache_key: str) -> Optional[float]:
    """Run the metric MLP forward pass"""
    try:
        import torch
        import torch.nn as nn
    except ImportError:
        return None

    keys = spec.get("input_keys") or [
        "sharpness_score",
        "contrast_score",
        "brightness_score",
        "noise_score",
    ]
    vec = _metrics_vector(metrics, keys)
    if vec is None:
        return None

    if cache_key not in _MLP_CACHE:
        class IqaMetricsMLP(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.net = nn.Sequential(
                    nn.Linear(len(keys), 16),
                    nn.ReLU(),
                    nn.Linear(16, 8),
                    nn.ReLU(),
                    nn.Linear(8, 1),
                    nn.Sigmoid(),
                )

            def forward(self, x: torch.Tensor) -> torch.Tensor:
                return self.net(x).squeeze(-1)

        model = IqaMetricsMLP()
        state = spec.get("state_dict")
        if not state:
            return None
        model.load_state_dict(state)
        model.eval()
        _MLP_CACHE[cache_key] = model

    model = _MLP_CACHE[cache_key]
    with torch.no_grad():
        x = torch.from_numpy(vec).unsqueeze(0)
        out = model(x)
        return float(out.item())


def score_image(abs_path: str,
                quality_metrics: Optional[Dict[str, float]] = None,
                model_id: str = "iqa-baseline-v1") -> Dict[str, Any]:
    """Compute the IQA score

    Args:
        abs_path: absolute image path
        quality_metrics: existing QC metrics (optional)
        model_id: model version identifier (a weights bundle may override it)

    Returns:
        {iqa_score, iqa_model_id, fallback, method, notes}
    """
    metrics = dict(quality_metrics or {})
    if not metrics:
        metrics = _compute_metrics_from_image(abs_path)

    dl_path = _resolve_iqa_path(getattr(config, "IQA_DL_WEIGHTS", None))
    if dl_path:
        dl_spec = _load_iqa_spec(dl_path)
        if dl_spec and dl_spec.get("method") == "mlp":
            mlp_score = _run_mlp_score(metrics, dl_spec, dl_path)
            if mlp_score is not None:
                return {
                    "iqa_score": max(0.0, min(1.0, mlp_score)),
                    "iqa_model_id": dl_spec.get("model_id") or model_id,
                    "fallback": False,
                    "method": "model",
                    "notes": dl_spec.get("notes") or "metrics MLP forward",
                }

    cal_path = _resolve_iqa_path(getattr(config, "IQA_WEIGHTS", None))
    if cal_path:
        spec = _load_iqa_spec(cal_path)
        if spec and spec.get("method") == "calibrated":
            cal_weights = spec.get("weights") or {}
            bias = float(spec.get("bias") or 0.0)
            score = _heuristic_score(metrics, cal_weights, bias)
            return {
                "iqa_score": score,
                "iqa_model_id": spec.get("model_id") or model_id,
                "fallback": False,
                "method": "calibrated",
                "notes": spec.get("notes") or f"calibration {spec.get('version', 'v1')}",
            }

    score = _heuristic_score(metrics)
    return {
        "iqa_score": score,
        "iqa_model_id": model_id,
        "fallback": True,
        "method": "heuristic",
        "notes": "weighted sharpness/contrast/brightness/noise",
    }
