"""Probe whether optional dependencies such as torch / sam2 / hyperspy / OCR / PDF are available."""
from __future__ import annotations

import importlib
import os
import shutil
from typing import Any, Dict, List, Optional, Tuple

import config


def _try_import(module: str) -> Tuple[bool, Optional[str], Optional[str]]:
    """Try to import a module and return (ok, version, error)"""
    try:
        mod = importlib.import_module(module)
        ver = getattr(mod, "__version__", None)
        return True, str(ver) if ver else None, None
    except Exception as exc:
        return False, None, str(exc)


def _file_status(path: str) -> Dict[str, Any]:
    """Check whether a weights/config file exists"""
    abs_path = path if os.path.isabs(path) else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        path,
    )
    exists = os.path.isfile(abs_path)
    size_mb = round(os.path.getsize(abs_path) / (1024 * 1024), 2) if exists else 0
    return {
        "path": abs_path,
        "exists": exists,
        "size_mb": size_mb,
    }


def get_optional_deps_status() -> Dict[str, Any]:
    """Summarize optional dependency status for the Dashboard / operations scripts"""
    back_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    sam2_weights = os.path.join(
        back_root,
        "static/ai_models/sam2/sam2.1_hiera_tiny.pt",
    )

    items: List[Dict[str, Any]] = []

    ok, ver, err = _try_import("torch")
    items.append({
        "key": "torch",
        "label": "PyTorch",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "bash scripts/install_torch.sh",
    })

    ok_sam2, ver_s2, err_s2 = _try_import("sam2")
    winfo = _file_status(sam2_weights)
    sam2_status = "ok" if ok_sam2 and winfo["exists"] else (
        "partial" if ok_sam2 or winfo["exists"] else "missing"
    )
    items.append({
        "key": "sam2",
        "label": "SAM2",
        "status": sam2_status,
        "version": ver_s2,
        "weights": winfo,
        "message": err_s2,
        "install": "bash scripts/install_ai_deps.sh",
    })

    ok, ver, err = _try_import("ultralytics")
    items.append({
        "key": "ultralytics",
        "label": "Ultralytics YOLO",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "pip install ultralytics (requirements.txt)",
    })

    ok, ver, err = _try_import("mrcfile")
    items.append({
        "key": "mrcfile",
        "label": "MRC decoding",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "bash scripts/install_em_raw_deps.sh",
    })

    ok, ver, err = _try_import("hyperspy")
    items.append({
        "key": "hyperspy",
        "label": "DM3/DM4 decoding",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "bash scripts/install_hyperspy.sh",
    })

    tess_bin = shutil.which("tesseract")
    items.append({
        "key": "tesseract",
        "label": "Scale bar OCR",
        "status": "ok" if tess_bin else "missing",
        "binary": tess_bin,
        "install": "conda install -c conda-forge tesseract",
    })

    ok, ver, err = _try_import("pytesseract")
    items.append({
        "key": "pytesseract",
        "label": "pytesseract",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
    })

    ok, ver, err = _try_import("weasyprint")
    items.append({
        "key": "weasyprint",
        "label": "Report PDF",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "conda install -c conda-forge weasyprint pango cairo",
    })

    ok, ver, err = _try_import("pptx")
    items.append({
        "key": "python_pptx",
        "label": "PPT export",
        "status": "ok" if ok else "missing",
        "version": ver,
        "message": err,
        "install": "pip install python-pptx",
    })

    iqa_weights = getattr(config, "IQA_WEIGHTS", "") or ""
    iqa_dl = getattr(config, "IQA_DL_WEIGHTS", "") or ""
    iqa_path = ""
    if iqa_weights:
        iqa_path = iqa_weights if os.path.isabs(iqa_weights) else os.path.join(back_root, iqa_weights)
    iqa_dl_path = ""
    if iqa_dl:
        iqa_dl_path = iqa_dl if os.path.isabs(iqa_dl) else os.path.join(back_root, iqa_dl)
    iqa_ok = False
    iqa_kind = None
    if iqa_path and os.path.isfile(iqa_path):
        iqa_ok = True
        iqa_kind = "json" if iqa_path.lower().endswith(".json") else "weights"
    dl_ok = bool(iqa_dl_path and os.path.isfile(iqa_dl_path))
    iqa_status = "ok" if (iqa_ok or dl_ok) else "optional"
    iqa_msg = "Heuristic scoring is used when not configured"
    if dl_ok and iqa_ok:
        iqa_msg = "MLP deep learning + JSON calibration both ready"
    elif dl_ok:
        iqa_msg = "MLP deep learning weights ready"
    elif iqa_ok:
        iqa_msg = "JSON calibration weights ready"
    items.append({
        "key": "iqa_weights",
        "label": "IQA calibration / deep learning weights",
        "status": iqa_status,
        "path": iqa_dl_path or iqa_path or None,
        "kind": "mlp" if dl_ok else iqa_kind,
        "message": iqa_msg,
    })

    try:
        from utils.notify_util import get_notify_status
        notify = get_notify_status()
    except Exception as exc:
        notify = {"enabled": False, "message": str(exc)}
    notify_status = "optional"
    mode = notify.get("delivery_mode", "")
    if notify.get("enabled") and mode == "sink":
        notify_status = "ok"
    elif notify.get("enabled") and mode == "smtp" and notify.get("smtp_ready"):
        notify_status = "ok"
    elif notify.get("enabled"):
        notify_status = "partial"
    items.append({
        "key": "email_notify",
        "label": "Email notification",
        "status": notify_status,
        "enabled": notify.get("enabled"),
        "delivery_mode": mode,
        "file_sink": notify.get("file_sink"),
        "smtp_ready": notify.get("smtp_ready"),
        "outbox_count": notify.get("outbox_count"),
        "message": (
            "EMVIEW_NOTIFY=1 + EMVIEW_EMAIL_SINK=1 enables local outbox verification"
            if notify_status == "optional"
            else (
                f"mode={mode} outbox={notify.get('outbox_count', 0)}"
                if mode == "sink"
                else f"mode={mode} smtp_ready={notify.get('smtp_ready')}"
            )
        ),
        "install": "EMVIEW_NOTIFY=1 EMVIEW_EMAIL_SINK=1 bash scripts/smoke_notify.sh",
    })

    ready_core = sum(1 for x in items if x["status"] == "ok")
    try:
        from utils.device_util import resolve_torch_device
        device_resolved = resolve_torch_device()
    except Exception:
        device_resolved = getattr(config, "AI_DEVICE", "cpu")
    return {
        "items": items,
        "ready_count": ready_core,
        "total_count": len(items),
        "device": device_resolved,
        "device_config": getattr(config, "AI_DEVICE", "auto"),
    }
