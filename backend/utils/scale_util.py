# Single entry point for converting pixels to real units;
# all services must call this module, no scattered conversion logic allowed
# Units are normalized by normalize_unit (including U+00B5); compute_pixel_size_um is the only pixel size algorithm;
# scale_info_from_row reads from image_scale.pixel_size_um
from dataclasses import dataclass
from typing import Optional


# Factors converting length units to μm
_LENGTH_TO_UM = {
    "nm": 1e-3,
    "um": 1.0,
    "μm": 1.0,
    "mm": 1e3,
}


@dataclass
class ScaleInfo:
    """Scale bar calibration info

    Attributes:
        pixel_size_um: real length of 1 pixel (μm/pixel)
        calibration_method: auto / manual / null
    """
    pixel_size_um: Optional[float]
    calibration_method: Optional[str]

    @property
    def is_calibrated(self) -> bool:
        return self.pixel_size_um is not None and self.pixel_size_um > 0


def build_scale(scale_bar_pixel_length: Optional[float],
                scale_bar_real_length: Optional[float],
                scale_bar_unit: Optional[str],
                method: Optional[str]) -> ScaleInfo:
    """Build a ScaleInfo from the three scale bar elements

    Args:
        scale_bar_pixel_length: scale bar length in pixels
        scale_bar_real_length: real scale bar length
        scale_bar_unit: unit (nm/μm/mm)
        method: auto / manual / None

    Returns:
        ScaleInfo
    """
    pixel_size_um = compute_pixel_size_um(
        scale_bar_pixel_length, scale_bar_real_length, scale_bar_unit)
    if pixel_size_um is None:
        return ScaleInfo(pixel_size_um=None, calibration_method=None)
    return ScaleInfo(pixel_size_um=pixel_size_um, calibration_method=method)


def normalize_length_unit(unit: Optional[str]) -> Optional[str]:
    """Normalize a length unit to nm / μm / mm; return None if unrecognized

    Args:
        unit: raw unit (accepts µm U+00B5, um, micron, etc.)
    """
    from utils.scale_ocr import normalize_unit
    return normalize_unit(str(unit)) if unit else None


def compute_pixel_size_um(scale_bar_pixel_length: Optional[float],
                          scale_bar_real_length: Optional[float],
                          scale_bar_unit: Optional[str]) -> Optional[float]:
    """The only pixel size (μm/px) algorithm: reading x unit factor / pixel length; None if any input is invalid

    Args:
        scale_bar_pixel_length: scale bar length in pixels (original image pixels)
        scale_bar_real_length: scale bar reading
        scale_bar_unit: unit
    """
    unit = normalize_length_unit(scale_bar_unit)
    try:
        px = float(scale_bar_pixel_length or 0)
        real = float(scale_bar_real_length or 0)
    except (TypeError, ValueError):
        return None
    if px <= 0 or real <= 0 or unit is None:
        return None
    return real * _LENGTH_TO_UM[unit] / px


def scale_info_from_row(row) -> ScaleInfo:
    """image_scale row -> ScaleInfo; pixel_size_um in the database is authoritative (computed by compute_pixel_size_um on write)

    Args:
        row: ImageScale or None
    """
    if row is None:
        return ScaleInfo(pixel_size_um=None, calibration_method=None)
    value = getattr(row, "pixel_size_um", None)
    if value is not None and value > 0:
        return ScaleInfo(pixel_size_um=float(value), calibration_method=row.calibration_method)
    return build_scale(row.scale_bar_pixel_length, row.scale_bar_real_length,
                       row.scale_bar_unit, row.calibration_method)


def pixel_to_um(value_px: float, scale: ScaleInfo) -> Optional[float]:
    """Convert a pixel length to μm

    Args:
        value_px: pixel value
        scale: ScaleInfo

    Returns:
        value in μm; None if uncalibrated
    """
    if not scale.is_calibrated or value_px is None:
        return None
    return value_px * scale.pixel_size_um


def pixel_area_to_um2(area_px: float, scale: ScaleInfo) -> Optional[float]:
    """Convert a pixel area to μm²

    Args:
        area_px: area (pixel²)
        scale: ScaleInfo

    Returns:
        value in μm²; None if uncalibrated
    """
    if not scale.is_calibrated or area_px is None:
        return None
    return area_px * (scale.pixel_size_um ** 2)
