"""
Image database service layer: facade only, re-exports the img_svc_* submodules, public symbols unchanged
"""

from services.img_svc_common import (  # noqa: F401
    _BROWSER_SAFE_EXTS,
    STATUS_TRANSITIONS,
    _ANNOTATION_SYNC_STATUSES,
    _METADATA_CLASSIFICATION_DIMS,
    TEACHING_EXEMPLAR_ROLES,
    logger,
    _ext_of,
    _is_browser_safe_path,
    _find_version_path,
    _thumbnail_media_url,
    _is_sbfsem_image,
    _sbfsem_slice_mask_exists,
    _batch_sbfsem_mask_image_ids,
    _sbfsem_normalized_ok,
    _display_status,
    _detected_object_labels_exist,
    _structure_labels_exist,
    _eds_exists,
    _parse_dt,
    _batch_has_structure_labels,
    _batch_has_eds,
    _ensure_sbfsem_stack_scales_synced,
    _batch_scale_summary,
    _merge_tags,
    _can_recommend_teaching_exemplar,
    _dict_name_lookup,
    _resolve_microscope_display,
    _scale_to_dict,
    _quality_to_dict,
)

from services.img_svc_media import (  # noqa: F401
    resolve_display_media,
    ensure_normalized_preview,
    refresh_thumbnail_for_image,
    get_inference_image_abs,
)

from services.img_svc_status import (  # noqa: F401
    image_has_structure_annotation,
    sync_image_status_from_annotation,
    _sync_list_status_from_annotation,
)

from services.img_svc_list import (  # noqa: F401
    list_images,
    _to_card,
)

from services.img_svc_detail import (  # noqa: F401
    get_image_detail,
    update_image,
    transition_status,
    delete_image,
)

from services.img_svc_annotations import (  # noqa: F401
    _load_sbfsem_mask_array,
    _build_sbfsem_annotation_objects,
    _get_sbfsem_image_annotations,
    _resolve_annotation_display_colors,
    get_image_annotations,
    get_image_classification_summary,
)

from services.img_svc_batch import (  # noqa: F401
    batch_update_tags,
    batch_assign_project,
    batch_transition_status,
    batch_delete,
)

__all__ = [
    "_BROWSER_SAFE_EXTS",
    "STATUS_TRANSITIONS",
    "_ANNOTATION_SYNC_STATUSES",
    "_METADATA_CLASSIFICATION_DIMS",
    "TEACHING_EXEMPLAR_ROLES",
    "logger",
    "_ext_of",
    "_is_browser_safe_path",
    "_find_version_path",
    "_thumbnail_media_url",
    "_is_sbfsem_image",
    "_sbfsem_slice_mask_exists",
    "_batch_sbfsem_mask_image_ids",
    "_sbfsem_normalized_ok",
    "_display_status",
    "_detected_object_labels_exist",
    "_structure_labels_exist",
    "_eds_exists",
    "_parse_dt",
    "_batch_has_structure_labels",
    "_batch_has_eds",
    "_ensure_sbfsem_stack_scales_synced",
    "_batch_scale_summary",
    "_merge_tags",
    "_can_recommend_teaching_exemplar",
    "_dict_name_lookup",
    "_resolve_microscope_display",
    "_scale_to_dict",
    "_quality_to_dict",
    "resolve_display_media",
    "ensure_normalized_preview",
    "refresh_thumbnail_for_image",
    "get_inference_image_abs",
    "image_has_structure_annotation",
    "sync_image_status_from_annotation",
    "_sync_list_status_from_annotation",
    "list_images",
    "_to_card",
    "get_image_detail",
    "update_image",
    "transition_status",
    "delete_image",
    "_load_sbfsem_mask_array",
    "_build_sbfsem_annotation_objects",
    "_get_sbfsem_image_annotations",
    "_resolve_annotation_display_colors",
    "get_image_annotations",
    "get_image_classification_summary",
    "batch_update_tags",
    "batch_assign_project",
    "batch_transition_status",
    "batch_delete",
]
