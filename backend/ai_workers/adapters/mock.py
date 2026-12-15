import random
from typing import List

import cv2
import numpy as np

from utils.image_io import imread_gray

from .base import BaseSegmenter, ObjectDict


class MockSegmenter(BaseSegmenter):
    """Development placeholder segmenter: grayscale + binarization + contour extraction produce pseudo objects

    Used to verify the detected_object insert, statistics and visualization end to end before a real model is trained.
    Production must switch to a real adapter (YOLO-seg / Mask R-CNN / Cellpose / SAM2).
    """

    def predict(self, image_path: str) -> List[ObjectDict]:
        img = imread_gray(image_path)
        if img is None:
            return []
        # Adaptive threshold + morphological closing
        thr = cv2.adaptiveThreshold(
            img, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY_INV, 41, 5
        )
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        thr = cv2.morphologyEx(thr, cv2.MORPH_CLOSE, kernel, iterations=2)
        contours, _ = cv2.findContours(thr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        objects: List[ObjectDict] = []
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 200:
                continue
            x, y, w, h = cv2.boundingRect(cnt)
            polygon = [[float(p[0][0]), float(p[0][1])] for p in cnt]
            objects.append(ObjectDict(
                class_name="mock_object",
                confidence=round(0.5 + random.random() * 0.4, 3),
                bbox=[float(x), float(y), float(w), float(h)],
                polygon=polygon,
            ))
        # Limit the number of objects to avoid excess noise
        objects.sort(key=lambda o: o.bbox[2] * o.bbox[3], reverse=True)
        objects = objects[:50]
        demo_classes = ["chloroplast", "mitochondria", "nucleus", "starch_granule"]
        for idx, obj in enumerate(objects):
            obj.class_name = demo_classes[idx % len(demo_classes)]
        return objects
