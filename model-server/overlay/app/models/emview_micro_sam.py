# μSAM (micro-sam) registered with the model service (TEM/SEM/LM microscopy segmentation)
# AIS: get_sam_model(return_state=True), and the state is passed on to get_predictor_and_segmenter
# AIS/AMG optional tiling: params.tile_shape + params.halo (must be given together, positive integers),
# the segmenter cache is keyed by (mode, tiled), logs carry tile= / halo=; invalid parameters raise ValueError
# Copied into the model service app/models/ directory at install time
from __future__ import annotations

from typing import Any, Dict, List, Optional

import cv2
import numpy as np
import torch
from loguru import logger

from app.core.registry import register_model
from app.schemas.shape import Shape
from . import BaseModel


def _model_type_from_id(model_id: str, params: Dict[str, Any]) -> str:
    """XAL model_id → micro_sam model_type"""
    explicit = str(params.get("micro_sam_model_type") or "").strip()
    if explicit:
        return explicit
    mid = (model_id or "").lower()
    if mid.endswith("_vit_t_em_organelles"):
        return "vit_t_em_organelles"
    if mid.endswith("_vit_b_lm"):
        return "vit_b_lm"
    return "vit_b_em_organelles"


def _normalize_device_for_micro_sam(device: str) -> str:
    """micro-sam only accepts cpu / cuda / mps, not cuda:0"""
    dev = str(device or "cuda").strip().lower()
    if dev.startswith("cuda"):
        return "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "mps":
        return "mps" if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() else "cpu"
    return "cpu"


def _prepare_microscopy_image(image: np.ndarray) -> np.ndarray:
    """BGR/OpenCV input -> 2D uint8 grayscale usable by micro_sam"""
    if image is None or image.size == 0:
        raise ValueError("empty image")
    if image.ndim == 2:
        gray = image
    elif image.shape[2] >= 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image[:, :, 0]
    if gray.dtype != np.uint8:
        g = gray.astype(np.float32)
        lo, hi = float(g.min()), float(g.max())
        if hi > lo:
            g = (g - lo) / (hi - lo) * 255.0
        gray = g.astype(np.uint8)
    return gray


def _mask_to_shapes(
    mask: np.ndarray,
    *,
    show_masks: bool,
    epsilon_factor: float,
    label: str = "AUTOLABEL_OBJECT",
) -> List[Shape]:
    """Binary/label mask -> polygon shapes"""
    if mask is None or not np.any(mask):
        return []
    binary = (mask > 0).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    shapes: List[Shape] = []
    for contour in contours:
        if cv2.contourArea(contour) < 4:
            continue
        epsilon = epsilon_factor * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, epsilon, True)
        points = approx.reshape(-1, 2).tolist()
        if len(points) < 3:
            continue
        if points[0] != points[-1]:
            points.append(points[0])
        if not show_masks:
            continue
        shapes.append(Shape(
            label=label,
            shape_type="polygon",
            points=[[float(p[0]), float(p[1])] for p in points],
        ))
    return shapes


def _label_image_to_shapes(
    label_img: np.ndarray,
    *,
    min_area: int,
    show_masks: bool,
    epsilon_factor: float,
) -> List[Shape]:
    """Instance label map -> multiple polygons"""
    shapes: List[Shape] = []
    if label_img is None:
        return shapes
    for label_id in np.unique(label_img):
        lid = int(label_id)
        if lid <= 0:
            continue
        m = (label_img == lid).astype(np.uint8)
        if int(m.sum()) < min_area:
            continue
        shapes.extend(_mask_to_shapes(
            m,
            show_masks=show_masks,
            epsilon_factor=epsilon_factor,
        ))
    return shapes


def _parse_tile_params(params: Dict[str, Any]):
    """Read the optional tile_shape / halo and convert them into a (tile_shape, halo) tuple.

    Neither given -> (None, None), process the whole image (same as the previous behavior).
    Only one given, or not 2 positive integers -> ValueError (never silently ignored).
    """
    raw_tile = params.get("tile_shape")
    raw_halo = params.get("halo")
    if raw_tile is None and raw_halo is None:
        return None, None
    if raw_tile is None or raw_halo is None:
        raise ValueError("tile_shape and halo must be provided together (or neither)")

    def _to_pair(name: str, value: Any):
        if isinstance(value, (str, bytes)) or not hasattr(value, "__len__") or len(value) != 2:
            raise ValueError(f"{name} must be 2 positive integers, e.g. [768, 768], got {value!r}")
        out = []
        for v in value:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{name} must be a positive integer, got {value!r}")
            if float(v) != int(v) or int(v) <= 0:
                raise ValueError(f"{name} must be a positive integer, got {value!r}")
            out.append(int(v))
        return tuple(out)

    tile = _to_pair("tile_shape", raw_tile)
    halo = _to_pair("halo", raw_halo)
    if halo[0] * 2 >= tile[0] or halo[1] * 2 >= tile[1]:
        raise ValueError(f"2 x halo must be smaller than tile_shape, got tile_shape={list(tile)} halo={list(halo)}")
    return tile, halo


def _tile_log_text(tile, halo) -> str:
    """Tile description in logs: tile=768x768 halo=128; tile=none when not tiled"""
    if tile is None:
        return "tile=none"
    return f"tile={tile[0]}x{tile[1]} halo={halo[0]}" + (
        "" if halo[0] == halo[1] else f"x{halo[1]}"
    )


def _exc_message(exc: BaseException) -> str:
    """Exception text: fall back to the type name when str(e) is empty (e.g. AssertionError)"""
    text = str(exc).strip()
    if text:
        return text
    return repr(exc) or type(exc).__name__


@register_model(
    "micro_sam_vit_b_em_organelles",
    "micro_sam_vit_t_em_organelles",
    "micro_sam_vit_b_lm",
)
class EmviewMicroSam(BaseModel):
    """μSAM microscopy segmentation: interactive points/boxes + whole-image automatic instance segmentation (AMG/AIS/APG)."""

    def load(self):
        from micro_sam.util import get_sam_model

        try:
            import importlib.metadata as _md

            _pkg_ver = _md.version("micro-sam")
        except Exception:
            _pkg_ver = "unknown"
        model_type = _model_type_from_id(getattr(self, "model_id", ""), self.params)
        device = _normalize_device_for_micro_sam(self.params.get("device") or "cuda")
        logger.info(
            "Loading μSAM micro-sam={} model_type={} device={}",
            _pkg_ver,
            model_type,
            device,
        )
        self._model_type = model_type
        self._device = device
        # AIS / APG need the decoder_state in the checkpoint; fetched together with return_state=True
        loaded = get_sam_model(
            model_type=model_type,
            device=device,
            return_state=True,
        )
        if isinstance(loaded, tuple) and len(loaded) >= 2:
            self.predictor, self._state = loaded[0], loaded[1]
        else:
            self.predictor = loaded
            self._state = {}
        if not isinstance(self._state, dict):
            self._state = {}
        self._segmenter = None
        self._segmenter_mode = None
        has_decoder = "decoder_state" in self._state
        logger.info(
            "μSAM loaded: {} decoder_state={}",
            model_type,
            has_decoder,
        )

    def _resolve_device(self) -> str:
        return _normalize_device_for_micro_sam(self._device or "cuda")

    def _get_segmenter(self, segmentation_mode: str, is_tiled: bool = False):
        from micro_sam.automatic_segmentation import get_predictor_and_segmenter

        mode = (segmentation_mode or "ais").strip().lower()
        is_tiled = bool(is_tiled)
        state = self._state if isinstance(getattr(self, "_state", None), dict) else {}
        # AIS/APG must have a decoder; otherwise fall back to AMG to avoid an empty AssertionError
        if mode in ("ais", "apg", "auto") and "decoder_state" not in state:
            logger.warning(
                "μSAM mode={} requires decoder_state, but the current weights have no decoder; falling back to amg",
                mode,
            )
            mode = "amg"
        # The cache is keyed by "mode + tiled", so tiled and whole-image runs do not share one segmenter
        cache_key = (mode, is_tiled)
        if self._segmenter is not None and self._segmenter_mode == cache_key:
            return self._segmenter, mode
        _predictor, segmenter = get_predictor_and_segmenter(
            model_type=self._model_type,
            device=self._resolve_device(),
            segmentation_mode=mode,
            is_tiled=is_tiled,
            predictor=self.predictor,
            state=state,
        )
        self._segmenter = segmenter
        self._segmenter_mode = cache_key
        return segmenter, mode

    def predict(self, image: np.ndarray, params: Dict[str, Any]) -> Dict[str, Any]:
        marks = params.get("marks") or []
        if marks:
            return self._predict_interactive(image, marks, params)
        return self._predict_automatic(image, params)

    def _predict_interactive(
        self,
        image: np.ndarray,
        marks: List[Dict[str, Any]],
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        gray = _prepare_microscopy_image(image)
        rgb = np.stack([gray, gray, gray], axis=-1)

        point_coords: List[List[float]] = []
        point_labels: List[int] = []
        box_coords: Optional[List[float]] = None

        for mark in marks:
            mtype = mark.get("type")
            data = mark.get("data") or []
            if mtype == "point" and len(data) == 2:
                point_coords.append([float(data[0]), float(data[1])])
                point_labels.append(int(mark.get("label", 1)))
            elif mtype == "rectangle" and len(data) == 4:
                box_coords = [float(v) for v in data]

        if not point_coords and box_coords is None:
            return {"shapes": [], "description": "", "replace": False}

        self.predictor.set_image(rgb)
        p_coords = np.array(point_coords) if point_coords else None
        p_labels = np.array(point_labels) if point_labels else None
        box = np.array(box_coords)[None, :] if box_coords else None

        masks, scores, _ = self.predictor.predict(
            point_coords=p_coords,
            point_labels=p_labels,
            box=box,
            multimask_output=bool(params.get(
                "multimask_output",
                self.params.get("multimask_output", False),
            )),
        )
        if masks is None or len(masks) == 0:
            return {"shapes": [], "description": "", "replace": False}

        best = masks[0]
        if isinstance(best, torch.Tensor):
            best = best.cpu().numpy()
        show_masks = bool(params.get("show_masks", self.params.get("show_masks", True)))
        epsilon = float(params.get(
            "epsilon_factor",
            self.params.get("epsilon_factor", 0.001),
        ))
        shapes = _mask_to_shapes(best, show_masks=show_masks, epsilon_factor=epsilon)
        return {"shapes": shapes, "description": "", "replace": False}

    def _predict_automatic(
        self,
        image: np.ndarray,
        params: Dict[str, Any],
    ) -> Dict[str, Any]:
        from micro_sam.automatic_segmentation import automatic_instance_segmentation

        # Parameter errors are raised directly and returned as an error by the predict endpoint, not shown as "0 objects"
        tile_shape, halo = _parse_tile_params(params)
        try:
            gray = _prepare_microscopy_image(image)
            mode = str(params.get(
                "segmentation_mode",
                self.params.get("segmentation_mode", "ais"),
            )).strip().lower()
            min_area = int(params.get(
                "min_area",
                self.params.get("min_area", 100),
            ))
            segmenter, mode = self._get_segmenter(mode, is_tiled=tile_shape is not None)
            tile_kwargs = {}
            if tile_shape is not None:
                tile_kwargs = {"tile_shape": tile_shape, "halo": halo}
            label_img = automatic_instance_segmentation(
                self.predictor,
                segmenter,
                gray,
                output_path=None,
                embedding_path=None,
                verbose=False,
                **tile_kwargs,
            )
            show_masks = bool(params.get("show_masks", self.params.get("show_masks", True)))
            epsilon = float(params.get(
                "epsilon_factor",
                self.params.get("epsilon_factor", 0.001),
            ))
            shapes = _label_image_to_shapes(
                label_img,
                min_area=min_area,
                show_masks=show_masks,
                epsilon_factor=epsilon,
            )
            logger.info(
                "μSAM automatic mode={} {} shapes={}",
                mode,
                _tile_log_text(tile_shape, halo),
                len(shapes),
            )
            return {"shapes": shapes, "description": "", "replace": False}
        except Exception as exc:
            logger.exception("μSAM automatic segmentation failed: {}", _exc_message(exc))
            raise RuntimeError(f"μSAM automatic failed: {_exc_message(exc)}") from exc

    def unload(self):
        if hasattr(self, "predictor"):
            del self.predictor
        self._segmenter = None
        self._segmenter_mode = None
        self._state = {}
        logger.info("μSAM unloaded")
