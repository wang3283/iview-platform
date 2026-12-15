# Morphology measures: aspect ratio = major/minor (>=1); circularity = 4*pi*A/P^2; roundness = 4A/(pi*major^2)
# major/minor come from region second-order moments (major = 4*sqrt(lambda1), minor = 4*sqrt(lambda2)); orientation_deg is also reported
# Objects with holes: area = outer ring - holes, perimeter = outer ring + holes; mask -> polygon uses RETR_CCOMP
# bbox is always computed from the outer-ring polygon
# Perimeter is the exact edge length of the same polygon (smoothing would shrink it and push circularity above 1); de-jaggedness is applied when rings are generated (0.7px)
# split_keyhole_rings: bridged polygons without holes are split back into outer ring + holes; bridge edges do not count toward the perimeter
# mask_to_rings(largest_only): an instance mask keeps only its largest connected piece and its holes
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

from ai_workers.adapters.base import ObjectDict
from utils.image_io import imread_bgr

# Mask contours run through pixel centers, so the true boundary lies half a pixel outside; the simplification tolerance also removes pixel jaggedness (0.7px: circle perimeter error about +1%, area < 1%)
MASK_EDGE_OFFSET = 0.5
MASK_SIMPLIFY_EPS = 0.7
# Treating the polygon as a union of unit pixel squares, the second moment is 1/12 larger than for discrete pixel points; after subtracting it, it agrees with regionprops
PIXEL_VARIANCE = 1.0 / 12.0


def _ring_array(ring: Sequence[Sequence[float]]) -> Optional[np.ndarray]:
    """[[x,y],...] -> (N,2) float64, dropping a trailing point that duplicates the first; returns None for fewer than 3 points

    Args:
        ring: vertex sequence
    """
    try:
        pts = np.asarray([[float(p[0]), float(p[1])] for p in ring], dtype=np.float64)
    except (TypeError, ValueError, IndexError):
        return None
    if len(pts) >= 2 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    if len(pts) < 3:
        return None
    return pts


def ring_moments(pts: np.ndarray) -> np.ndarray:
    """Green's theorem: origin moments [m00, m10, m01, m20, m02, m11] of a simple polygon (taken with positive orientation)

    Args:
        pts: (N,2) vertices
    """
    x = pts[:, 0]
    y = pts[:, 1]
    x1 = np.roll(x, -1)
    y1 = np.roll(y, -1)
    c = x * y1 - x1 * y
    m00 = c.sum() / 2.0
    m10 = ((x + x1) * c).sum() / 6.0
    m01 = ((y + y1) * c).sum() / 6.0
    m20 = ((x * x + x * x1 + x1 * x1) * c).sum() / 12.0
    m02 = ((y * y + y * y1 + y1 * y1) * c).sum() / 12.0
    m11 = ((x * y1 + 2 * x * y + 2 * x1 * y1 + x1 * y) * c).sum() / 24.0
    sign = 1.0 if m00 >= 0 else -1.0
    return np.array([m00, m10, m01, m20, m02, m11], dtype=np.float64) * sign


def _ring_length(pts: np.ndarray) -> float:
    """Closed ring perimeter: sum of exact edge lengths of the same polygon used for area (guarantees 4*pi*A/P^2 <= 1)

    Pixel jaggedness of mask contours is already suppressed by MASK_SIMPLIFY_EPS when _contour_to_ring generates the ring, so no further smoothing is done here.

    Args:
        pts: (N,2) vertices
    """
    closed = np.vstack([pts, pts[:1]])
    return float(np.sqrt((np.diff(closed, axis=0) ** 2).sum(axis=1)).sum())


def polygon_bbox(ring: Sequence[Sequence[float]]) -> List[float]:
    """Outer ring polygon -> [x, y, w, h] (float, minimal axis-aligned bounding rectangle)

    Args:
        ring: vertex sequence
    """
    pts = _ring_array(ring)
    if pts is None:
        return [0.0, 0.0, 0.0, 0.0]
    x0, y0 = pts.min(axis=0)
    x1, y1 = pts.max(axis=0)
    return [float(x0), float(y0), float(x1 - x0), float(y1 - y0)]


def _offset_ring(pts: np.ndarray, distance: float) -> np.ndarray:
    """Offset the ring by distance along vertex angle-bisector normals toward the outside (positive: outer ring grows; pass a negative value to shrink a hole ring)

    Args:
        pts: (N,2) vertices
        distance: offset distance (pixels)
    """
    x = pts[:, 0]
    y = pts[:, 1]
    area2 = (x * np.roll(y, -1) - np.roll(x, -1) * y).sum()
    sign = 1.0 if area2 > 0 else -1.0
    prev_pts = np.roll(pts, 1, axis=0)
    next_pts = np.roll(pts, -1, axis=0)

    def _edge_normal(vec: np.ndarray) -> np.ndarray:
        n = np.stack([vec[:, 1], -vec[:, 0]], axis=1) * sign
        length = np.linalg.norm(n, axis=1, keepdims=True)
        length[length == 0] = 1.0
        return n / length

    n_in = _edge_normal(pts - prev_pts)
    normal = n_in + _edge_normal(next_pts - pts)
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    length[length == 0] = 1.0
    bisector = normal / length
    # Only sharp corners (turning angle >= ~74 deg) get a miter d/cos(theta/2), clamped to 2x; small turns from pixel steps are treated as curves without a miter
    cos_half = np.clip(np.sum(bisector * n_in, axis=1, keepdims=True), 0.5, 1.0)
    cos_half = np.where(cos_half < 0.8, cos_half, 1.0)
    return pts + bisector * (distance / cos_half)


def _contour_to_ring(contour: np.ndarray, is_hole: bool,
                     max_points: int = 0) -> Optional[List[List[float]]]:
    """OpenCV pixel-center contour -> sub-pixel ring fitted to the outer pixel boundary

    Args:
        contour: findContours contour (CHAIN_APPROX_NONE)
        is_hole: whether it is a hole (a hole is shrunk half a pixel inward)
        max_points: when > 0, uniformly thin out to at most this many points
    """
    pts = contour.reshape(-1, 2).astype(np.float64)
    if len(pts) < 3:
        return None
    pts = _offset_ring(pts, -MASK_EDGE_OFFSET if is_hole else MASK_EDGE_OFFSET)
    approx = cv2.approxPolyDP(pts.astype(np.float32).reshape(-1, 1, 2), MASK_SIMPLIFY_EPS, True)
    pts = approx.reshape(-1, 2).astype(np.float64) if len(approx) >= 3 else pts
    if max_points and len(pts) > max_points:
        idx = np.linspace(0, len(pts) - 1, num=max_points, dtype=np.int32)
        pts = pts[idx]
    if len(pts) < 3:
        return None
    return [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in pts]


def mask_to_rings(mask: np.ndarray, min_area: float = 0.0,
                  max_points: int = 0,
                  largest_only: bool = False) -> List[Tuple[List[List[float]], List[List[List[float]]]]]:
    """Binary mask -> [(outer ring, [hole ring,...]), ...], one object per connected outer ring (RETR_CCOMP)

    Args:
        mask: binary image (>0 is foreground)
        min_area: lower bound on outer-ring pixel area (after subtracting holes)
        max_points: upper bound on points per ring (0 = unlimited)
        largest_only: return only the connected piece with the largest area after subtracting holes (instance segmentation: one detection = one object, fragments dropped)
    """
    if largest_only:
        rings = mask_to_rings(mask, min_area=min_area, max_points=max_points)
        if len(rings) <= 1:
            return rings
        return [max(rings, key=lambda r: compute_ring_metrics(r[0], r[1])["area_pixel"])]
    binary = (np.asarray(mask) > 0).astype(np.uint8)
    if not binary.any():
        return []
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if not contours or hierarchy is None:
        return []
    hier = hierarchy[0]
    out = []
    for idx, h in enumerate(hier):
        if int(h[3]) >= 0:
            continue
        outer = _contour_to_ring(contours[idx], False, max_points)
        if outer is None:
            continue
        holes = []
        child = int(h[2])
        while child >= 0:
            hole = _contour_to_ring(contours[child], True, max_points)
            if hole is not None:
                holes.append(hole)
            child = int(hier[child][0])
        if min_area > 0:
            area = compute_ring_metrics(outer, holes)["area_pixel"]
            if area < min_area:
                continue
        out.append((outer, holes))
    return out


def keyhole_merge(outer: Sequence[Sequence[float]],
                  holes: Sequence[Sequence[Sequence[float]]]) -> List[List[float]]:
    """Join outer ring + holes with zero-width bridges into a single display polygon (the front-end fillPoly leaves holes empty naturally)

    Args:
        outer: outer ring
        holes: list of hole rings
    """
    result = [[float(p[0]), float(p[1])] for p in outer]
    for hole in holes or []:
        if not hole or len(hole) < 3:
            continue
        hole_pts = [[float(p[0]), float(p[1])] for p in hole]
        best = None
        for oi, op in enumerate(result):
            for hi, hp in enumerate(hole_pts):
                d = (op[0] - hp[0]) ** 2 + (op[1] - hp[1]) ** 2
                if best is None or d < best[0]:
                    best = (d, oi, hi)
        _, oi, hi = best
        ordered = hole_pts[hi:] + hole_pts[:hi] + [hole_pts[hi]]
        result = result[: oi + 1] + ordered + result[oi:]
    return result


def outer_from_keyhole(polygon: Sequence[Sequence[float]],
                       holes: Sequence[Sequence[Sequence[float]]]) -> List[List[float]]:
    """Restore the outer ring from a bridged display polygon (remove hole vertices and duplicated bridge points)

    Args:
        polygon: keyhole_merge output (or a plain outer ring)
        holes: list of hole rings
    """
    if not holes:
        return [[float(p[0]), float(p[1])] for p in polygon]
    hole_keys = {(round(float(p[0]), 4), round(float(p[1]), 4)) for h in holes for p in h}
    outer: List[List[float]] = []
    for p in polygon:
        key = (round(float(p[0]), 4), round(float(p[1]), 4))
        if key in hole_keys:
            continue
        if outer and abs(outer[-1][0] - key[0]) < 1e-9 and abs(outer[-1][1] - key[1]) < 1e-9:
            continue
        outer.append([key[0], key[1]])
    if len(outer) >= 2 and outer[0] == outer[-1]:
        outer.pop()
    return outer


def split_keyhole_rings(polygon: Sequence[Sequence[float]]) -> Tuple[List[List[float]], List[List[List[float]]]]:
    """Bridged polygon -> (outer ring, list of holes): remove paired zero-width bridge edges, then trace closed loops along the remaining edges

    Used when saving without holes (the editor / /annotation/save submits keyhole_merge output):
    bridge edges do not count toward the perimeter; the ring with the largest area is the outer ring and the rest are holes. With no paired bridge edges it returns the input unchanged with no holes.

    Args:
        polygon: display polygon
    """
    pts = [[float(p[0]), float(p[1])] for p in polygon or []]
    n = len(pts)
    if n < 6:
        return pts, []
    keys = [(round(p[0], 4), round(p[1], 4)) for p in pts]
    edges = [(keys[i], keys[(i + 1) % n]) for i in range(n)]
    alive = [e[0] != e[1] for e in edges]
    open_by_edge: Dict[Tuple, List[int]] = {}
    paired = False
    for i, (a, b) in enumerate(edges):
        if not alive[i]:
            continue
        rev = open_by_edge.get((b, a))
        if rev:
            j = rev.pop()
            alive[i] = alive[j] = False
            paired = True
        else:
            open_by_edge.setdefault((a, b), []).append(i)
    if not paired:
        return pts, []
    rings: List[List[List[float]]] = []
    used = [not a for a in alive]
    for start in range(n):
        if used[start]:
            continue
        ring: List[List[float]] = []
        k = start
        while not used[k]:
            used[k] = True
            ring.append(list(keys[k]))
            end = edges[k][1]
            nxt = None
            for step in range(1, n + 1):
                c = (k + step) % n
                if not used[c] and edges[c][0] == end:
                    nxt = c
                    break
                if c == start and edges[c][0] == end:
                    nxt = c
                    break
            if nxt is None:
                break
            k = nxt
        if len(ring) >= 3:
            rings.append(ring)
    if not rings:
        return pts, []
    areas = [float(ring_moments(np.asarray(r, dtype=np.float64))[0]) for r in rings]
    order = sorted(range(len(rings)), key=lambda i: areas[i], reverse=True)
    holes = [rings[i] for i in order[1:] if areas[i] > 1e-6]
    return rings[order[0]], holes


def holes_still_present(polygon: Sequence[Sequence[float]],
                        holes: Sequence[Sequence[Sequence[float]]]) -> bool:
    """After a polygon is edited by hand, decide whether the holes still exist (only if all hole vertices are kept)

    Args:
        polygon: display polygon
        holes: list of hole rings
    """
    if not holes:
        return False
    keys = {(round(float(p[0]), 4), round(float(p[1]), 4)) for p in polygon or []}
    for hole in holes:
        for p in hole:
            if (round(float(p[0]), 4), round(float(p[1]), 4)) not in keys:
                return False
    return True


def _empty_metrics() -> Dict[str, Any]:
    """All-zero measures template"""
    return {
        "area_pixel": 0.0,
        "perimeter_pixel": 0.0,
        "major_axis_pixel": 0.0,
        "minor_axis_pixel": 0.0,
        "equivalent_diameter_pixel": 0.0,
        "roundness": 0.0,
        "circularity": 0.0,
        "aspect_ratio": 0.0,
        "orientation_deg": 0.0,
        "bbox": [0.0, 0.0, 0.0, 0.0],
    }


def compute_ring_metrics(outer: Sequence[Sequence[float]],
                         holes: Optional[Sequence[Sequence[Sequence[float]]]] = None) -> Dict[str, Any]:
    """Outer ring + holes -> pixel-unit morphology measures (all from the same set of rings)

    Definitions:
        area = |outer ring| - sum|holes|
        perimeter = outer ring + hole perimeters (exact edge length of the same polygon, excluding keyhole bridge edges)
        major/minor = 4*sqrt(lambda1) / 4*sqrt(lambda2) (eigenvalues of the region second central moment covariance, consistent with regionprops)
        aspect_ratio = major / minor (>=1)
        circularity = 4πA / P²
        roundness = 4A / (π·major²)
        orientation_deg = angle between the major axis and the x axis (image coordinates, y down, range (-90, 90])

    Args:
        outer: outer ring
        holes: list of hole rings
    """
    metrics = _empty_metrics()
    outer_pts = _ring_array(outer)
    if outer_pts is None:
        return metrics
    moments = ring_moments(outer_pts)
    perimeter = _ring_length(outer_pts)
    for hole in holes or []:
        hole_pts = _ring_array(hole)
        if hole_pts is None:
            continue
        moments = moments - ring_moments(hole_pts)
        perimeter += _ring_length(hole_pts)
    m00, m10, m01, m20, m02, m11 = [float(v) for v in moments]
    metrics["bbox"] = polygon_bbox(outer)
    metrics["perimeter_pixel"] = perimeter
    if m00 <= 0:
        return metrics
    area = m00
    metrics["area_pixel"] = area
    metrics["equivalent_diameter_pixel"] = math.sqrt(4.0 * area / math.pi)
    if perimeter > 0:
        metrics["circularity"] = 4.0 * math.pi * area / (perimeter ** 2)
    cx = m10 / m00
    cy = m01 / m00
    mu20 = max(m20 / m00 - cx * cx - PIXEL_VARIANCE, 0.0)
    mu02 = max(m02 / m00 - cy * cy - PIXEL_VARIANCE, 0.0)
    mu11 = m11 / m00 - cx * cy
    half_diff = (mu20 - mu02) / 2.0
    root = math.sqrt(half_diff * half_diff + mu11 * mu11)
    lam1 = (mu20 + mu02) / 2.0 + root
    lam2 = max((mu20 + mu02) / 2.0 - root, 0.0)
    major = 4.0 * math.sqrt(max(lam1, 0.0))
    minor = 4.0 * math.sqrt(lam2)
    metrics["major_axis_pixel"] = major
    metrics["minor_axis_pixel"] = minor
    if minor > 0:
        metrics["aspect_ratio"] = major / minor
    if major > 0:
        metrics["roundness"] = 4.0 * area / (math.pi * major * major)
    angle = 0.5 * math.degrees(math.atan2(2.0 * mu11, mu20 - mu02))
    metrics["orientation_deg"] = 90.0 if angle <= -90.0 else angle
    return metrics


def compute_morphology(obj: ObjectDict) -> Dict[str, Any]:
    """Compute morphology measures (pixel units) for one object; polygon is the outer ring and obj.holes are the holes

    Falls back to the bbox rectangle when there is no polygon

    Args:
        obj: ObjectDict

    Returns:
        dict of measures (including bbox)
    """
    if obj.polygon and len(obj.polygon) >= 3:
        return compute_ring_metrics(obj.polygon, getattr(obj, "holes", None) or [])
    x, y, w, h = [float(v) for v in (obj.bbox or [0, 0, 0, 0])[:4]]
    rect = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    return compute_ring_metrics(rect, [])


def enrich_object(obj: ObjectDict) -> Dict[str, Any]:
    """Inference object -> database/disk structure: bbox from the outer ring, polygon is the display polygon, holes saved separately

    Args:
        obj: ObjectDict (polygon is the outer ring)
    """
    morph = compute_morphology(obj)
    holes = [h for h in (getattr(obj, "holes", None) or []) if h and len(h) >= 3]
    polygon = keyhole_merge(obj.polygon, holes) if holes and obj.polygon else obj.polygon
    return {
        "class_name": obj.class_name,
        "confidence": obj.confidence,
        **morph,
        "polygon": polygon,
        "holes": holes or None,
    }


def _draw_rings(canvas: np.ndarray, obj: ObjectDict, value) -> bool:
    """Fill an object (with holes) onto the canvas; returns False if there is no polygon

    Args:
        canvas: canvas
        obj: ObjectDict
        value: fill value
    """
    if not obj.polygon or len(obj.polygon) < 3:
        return False
    rings = [np.round(np.asarray(obj.polygon, dtype=np.float64)).astype(np.int32)]
    for hole in getattr(obj, "holes", None) or []:
        if hole and len(hole) >= 3:
            rings.append(np.round(np.asarray(hole, dtype=np.float64)).astype(np.int32))
    cv2.fillPoly(canvas, rings, value)
    return True


def overlay_objects(image_path: str, objects: List[ObjectDict],
                    out_path: str, color: Tuple[int, int, int] = (0, 255, 90)) -> str:
    """Generate the overlay JPG

    Args:
        image_path: original image path
        objects: detected objects
        out_path: output path
        color: BGR

    Returns:
        output path
    """
    img = imread_bgr(image_path)
    if img is None:
        return out_path
    overlay = img.copy()
    for obj in objects:
        if _draw_rings(overlay, obj, color):
            pts = np.asarray(obj.polygon, dtype=np.int32)
            cv2.polylines(overlay, [pts], True, color, 2)
        else:
            x, y, w, h = [int(v) for v in obj.bbox]
            cv2.rectangle(overlay, (x, y), (x + w, y + h), color, 2)
    blended = cv2.addWeighted(overlay, 0.35, img, 0.65, 0)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv2.imwrite(out_path, blended, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    return out_path


def save_mask(image_shape: Tuple[int, int], objects: List[ObjectDict],
              out_path: str) -> str:
    """Generate a mask PNG (single channel, object index as pixel value; holes not filled)

    Args:
        image_shape: (height, width)
        objects: detected objects
        out_path: output path
    """
    h, w = image_shape[:2]
    mask = np.zeros((h, w), dtype=np.uint16)
    for idx, obj in enumerate(objects, start=1):
        if not _draw_rings(mask, obj, idx):
            x, y, ww, hh = [int(v) for v in obj.bbox]
            mask[max(y, 0):y + hh, max(x, 0):x + ww] = idx
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    cv2.imwrite(out_path, mask)
    return out_path
