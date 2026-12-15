# Simplify LM object contours (for SVG overlay in the front end)
from __future__ import annotations

from typing import List, Optional

import cv2
import numpy as np


def mask_to_polygon(
    mask: np.ndarray,
    *,
    max_points: int = 400,
    epsilon_ratio: float = 0.001,
    min_epsilon: float = 0.5,
) -> Optional[List[List[int]]]:
    """Simplify a binary mask to a polygon vertex list [[x,y], ...]

    Args:
        mask: binary or label mask
        max_points: vertex limit (too many hurts front-end performance)
        epsilon_ratio: approxPolyDP ratio of perimeter; smaller gives denser anchors
        min_epsilon: lower bound of approximation error (pixels)

    Returns:
        polygon vertices; None if extraction fails
    """
    if mask is None or not np.any(mask):
        return None
    binary = (mask > 0).astype(np.uint8)
    cnts, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    cnt = max(cnts, key=cv2.contourArea)
    if cv2.contourArea(cnt) < 1:
        return None
    peri = float(cv2.arcLength(cnt, True))
    epsilon = max(float(min_epsilon), float(epsilon_ratio) * peri)
    approx = cv2.approxPolyDP(cnt, epsilon, True)
    pts = approx.reshape(-1, 2)
    # Tighten once more if still too sparse, to follow jagged edges
    if len(pts) < 12 and peri > 80:
        epsilon = max(0.35, 0.0005 * peri)
        approx = cv2.approxPolyDP(cnt, epsilon, True)
        pts = approx.reshape(-1, 2)
    if len(pts) > max_points:
        # Uniform thinning to avoid local distortion from step jumps
        idx = np.linspace(0, len(pts) - 1, num=max_points, dtype=np.int32)
        pts = pts[idx]
    if len(pts) < 3:
        return None
    return [[int(x), int(y)] for x, y in pts.tolist()]


def build_object_geometry(
    original_mask: np.ndarray,
    *,
    centronuc_count: int = 0,
    max_points: int = 400,
) -> dict:
    """Build the fields written to geometry_json (bbox + contour)"""
    ys, xs = np.where(original_mask)
    geom: dict = {"centronuc_count": int(centronuc_count or 0)}
    if len(ys):
        geom["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
        polygon = mask_to_polygon(original_mask, max_points=max_points)
        if polygon:
            geom["polygon"] = polygon
    return geom
