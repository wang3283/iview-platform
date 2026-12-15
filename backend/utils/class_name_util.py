import re
from typing import Any, Dict, Iterable, List, Optional

DETECT_MODE_ALL = "all"
DETECT_MODE_SINGLE = "single"
AI_TARGET_ALL_CODE = "__all__"


# Platform dictionary code -> class_name spellings that may occur in the database
_TARGET_CLASS_VARIANTS = {
    "chloroplast": ["chloroplast"],
    "mitochondria": ["mitochondria", "mitochondrion"],
    "nucleus": ["nucleus"],
    "plastoglobule": ["plastoglobule"],
    "endoplasmic_reticulum": ["endoplasmic_reticulum"],
    "lipid_droplet": ["lipid_droplet"],
    "plant_organelle": ["chloroplast", "mitochondria", "mitochondrion", "nucleus"],
}

# Raw model / annotation class name -> platform dictionary code (lower-case keys)
_MODEL_TO_DICT = {
    "mitochondrion": "mitochondria",
}


def normalize_class_name(class_name: Optional[str]) -> str:
    """Map a raw model class name to the platform dictionary code"""
    raw = (class_name or "").strip()
    if not raw:
        return raw
    return _MODEL_TO_DICT.get(raw.lower(), raw)


def sanitize_class_code(raw: Optional[str]) -> str:
    """Normalize user input / model-service labels to a platform class_name code (alphanumeric and underscore)"""
    s = normalize_class_name((raw or "").strip())
    if not s:
        return ""
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^\w\-]", "", s)
    return s[:60]


def parse_target_codes(raw: Optional[str]) -> List[str]:
    """Parse the comma-separated annotation_task.target_codes string"""
    if not raw:
        return []
    return [c.strip() for c in str(raw).split(",") if c.strip()]


def merge_target_code_lists(*lists: Iterable[str]) -> List[str]:
    """Merge several class lists, de-duplicating in order of appearance (case-insensitive)"""
    seen = set()
    out: List[str] = []
    for lst in lists:
        for item in lst:
            code = sanitize_class_code(item)
            if not code:
                continue
            key = code.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(code)
    return out


def is_all_target_code(code: Optional[str]) -> bool:
    """Whether the code is the "detect all targets" placeholder"""
    if code is None:
        return True
    raw = str(code).strip().lower()
    return raw in ("", "__all__", "all", "auto", "*", "multi")


def resolve_detect_mode(params: Optional[Dict[str, Any]],
                        target_code: Optional[str]) -> str:
    """Parse the AI task detection mode: all = output all classes, single = keep only the given class"""
    mode = (params or {}).get("detect_mode")
    if mode in (DETECT_MODE_ALL, DETECT_MODE_SINGLE):
        return mode
    if is_all_target_code(target_code):
        return DETECT_MODE_ALL
    return DETECT_MODE_SINGLE


def object_matches_target(class_name: Optional[str], target_code: Optional[str]) -> bool:
    """Whether a detected class_name belongs to target_code (including alias variants)"""
    if is_all_target_code(target_code):
        return True
    norm = sanitize_class_code(normalize_class_name(class_name or ""))
    code = sanitize_class_code(target_code or "")
    if not code:
        return True
    allowed = set(class_names_for_target(code))
    allowed.add(code)
    allowed.add(sanitize_class_code(normalize_class_name(code)))
    return norm in allowed or sanitize_class_code(class_name or "") in allowed


def object_matches_any_target(class_name: Optional[str],
                              target_codes: Optional[List[str]]) -> bool:
    """Whether a detected class name belongs to any target class (case-insensitive; always True when targets are empty or contain the all placeholder)

    Used to filter batch pre-labeling by the target classes of the annotation task
    """
    codes = [c for c in (target_codes or []) if str(c or "").strip()]
    if not codes or any(is_all_target_code(c) for c in codes):
        return True
    for code in codes:
        if object_matches_target(class_name, code):
            return True
        if object_matches_target((class_name or "").lower(), str(code).lower()):
            return True
    return False


def filter_detected_object_dicts(objects: List[Dict[str, Any]],
                                 target_code: Optional[str],
                                 detect_mode: str) -> List[Dict[str, Any]]:
    """Filter a list of inference result dicts by detection mode (run_single output)"""
    if detect_mode != DETECT_MODE_SINGLE or is_all_target_code(target_code):
        return objects
    return [o for o in objects if object_matches_target(o.get("class_name"), target_code)]


def filter_segmentation_objects(objects: List[Any],
                                target_code: Optional[str],
                                detect_mode: str) -> List[Any]:
    """Filter a list of adapter ObjectDict by detection mode"""
    if detect_mode != DETECT_MODE_SINGLE or is_all_target_code(target_code):
        return objects
    kept = []
    for obj in objects:
        name = getattr(obj, "class_name", None) or (obj.get("class_name") if isinstance(obj, dict) else None)
        if object_matches_target(name, target_code):
            kept.append(obj)
    return kept


def class_names_for_target(target_code: Optional[str]) -> List[str]:
    """For statistics/filtering: candidate detected_object.class_name values for a target_code"""
    if not target_code:
        return []
    key = target_code.strip()
    if key in _TARGET_CLASS_VARIANTS:
        return list(_TARGET_CLASS_VARIANTS[key])
    return [key]


def class_names_for_targets(target_codes: Optional[List[str]]) -> List[str]:
    """Multi-select target classes: merge all class_name variants (de-duplicated)"""
    if not target_codes:
        return []
    seen = set()
    out: List[str] = []
    for code in target_codes:
        if not code:
            continue
        for name in class_names_for_target(str(code).strip()):
            if name not in seen:
                seen.add(name)
                out.append(name)
    return out


def display_label_for_class(class_name: str, lang: str = "zh") -> str:
    """Class label for front-end display; the English UI returns English only"""
    labels_zh = {
        "chloroplast": "Chloroplast",
        "mitochondria": "Mitochondria",
        "mitochondrion": "Mitochondria",
        "nucleus": "Nucleus",
        "plant_organelle": "Plant organelles (all)",
        "thylakoid": "Granum",
        "starch_granule": "Starch granule",
        "starch": "Starch granule",
        "cell_wall": "Cell wall",
        "vacuole": "Vacuole",
        "cell": "Cell",
    }
    labels_en = {
        "chloroplast": "Chloroplast",
        "mitochondria": "Mitochondria",
        "mitochondrion": "Mitochondria",
        "nucleus": "Nucleus",
        "plant_organelle": "Plant organelles (all)",
        "thylakoid": "Granum",
        "starch_granule": "Starch granule",
        "starch": "Starch granule",
        "cell_wall": "Cell wall",
        "vacuole": "Vacuole",
        "cell": "Cell",
    }
    key = (class_name or "").strip()
    if str(lang or "").lower().startswith("en"):
        return labels_en.get(key, key)
    return labels_zh.get(key, key)
