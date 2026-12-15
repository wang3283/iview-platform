from typing import List, Optional, Set

import config
from utils.device_util import resolve_torch_device
from utils.model_path_util import resolve_model_weights

from .base import BaseSegmenter, ObjectDict


def _skip_class_names() -> Set[str]:
    """Background class names skipped during inference (lowercase)"""
    raw = getattr(config, "YOLO_SKIP_CLASS_NAMES", ()) or ()
    return {str(x).strip().lower() for x in raw if str(x).strip()}


def _load_bgr(image_path: str):
    """
    Read as a 3-channel 8-bit BGR array before passing to ultralytics
    Grayscale / 16-bit TEM images passed by path enter the network as a single channel, and weights that require 3 channels fail outright;
    if reading fails, fall back to the path and let ultralytics handle it
    @param image_path: absolute image path
    @return: numpy array (H, W, 3) or the original path
    """
    try:
        import cv2
        import numpy as np
        img = cv2.imread(image_path, cv2.IMREAD_UNCHANGED)
        if img is None:
            from PIL import Image as _PILImage
            img = np.array(_PILImage.open(image_path))
        if img.dtype != np.uint8:
            img = cv2.normalize(img, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        elif img.ndim == 3 and img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        elif img.ndim == 3 and img.shape[2] == 1:
            img = cv2.cvtColor(img[:, :, 0], cv2.COLOR_GRAY2BGR)
        return img
    except Exception:
        return image_path


def restore_letterbox_mask(mask, orig_h: int, orig_w: int):
    """
    Mask at model input resolution -> original image size: crop the letterbox top/bottom/left/right padding first, then resize
    Resizing the whole mask directly would stretch the padding too, shifting and distorting the mask
    @param mask: (h, w) mask (probability or 0/1)
    @param orig_h: original image height
    @param orig_w: original image width
    @return: (orig_h, orig_w) float32
    """
    import cv2
    import numpy as np
    mask_h, mask_w = mask.shape[:2]
    if mask_h == orig_h and mask_w == orig_w:
        return mask.astype(np.float32)
    gain = min(mask_h / orig_h, mask_w / orig_w)
    pad_w = (mask_w - round(orig_w * gain)) / 2
    pad_h = (mask_h - round(orig_h * gain)) / 2
    top, left = round(pad_h - 0.1), round(pad_w - 0.1)
    bottom, right = mask_h - round(pad_h + 0.1), mask_w - round(pad_w + 0.1)
    cropped = mask[top:bottom, left:right].astype(np.float32)
    return cv2.resize(cropped, (orig_w, orig_h), interpolation=cv2.INTER_LINEAR)


def _train_imgsz(model) -> Optional[int]:
    """
    Read the imgsz used when the weights were trained (ckpt.train_args or overrides); returns None if unavailable
    @param model: ultralytics YOLO instance
    """
    sources = [((getattr(model, "ckpt", None) or {}).get("train_args") or {}),
               (getattr(model, "overrides", None) or {})]
    for src in sources:
        value = src.get("imgsz") if isinstance(src, dict) else None
        if isinstance(value, (list, tuple)) and value:
            value = max(int(v) for v in value)
        try:
            if value:
                return int(value)
        except (TypeError, ValueError):
            continue
    return None


class YoloSegSegmenter(BaseSegmenter):
    """YOLOv8-seg adapter (ultralytics)"""

    def __init__(self, weights_path: Optional[str] = None, conf: float = 0.3,
                 device: Optional[str] = None, imgsz: Optional[int] = None):
        super().__init__(weights_path=weights_path, conf=conf)
        self.model = None
        self._device = device
        self._imgsz_override = imgsz
        self._imgsz = imgsz or int(getattr(config, "YOLO_INFER_IMGSZ", 1024))
        self._weights_abs: Optional[str] = None

    def load(self) -> None:
        """Lazy loading, to avoid crashing the main process in environments without a GPU"""
        if self.model is not None:
            return
        try:
            from ultralytics import YOLO
        except Exception:
            self.model = None
            return
        self._weights_abs = resolve_model_weights(self.weights_path)
        if not self._weights_abs:
            return
        self.model = YOLO(self._weights_abs)
        if not self._imgsz_override:
            self._imgsz = _train_imgsz(self.model) or self._imgsz

    def predict(self, image_path: str) -> List[ObjectDict]:
        """Run inference

        Args:
            image_path: absolute image path

        Returns:
            list of ObjectDict (with bbox / polygon / confidence; background excluded)
        """
        self.load()
        if self.model is None:
            return []
        device = resolve_torch_device(self._device)
        results = self.model.predict(
            _load_bgr(image_path),
            conf=self.conf,
            imgsz=self._imgsz,
            device=device,
            verbose=False,
        )
        if not results:
            return []
        r = results[0]
        names = r.names or {}
        skip = _skip_class_names()
        objects: List[ObjectDict] = []
        if r.masks is None or r.boxes is None:
            return []
        from ai_workers.postprocess.morphology import mask_to_rings, polygon_bbox
        orig_h, orig_w = r.orig_shape[:2]
        mask_data = r.masks.data.cpu().numpy()
        for i in range(len(r.boxes)):
            cls_id = int(r.boxes.cls[i].item())
            class_name = str(names.get(cls_id, str(cls_id)))
            if class_name.strip().lower() in skip:
                continue
            conf = float(r.boxes.conf[i].item())
            binary = restore_letterbox_mask(mask_data[i], orig_h, orig_w) > 0.5
            # One detection yields one object: keep the largest connected piece and its holes, drop fragments
            for outer, holes in mask_to_rings(binary, min_area=4.0, largest_only=True):
                objects.append(ObjectDict(
                    class_name=class_name,
                    confidence=round(conf, 4),
                    bbox=polygon_bbox(outer),
                    polygon=outer,
                    holes=holes,
                ))
        return objects
