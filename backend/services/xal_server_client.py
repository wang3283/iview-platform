"""Wrap XAL-Server /health, /v1/models and /v1/predict for proxy calls from iView."""
from __future__ import annotations

import base64
import json
import subprocess
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from utils.log_util import get_logger


logger = get_logger("xal_server_client")


class XalServerBusyError(Exception):
    """XAL-Server GPU is busy or the queue is full; suitable for Celery delayed retry"""


def _cfg(name: str, default: Any = None) -> Any:
    import config

    return getattr(config, name, default)


def _server_url(path: str) -> str:
    base = str(_cfg("XANYLABELING_SERVER_URL", "http://127.0.0.1:8008")).rstrip("/")
    if not path.startswith("/"):
        path = "/" + path
    return base + path


def _auth_headers() -> Dict[str, str]:
    token = str(_cfg("XANYLABELING_SERVER_API_KEY", "") or "").strip()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Token"] = token
    return headers


def _http_request(
    method: str,
    path: str,
    body: Optional[bytes] = None,
    timeout: Optional[float] = None,
) -> Tuple[bool, int, Any]:
    """HTTP request; returns (ok, status_code, parsed_json_or_text)"""
    if timeout is None:
        timeout = float(_cfg("XANYLABELING_SERVER_TIMEOUT", 300))
    req = urllib.request.Request(
        _server_url(path),
        data=body,
        method=method,
        headers=_auth_headers(),
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return True, resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return True, resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return False, exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return False, exc.code, raw
    except Exception as exc:
        logger.warning("XAL-Server request failed %s %s: %s", method, path, exc)
        return False, 0, str(exc)


def _unwrap_success(payload: Any) -> Any:
    """Parse the XAL SuccessResponse {success, data}"""
    if isinstance(payload, dict) and payload.get("success") is True:
        return payload.get("data")
    return payload


def query_gpu_summary() -> List[Dict[str, Any]]:
    """Read the four-GPU memory summary from nvidia-smi (same as the guard script, shown on the status page)"""
    devices = _cfg("XANYLABELING_SERVER_GPU_DEVICES", [0, 1, 2, 3]) or [0, 1, 2, 3]
    allowed = {str(i) for i in devices}
    rows: List[Dict[str, Any]] = []
    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,memory.total,memory.used,memory.free",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if proc.returncode != 0:
            return rows
        for line in proc.stdout.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 4:
                continue
            gpu_id, total_mb, used_mb, free_mb = parts[0], parts[1], parts[2], parts[3]
            if gpu_id not in allowed:
                continue
            rows.append({
                "gpu_id": int(gpu_id),
                "total_mb": int(float(total_mb)),
                "used_mb": int(float(used_mb)),
                "free_mb": int(float(free_mb)),
            })
    except Exception as exc:
        logger.debug("nvidia-smi unavailable: %s", exc)
    return rows


def probe_status() -> Dict[str, Any]:
    """Lightweight probe embedded in /xal/status (without GPU details)"""
    enabled = bool(_cfg("XANYLABELING_SERVER_ENABLED", False))
    public_url = str(_cfg("XANYLABELING_SERVER_PUBLIC_URL", "") or "").strip()
    default_model = str(_cfg("XANYLABELING_SERVER_DEFAULT_MODEL", "plant_organelle_seg"))
    result: Dict[str, Any] = {
        "enabled": enabled,
        "reachable": False,
        "healthy": False,
        "models_loaded": 0,
        "model_ids": [],
        "url_hint": public_url or str(_cfg("XANYLABELING_SERVER_URL", "")),
        "default_model": default_model,
        "message": "",
    }
    if not enabled:
        result["message"] = "XANYLABELING_SERVER_ENABLED=false"
        return result

    ok, code, payload = _http_request("GET", "/health", timeout=5)
    if not ok or code != 200:
        result["message"] = f"health unavailable (code={code})"
        return result

    result["reachable"] = True
    if isinstance(payload, dict):
        result["healthy"] = payload.get("status") == "healthy"
        result["models_loaded"] = int(payload.get("models_loaded") or 0)

    ok_models, code_models, models_payload = _http_request("GET", "/v1/models", timeout=8)
    if ok_models and code_models == 200:
        inner = _unwrap_success(models_payload)
        if isinstance(inner, dict):
            result["model_ids"] = list(inner.keys())
            if not result["models_loaded"]:
                result["models_loaded"] = len(result["model_ids"])
    elif not result["message"]:
        result["message"] = f"models unavailable (code={code_models})"
    return result


def get_full_status() -> Dict[str, Any]:
    """Full status (including the GPU summary) for /xal-server/status"""
    base = probe_status()
    gpus = query_gpu_summary()
    base["gpu_devices"] = list(_cfg("XANYLABELING_SERVER_GPU_DEVICES", [0, 1, 2, 3]) or [])
    base["gpu_prefer"] = int(_cfg("XANYLABELING_SERVER_GPU_PREFER", 2))
    base["gpus"] = gpus
    if gpus:
        best = max(gpus, key=lambda x: x.get("free_mb", 0))
        base["gpu_best_free_mb"] = best.get("free_mb")
        base["gpu_best_id"] = best.get("gpu_id")
    setup_hint = (
        "Desktop X-AnyLabeling: Ctrl+A → Remote-Server → set URL to "
        f"{base.get('url_hint')}, ask the administrator for the token, choose model {base.get('default_model')}"
    )
    base["remote_setup_hint"] = setup_hint
    return base


def list_models() -> Dict[str, Any]:
    """GET /v1/models"""
    ok, code, payload = _http_request("GET", "/v1/models", timeout=15)
    if not ok or code != 200:
        return {
            "ok": False,
            "status_code": code,
            "models": {},
            "message": payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False),
        }
    inner = _unwrap_success(payload)
    models = inner if isinstance(inner, dict) else {}
    import config
    from services.sam2_variants import (
        prefer_interactive_model_id,
        sam2_default_model_id,
        sam2_variant_catalog,
        sort_interactive_model_ids,
    )
    from services.micro_sam_variants import (
        micro_sam_default_model_id,
        micro_sam_package_version,
        micro_sam_variant_catalog,
        resolve_default_interactive_model_id,
    )
    loaded_ids = list(models.keys())
    interactive_ids = list_interactive_model_ids(models)
    curated = build_interactive_model_choices(models, loaded_ids)
    if not curated:
        curated = sort_interactive_model_ids(interactive_ids)
    configured_default = getattr(
        config, "XAL_INTERACTIVE_DEFAULT_MODEL_ID", sam2_default_model_id()
    )
    return {
        "ok": True,
        "status_code": code,
        "models": models,
        "interactive_model_ids": sort_interactive_model_ids(interactive_ids),
        "interactive_model_choices": curated,
        "default_interactive_model_id": resolve_default_interactive_model_id(
            curated, configured_default
        ),
        "sam2_default_model_id": sam2_default_model_id(),
        "sam2_variants": sam2_variant_catalog(),
        "micro_sam_default_model_id": micro_sam_default_model_id(),
        "micro_sam_package_version": micro_sam_package_version(),
        "micro_sam_variants": micro_sam_variant_catalog(),
    }


def enrich_predict_params(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Convert web parameters to the XAL-Server predict format (SAM marks / text text_prompt)"""
    out = dict(params or {})
    if not out.get("text_prompt"):
        for key in ("text", "prompt", "custom_prompt"):
            val = out.get(key)
            if val is not None and str(val).strip():
                out["text_prompt"] = str(val).strip()
                break
    if out.get("marks"):
        # When externally supplied marks lack a label, default to 1; XAL SAM3 treats the default label=0 as a negative box, so a single box would return 0 shapes
        fixed = []
        for mark in out.get("marks") or []:
            if isinstance(mark, dict) and mark.get("label") is None:
                mark = {**mark, "label": 1}
            fixed.append(mark)
        out["marks"] = fixed
        return out
    marks: List[Dict[str, Any]] = []
    ptype = str(out.get("prompt_type") or "point").strip().lower()
    if ptype == "rectangle":
        rect = out.get("rect") or []
        if len(rect) >= 4:
            marks.append({
                "type": "rectangle",
                "data": [float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])],
                "label": 1,
            })
    else:
        points = out.get("points") or []
        labels = out.get("point_labels") or [1] * len(points)
        for pt, lb in zip(points, labels):
            if pt and len(pt) >= 2:
                marks.append({
                    "type": "point",
                    "data": [float(pt[0]), float(pt[1])],
                    "label": int(lb),
                })
    if marks:
        out["marks"] = marks
    return out


def predict_image(
    image_abs: str,
    model_id: str,
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Call POST /v1/predict on a local image file

    Args:
        image_abs: absolute path
        model_id: XAL model ID
        params: conf_threshold / iou_threshold, etc.
    """
    params = enrich_predict_params(params)
    if "segment_anything_3" in str(model_id or "").lower() and isinstance(params, dict):
        params.setdefault("show_boxes", False)
    with open(image_abs, "rb") as fh:
        b64 = base64.b64encode(fh.read()).decode("ascii")
    body = json.dumps({
        "model": model_id,
        "image": b64,
        "params": params,
    }).encode("utf-8")
    ok, code, payload = _http_request("POST", "/v1/predict", body=body)
    # On failure, older XAL versions often still return HTTP 200 + {success:false,error:{...}}; do not treat it as an empty success
    if ok and isinstance(payload, dict) and payload.get("success") is False:
        ok = False
        if code < 400:
            code = 500
    if not ok:
        err_msg = payload
        if isinstance(payload, dict):
            err = payload.get("error") or {}
            err_msg = err.get("message") or payload
        msg = str(err_msg).strip() or "XAL-Server inference failed"
        if code == 503 or "queue is full" in msg.lower() or "busy" in msg.lower():
            raise XalServerBusyError(msg)
        return {
            "ok": False,
            "status_code": code,
            "message": msg,
            "shapes": [],
        }
    inner = _unwrap_success(payload)
    shapes = []
    if isinstance(inner, dict):
        shapes = inner.get("shapes") or []
    return {
        "ok": True,
        "status_code": code,
        "shapes": shapes,
        "description": (inner or {}).get("description", "") if isinstance(inner, dict) else "",
        "shape_count": len(shapes),
    }


def resolve_prelabel_backend(requested: Optional[str] = None) -> str:
    """Resolve the pre-labeling backend: auto / local / xal_server"""
    import config

    mode = (requested or getattr(config, "ANNOTATION_PRELABEL_BACKEND", "auto") or "auto").strip().lower()
    if mode not in ("auto", "local", "xal_server"):
        mode = "auto"
    if mode == "local":
        return "local"
    if not getattr(config, "XANYLABELING_SERVER_PRELABEL_ENABLED", True):
        return "local"
    if not getattr(config, "XANYLABELING_SERVER_ENABLED", False):
        return "local"
    if mode == "xal_server":
        return "xal_server"
    st = probe_status()
    if st.get("enabled") and st.get("reachable") and (st.get("models_loaded") or 0) > 0:
        return "xal_server"
    return "local"


def map_emview_model_to_xal(model_id: Optional[str], db: Any = None) -> str:
    """iView model_version ID -> model service model_id"""
    import config

    default = str(getattr(config, "XANYLABELING_SERVER_DEFAULT_MODEL", "plant_organelle_seg"))
    if db is not None:
        try:
            from services import xal_model_sync
            return xal_model_sync.resolve_xal_model_id(db, model_id)
        except Exception:
            pass
    if not model_id:
        return default
    mid = model_id.lower()
    if "plant_organelle" in mid:
        return default
    return default


def shape_to_polygon(shape: Dict[str, Any]) -> Optional[List[List[float]]]:
    """LabelMe/XAL shape -> polygon vertices"""
    if not shape:
        return None
    st = (shape.get("shape_type") or shape.get("type") or "polygon").lower()
    points = shape.get("points") or []
    if st == "polygon" and len(points) >= 3:
        return [[float(p[0]), float(p[1])] for p in points]
    if st == "rectangle" and len(points) >= 2:
        # An XAL rectangle may have 2 diagonal points or 4 vertices (the first two on the same edge); use min/max over all points
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
        return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    return None


SAM3_MIN_POLYGON_SIDE = 3.0


def _polygon_bbox_wh(poly: List[List[float]]) -> tuple:
    """Bounding width and height of a polygon (pixels)"""
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    return max(xs) - min(xs), max(ys) - min(ys)


def is_valid_segmentation_polygon(
    poly: Optional[List[List[float]]],
    min_side: float = SAM3_MIN_POLYGON_SIDE,
) -> bool:
    """Drop degenerate contours that SAM3 occasionally produces (e.g. horizontal lines with height ≈ 0, very narrow strips)"""
    if not poly or len(poly) < 3:
        return False
    w, h = _polygon_bbox_wh(poly)
    return w >= min_side and h >= min_side


def _shape_type(shape: Dict[str, Any]) -> str:
    """Shape type (lowercase)"""
    return str(shape.get("shape_type") or shape.get("type") or "polygon").lower()


def normalize_predict_shapes(shapes: List[Dict[str, Any]],
                             stats: Optional[Dict[str, int]] = None,
                             drop_companion_boxes: bool = True) -> List[Dict[str, Any]]:
    """Filter and normalize the shapes returned by predict (including removal of degenerate polygons)

    Args:
        shapes: shapes returned by XAL
        stats: optional, filled with {degenerate, unsupported, companion_boxes}; degenerate counts only truly degenerate (too narrow/flat) contours
        drop_companion_boxes: when a single response contains both polygons and rectangles, the rectangles are treated as detection boxes accompanying the segmentation result, not objects
    """
    counts = {"degenerate": 0, "unsupported": 0, "companion_boxes": 0}
    has_polygon = drop_companion_boxes and any(
        _shape_type(sh) == "polygon" and len(sh.get("points") or []) >= 3
        for sh in shapes or [] if isinstance(sh, dict)
    )
    out: List[Dict[str, Any]] = []
    for shape in shapes or []:
        if not isinstance(shape, dict):
            counts["unsupported"] += 1
            continue
        if has_polygon and _shape_type(shape) == "rectangle":
            counts["companion_boxes"] += 1
            continue
        poly = shape_to_polygon(shape)
        if not poly:
            counts["unsupported"] += 1
            continue
        if not is_valid_segmentation_polygon(poly):
            counts["degenerate"] += 1
            continue
        label = (shape.get("label") or "unknown").strip()
        score = shape.get("score")
        if score is None:
            score = shape.get("confidence")
        item = {
            "label": label,
            "points": poly,
            "score": float(score) if score is not None else None,
            "shape_type": "polygon",
        }
        holes = _shape_holes(shape)
        if holes:
            item["holes"] = holes
        out.append(item)
    if stats is not None:
        stats.update(counts)
    return out


def _shape_holes(shape: Dict[str, Any]) -> List[List[List[float]]]:
    """Read the shape hole rings (attributes.holes or top-level holes)"""
    attrs = shape.get("attributes") if isinstance(shape.get("attributes"), dict) else {}
    raw = shape.get("holes") or attrs.get("holes") or []
    holes: List[List[List[float]]] = []
    for ring in raw if isinstance(raw, list) else []:
        try:
            pts = [[float(p[0]), float(p[1])] for p in ring]
        except (TypeError, ValueError, IndexError):
            continue
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if len(pts) >= 3:
            holes.append(pts)
    return holes


def is_text_prompt_model(model_id: str, meta: Optional[Dict[str, Any]] = None) -> bool:
    """Check whether the model supports text prompts (Grounding / SAM3 text mode)"""
    mid = (model_id or "").lower()
    hints = ("grounding", "qwen3vl", "glm_4", "segment_anything_3", "sam3", "text_prompt")
    if any(h in mid for h in hints):
        return True
    if not meta:
        return False
    mode = str(meta.get("batch_processing_mode") or "").lower()
    return mode == "text_prompt"


def is_direct_xal_model_id(model_id: str, meta: Optional[Dict[str, Any]] = None) -> bool:
    """XAL model_id directly usable by the front end/API (no model_version mapping needed)"""
    mid = (model_id or "").strip()
    if not mid:
        return False
    default = str(_cfg("XANYLABELING_SERVER_DEFAULT_MODEL", "plant_organelle_seg"))
    if mid == default:
        return True
    if is_interactive_model(mid, meta):
        return True
    if is_text_prompt_model(mid, meta):
        return True
    lower = mid.lower()
    if lower in ("yolo11n_seg", "yolo11n") or lower.startswith("yolo11n_") or lower.startswith("yoloe_"):
        return True
    if lower.startswith("micro_sam_"):
        return True
    return False


def list_text_prompt_model_ids(models: Optional[Dict[str, Any]] = None) -> List[str]:
    """Select text-prompt model IDs from the models dict"""
    models = models or {}
    ids: List[str] = []
    for mid, meta in models.items():
        if is_text_prompt_model(str(mid), meta if isinstance(meta, dict) else None):
            ids.append(str(mid))
    return ids


def build_text_grounding_params(
    text_prompt: str,
    conf_threshold: Optional[float] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build predict params for text Grounding / SAM3 text mode

    Args:
        text_prompt: detection classes, multiple separated by ".", e.g. "nucleus . mitochondrion"
        conf_threshold: optional confidence threshold
        extra: other pass-through parameters
    """
    params: Dict[str, Any] = dict(extra or {})
    params["text_prompt"] = str(text_prompt or "").strip()
    if conf_threshold is not None:
        params["conf_threshold"] = float(conf_threshold)
    return params


def object_to_exemplar_shape(obj: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Annotation object -> SAM3 exemplar shape (polygon / two-point rectangle format)

    Args:
        obj: dict with fields such as polygon and class_name (serialized DetectedObject)
    """
    if not obj:
        return None
    poly = obj.get("polygon")
    if poly and len(poly) >= 3:
        return {
            "shape_type": "polygon",
            "points": [[float(p[0]), float(p[1])] for p in poly],
            "label": obj.get("class_name") or obj.get("label"),
        }
    return None


# SAM3 same-class expansion: if the bbox IoU / containment with an exemplar or with each other is too high, treat it as the same protrusion and drop it
# At low confidence one target often yields two contour sets, so containment and mutual-exclusion dedup are applied as well
SAM3_EXEMPLAR_DEDUP_IOU = 0.35
SAM3_EXEMPLAR_DEDUP_CONTAINMENT = 0.5
SAM3_EXEMPLAR_MAX_COUNT = 5


def _shape_bbox(shape: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    """shape / annotation object -> axis-aligned bounding box (x1, y1, x2, y2)"""
    if not shape:
        return None
    poly = shape_to_polygon(shape)
    if not poly:
        points = shape.get("points") or shape.get("polygon") or []
        if len(points) >= 2 and len(points[0]) >= 2:
            xs = [float(p[0]) for p in points]
            ys = [float(p[1]) for p in points]
            return min(xs), min(ys), max(xs), max(ys)
        return None
    xs = [p[0] for p in poly]
    ys = [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def bbox_iou(
    box_a: Tuple[float, float, float, float],
    box_b: Tuple[float, float, float, float],
) -> float:
    """IoU of two axis-aligned rectangular bboxes"""
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def bbox_containment(
    box_a: Tuple[float, float, float, float],
    box_b: Tuple[float, float, float, float],
) -> float:
    """Fraction of the intersection relative to the smaller box. At low confidence the same protrusion often gets two offset box sets: IoU is not high but one mostly lies inside the other."""
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    smaller = min(area_a, area_b)
    return inter / smaller if smaller > 0 else 0.0


def _boxes_same_instance(
    box_a: Tuple[float, float, float, float],
    box_b: Tuple[float, float, float, float],
    iou_threshold: float,
    containment_threshold: float,
) -> bool:
    """Treated as the same target if either IoU or containment exceeds its threshold."""
    if bbox_iou(box_a, box_b) > float(iou_threshold):
        return True
    return bbox_containment(box_a, box_b) > float(containment_threshold)


def filter_shapes_overlapping_exemplars(
    shapes: List[Dict[str, Any]],
    exemplar_shapes: List[Dict[str, Any]],
    iou_threshold: float = SAM3_EXEMPLAR_DEDUP_IOU,
    containment_threshold: float = SAM3_EXEMPLAR_DEDUP_CONTAINMENT,
) -> Tuple[List[Dict[str, Any]], int]:
    """Drop predicted contours that heavily overlap any exemplar box (avoids labeling the exemplar itself again)

    Args:
        shapes: predict shapes after normalize
        exemplar_shapes: exemplar_shapes in the request (polygons/rectangles)
        iou_threshold: bbox IoU threshold
        containment_threshold: fraction of the intersection relative to the smaller box, to catch offset duplicates

    Returns:
        (kept shapes, number dropped)
    """
    exemplar_boxes: List[Tuple[float, float, float, float]] = []
    for ex in exemplar_shapes or []:
        bb = _shape_bbox(ex)
        if bb:
            exemplar_boxes.append(bb)
    if not exemplar_boxes:
        return list(shapes or []), 0

    kept: List[Dict[str, Any]] = []
    removed = 0
    for shape in shapes or []:
        bb = _shape_bbox(shape)
        if not bb:
            kept.append(shape)
            continue
        if any(
            _boxes_same_instance(bb, eb, iou_threshold, containment_threshold)
            for eb in exemplar_boxes
        ):
            removed += 1
        else:
            kept.append(shape)
    return kept, removed


def dedupe_overlapping_shapes(
    shapes: List[Dict[str, Any]],
    iou_threshold: float = SAM3_EXEMPLAR_DEDUP_IOU,
    containment_threshold: float = SAM3_EXEMPLAR_DEDUP_CONTAINMENT,
) -> Tuple[List[Dict[str, Any]], int]:
    """Deduplicate predictions against each other: at low confidence the same protrusion often gets several contour sets; keep the higher-scoring one."""
    ranked = sorted(
        list(shapes or []),
        key=lambda item: float(item.get("score") or item.get("confidence") or 0),
        reverse=True,
    )
    kept: List[Dict[str, Any]] = []
    kept_boxes: List[Tuple[float, float, float, float]] = []
    removed = 0
    for shape in ranked:
        bb = _shape_bbox(shape)
        if not bb:
            kept.append(shape)
            continue
        if any(
            _boxes_same_instance(bb, prev, iou_threshold, containment_threshold)
            for prev in kept_boxes
        ):
            removed += 1
            continue
        kept.append(shape)
        kept_boxes.append(bb)
    return kept, removed


def shapes_to_sam3_marks(shapes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert rectangle/polygon/brush contours to SAM3 marks (positive rectangle only)

    XAL-Server segment_anything_3._predict_with_boxes only handles type==rectangle;
    polygons and brushes are converted to bounding boxes on the iView side. Point prompts are ignored and may return 0 shapes.
    """
    marks: List[Dict[str, Any]] = []
    for shape in shapes or []:
        st = (shape.get("shape_type") or shape.get("type") or "polygon").lower()
        points = shape.get("points") or []
        if st == "rectangle" and len(points) >= 2:
            (x1, y1), (x2, y2) = points[0], points[1]
            x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
        else:
            poly = shape_to_polygon(shape)
            if not poly:
                continue
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        if x2 <= x1 or y2 <= y1:
            continue
        marks.append({
            "type": "rectangle",
            "data": [x1, y1, x2, y2],
            "label": 1,
        })
    return marks


def predict_grounding_then_sam3(
    image_abs: str,
    text_prompt: str,
    *,
    grounding_model_id: str = "qwen3vl_grounding_transformers",
    sam3_model_id: str = "segment_anything_3",
    conf_threshold: Optional[float] = None,
    skip_grounding: bool = False,
) -> Dict[str, Any]:
    """Two-step open vocabulary: Qwen3-VL box detection -> SAM3 segmentation refinement (iView orchestration when XAL has no grounding_sam)

    Args:
        image_abs: absolute image path
        text_prompt: text classes, separated by "."
        grounding_model_id: Grounding model ID
        sam3_model_id: SAM3 model ID
        conf_threshold: confidence
        skip_grounding: when True only SAM3 text_prompt is used (same as standalone SAM3)
    """
    text = str(text_prompt or "").strip()
    if not text:
        return {"ok": False, "message": "text_prompt must not be empty", "shapes": []}

    models_resp = list_models()
    loaded = models_resp.get("models") or {}
    if sam3_model_id not in loaded:
        return {
            "ok": False,
            "message": f"SAM3 not loaded: {sam3_model_id} (please setup_xal_sam3.sh + Tier C restart)",
            "shapes": [],
        }

    sam3_params = build_text_grounding_params(text, conf_threshold)
    grounding_shapes: List[Dict[str, Any]] = []
    grounding_count = 0

    if not skip_grounding:
        if grounding_model_id not in loaded:
            logger.warning("Grounding model %s not loaded, falling back to plain SAM3 text_prompt", grounding_model_id)
        else:
            g_pred = predict_image(
                image_abs,
                grounding_model_id,
                build_text_grounding_params(text, conf_threshold),
            )
            if not g_pred.get("ok"):
                return g_pred
            grounding_shapes = normalize_predict_shapes(g_pred.get("shapes") or [])
            grounding_count = len(grounding_shapes)
            marks = shapes_to_sam3_marks(grounding_shapes)
            if marks:
                sam3_params["marks"] = marks

    sam3_pred = predict_image(image_abs, sam3_model_id, sam3_params)
    if not sam3_pred.get("ok"):
        return sam3_pred

    final_shapes = normalize_predict_shapes(sam3_pred.get("shapes") or [])
    return {
        "ok": True,
        "shapes": final_shapes,
        "shape_count": len(final_shapes),
        "grounding_shape_count": grounding_count,
        "sam3_model_id": sam3_model_id,
        "grounding_model_id": grounding_model_id if not skip_grounding else None,
        "used_marks": bool(sam3_params.get("marks")),
    }


def predict_sam3_exemplar(
    image_abs: str,
    exemplar_shapes: List[Dict[str, Any]],
    *,
    sam3_model_id: str = "segment_anything_3",
    conf_threshold: Optional[float] = None,
    extra_params: Optional[Dict[str, Any]] = None,
    dedup_iou_threshold: float = SAM3_EXEMPLAR_DEDUP_IOU,
) -> Dict[str, Any]:
    """SAM3 same-class expansion: use the bounding boxes of labeled exemplars as geometric prompts to segment similar instances in the image

    Mutually exclusive with the text_prompt path: when XAL has marks it uses _predict_with_boxes and does not read the text.
    Supports multiple exemplar_shapes (up to SAM3_EXEMPLAR_MAX_COUNT) and IoU dedup against results overlapping the exemplars.
    """
    if len(exemplar_shapes or []) > SAM3_EXEMPLAR_MAX_COUNT:
        return {
            "ok": False,
            "message": f"At most {SAM3_EXEMPLAR_MAX_COUNT} exemplars",
            "shapes": [],
            "exemplar_mark_count": 0,
        }

    marks = shapes_to_sam3_marks(exemplar_shapes)
    if not marks:
        return {
            "ok": False,
            "message": "No valid exemplar box (polygon/rectangle/brush contour required, converted to a bounding rectangle)",
            "shapes": [],
            "exemplar_mark_count": 0,
        }

    models_resp = list_models()
    loaded = models_resp.get("models") or {}
    if sam3_model_id not in loaded:
        return {
            "ok": False,
            "message": f"SAM3 not loaded: {sam3_model_id} (please setup_xal_sam3.sh + Tier C restart)",
            "shapes": [],
        }

    params: Dict[str, Any] = dict(extra_params or {})
    if conf_threshold is not None:
        params["conf_threshold"] = float(conf_threshold)
    params["marks"] = marks

    sam3_pred = predict_image(image_abs, sam3_model_id, params)
    if not sam3_pred.get("ok"):
        return sam3_pred

    norm_stats: Dict[str, int] = {}
    raw_shapes = normalize_predict_shapes(sam3_pred.get("shapes") or [], stats=norm_stats)
    degenerate_removed = int(norm_stats.get("degenerate", 0))
    after_exemplar, exemplar_removed = filter_shapes_overlapping_exemplars(
        raw_shapes,
        exemplar_shapes,
        iou_threshold=dedup_iou_threshold,
    )
    final_shapes, mutual_removed = dedupe_overlapping_shapes(
        after_exemplar,
        iou_threshold=dedup_iou_threshold,
    )
    dedup_removed = exemplar_removed + mutual_removed
    return {
        "ok": True,
        "shapes": final_shapes,
        "shape_count": len(final_shapes),
        "sam3_model_id": sam3_model_id,
        "exemplar_mark_count": len(marks),
        "used_marks": True,
        "dedup_removed_count": dedup_removed,
        "dedup_iou_threshold": float(dedup_iou_threshold),
        "degenerate_removed_count": degenerate_removed,
        "raw_shape_count": len(raw_shapes),
    }


def is_interactive_model(model_id: str, meta: Optional[Dict[str, Any]] = None) -> bool:
    """Check whether the model supports point/box interactive segmentation (SAM2 etc., excluding SAM3 text/exemplar models)"""
    mid = (model_id or "").lower()
    if mid.startswith("micro_sam_"):
        return True
    if "segment_anything_3" in mid or mid.endswith("_sam3") or mid == "sam3":
        return False
    if "grounding" in mid or "qwen3vl" in mid:
        return False
    hints = ("sam", "segment_anything", "segment-anything", "interactive")
    if any(h in mid for h in hints):
        return True
    if not meta:
        return False
    text = " ".join([
        str(meta.get("display_name") or ""),
        str(meta.get("type") or ""),
        str(meta.get("model_type") or ""),
    ]).lower()
    return any(h in text for h in hints)


def list_interactive_model_ids(models: Optional[Dict[str, Any]] = None) -> List[str]:
    """Select interactive model IDs from the models dict"""
    models = models or {}
    ids: List[str] = []
    for mid, meta in models.items():
        if is_interactive_model(str(mid), meta if isinstance(meta, dict) else None):
            ids.append(str(mid))
    return ids


def build_interactive_model_choices(
    models: Dict[str, Any],
    loaded_ids: Optional[List[str]] = None,
) -> List[str]:
    """Annotation page interactive-model dropdown: synced with the XAL enabled_models written by system settings (and loaded).

    config.XAL_INTERACTIVE_MODEL_CHOICES is only a fallback when XAL is unreadable or has no match.
    """
    from services.micro_sam_variants import resolve_interactive_model_choices
    from services.sam2_variants import sort_interactive_model_ids

    loaded_set = {str(x) for x in (loaded_ids or list(models.keys())) if x}
    if not loaded_set:
        return []

    try:
        from services.sam2_variant_admin import read_enabled_models

        enabled = read_enabled_models()
        dynamic: List[str] = []
        for mid in enabled:
            s = str(mid).strip()
            if not s or s not in loaded_set:
                continue
            meta = models.get(s) if isinstance(models, dict) else None
            if is_interactive_model(s, meta if isinstance(meta, dict) else None):
                dynamic.append(s)
        if dynamic:
            return sort_interactive_model_ids(dynamic)
    except Exception:
        pass

    import config

    configured = getattr(config, "XAL_INTERACTIVE_MODEL_CHOICES", None) or []
    return resolve_interactive_model_choices(list(loaded_set), configured)


def build_interactive_predict_params(
    prompt_type: str,
    points: Optional[List[List[float]]] = None,
    point_labels: Optional[List[int]] = None,
    rect: Optional[List[float]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build predict params for SAM-type models"""
    params: Dict[str, Any] = dict(extra or {})
    ptype = (prompt_type or "point").strip().lower()
    if ptype == "rectangle" and rect and len(rect) >= 4:
        params["prompt_type"] = "rectangle"
        params["rect"] = [float(rect[0]), float(rect[1]), float(rect[2]), float(rect[3])]
        return params
    pts = points or []
    labels = point_labels or [1] * len(pts)
    params["prompt_type"] = "point"
    params["points"] = [[float(p[0]), float(p[1])] for p in pts]
    params["point_labels"] = [int(x) for x in labels[:len(pts)]]
    return params
