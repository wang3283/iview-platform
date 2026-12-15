"""Call the nnUNet v2 CLI inside a Celery worker for planning, preprocessing and training."""
import glob
import os
import re
import shutil
import subprocess
from typing import Any, Callable, Dict, List, Optional

from core.training.nnunetv2_catalog import check_nnunet_cli_available
from utils.log_util import get_logger

logger = get_logger("train_nnunet")


class TrainingCancelled(Exception):
    """Training cancelled by the user"""


_EPOCH_RE = re.compile(
    r"epoch\s*:?\s*(\d+)\s*/\s*(\d+)",
    re.IGNORECASE,
)
_EPOCH_LINE_RE = re.compile(r"Epoch\s+(\d+)\s*$", re.IGNORECASE)
_LOSS_RE = re.compile(
    r"loss\s*[:=]\s*([0-9.eE+-]+)",
    re.IGNORECASE,
)
_TRAIN_LOSS_RE = re.compile(r"train_loss\s+([-\d.eE+]+)", re.IGNORECASE)
_VAL_LOSS_RE = re.compile(r"val_loss\s+([-\d.eE+]+)", re.IGNORECASE)
_PSEUDO_DICE_RE = re.compile(
    r"Pseudo dice\s*\[.*?([\d.eE+-]+)",
    re.IGNORECASE,
)
_MEAN_VAL_DICE_RE = re.compile(
    r"Mean Validation Dice:\s*([\d.eE+-]+)",
    re.IGNORECASE,
)


def _nnunet_env(nnunet_root_abs: str) -> Dict[str, str]:
    """Build the three nnUNet path environment variables"""
    from core.training.nnunetv2_catalog import patch_nnunet_compile_env

    env = os.environ.copy()
    env["nnUNet_raw"] = os.path.join(nnunet_root_abs, "raw")
    env["nnUNet_preprocessed"] = os.path.join(nnunet_root_abs, "preprocessed")
    env["nnUNet_results"] = os.path.join(nnunet_root_abs, "results")
    return patch_nnunet_compile_env(env)


def _resolve_device(device: str) -> str:
    """Map the iView device to the nnUNet -device argument"""
    d = (device or "cpu").strip().lower()
    if d in ("cpu",):
        return "cpu"
    if d.isdigit():
        return "cuda" if d == "0" else f"cuda:{d}"
    if d.startswith("cuda"):
        return d
    return "cuda"


def _find_results_dir(
    nnunet_root_abs: str,
    folder_name: str,
    configuration: str,
    fold: int,
) -> Optional[str]:
    """Locate the nnUNet training output directory"""
    base = os.path.join(nnunet_root_abs, "results", folder_name)
    if not os.path.isdir(base):
        return None
    pattern = os.path.join(base, f"**/*{configuration}*fold_{fold}*")
    matches = sorted(glob.glob(pattern, recursive=True))
    if not matches:
        matches = sorted(glob.glob(os.path.join(base, f"**/fold_{fold}"), recursive=True))
    for path in reversed(matches):
        if os.path.isdir(path) and os.path.isfile(os.path.join(path, "progress.png")):
            return path
    for path in reversed(matches):
        if os.path.isdir(path):
            return path
    return None


def _find_checkpoint(results_dir: str) -> Optional[str]:
    """Find the final or best checkpoint"""
    for name in ("checkpoint_final.pth", "checkpoint_best.pth", "checkpoint_latest.pth"):
        p = os.path.join(results_dir, name)
        if os.path.isfile(p):
            return p
    return None


def _parse_progress_line(line: str) -> Dict[str, Any]:
    """Parse epoch / loss from a log line"""
    out: Dict[str, Any] = {}
    stripped = (line or "").strip()
    m = _EPOCH_RE.search(stripped)
    if m:
        out["epoch"] = int(m.group(1))
        out["epochs"] = int(m.group(2))
    else:
        m0 = _EPOCH_LINE_RE.search(stripped)
        if m0:
            out["epoch"] = int(m0.group(1))
    m2 = _LOSS_RE.search(stripped)
    if m2:
        try:
            out["loss"] = float(m2.group(1))
        except ValueError:
            pass
    else:
        m3 = _TRAIN_LOSS_RE.search(stripped)
        if m3:
            try:
                out["loss"] = float(m3.group(1))
            except ValueError:
                pass
    return out


def parse_training_log_summary(results_dir: str) -> Dict[str, Any]:
    """Extract the final epoch, loss and nnUNet validation Dice from the fold training log"""
    summary: Dict[str, Any] = {}
    if not results_dir or not os.path.isdir(results_dir):
        return summary
    log_files = sorted(glob.glob(os.path.join(results_dir, "**", "training_log*.txt"), recursive=True))
    if not log_files:
        log_files = sorted(glob.glob(os.path.join(results_dir, "training_log*.txt")))
    if not log_files:
        return summary
    text = ""
    try:
        with open(log_files[-1], "r", encoding="utf-8", errors="ignore") as fp:
            text = fp.read()
    except OSError:
        return summary

    last_epoch = None
    last_train_loss = None
    last_val_loss = None
    last_pseudo_dice = None
    mean_val_dice = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        m_ep = _EPOCH_LINE_RE.search(line)
        if m_ep:
            last_epoch = int(m_ep.group(1))
        m_tl = _TRAIN_LOSS_RE.search(line)
        if m_tl:
            try:
                last_train_loss = float(m_tl.group(1))
            except ValueError:
                pass
        m_vl = _VAL_LOSS_RE.search(line)
        if m_vl:
            try:
                last_val_loss = float(m_vl.group(1))
            except ValueError:
                pass
        m_pd = _PSEUDO_DICE_RE.search(line)
        if m_pd:
            try:
                last_pseudo_dice = float(m_pd.group(1))
            except ValueError:
                pass
        m_mv = _MEAN_VAL_DICE_RE.search(line)
        if m_mv:
            try:
                mean_val_dice = float(m_mv.group(1))
            except ValueError:
                pass

    if last_epoch is not None:
        summary["final_epoch"] = last_epoch
    if last_train_loss is not None:
        summary["last_train_loss"] = round(last_train_loss, 4)
    if last_val_loss is not None:
        summary["last_val_loss"] = round(last_val_loss, 4)
    if last_pseudo_dice is not None:
        summary["last_pseudo_dice"] = round(last_pseudo_dice, 4)
    if mean_val_dice is not None:
        summary["nnunet_val_dice"] = round(mean_val_dice, 4)
    return summary


def _collect_artifacts(results_dir: str) -> Dict[str, Any]:
    """Collect nnUNet training artifacts"""
    artifacts: Dict[str, Any] = {"charts": [], "val_images": [], "weights": []}
    if not results_dir or not os.path.isdir(results_dir):
        return artifacts
    progress_png = os.path.join(results_dir, "progress.png")
    if os.path.isfile(progress_png):
        artifacts["charts"].append({"name": "progress.png", "path": progress_png})
    for name in ("checkpoint_final.pth", "checkpoint_best.pth"):
        p = os.path.join(results_dir, name)
        if os.path.isfile(p):
            artifacts["weights"].append({"name": name, "path": p})
    debug_dir = os.path.join(results_dir, "debug.json")
    if os.path.isfile(debug_dir):
        artifacts["debug_json"] = debug_dir
    return artifacts


def _copy_artifacts_to_media(
    artifacts: Dict[str, Any],
    training_id: str,
    sync_fn: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Copy artifacts to data/training/{id}/artifacts"""
    from utils.image_io import absolute_media_path, ensure_dir

    rel_prefix = os.path.join("training", training_id, "artifacts")
    abs_prefix = absolute_media_path(rel_prefix)
    ensure_dir(abs_prefix)
    out: Dict[str, Any] = {"charts": [], "val_images": [], "weights": []}

    def _copy_one(src: str, sub: str) -> str:
        name = os.path.basename(src)
        rel = os.path.join(rel_prefix, sub, name)
        dst = absolute_media_path(rel)
        ensure_dir(dst)
        shutil.copy2(src, dst)
        if sync_fn:
            sync_fn(rel)
        return rel

    for item in artifacts.get("charts") or []:
        rel = _copy_one(item["path"], "charts")
        out["charts"].append({"name": item["name"], "url": rel})
    for item in artifacts.get("weights") or []:
        rel = _copy_one(item["path"], "weights")
        out["weights"].append({"name": item["name"], "url": rel})
    return out


def _run_subprocess_stream(
    cmd: List[str],
    env: Dict[str, str],
    progress_cb: Optional[Callable[[Dict[str, Any]], None]],
    cancel_check: Optional[Callable[[], bool]],
    total_epochs_hint: Optional[int] = None,
) -> None:
    """Run a subprocess and parse progress from its streamed output"""
    proc = subprocess.Popen(
        cmd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        if cancel_check and cancel_check():
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            raise TrainingCancelled("training cancelled by user")
        stripped = (line or "").strip()
        if stripped:
            logger.info("[nnUNet] %s", stripped)
        meta = _parse_progress_line(stripped)
        if meta and progress_cb:
            if total_epochs_hint and "epochs" not in meta:
                meta["epochs"] = total_epochs_hint
            if meta.get("epoch") and meta.get("epochs"):
                meta["progress"] = float(meta["epoch"]) / float(meta["epochs"])
            progress_cb(meta)
    code = proc.wait()
    if code != 0:
        raise RuntimeError(f"nnUNet command failed ({code}): {' '.join(cmd)}")


def run_nnunet_training(
    nnunet_root_abs: str,
    nnunet_dataset_id: int,
    folder_name: str,
    configuration: str = "2d",
    fold: Any = 0,
    device: str = "cuda",
    num_epochs: Optional[int] = None,
    verify_dataset_integrity: bool = True,
    continue_training: bool = False,
    trainer: Optional[str] = None,
    progress_cb: Optional[Callable[[Dict[str, Any]], None]] = None,
    training_id: Optional[str] = None,
    sync_media_fn: Optional[Callable[[str], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> Dict[str, Any]:
    """Run nnUNet v2 planning, preprocessing and training

    Args:
        nnunet_root_abs: absolute path of the nnUNet root (containing raw/preprocessed/results)
        nnunet_dataset_id: numeric dataset ID
        folder_name: DatasetXXX_Name
        configuration: 2d / 3d_fullres etc.
        fold: 0-4 or "all"
        device: cpu / cuda / cuda:0
        num_epochs: optional override of the number of epochs
        verify_dataset_integrity: whether to verify during plan
        continue_training: whether to continue from a checkpoint
        trainer: nnUNet -tr trainer class name (e.g. nnUNetTrainer_20epochs)
        progress_cb: progress callback
        training_id: training ID (artifact archiving)
        sync_media_fn: MinIO sync
        cancel_check: cancellation check

    Returns:
        {status, best_weights, metrics, run_dir, artifacts}
    """
    from core.training.nnunetv2_catalog import resolve_trainer_for_epochs

    cli = check_nnunet_cli_available()
    if not cli.get("available"):
        raise RuntimeError(
            "nnUNet v2 CLI not found. Install nnunetv2 on the training server."
        )

    env = _nnunet_env(nnunet_root_abs)
    os.makedirs(env["nnUNet_raw"], exist_ok=True)
    os.makedirs(env["nnUNet_preprocessed"], exist_ok=True)
    os.makedirs(env["nnUNet_results"], exist_ok=True)

    plan_cmd = [
        "nnUNetv2_plan_and_preprocess",
        "-d", str(nnunet_dataset_id),
    ]
    if verify_dataset_integrity:
        plan_cmd.append("--verify_dataset_integrity")

    logger.info("nnUNet plan/preprocess start dataset=%s", nnunet_dataset_id)
    _run_subprocess_stream(plan_cmd, env, progress_cb, cancel_check)

    folds_to_run: List[int]
    if fold == "all":
        folds_to_run = list(range(5))
    else:
        folds_to_run = [int(fold)]

    nn_device = _resolve_device(device)
    trainer_name = (trainer or "").strip() or resolve_trainer_for_epochs(num_epochs)
    last_results_dir = None
    last_checkpoint = None

    for f in folds_to_run:
        if cancel_check and cancel_check():
            raise TrainingCancelled("training cancelled by user")
        train_cmd = [
            "nnUNetv2_train",
            str(nnunet_dataset_id),
            configuration,
            str(f),
            "-device", nn_device,
        ]
        if continue_training:
            train_cmd.append("-c")
        if trainer_name:
            train_cmd.extend(["-tr", trainer_name])

        logger.info(
            "nnUNet train start dataset=%s config=%s fold=%s device=%s trainer=%s",
            nnunet_dataset_id, configuration, f, nn_device, trainer_name or "default",
        )
        _run_subprocess_stream(
            train_cmd,
            env,
            progress_cb,
            cancel_check,
            total_epochs_hint=num_epochs,
        )
        last_results_dir = _find_results_dir(
            nnunet_root_abs, folder_name, configuration, f,
        )
        if last_results_dir:
            ckpt = _find_checkpoint(last_results_dir)
            if ckpt:
                last_checkpoint = ckpt
        if progress_cb:
            progress_cb({"progress": 1.0, "fold": f, "folds_total": len(folds_to_run)})

    if not last_results_dir or not last_checkpoint:
        raise RuntimeError("nnUNet training finished but checkpoint not found")

    model_folder = os.path.dirname(last_results_dir)
    raw_artifacts = _collect_artifacts(last_results_dir)
    media_artifacts = {}
    if training_id:
        media_artifacts = _copy_artifacts_to_media(
            raw_artifacts, training_id, sync_media_fn,
        )

    metrics: Dict[str, Any] = {
        "framework": "nnunetv2",
        "configuration": configuration,
        "fold": fold,
        "nnunet_dataset_id": nnunet_dataset_id,
        "trainer": trainer_name,
    }
    training_summary = parse_training_log_summary(last_results_dir or "")
    if training_summary.get("nnunet_val_dice") is not None:
        metrics["nnunet_val_dice"] = training_summary["nnunet_val_dice"]

    return {
        "status": "success",
        "best_weights": last_checkpoint,
        "model_folder": model_folder,
        "metrics": metrics,
        "training_summary": training_summary,
        "run_dir": last_results_dir,
        "artifacts": media_artifacts or raw_artifacts,
    }
