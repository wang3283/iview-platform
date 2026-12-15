"""model_version.metrics_json = {"entries": [...]}.

The metric_dice / metric_iou / metric_precision / metric_recall on the model card are written only by test-set evaluation;
metrics reported by Ultralytics / nnU-Net during training are recorded in entries as they are, with their real names.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

SOURCE_TRAIN_VAL = "train_val"
SOURCE_NNUNET_VAL = "nnunet_val"
SOURCE_TEST_EVAL = "test_eval"
SOURCE_USER = "user_reported"
SOURCE_LEGACY_VOID = "legacy_void"

SOURCE_LABELS = {
    SOURCE_TRAIN_VAL: "Training validation set (at the end of Ultralytics training)",
    SOURCE_NNUNET_VAL: "nnU-Net training log (validation fold)",
    SOURCE_TEST_EVAL: "Test set evaluation",
    SOURCE_USER: "Entered by the user at registration",
    SOURCE_LEGACY_VOID: "Legacy value (void)",
}

METRIC_NAMES = {
    "mask_map50": "mask mAP50 (metrics/mAP50(M))",
    "mask_map50_95": "mask mAP50-95 (metrics/mAP50-95(M))",
    "mask_precision": "mask precision (metrics/precision(M))",
    "mask_recall": "mask recall (metrics/recall(M))",
    "box_map50": "box mAP50 (metrics/mAP50(B))",
    "box_map50_95": "box mAP50-95 (metrics/mAP50-95(B))",
    "box_precision": "box precision (metrics/precision(B))",
    "box_recall": "box recall (metrics/recall(B))",
    "accuracy_top1": "top-1 accuracy (metrics/accuracy_top1)",
    "accuracy_top5": "top-5 accuracy (metrics/accuracy_top5)",
    "nnunet_val_dice": "nnU-Net validation pseudo Dice (training log)",
    "precision": "Instance precision (matched per class, IoU>=0.5)",
    "recall": "Instance recall (matched per class, IoU>=0.5)",
    "f1": "Instance F1",
    "pixel_dice": "Pixel-wise Dice (composite mask per image per class, averaged over images)",
    "pixel_iou": "Pixel-wise IoU (composite mask per image per class, averaged over images)",
    "mask_ap50": "mask AP50 (pycocotools)",
    "mask_ap50_95": "mask AP50:95 (pycocotools)",
    "dice": "Dice",
    "iou": "IoU",
}


def metric_entries(values: Dict[str, Any], *, source: str,
                   eval_set: Optional[str] = None,
                   image_count: Optional[int] = None,
                   object_count: Optional[int] = None,
                   keys: Optional[Iterable[str]] = None,
                   extra: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Convert a metric dict into provenance entries; only numeric values whose key is in keys (default METRIC_NAMES) are kept

    Args:
        values: {key: value}
        source: origin SOURCE_*
        eval_set: evaluation set description (e.g. DS-xxx/val)
        image_count / object_count: number of images and objects in the evaluation set
        keys: restrict which metric keys are recorded
        extra: fields added to every entry
    """
    allow = list(keys) if keys is not None else list(METRIC_NAMES)
    date = datetime.now().isoformat(timespec="seconds")
    out: List[Dict[str, Any]] = []
    for key in allow:
        val = values.get(key)
        if val is None or isinstance(val, bool):
            continue
        try:
            num = float(val)
        except (TypeError, ValueError):
            continue
        entry = {
            "key": key,
            "name": METRIC_NAMES.get(key, key),
            "value": num,
            "source": source,
            "source_label": SOURCE_LABELS.get(source, source),
            "eval_set": eval_set,
            "image_count": image_count,
            "object_count": object_count,
            "date": date,
        }
        if extra:
            entry.update(extra)
        out.append(entry)
    return out


def set_metric_entries(model, entries: List[Dict[str, Any]], source: str) -> None:
    """Replace entries of the same source in the model metrics_json

    Args:
        model: ModelVersion
        entries: new entries
        source: the source being replaced
    """
    data = dict(model.metrics_json or {})
    kept = [e for e in (data.get("entries") or []) if e.get("source") != source]
    data["entries"] = kept + list(entries)
    model.metrics_json = data


def model_metric_entries(model) -> List[Dict[str, Any]]:
    """All metric provenance entries of the model"""
    return list((model.metrics_json or {}).get("entries") or [])
