from __future__ import annotations

from io import BytesIO
from typing import Any, Dict, Optional

from PIL import Image

import config
from core.sbfsem.image_util import create_preview_image
from utils.image_io import absolute_media_path, build_media_path, ensure_dir, sync_media_to_minio
from utils.log_util import get_logger

logger = get_logger("sbfsem.preview")

# Matches the SbfsemWorkspace displayParams defaults
DEFAULT_LOW = 0.5
DEFAULT_HIGH = 99.5
DEFAULT_GAMMA = 0.95
DEFAULT_SHARPEN = 0.1
DEFAULT_MODE = "local"
DEFAULT_NORM_MAX_WIDTH = 1200
DEFAULT_THUMB_MAX_WIDTH = 512


def build_sbfsem_preview_png(
    image_id: str,
    abs_src: str,
    *,
    max_width: Optional[int] = None,
    low: float = DEFAULT_LOW,
    high: float = DEFAULT_HIGH,
    gamma: float = DEFAULT_GAMMA,
    sharpen: float = DEFAULT_SHARPEN,
    mode: str = DEFAULT_MODE,
) -> Optional[Dict[str, Any]]:
    """Convert a SBFSEM 16-bit TIFF to a normalized PNG after percentile stretch

    Args:
        image_id: image ID
        abs_src: absolute path of the source TIFF
        max_width: maximum preview width
        low/high/gamma/sharpen/mode: same as the stack browsing preview parameters

    Returns:
        {decoded, normalized_path, width, height} or None
    """
    width_cap = int(max_width or getattr(config, "SBFSEM_PREVIEW_MAX_WIDTH", DEFAULT_NORM_MAX_WIDTH))
    try:
        jpeg_bytes = create_preview_image(
            abs_src,
            width_cap,
            low,
            high,
            gamma,
            sharpen,
            mode,
        )
    except Exception as exc:
        logger.warning("SBFSEM preview generation failed %s: %s", abs_src, exc)
        return None

    try:
        with Image.open(BytesIO(jpeg_bytes)) as im:
            norm_rel = build_media_path("normalized", image_id, ".png")
            abs_out = absolute_media_path(norm_rel)
            ensure_dir(abs_out)
            im.save(abs_out, format="PNG")
            sync_media_to_minio(norm_rel)
            w, h = im.size
    except Exception as exc:
        logger.warning("SBFSEM preview write failed %s: %s", image_id, exc)
        return None

    return {
        "decoded": True,
        "normalized_path": norm_rel,
        "width": int(w),
        "height": int(h),
    }
