# Dataset labels come from the dataset label snapshot; train+val go to imagesTr (nnU-Net internal cross-validation), test goes to imagesTs/labelsTs
# Single channel if all images are grayscale, otherwise uniform RGB; channel count is written to dataset.json and returned for inference alignment
"""Export an iView Dataset + DetectedObject as an nnUNet v2 dataset directory structure."""
import json
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from PIL import Image as PilImage, ImageDraw
from sqlalchemy.orm import Session

from core.training.nnunetv2_catalog import allocate_dataset_id, dataset_folder_name
from models.mysql.annotation import Dataset, DatasetImage
from models.mysql.image import Image
from utils.image_io import absolute_media_path, ensure_dir
from utils.log_util import get_logger

logger = get_logger("dataset_nnunet")


def _safe_case_id(image_id: str, index: int) -> str:
    """Generate an nnUNet case identifier (letters, digits and underscores only)"""
    base = re.sub(r"[^a-zA-Z0-9_]", "_", (image_id or f"case_{index}"))
    return base[:48] or f"case_{index:04d}"


def _build_label_mask(
    width: int,
    height: int,
    objs: list,
    name_to_id: Dict[str, int],
    default_class: Optional[str],
) -> PilImage.Image:
    """Rasterize polygon annotations into a semantic segmentation label map (uint8 class IDs)"""
    mask = PilImage.new("L", (width, height), 0)
    draw = ImageDraw.Draw(mask)
    for obj in objs:
        name = (obj.class_name or default_class or "object").strip()
        label_id = name_to_id.get(name, 0)
        if label_id <= 0:
            continue
        poly = obj.polygon or []
        if len(poly) < 3:
            continue
        flat = [(float(p[0]), float(p[1])) for p in poly]
        draw.polygon(flat, fill=label_id)
    return mask


def export_dataset_to_nnunet(
    db: Session,
    dataset_id: str,
    output_root: str,
    training_id: str,
    default_class: Optional[str] = None,
) -> Dict[str, Any]:
    """Export a dataset as an nnUNet v2 directory (imagesTr / labelsTr + dataset.json)

    Args:
        db: Session
        dataset_id: dataset ID
        output_root: nnUNet root directory relative to data/ (raw/preprocessed/results are created under it)
        training_id: training job ID (used to allocate the nnUNet dataset id)
        default_class: default class when class_name is missing

    Returns:
        {dataset_id, dataset_name, folder_name, raw_dir, class_names, image_count, ...}
    """
    ds = db.query(Dataset).filter(Dataset.dataset_id == dataset_id).first()
    if not ds:
        raise ValueError(f"dataset not found: {dataset_id}")

    rows = (
        db.query(DatasetImage)
        .filter(DatasetImage.dataset_id == dataset_id)
        .all()
    )
    if not rows:
        raise ValueError("dataset has no images")

    nn_id = allocate_dataset_id(training_id)
    folder = dataset_folder_name(nn_id, suffix=ds.dataset_name or "EMview")
    root_abs = absolute_media_path(output_root)
    raw_abs = os.path.join(root_abs, "raw", folder)
    images_tr = os.path.join(raw_abs, "imagesTr")
    labels_tr = os.path.join(raw_abs, "labelsTr")
    ensure_dir(images_tr)
    ensure_dir(labels_tr)

    from services.dataset_snapshot_service import load_snapshot, snapshot_images, verify_image_md5
    snap = load_snapshot(db, ds)
    images_ts = os.path.join(raw_abs, "imagesTs")
    labels_ts = os.path.join(raw_abs, "labelsTs")
    class_names: Set[str] = set()
    pending: List[Tuple[Dict[str, Any], str, list]] = []
    for entry, objs in snapshot_images(snap):
        if not entry.get("file_name") or not objs:
            continue
        for obj in objs:
            name = (obj.class_name or default_class or ds.target_code or "object").strip()
            class_names.add(name)
        part = "test" if entry.get("split") == "test" else "train"
        pending.append((entry, part, objs))

    if not class_names:
        fallback = default_class or ds.target_code or "object"
        class_names.add(fallback)

    from ai_workers.adapters.nnunet_seg import channel_names_for, is_gray_like, nnunet_channel_image
    channels = 1
    for entry, _part, _objs in pending:
        src_abs = absolute_media_path(entry["file_name"])
        if not os.path.isfile(src_abs):
            continue
        with PilImage.open(src_abs) as im:
            if not is_gray_like(im):
                channels = 3
                break

    names_sorted = sorted(class_names)
    name_to_id = {n: i + 1 for i, n in enumerate(names_sorted)}
    labels_json = {"background": 0}
    for name in names_sorted:
        labels_json[name] = name_to_id[name]

    image_count = 0
    label_count = 0
    case_index = 0

    test_count = 0
    for entry, part, objs in pending:
        image_id = entry["image_id"]
        src_abs = absolute_media_path(entry["file_name"])
        if not os.path.isfile(src_abs):
            logger.warning("nnUNet export skipped missing image %s", src_abs)
            continue
        verify_image_md5(entry)
        case_id = _safe_case_id(image_id, case_index)
        case_index += 1
        img_dir, lbl_dir = (images_ts, labels_ts) if part == "test" else (images_tr, labels_tr)
        ensure_dir(img_dir)
        ensure_dir(lbl_dir)
        img_dst = os.path.join(img_dir, f"{case_id}_0000.png")
        label_dst = os.path.join(lbl_dir, f"{case_id}.png")

        with PilImage.open(src_abs) as im:
            width, height = im.size
            nnunet_channel_image(im, channels).save(img_dst, format="PNG")

        mask = _build_label_mask(width, height, objs, name_to_id, default_class)
        mask.save(label_dst, format="PNG")

        if part == "test":
            test_count += 1
            continue
        image_count += 1
        label_count += len(objs)

    if image_count < 1:
        raise ValueError("no labeled training images exported for nnUNet")

    channel_names = channel_names_for(channels)

    dataset_json = {
        "channel_names": channel_names,
        "labels": labels_json,
        "numTraining": image_count,
        "file_ending": ".png",
    }
    json_path = os.path.join(raw_abs, "dataset.json")
    with open(json_path, "w", encoding="utf-8") as fp:
        json.dump(dataset_json, fp, indent=2, ensure_ascii=False)

    preprocessed_abs = os.path.join(root_abs, "preprocessed")
    results_abs = os.path.join(root_abs, "results")
    ensure_dir(preprocessed_abs)
    ensure_dir(results_abs)

    return {
        "nnunet_dataset_id": nn_id,
        "dataset_name": folder,
        "folder_name": folder,
        "raw_dir": os.path.join(output_root, "raw", folder),
        "nnunet_root": output_root,
        "class_names": names_sorted,
        "labels": labels_json,
        "image_count": image_count,
        "label_count": label_count,
        "dataset_json": json_path,
        "test_image_count": test_count,
        "channel_names": channel_names,
        "snapshot_md5": ds.snapshot_md5,
    }
