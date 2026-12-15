"""Load an nnUNet bundle exported by iView, run 2D inference and convert the label map into polygon objects."""
import multiprocessing
import os
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional

import cv2
import numpy as np

import config
from utils.log_util import get_logger
from utils.model_path_util import resolve_nnunet_bundle, resolve_nnunet_meta

from .base import BaseSegmenter, ObjectDict

logger = get_logger("nnunet_seg")

CASE_ID = "EMview_infer"


def _labels_to_id_name_map(labels: Dict[str, Any]) -> Dict[int, str]:
    """dataset.json labels -> {int_id: class_name}"""
    out: Dict[int, str] = {}
    for name, val in (labels or {}).items():
        try:
            lid = int(val)
        except (TypeError, ValueError):
            continue
        if lid <= 0:
            continue
        out[lid] = str(name)
    return out


def _mask_to_objects(
    label_map: np.ndarray,
    id_to_name: Dict[int, str],
    min_area: float,
) -> List[ObjectDict]:
    """Semantic label map -> list of connected-component polygons (RETR_CCOMP keeps inner holes)"""
    from ai_workers.postprocess.morphology import mask_to_rings, polygon_bbox
    objects: List[ObjectDict] = []
    if label_map is None or label_map.size == 0:
        return objects
    h, w = label_map.shape[:2]
    for label_id, class_name in id_to_name.items():
        binary = (label_map == int(label_id)).astype(np.uint8)
        if binary.max() == 0:
            continue
        for outer, holes in mask_to_rings(binary, min_area=float(min_area)):
            objects.append(ObjectDict(
                class_name=class_name,
                confidence=1.0,
                bbox=polygon_bbox(outer),
                polygon=outer,
                holes=holes,
            ))
    if not objects and label_map.max() > 0:
        logger.debug("nnUNet mask has labels but no objects above min_area=%s (%sx%s)",
                     min_area, w, h)
    return objects


_GRAY_MODES = ("1", "L", "LA", "I", "I;16", "I;16B", "I;16L", "F")


def is_gray_like(im) -> bool:
    """Whether a PIL image is grayscale (including pseudo-color storage with three identical channels)

    Args:
        im: PIL.Image
    """
    if im.mode in _GRAY_MODES:
        return True
    if im.mode == "P":
        im = im.convert("RGB")
    if im.mode in ("RGB", "RGBA"):
        arr = np.asarray(im.convert("RGB"))
        return bool(np.array_equal(arr[..., 0], arr[..., 1]) and np.array_equal(arr[..., 1], arr[..., 2]))
    return False


def nnunet_channel_image(im, channels: int):
    """Convert the input image to the number of model channels (shared by training export and inference)

    Args:
        im: PIL.Image
        channels: 1 (grayscale) or 3 (RGB)
    """
    return im.convert("L") if int(channels) == 1 else im.convert("RGB")


def channel_names_for(channels: int) -> Dict[str, str]:
    """dataset.json channel_names"""
    return {"0": "EM"} if int(channels) == 1 else {"0": "R", "1": "G", "2": "B"}


def bundle_channel_count(bundle_dir: Optional[str], meta: Dict[str, Any]) -> Optional[int]:
    """Number of input channels used in training: meta.channel_names first, then the nnU-Net dataset.json inside the bundle

    Args:
        bundle_dir: training results directory
        meta: content of nnunet_meta.json
    """
    names = meta.get("channel_names")
    if not names and bundle_dir:
        path = os.path.join(bundle_dir, "dataset.json")
        if os.path.isfile(path):
            import json
            with open(path, encoding="utf-8") as fp:
                names = (json.load(fp) or {}).get("channel_names")
    return len(names) if names else None


def _prepare_nnunet_input(image_path: str, input_dir: str, channels: int) -> str:
    """Convert an image to the nnUNet 2D input {case}_0000.png, with the channel count matching training

    Args:
        image_path: source image
        input_dir: nnU-Net input directory
        channels: number of channels used in training
    """
    from PIL import Image
    dst = os.path.join(input_dir, f"{CASE_ID}_0000.png")
    with Image.open(image_path) as im:
        nnunet_channel_image(im, channels).save(dst, format="PNG")
    return dst


def _is_daemon_worker() -> bool:
    """The Celery worker is a daemon process and cannot spawn subprocesses directly"""
    return bool(multiprocessing.current_process().daemon)


def _trainer_folder_name(meta: Dict[str, Any]) -> str:
    """Build the trainer directory name under nnUNet results from meta"""
    trainer = (meta.get("trainer") or "nnUNetTrainer").strip()
    configuration = (meta.get("configuration") or "2d").strip()
    return f"{trainer}__nnUNetPlans__{configuration}"


def _resolve_predict_device() -> str:
    """Inference device: cuda / cpu"""
    try:
        import torch
        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


def _build_nnunet_results_root(model_folder: str, meta: Dict[str, Any]) -> Optional[str]:
    """Build an nnUNet_results layout in a temporary directory and symlink it to the bundle

    The nnUNet v2.7 CLI locates the model through nnUNet_results/DatasetXXX/trainer_folder.
    """
    folder_name = (meta.get("folder_name") or "").strip()
    dataset_id = meta.get("nnunet_dataset_id")
    if not folder_name or dataset_id is None:
        logger.error("nnUNet meta missing folder_name or nnunet_dataset_id")
        return None
    if not model_folder or not os.path.isdir(model_folder):
        return None

    results_root = tempfile.mkdtemp(prefix="emview-nnunet-results-")
    trainer_dir = os.path.join(
        results_root,
        folder_name,
        _trainer_folder_name(meta),
    )
    os.makedirs(os.path.dirname(trainer_dir), exist_ok=True)
    os.symlink(os.path.abspath(model_folder), trainer_dir)
    return results_root


def _read_prediction_mask(output_dir: str, case_id: str = CASE_ID) -> Optional[np.ndarray]:
    """Read the nnUNet output label map"""
    for name in (f"{case_id}.png", f"{case_id}.tif", f"{case_id}.tiff"):
        p = os.path.join(output_dir, name)
        if os.path.isfile(p):
            arr = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            if arr is not None:
                return arr
    for fn in os.listdir(output_dir):
        if fn.endswith((".png", ".tif", ".tiff")):
            p = os.path.join(output_dir, fn)
            arr = cv2.imread(p, cv2.IMREAD_UNCHANGED)
            if arr is not None:
                return arr
    return None


def _should_use_subprocess() -> bool:
    """When running under a Celery daemon or a non-real-script __main__, the CLI subprocess must be used"""
    if _is_daemon_worker():
        return True
    import sys
    main_mod = sys.modules.get("__main__")
    main_file = getattr(main_mod, "__file__", None) or ""
    if not main_file or main_file in ("<stdin>", "-c"):
        return True
    return False


def _predict_python(
    image_path: str,
    model_folder: str,
    fold: int,
    checkpoint: str,
    channels: int = 3,
) -> Optional[np.ndarray]:
    """Run inference with the nnUNet v2 Python API"""
    try:
        from core.training.nnunetv2_catalog import patch_nnunet_compile_env
        patch_nnunet_compile_env(os.environ)
        import torch
        from nnunetv2.inference.predict_from_raw_data import nnUNetPredictor
    except Exception as exc:
        logger.warning("nnUNet Python API unavailable: %s", exc)
        return None

    case_id = "EMview_infer"
    with tempfile.TemporaryDirectory(prefix="emview-nnunet-in-") as input_dir:
        with tempfile.TemporaryDirectory(prefix="emview-nnunet-out-") as output_dir:
            input_file = _prepare_nnunet_input(image_path, input_dir, channels)
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            predictor = nnUNetPredictor(
                tile_step_size=0.5,
                use_gaussian=True,
                use_mirroring=True,
                perform_everything_on_device=True,
                device=device,
                verbose=False,
                verbose_preprocessing=False,
                allow_tqdm=False,
            )
            predictor.initialize_from_trained_model_folder(
                model_folder,
                use_folds=(int(fold),),
                checkpoint_name=checkpoint,
            )
            predictor.predict_from_files(
                [[input_file]],
                [output_dir],
                save_probabilities=False,
                overwrite=True,
                num_processes_preprocessing=1,
                num_processes_segmentation_export=1,
                folder_with_segs_from_prev_stage=None,
                num_parts=1,
                part_id=0,
            )
            return _read_prediction_mask(output_dir, case_id)


def _predict_subprocess(
    image_path: str,
    model_folder: str,
    fold: int,
    checkpoint: str,
    meta: Dict[str, Any],
    channels: int = 3,
) -> Optional[np.ndarray]:
    """Run nnUNetv2_predict CLI (separate subprocess, compatible with Celery daemon workers)"""
    bin_name = "nnUNetv2_predict"
    if not shutil.which(bin_name):
        return None

    dataset_id = meta.get("nnunet_dataset_id")
    configuration = (meta.get("configuration") or "2d").strip()
    trainer = (meta.get("trainer") or "nnUNetTrainer").strip()
    if dataset_id is None:
        logger.error("nnUNet meta missing nnunet_dataset_id")
        return None

    results_root = _build_nnunet_results_root(model_folder, meta)
    if not results_root:
        return None

    try:
        with tempfile.TemporaryDirectory(prefix="emview-nnunet-in-") as input_dir:
            with tempfile.TemporaryDirectory(prefix="emview-nnunet-out-") as output_dir:
                _prepare_nnunet_input(image_path, input_dir, channels)
                cmd = [
                    bin_name,
                    "-i", input_dir,
                    "-o", output_dir,
                    "-d", str(int(dataset_id)),
                    "-c", configuration,
                    "-tr", trainer,
                    "-f", str(int(fold)),
                    "-chk", checkpoint,
                    "-device", _resolve_predict_device(),
                    "-npp", "1",
                    "-nps", "1",
                ]
                logger.info("nnUNet CLI predict: %s", " ".join(cmd))
                from core.training.nnunetv2_catalog import patch_nnunet_compile_env
                env = patch_nnunet_compile_env(os.environ.copy())
                env["nnUNet_results"] = results_root
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=600,
                )
                if proc.returncode != 0:
                    logger.error(
                        "nnUNet CLI failed: %s",
                        (proc.stderr or proc.stdout)[-800:],
                    )
                    return None
                return _read_prediction_mask(output_dir, CASE_ID)
    finally:
        shutil.rmtree(results_root, ignore_errors=True)


class NnunetSegSegmenter(BaseSegmenter):
    """nnUNet v2 semantic segmentation inference (bundle produced by iView training)"""

    def __init__(self, weights_path: Optional[str] = None, conf: float = 0.3):
        super().__init__(weights_path=weights_path, conf=conf)
        self._bundle_dir: Optional[str] = None
        self._meta: Dict[str, Any] = {}
        self._id_to_name: Dict[int, str] = {}
        self._fold = 0
        self._checkpoint = "checkpoint_final.pth"
        self._min_area = float(getattr(config, "NNUNET_MIN_OBJECT_AREA", 32))

    def load(self) -> None:
        """Resolve the bundle directory and meta.json"""
        if self._bundle_dir:
            return
        self._bundle_dir = resolve_nnunet_bundle(self.weights_path)
        self._meta = resolve_nnunet_meta(self.weights_path) or {}
        labels = self._meta.get("labels") or {}
        self._id_to_name = _labels_to_id_name_map(labels)
        if not self._id_to_name:
            names = self._meta.get("class_names") or []
            self._id_to_name = {i + 1: n for i, n in enumerate(names)}
        fold = self._meta.get("fold", 0)
        try:
            self._fold = int(fold)
        except (TypeError, ValueError):
            self._fold = 0
        if not self._bundle_dir or not os.path.isdir(self._bundle_dir):
            logger.warning("nnUNet bundle not found for path=%s", self.weights_path)
            self._bundle_dir = None

    @property
    def engine(self) -> str:
        return "nnunetv2"

    def predict(self, image_path: str) -> List[ObjectDict]:
        """Run nnUNet inference and convert to an ObjectDict list"""
        self.load()
        if not self._bundle_dir:
            raise RuntimeError(f"nnUNet model directory does not exist: {self.weights_path}")
        if not os.path.isfile(image_path):
            raise RuntimeError(f"Inference image does not exist: {image_path}")
        channels = bundle_channel_count(self._bundle_dir, self._meta)
        if channels not in (1, 3):
            raise RuntimeError(f"Cannot determine the number of input channels used in nnUNet model training ({channels})")

        label_map = _predict_subprocess(
            image_path, self._bundle_dir, self._fold, self._checkpoint, self._meta, channels,
        )
        if label_map is None:
            raise RuntimeError(f"nnUNet inference failed: {os.path.basename(image_path)}")

        if label_map.ndim == 3:
            label_map = label_map[:, :, 0]
        return _mask_to_objects(label_map, self._id_to_name, self._min_area)
