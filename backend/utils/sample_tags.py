from __future__ import annotations

from typing import Any, Dict, List, Optional


TIME_POINT_PREFIX = "Time point:"
BATCH_PREFIX = "Batch:"
LM_EXPERIMENT_GROUP_LABEL = "Experiment group"


def build_sample_tags(
    *,
    time_point: Optional[str] = None,
    batch_tag: Optional[str] = None,
    custom_tags: Optional[List[str]] = None,
) -> Optional[str]:
    """Merge grouping fields into a comma-separated image.tags string"""
    parts: List[str] = []
    tp = str(time_point or "").strip()
    if tp:
        parts.append(f"{TIME_POINT_PREFIX}{tp}")
    bt = str(batch_tag or "").strip()
    if bt:
        parts.append(f"{BATCH_PREFIX}{bt}")
    for raw in custom_tags or []:
        text = str(raw or "").strip()
        if text and text not in parts:
            parts.append(text)
    return ",".join(parts) if parts else None


def build_sample_tags_from_metadata(metadata: Dict[str, Any]) -> Optional[str]:
    """Extract grouping fields from upload metadata and build tags"""
    custom = metadata.get("custom_tags")
    if isinstance(custom, str):
        custom = [t.strip() for t in custom.split(",") if t.strip()]
    elif not isinstance(custom, list):
        custom = []
    return build_sample_tags(
        time_point=metadata.get("time_point"),
        batch_tag=metadata.get("batch_tag"),
        custom_tags=custom,
    )


def grouping_label_from_parsed(parsed: Dict[str, Any]) -> str:
    """Merge parsed grouping fields into readable labels (for list display and MVA grouping)"""
    parts: List[str] = []
    tp = str(parsed.get("time_point") or "").strip()
    if tp:
        parts.append(f"{TIME_POINT_PREFIX}{tp}")
    bt = str(parsed.get("batch_tag") or "").strip()
    if bt:
        parts.append(f"{BATCH_PREFIX}{bt}")
    for g in parsed.get("custom_groups") or []:
        label = str((g or {}).get("label") or "").strip()
        value = str((g or {}).get("value") or "").strip()
        if label and value:
            parts.append(f"{label}:{value}")
    for t in parsed.get("free_tags") or []:
        text = str(t or "").strip()
        if text:
            parts.append(text)
    return "|".join(parts)


def has_meaningful_grouping(parsed: Dict[str, Any]) -> bool:
    """Whether sample grouping info (time point / batch / custom group) is configured"""
    if str(parsed.get("time_point") or "").strip():
        return True
    if str(parsed.get("batch_tag") or "").strip():
        return True
    if parsed.get("custom_groups"):
        return True
    if parsed.get("free_tags"):
        return True
    return False


def sample_tag_from_image_tags(tags: Optional[str], fallback: Optional[str] = None) -> str:
    """Build the sample_tag for LM analysis from image.tags; falls back to a filename prefix when ungrouped"""
    parsed = parse_sample_tags(tags)
    label = grouping_label_from_parsed(parsed)
    if label:
        return label[:80]
    fb = str(fallback or "").strip()
    if fb:
        return fb[:80]
    return "unknown"


def parse_sample_tags(tags: Optional[str]) -> Dict[str, Any]:
    """Parse image.tags into structured grouping info"""
    result: Dict[str, Any] = {
        "time_point": "",
        "batch_tag": "",
        "custom_groups": [],
        "free_tags": [],
    }
    if not tags:
        return result
    for part in str(tags).split(","):
        text = part.strip()
        if not text:
            continue
        if text.startswith(TIME_POINT_PREFIX):
            result["time_point"] = text[len(TIME_POINT_PREFIX):]
        elif text.startswith(BATCH_PREFIX):
            result["batch_tag"] = text[len(BATCH_PREFIX):]
        elif ":" in text:
            key, _, val = text.partition(":")
            result["custom_groups"].append({
                "label": key.strip(),
                "value": val.strip(),
            })
        else:
            result["free_tags"].append(text)
    return result


def experiment_group_value_from_parsed(parsed: Dict[str, Any]) -> str:
    """Read the value of the experiment-group custom tag (e.g. control / treated)"""
    for g in parsed.get("custom_groups") or []:
        if str((g or {}).get("label") or "").strip() == LM_EXPERIMENT_GROUP_LABEL:
            return str((g or {}).get("value") or "").strip()
    return ""


def apply_experiment_group_to_tags(
    tags: Optional[str],
    group_name: Optional[str],
    label_key: str = LM_EXPERIMENT_GROUP_LABEL,
) -> Optional[str]:
    """Write or clear the experiment group (keeps other tags such as time point and batch)"""
    parsed = parse_sample_tags(tags)
    kept = [
        g for g in (parsed.get("custom_groups") or [])
        if str((g or {}).get("label") or "").strip() != label_key
    ]
    gn = str(group_name or "").strip()
    if gn:
        kept.append({"label": label_key, "value": gn})
    custom_tags = [
        f"{g['label']}:{g['value']}"
        for g in kept
        if str(g.get("label") or "").strip() and str(g.get("value") or "").strip()
    ]
    return build_sample_tags(
        time_point=parsed.get("time_point"),
        batch_tag=parsed.get("batch_tag"),
        custom_tags=custom_tags,
    )
