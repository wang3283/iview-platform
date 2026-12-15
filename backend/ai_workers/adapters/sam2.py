# SAM2 adapter with weights and automatic mask generation
# Raise on missing weights/config or load failure; fall back to mock only in test environments (TRAINING_ALLOW_MOCK)
"""SAM2 segmentation adapter: prefers the official sam2 package, falls back to MockSegmenter when unavailable."""
import os
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

import config
from utils.image_io import imread_bgr
from utils.log_util import get_logger

from .base import BaseSegmenter, ObjectDict
from .mock import MockSegmenter

logger = get_logger("sam2_adapter")

_BACK_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _resolve_weights(path: Optional[str]) -> Optional[str]:
    """Resolve the absolute path of the SAM2 weights"""
    rel = path or getattr(config, "SAM2_CHECKPOINT", "")
    if not rel:
        return None
    if os.path.isabs(rel) and os.path.isfile(rel):
        return rel
    for candidate in (
        os.path.join(_BACK_ROOT, rel),
        os.path.join(_BACK_ROOT, config.AI_MODEL_DIR, os.path.basename(rel)),
    ):
        if os.path.isfile(candidate):
            return candidate
    return None


def _resolve_model_cfg(cfg: Optional[str]) -> Optional[str]:
    """Resolve the SAM2 Hydra config name (used by build_sam2, not an absolute path)"""
    rel = cfg or getattr(config, "SAM2_MODEL_CFG", "")
    if not rel:
        return None
    # Already a Hydra path relative to the package
    if not rel.startswith("static/") and not os.path.isabs(rel):
        try:
            import sam2
            in_pkg = os.path.join(os.path.dirname(sam2.__file__), rel)
            if os.path.isfile(in_pkg):
                return rel
        except Exception:
            pass
    # Map offline static/ yaml files to standard in-package Hydra names
    base = os.path.basename(rel)
    hydra_name = f"configs/sam2.1/{base}"
    try:
        import sam2
        in_pkg = os.path.join(os.path.dirname(sam2.__file__), hydra_name)
        if os.path.isfile(in_pkg):
            return hydra_name
    except Exception:
        pass
    static_abs = os.path.join(_BACK_ROOT, rel) if rel.startswith("static/") else rel
    if os.path.isfile(static_abs):
        return hydra_name
    return None


def _mask_to_polygon(mask: np.ndarray) -> Tuple[List[List[float]], List[float]]:
    """Convert a binary mask to polygon and bbox"""
    mask_u8 = (mask.astype(np.uint8) * 255)
    contours, _ = cv2.findContours(mask_u8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return [], [0, 0, 0, 0]
    cnt = max(contours, key=cv2.contourArea)
    if cv2.contourArea(cnt) < 10:
        return [], [0, 0, 0, 0]
    x, y, w, h = cv2.boundingRect(cnt)
    polygon = [[float(p[0][0]), float(p[0][1])] for p in cnt]
    return polygon, [float(x), float(y), float(w), float(h)]


class Sam2Segmenter(BaseSegmenter):
    """SAM2 (Segment Anything 2) adapter

    - Without prompts, uses SAM2AutomaticMaskGenerator for automatic segmentation
    - Point/box prompts can be passed via prompts (SAM2ImagePredictor)
    - Falls back to MockSegmenter when the sam2 package or weights are missing (fallback_mode=True)
    """

    def __init__(self, weights_path: Optional[str] = None, conf: float = 0.3,
                 prompts: Optional[list] = None):
        super().__init__(weights_path=weights_path, conf=conf)
        self.prompts = prompts or []
        self._model = None
        self._mask_generator = None
        self._predictor = None
        self._fallback: Optional[MockSegmenter] = None
        from utils.device_util import resolve_torch_device
        self._device = resolve_torch_device(getattr(config, "AI_DEVICE", None))

    @property
    def fallback_mode(self) -> bool:
        """Whether running in mock fallback mode"""
        return self._fallback is not None

    @property
    def engine(self) -> str:
        """Inference engine identifier: sam2 / mock"""
        return "mock" if self.fallback_mode else "sam2"

    def _fail(self, reason: str) -> None:
        """Load failure: fall back to mock in test environments, raise in production (no fake results)"""
        if getattr(config, "TRAINING_ALLOW_MOCK", False):
            logger.warning("%s, falling back to MockSegmenter in test environment", reason)
            self._fallback = MockSegmenter(weights_path=None, conf=self.conf)
            return
        raise RuntimeError(reason)

    def load(self) -> None:
        """Load SAM2 weights; raise on failure (fall back to mock in test environments)"""
        if self._model is not None or self._fallback is not None:
            return
        weights = _resolve_weights(self.weights_path)
        cfg_path = _resolve_model_cfg(getattr(config, "SAM2_MODEL_CFG", None))
        if not weights or not os.path.isfile(weights):
            self._fail(f"SAM2 weights not found weights={weights}")
            return
        if not cfg_path:
            self._fail("SAM2 config yaml not found")
            return
        try:
            import torch
            from sam2.build_sam import build_sam2
            if self._device.startswith("cuda") and not torch.cuda.is_available():
                self._device = "cpu"
            self._model = build_sam2(cfg_path, weights, device=self._device)
            if self.prompts:
                from sam2.sam2_image_predictor import SAM2ImagePredictor
                self._predictor = SAM2ImagePredictor(self._model)
            else:
                from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
                pps = int(getattr(config, "SAM2_POINTS_PER_SIDE", 16))
                self._mask_generator = SAM2AutomaticMaskGenerator(
                    self._model,
                    points_per_side=pps,
                    pred_iou_thresh=float(self.conf),
                    stability_score_thresh=0.92,
                )
            logger.info("SAM2 loaded weights=%s device=%s", weights, self._device)
        except Exception as exc:
            self._fail(f"SAM2 load failed: {exc}")

    def predict(self, image_path: str) -> List[ObjectDict]:
        """Run SAM2 inference on a single image"""
        if self._model is None and self._fallback is None:
            self.load()
        if self._fallback is not None:
            return self._fallback.predict(image_path)

        bgr = imread_bgr(image_path)
        if bgr is None:
            return []
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

        if self._predictor is not None:
            return self._predict_with_prompts(rgb)
        if self._mask_generator is not None:
            return self._predict_auto(rgb)
        return []

    def _predict_auto(self, rgb: np.ndarray) -> List[ObjectDict]:
        """Automatic mask generation"""
        records = self._mask_generator.generate(rgb)
        objects: List[ObjectDict] = []
        for rec in records:
            score = float(rec.get("predicted_iou") or rec.get("stability_score") or 0)
            if score < self.conf:
                continue
            seg = rec.get("segmentation")
            if seg is None:
                continue
            polygon, bbox = _mask_to_polygon(np.asarray(seg))
            if not polygon:
                continue
            objects.append(ObjectDict(
                class_name="sam2_object",
                confidence=round(score, 4),
                bbox=bbox,
                polygon=polygon,
            ))
        objects.sort(key=lambda o: o.bbox[2] * o.bbox[3], reverse=True)
        max_objs = int(getattr(config, "SAM2_MAX_OBJECTS", 80))
        return objects[:max_objs]

    def _predict_with_prompts(self, rgb: np.ndarray) -> List[ObjectDict]:
        """Point/box prompt inference"""
        self._predictor.set_image(rgb)
        point_coords = None
        point_labels = None
        box = None
        for p in self.prompts:
            ptype = (p.get("type") or "").lower()
            if ptype == "point":
                pt = np.array([[float(p["x"]), float(p["y"])]], dtype=np.float32)
                if point_coords is None:
                    point_coords = pt
                    point_labels = np.array([int(p.get("label", 1))], dtype=np.int32)
                else:
                    point_coords = np.vstack([point_coords, pt])
                    point_labels = np.append(
                        point_labels, int(p.get("label", 1)))
            elif ptype == "box":
                box = np.array([
                    float(p["x1"]), float(p["y1"]),
                    float(p["x2"]), float(p["y2"]),
                ], dtype=np.float32)

        masks, scores, _ = self._predictor.predict(
            point_coords=point_coords,
            point_labels=point_labels,
            box=box,
            multimask_output=True,
        )
        objects: List[ObjectDict] = []
        for mask, score in zip(masks, scores):
            conf = float(score)
            if conf < self.conf:
                continue
            polygon, bbox = _mask_to_polygon(np.asarray(mask))
            if not polygon:
                continue
            objects.append(ObjectDict(
                class_name="sam2_object",
                confidence=round(conf, 4),
                bbox=bbox,
                polygon=polygon,
            ))
        return objects
