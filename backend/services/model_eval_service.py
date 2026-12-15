"""Model evaluation: run all images of the dataset label snapshot test split through the same inference path as AI analysis.

- Reference annotations: manual / manually corrected / approved objects in the snapshot (see dataset_snapshot_service)
- Instance metrics: per image per class, greedy matching by descending confidence; mask IoU >= threshold (default 0.5) counts as TP; outputs P/R/F1 per class
- Pixel metrics: per image per class, merge objects into one mask and compute Dice/IoU; average over images per class first, overall is the mean over classes
- mask AP50 / AP50:95: pycocotools COCOeval(iouType="segm")
- Report an error when there are no evaluable samples; do not fall back to registered metrics
"""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

import config
from models.mysql.analysis import ModelVersion
from models.mysql.annotation import Dataset
from utils.class_name_util import normalize_class_name
from utils.errors import BizError, ERR_TASK_FAILED
from utils.log_util import get_logger

logger = get_logger("model_eval")

REPORT_KEY = "test_eval_report"


def _flat(poly: Sequence[Sequence[float]]) -> List[float]:
    return [float(v) for p in poly for v in (p[0], p[1])]


def polygon_rle(poly: Sequence[Sequence[float]], holes: Optional[Sequence[Sequence[Sequence[float]]]],
                height: int, width: int) -> Optional[Dict[str, Any]]:
    """Polygon (with holes) -> COCO RLE; returns None if fewer than 3 points

    Args:
        poly: outer ring [[x,y],...]
        holes: list of holes
        height / width: image size
    """
    from pycocotools import mask as mu
    if not poly or len(poly) < 3:
        return None
    rle = mu.frPyObjects([_flat(poly)], height, width)[0]
    hole_list = [h for h in (holes or []) if h and len(h) >= 3]
    if not hole_list:
        return rle
    m = mu.decode(rle)
    for h in hole_list:
        m[mu.decode(mu.frPyObjects([_flat(h)], height, width)[0]) > 0] = 0
    return mu.encode(np.asfortranarray(m))


def _cls(name: Optional[str], fallback: Optional[str]) -> str:
    raw = (name or "").strip() or (fallback or "").strip() or "object"
    return normalize_class_name(raw) or raw


def compute_metrics(images: List[Dict[str, Any]], iou_thr: float = 0.5) -> Dict[str, Any]:
    """Compute all metrics from per-image reference/predictions (decoupled from inference, easy to test)

    Args:
        images: [{image_id, height, width,
                  gt: [{class_name, polygon, holes}],
                  pred: [{class_name, polygon, holes, confidence}]}]
        iou_thr: IoU threshold for instance matching

    Returns:
        {metrics, per_class, object_count, pred_count, ignored_pred_classes}
    """
    from pycocotools import mask as mu
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    classes = sorted({g["class_name"] for im in images for g in im["gt"]})
    if not classes:
        raise BizError(ERR_TASK_FAILED, "The test set has no reference annotation objects; cannot evaluate", http_status=400)
    cat_id = {c: i + 1 for i, c in enumerate(classes)}
    fold = {c.casefold(): c for c in classes}
    stat = {c: {"gt": 0, "pred": 0, "tp": 0, "dice": [], "iou": []} for c in classes}
    ignored: Dict[str, int] = {}
    coco_images, coco_gt, coco_dt = [], [], []
    max_dets = 100
    for idx, im in enumerate(images, start=1):
        h, w = int(im["height"]), int(im["width"])
        coco_images.append({"id": idx, "height": h, "width": w})
        per_cls_gt: Dict[str, List[Dict[str, Any]]] = {}
        per_cls_dt: Dict[str, List[Tuple[float, Dict[str, Any]]]] = {}
        for g in im["gt"]:
            rle = polygon_rle(g["polygon"], g.get("holes"), h, w)
            if rle is None:
                continue
            per_cls_gt.setdefault(g["class_name"], []).append(rle)
            coco_gt.append({"id": len(coco_gt) + 1, "image_id": idx, "category_id": cat_id[g["class_name"]],
                            "segmentation": rle, "area": float(mu.area(rle)), "iscrowd": 0,
                            "bbox": [float(v) for v in mu.toBbox(rle)]})
        for p in im["pred"]:
            name = fold.get(str(p["class_name"]).casefold())
            if name is None:
                ignored[p["class_name"]] = ignored.get(p["class_name"], 0) + 1
                continue
            p = dict(p, class_name=name)
            rle = polygon_rle(p["polygon"], p.get("holes"), h, w)
            if rle is None:
                continue
            score = float(p.get("confidence") or 0.0)
            per_cls_dt.setdefault(p["class_name"], []).append((score, rle))
            coco_dt.append({"image_id": idx, "category_id": cat_id[p["class_name"]],
                            "segmentation": rle, "score": score})
        for c in classes:
            gts = per_cls_gt.get(c, [])
            dts = sorted(per_cls_dt.get(c, []), key=lambda x: -x[0])
            max_dets = max(max_dets, len(dts))
            stat[c]["gt"] += len(gts)
            stat[c]["pred"] += len(dts)
            if gts and dts:
                ious = np.asarray(mu.iou([d[1] for d in dts], gts, [0] * len(gts)))
                used = set()
                for i in range(len(dts)):
                    best, best_j = iou_thr, -1
                    for j in range(len(gts)):
                        if j not in used and ious[i, j] >= best:
                            best, best_j = ious[i, j], j
                    if best_j >= 0:
                        used.add(best_j)
                        stat[c]["tp"] += 1
            if not gts and not dts:
                continue
            a = mu.merge(gts, intersect=0) if gts else None
            b = mu.merge([d[1] for d in dts], intersect=0) if dts else None
            area_a = float(mu.area(a)) if a else 0.0
            area_b = float(mu.area(b)) if b else 0.0
            inter = float(mu.area(mu.merge([a, b], intersect=1))) if (a and b) else 0.0
            union = area_a + area_b - inter
            stat[c]["dice"].append(2 * inter / (area_a + area_b) if (area_a + area_b) > 0 else 0.0)
            stat[c]["iou"].append(inter / union if union > 0 else 0.0)

    ap50 = {c: 0.0 for c in classes}
    ap = {c: 0.0 for c in classes}
    if coco_dt:
        with contextlib.redirect_stdout(io.StringIO()):
            gt = COCO()
            gt.dataset = {"images": coco_images, "annotations": coco_gt,
                          "categories": [{"id": cat_id[c], "name": c} for c in classes]}
            gt.createIndex()
            dt = gt.loadRes(coco_dt)
            ev = COCOeval(gt, dt, iouType="segm")
            ev.params.maxDets = [1, 10, max_dets]
            ev.evaluate()
            ev.accumulate()
            ev.summarize()
        prec = ev.eval["precision"]  # [T, R, K, A, M]
        for k, c in enumerate(classes):
            p_all = prec[:, :, k, 0, -1]
            p50 = prec[0, :, k, 0, -1]
            ap[c] = float(np.mean(p_all[p_all > -1])) if np.any(p_all > -1) else 0.0
            ap50[c] = float(np.mean(p50[p50 > -1])) if np.any(p50 > -1) else 0.0
        overall_ap, overall_ap50 = float(max(ev.stats[0], 0.0)), float(max(ev.stats[1], 0.0))
    else:
        overall_ap, overall_ap50 = 0.0, 0.0

    def _prf(tp: int, n_pred: int, n_gt: int) -> Tuple[float, float, float]:
        p = tp / n_pred if n_pred else 0.0
        r = tp / n_gt if n_gt else 0.0
        return p, r, (2 * p * r / (p + r) if (p + r) else 0.0)

    per_class = []
    for c in classes:
        s = stat[c]
        p, r, f = _prf(s["tp"], s["pred"], s["gt"])
        per_class.append({
            "class_name": c, "gt": s["gt"], "pred": s["pred"], "tp": s["tp"],
            "fp": s["pred"] - s["tp"], "fn": s["gt"] - s["tp"],
            "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
            "pixel_dice": round(float(np.mean(s["dice"])), 4) if s["dice"] else 0.0,
            "pixel_iou": round(float(np.mean(s["iou"])), 4) if s["iou"] else 0.0,
            "image_count": len(s["dice"]),
            "ap50": round(ap50[c], 4), "ap50_95": round(ap[c], 4),
        })
    tp = sum(stat[c]["tp"] for c in classes)
    n_pred = sum(stat[c]["pred"] for c in classes)
    n_gt = sum(stat[c]["gt"] for c in classes)
    p, r, f = _prf(tp, n_pred, n_gt)
    metrics = {
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f, 4),
        "pixel_dice": round(float(np.mean([x["pixel_dice"] for x in per_class])), 4),
        "pixel_iou": round(float(np.mean([x["pixel_iou"] for x in per_class])), 4),
        "mask_ap50": round(overall_ap50, 4),
        "mask_ap50_95": round(overall_ap, 4),
    }
    return {"metrics": metrics, "per_class": per_class, "object_count": n_gt,
            "pred_count": n_pred, "ignored_pred_classes": ignored}


def _model_meta(model: ModelVersion) -> Dict[str, Any]:
    return {
        "model_id": model.model_id,
        "model_name": model.model_name,
        "version": model.version,
        "published": bool(model.published),
        "description": model.description,
        "target_code": model.target_code,
    }


def get_eval_report(db, model_id: str) -> Dict[str, Any]:
    """Read the latest test-set evaluation report of a model (no re-inference)"""
    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise BizError(ERR_TASK_FAILED, "Model does not exist", http_status=404)
    report = (model.metrics_json or {}).get(REPORT_KEY)
    if not report:
        return {**_model_meta(model), "dataset_id": model.dataset_id, "source": "none",
                "message": "Test-set evaluation has not been run yet"}
    return {**_model_meta(model), **report}


def run_test_evaluation(db, model_id: str, dataset_id: Optional[str] = None,
                        persist: bool = True) -> Dict[str, Any]:
    """Evaluate a model on the dataset snapshot test split

    Args:
        db: Session
        model_id: model ID
        dataset_id: evaluation dataset (defaults to the dataset registered with the model)
        persist: whether to write back to the model card and metric provenance
    """
    from services.ai_svc_infer import run_model_on_image
    from services.dataset_snapshot_service import load_snapshot, snapshot_images, verify_image_md5
    from services.model_metrics_service import SOURCE_TEST_EVAL, metric_entries, set_metric_entries
    from utils.class_name_util import resolve_detect_mode

    model = db.query(ModelVersion).filter(ModelVersion.model_id == model_id).first()
    if not model:
        raise BizError(ERR_TASK_FAILED, "Model does not exist", http_status=404)
    target_ds = dataset_id or model.dataset_id
    ds = db.query(Dataset).filter(Dataset.dataset_id == target_ds).first() if target_ds else None
    if not ds:
        raise BizError(ERR_TASK_FAILED, "Model is not linked to a dataset; cannot run test-set evaluation", http_status=400)
    snap = load_snapshot(db, ds)
    test_items = [(e, o) for e, o in snapshot_images(snap, ["test"]) if e.get("file_name")]
    if not test_items:
        raise BizError(ERR_TASK_FAILED, f"Dataset {ds.dataset_id} has no images in the test split; cannot evaluate", http_status=400)
    limit = int(getattr(config, "MODEL_EVAL_MAX_SAMPLES", 0) or 0)
    sample_count = len(test_items)
    if limit > 0:
        test_items = test_items[:limit]
    iou_thr = float(getattr(config, "MODEL_EVAL_IOU_THRESHOLD", 0.5))
    conf = float(config.AI_DEFAULT_CONF_THRESHOLD)
    detect_mode = resolve_detect_mode({}, model.target_code)

    evaluated: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="emview-eval-") as tmp:
        for entry, objs in test_items:
            iid = entry["image_id"]
            try:
                verify_image_md5(entry)
                out = run_model_on_image(
                    db, model, iid, conf=conf, detect_mode=detect_mode,
                    target_code=model.target_code,
                    overlay_out=os.path.join(tmp, f"{iid}.jpg"),
                    mask_out=os.path.join(tmp, f"{iid}.png"),
                    result_json_out=os.path.join(tmp, f"{iid}.json"),
                )
            except Exception as exc:
                logger.warning("Model evaluation inference failed %s: %s", iid, exc)
                failed.append({"image_id": iid, "error": str(exc)[:200]})
                continue
            h, w = entry.get("height"), entry.get("width")
            if not h or not w:
                from PIL import Image as PilImage
                from utils.image_io import absolute_media_path
                with PilImage.open(absolute_media_path(entry["file_name"])) as im:
                    w, h = im.size
            evaluated.append({
                "image_id": iid, "height": h, "width": w,
                "gt": [{"class_name": _cls(o.class_name, model.target_code), "polygon": o.polygon,
                        "holes": o.holes} for o in objs],
                "pred": [{"class_name": _cls(p.get("class_name"), model.target_code),
                          "polygon": p.get("polygon"), "holes": p.get("holes"),
                          "confidence": p.get("confidence")} for p in out.get("objects") or []],
            })
    if not evaluated:
        raise BizError(ERR_TASK_FAILED, "Inference failed on all test-set images; cannot evaluate",
                       http_status=500, detail={"failed": failed[:20]})
    res = compute_metrics(evaluated, iou_thr)
    notes = []
    if limit > 0 and sample_count > limit:
        notes.append(f"Only the first {limit} images were evaluated per the configured limit ({sample_count} in the test split)")
    if failed:
        notes.append(f"{len(failed)} images failed inference and were not counted")
    if res["ignored_pred_classes"]:
        notes.append("Predictions for classes not annotated in the test set are not counted: " + ", ".join(
            f"{k}×{v}" for k, v in sorted(res["ignored_pred_classes"].items())))
    report = {
        "dataset_id": ds.dataset_id,
        "eval_set": f"{ds.dataset_id}/test",
        "snapshot_md5": ds.snapshot_md5,
        "sample_count": sample_count,
        "evaluated_count": len(evaluated),
        "failed": failed[:50],
        "object_count": res["object_count"],
        "pred_count": res["pred_count"],
        "iou_threshold": iou_thr,
        "conf_threshold": conf,
        "metrics": res["metrics"],
        "per_class": res["per_class"],
        "ignored_pred_classes": res["ignored_pred_classes"],
        "source": SOURCE_TEST_EVAL,
        "evaluated_at": datetime.now().isoformat(timespec="seconds"),
        "message": "; ".join(notes) or None,
    }
    if persist:
        m = res["metrics"]
        model.metric_precision = m["precision"]
        model.metric_recall = m["recall"]
        model.metric_dice = m["pixel_dice"]
        model.metric_iou = m["pixel_iou"]
        set_metric_entries(model, metric_entries(
            m, source=SOURCE_TEST_EVAL, eval_set=report["eval_set"],
            image_count=len(evaluated), object_count=res["object_count"],
            keys=["precision", "recall", "f1", "pixel_dice", "pixel_iou", "mask_ap50", "mask_ap50_95"],
            extra={"iou_threshold": iou_thr, "conf_threshold": conf, "snapshot_md5": ds.snapshot_md5},
        ), SOURCE_TEST_EVAL)
        data = dict(model.metrics_json or {})
        data[REPORT_KEY] = report
        model.metrics_json = data
        db.commit()
    return {**_model_meta(model), **report}
