"""
Facade for the AI recognition and segmentation service layer; re-exports the ai_svc_* submodules.
"""

from services.ai_svc_common import (  # noqa: F401
    _group_name_map,
    model_visible_to_user,
    model_usable_for_inference,
    can_edit_model,
    apply_model_scope,
    _groups_have_members,
    _resolve_annotator_display_map,
    _annotator_fields,
    _is_object_pending_review,
    _task_review_object_summary,
    _compute_polygon_metrics,
    _object_item_dict,
    _read_annotation_link,
    _write_annotation_link,
    _parse_ann_description,
    _collect_task_image_ids,
    _task_image_ids,
    logger,
    CONTOUR_AUTHORITY_RULE,
)

from services.ai_svc_models import (  # noqa: F401
    list_models,
    update_model,
    compare_models,
    batch_delete_models,
)

from services.ai_svc_infer import (  # noqa: F401
    _infer_one,
    execute_analysis_task,
    create_analysis_task,
    create_batch_analysis,
)

from services.ai_svc_tasks import (  # noqa: F401
    list_tasks,
    get_task_progress,
    list_task_results,
    refresh_task_real_metrics,
    get_task_result_summary,
    batch_delete_tasks,
)

from services.ai_svc_objects import (  # noqa: F401
    list_objects,
    review_object,
    get_task_review_progress,
    batch_review_objects,
    create_manual_object,
    update_object_geometry,
    recalc_task_image_metrics,
)

from services.ai_svc_annotation import (  # noqa: F401
    get_annotation_link,
    get_training_review,
    _sync_image_objects_to_annotation,
    ensure_annotation_task,
    import_ai_image_to_annotation,
    submit_training_review,
    ensure_training_annotation_task,
)

from services.ai_svc_groups import (  # noqa: F401
    get_task_group_context,
    assign_task_image_group,
    save_task_group_set,
)

__all__ = [
    "_group_name_map",
    "model_visible_to_user",
    "model_usable_for_inference",
    "can_edit_model",
    "apply_model_scope",
    "_groups_have_members",
    "_resolve_annotator_display_map",
    "_annotator_fields",
    "_is_object_pending_review",
    "_task_review_object_summary",
    "_compute_polygon_metrics",
    "_object_item_dict",
    "_read_annotation_link",
    "_write_annotation_link",
    "_parse_ann_description",
    "_collect_task_image_ids",
    "_task_image_ids",
    "logger",
    "CONTOUR_AUTHORITY_RULE",
    "list_models",
    "update_model",
    "compare_models",
    "batch_delete_models",
    "_infer_one",
    "execute_analysis_task",
    "create_analysis_task",
    "create_batch_analysis",
    "list_tasks",
    "get_task_progress",
    "list_task_results",
    "refresh_task_real_metrics",
    "get_task_result_summary",
    "batch_delete_tasks",
    "list_objects",
    "review_object",
    "get_task_review_progress",
    "batch_review_objects",
    "create_manual_object",
    "update_object_geometry",
    "recalc_task_image_metrics",
    "get_annotation_link",
    "get_training_review",
    "_sync_image_objects_to_annotation",
    "ensure_annotation_task",
    "import_ai_image_to_annotation",
    "submit_training_review",
    "ensure_training_annotation_task",
    "get_task_group_context",
    "assign_task_image_group",
    "save_task_group_set",
]
