"""Read pixel size from the file header; returns None if unavailable, without affecting the scale-bar OCR flow.

DM3/DM4 require ncempy and are skipped if it is not installed.
"""
from __future__ import annotations

import os
import re
from typing import Optional

from utils.log_util import get_logger

logger = get_logger("scale_header")

_TAG_FEI = 34682
_TAG_ZEISS = 34118
_LEN_TO_UM = {"pm": 1e-6, "nm": 1e-3, "um": 1.0, "µm": 1.0, "μm": 1.0, "mm": 1e3, "m": 1e6}


def _fei_pixel_size_um(text: str) -> Optional[float]:
    """FEI/Thermo metadata (INI text); [Scan] PixelWidth is in meters"""
    m = re.search(r"^\s*PixelWidth\s*=\s*([0-9.eE+-]+)", text, re.MULTILINE)
    if not m:
        return None
    value = float(m.group(1))
    return value * 1e6 if value > 0 else None


def _zeiss_pixel_size_um(text: str) -> Optional[float]:
    """Zeiss CZ_SEM metadata, e.g. "Image Pixel Size = 2.233 nm" """
    m = re.search(r"Image Pixel Size\s*=\s*([0-9.eE+-]+)\s*(pm|nm|um|µm|μm|mm)", text)
    if not m:
        return None
    value = float(m.group(1)) * _LEN_TO_UM[m.group(2)]
    return value if value > 0 else None


def _fei_from_dict(meta: dict) -> Optional[float]:
    """FEI metadata already parsed by tifffile {'Scan': {'PixelWidth': m}}"""
    for section in ("Scan", "EScan"):
        value = (meta.get(section) or {}).get("PixelWidth")
        if value:
            return float(value) * 1e6
    return None


def _zeiss_from_dict(meta: dict) -> Optional[float]:
    """Zeiss metadata already parsed by tifffile {'ap_pixel_size': ('Image Pixel Size', 3.1, 'nm')}"""
    item = meta.get("ap_pixel_size")
    if isinstance(item, (tuple, list)) and len(item) >= 3:
        factor = _LEN_TO_UM.get(str(item[2]).strip())
        if factor and float(item[1]) > 0:
            return float(item[1]) * factor
    return None


def _tiff_pixel_size_um(abs_path: str) -> Optional[float]:
    """Read pixel size from FEI / Zeiss TIFF private tags (tifffile may parse them as a dict or raw text)"""
    import tifffile
    with tifffile.TiffFile(abs_path) as tif:
        page = tif.pages[0]
        for code, from_dict, from_text in ((_TAG_FEI, _fei_from_dict, _fei_pixel_size_um),
                                           (_TAG_ZEISS, _zeiss_from_dict, _zeiss_pixel_size_um)):
            tag = page.tags.get(code)
            if tag is None:
                continue
            value = tag.value
            if isinstance(value, dict):
                result = from_dict(value)
            elif isinstance(value, bytes):
                result = from_text(value.decode("latin-1", errors="ignore"))
            else:
                result = from_text(str(value))
            if result:
                return result
    return None


def _mrc_pixel_size_um(abs_path: str) -> Optional[float]:
    """MRC header voxel_size (Å) -> μm"""
    import mrcfile
    with mrcfile.open(abs_path, permissive=True, header_only=True) as mrc:
        value = float(mrc.voxel_size.x)
    return value * 1e-4 if value > 0 else None


def _dm_pixel_size_um(abs_path: str) -> Optional[float]:
    """DM3/DM4 pixel size (requires ncempy)"""
    try:
        from ncempy.io import dm  # type: ignore
    except ImportError:
        return None
    with dm.fileDM(abs_path) as f:
        data = f.getDataset(0)
    scale = float((data.get("pixelSize") or [0])[-1])
    unit = str((data.get("pixelUnit") or [""])[-1]).strip()
    factor = _LEN_TO_UM.get(unit)
    return scale * factor if factor and scale > 0 else None


def read_header_pixel_size_um(abs_path: Optional[str]) -> Optional[float]:
    """Read pixel size (μm/px) from the file header by extension; returns None on failure or if absent

    Args:
        abs_path: absolute path of the original file
    """
    if not abs_path or not os.path.isfile(abs_path):
        return None
    ext = os.path.splitext(abs_path)[1].lower()
    try:
        if ext in (".tif", ".tiff"):
            return _tiff_pixel_size_um(abs_path)
        if ext in (".mrc", ".mrcs", ".st", ".rec"):
            return _mrc_pixel_size_um(abs_path)
        if ext in (".dm3", ".dm4"):
            return _dm_pixel_size_um(abs_path)
    except Exception as exc:
        logger.warning("read header pixel size failed %s: %s", abs_path, exc)
    return None
