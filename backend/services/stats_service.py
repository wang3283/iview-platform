"""
Quantitative statistics service layer: facade only, re-exports the stats_svc_* submodules, public symbols unchanged
"""

from services.stats_svc_common import logger  # noqa: F401

from services.stats_svc_common import (  # noqa: F401
    _detect_source_task,
    _source_task_meta,
    _image_ids_for_source_task,
    get_source_task_hints,
    _apply_detected_object_filters,
    _fetch_detected_objects_for_statistics,
    _groups_dict_has_members,
    _invert_image_group_map,
    _groups_from_ai_task,
    _resolve_groups_dict,
    _ensure_statistics_config_groups,
    _resolve_image_group_map,
    _load_image_name_map,
    _target_display_label,
    _resolve_target_codes,
    _load_scale_map,
    _resolve_object_metrics,
    _image_field_area_um2,
    _derive_image_coverage_metrics,
    _metric_value,
    _validate_statistics_source,
    get_image_object_summary,  # per-image object summary
)

from services.stats_svc_tasks import (  # noqa: F401
    create_statistics_task,
    list_tasks,
    submit_statistics_async,
    batch_delete_tasks,
)

from services.stats_svc_execute import (  # noqa: F401
    execute_statistics,
)

from services.stats_svc_results import (  # noqa: F401
    get_object_table,
    get_image_summary,
    get_sample_summary,
    get_group_summary,
    detect_outliers,
)

from services.stats_svc_pca import (  # noqa: F401
    _PCA_FEATURE_FIELDS,
    _PCA_FEATURE_LABELS,
    _pca_feature_value,
    _load_image_field_area_map,
    _build_pca_matrix,
    compute_pca_clustering,
)

from services.stats_svc_export import (  # noqa: F401
    export_statistics_excel,
    export_statistics_csv,
    export_statistics_ppt,
)

from services.stats_svc_tests import (  # noqa: F401
    _gather_group_values,
    _significance_label,
    run_statistical_tests,
)

__all__ = [
    "logger",
    "_detect_source_task",
    "_source_task_meta",
    "_image_ids_for_source_task",
    "get_source_task_hints",
    "_apply_detected_object_filters",
    "_fetch_detected_objects_for_statistics",
    "_groups_dict_has_members",
    "_invert_image_group_map",
    "_groups_from_ai_task",
    "_resolve_groups_dict",
    "_ensure_statistics_config_groups",
    "_resolve_image_group_map",
    "_load_image_name_map",
    "_target_display_label",
    "_resolve_target_codes",
    "_load_scale_map",
    "_resolve_object_metrics",
    "_image_field_area_um2",
    "_derive_image_coverage_metrics",
    "_metric_value",
    "_validate_statistics_source",
    "create_statistics_task",
    "list_tasks",
    "execute_statistics",
    "get_object_table",
    "get_image_summary",
    "get_sample_summary",
    "get_group_summary",
    "_PCA_FEATURE_FIELDS",
    "_PCA_FEATURE_LABELS",
    "_pca_feature_value",
    "_load_image_field_area_map",
    "_build_pca_matrix",
    "compute_pca_clustering",
    "export_statistics_excel",
    "export_statistics_csv",
    "export_statistics_ppt",
    "_gather_group_values",
    "_significance_label",
    "run_statistical_tests",
    "submit_statistics_async",
    "detect_outliers",
    "batch_delete_tasks",
]
