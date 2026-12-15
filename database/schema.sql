-- iView database schema (MySQL 8, utf8mb4).
-- Generated from the SQLAlchemy models in backend/models/mysql/.
-- The back end creates missing tables automatically at start-up; this file is a reference.

SET NAMES utf8mb4;

CREATE TABLE analysis_result (
	id BIGINT NOT NULL AUTO_INCREMENT,
	result_id VARCHAR(40) NOT NULL,
	task_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	model_id VARCHAR(80),
	overlay_path VARCHAR(500) COMMENT 'overlay image path',
	mask_path VARCHAR(500) COMMENT 'mask PNG path',
	result_json_path VARCHAR(500) COMMENT 'result JSON path',
	object_count INTEGER,
	avg_confidence FLOAT,
	quality_flag VARCHAR(20) COMMENT 'ok/low_conf/missing_scale/no_object',
	review_status VARCHAR(20) COMMENT 'pending/reviewed/needs_fix',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (result_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_analysis_result_image_id ON analysis_result (image_id);
CREATE INDEX ix_analysis_result_task_id ON analysis_result (task_id);

CREATE TABLE analysis_task (
	id BIGINT NOT NULL AUTO_INCREMENT,
	task_id VARCHAR(40) NOT NULL,
	task_name VARCHAR(200) NOT NULL,
	project_id VARCHAR(40),
	user_id VARCHAR(40),
	microscope_code VARCHAR(40),
	target_code VARCHAR(60),
	model_id VARCHAR(80),
	image_count INTEGER,
	finished_count INTEGER,
	failed_count INTEGER,
	image_ids_json JSON COMMENT 'list of image_id in this task',
	params_json JSON COMMENT 'inference parameters such as thresholds',
	status VARCHAR(20) COMMENT 'pending/running/completed/failed/cancelled',
	celery_task_id VARCHAR(100),
	started_time DATETIME,
	finished_time DATETIME,
	created_at DATETIME DEFAULT (now()),
	remark TEXT,
	PRIMARY KEY (id),
	UNIQUE (task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_analysis_task_project_id ON analysis_task (project_id);
CREATE INDEX ix_analysis_task_status ON analysis_task (status);
CREATE INDEX ix_analysis_task_target_code ON analysis_task (target_code);
CREATE INDEX ix_analysis_task_user_id ON analysis_task (user_id);

CREATE TABLE annotation_task (
	id BIGINT NOT NULL AUTO_INCREMENT,
	task_id VARCHAR(40) NOT NULL,
	task_name VARCHAR(200) NOT NULL,
	project_id VARCHAR(40),
	microscope_code VARCHAR(40),
	sample_type_code VARCHAR(40),
	target_codes VARCHAR(255) COMMENT 'Target codes, comma separated',
	class_colors_json JSON COMMENT 'Task-level class color override {code:#RRGGBB}',
	annotation_type VARCHAR(40) COMMENT 'polygon/mask/point/line/classification',
	image_count INTEGER,
	image_ids_json JSON,
	creator_id VARCHAR(40),
	annotator_id VARCHAR(40) COMMENT 'Primary annotator',
	reviewer_id VARCHAR(40) COMMENT 'Reviewer',
	status VARCHAR(30) COMMENT 'unassigned/pending_label/labeling/pending_review/need_revision/done/in_training_set',
	deadline DATETIME,
	enable_ai_prelabel INTEGER,
	pretrained_model_id VARCHAR(80),
	description TEXT,
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_annotation_task_project_id ON annotation_task (project_id);
CREATE INDEX ix_annotation_task_status ON annotation_task (status);

CREATE TABLE comparison_task (
	id BIGINT NOT NULL AUTO_INCREMENT,
	comparison_task_id VARCHAR(40) NOT NULL,
	project_id VARCHAR(40),
	statistics_task_id VARCHAR(40),
	task_name VARCHAR(200),
	group_config JSON COMMENT 'Group definition',
	metric_config JSON COMMENT 'List of metrics to compare',
	statistical_method VARCHAR(40) COMMENT 't_test/mann_whitney/anova/kruskal',
	data_level VARCHAR(20) COMMENT 'object/image/sample/group',
	filter_config JSON,
	status VARCHAR(20),
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (comparison_task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_comparison_task_project_id ON comparison_task (project_id);
CREATE INDEX ix_comparison_task_statistics_task_id ON comparison_task (statistics_task_id);

CREATE TABLE dataset (
	id BIGINT NOT NULL AUTO_INCREMENT,
	dataset_id VARCHAR(40) NOT NULL,
	dataset_name VARCHAR(200) NOT NULL,
	target_code VARCHAR(1000),
	annotation_mode VARCHAR(20) COMMENT 'segmentation/classification',
	label_source VARCHAR(60) COMMENT 'segmentation/classification_task/metadata:field',
	microscope_code VARCHAR(40),
	sample_type_code VARCHAR(40),
	image_count INTEGER,
	object_count INTEGER,
	train_count INTEGER,
	val_count INTEGER,
	test_count INTEGER,
	version VARCHAR(20),
	status VARCHAR(20) COMMENT 'draft/published/archived',
	description TEXT,
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	source_task_ids JSON COMMENT 'List of source annotation task IDs for the labels (in priority order)',
	label_rule VARCHAR(200) COMMENT 'Description of the rule for including objects',
	split_seed INTEGER COMMENT 'Random seed for the split',
	split_by VARCHAR(20) COMMENT 'image / replicate',
	snapshot_path VARCHAR(500) COMMENT 'Relative path of the label snapshot COCO JSON',
	snapshot_md5 VARCHAR(64) COMMENT 'Snapshot file MD5',
	content_md5 VARCHAR(64) COMMENT 'Label content MD5 (excludes dataset ID, comparable across datasets)',
	snapshot_at DATETIME COMMENT 'Snapshot generation time',
	PRIMARY KEY (id),
	UNIQUE (dataset_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_dataset_target_code ON dataset (target_code);

CREATE TABLE dataset_image (
	id BIGINT NOT NULL AUTO_INCREMENT,
	dataset_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	split_type VARCHAR(10) NOT NULL COMMENT 'train/val/test',
	class_name VARCHAR(60) COMMENT 'Whole-image classification label',
	annotation_count INTEGER,
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_dataset_image ON dataset_image (dataset_id, image_id);
CREATE INDEX ix_dataset_image_dataset_id ON dataset_image (dataset_id);
CREATE INDEX ix_dataset_image_image_id ON dataset_image (image_id);

CREATE TABLE detected_object (
	id BIGINT NOT NULL AUTO_INCREMENT,
	object_id VARCHAR(40) NOT NULL,
	result_id VARCHAR(40),
	task_id VARCHAR(40),
	image_id VARCHAR(40) NOT NULL,
	class_name VARCHAR(60),
	confidence FLOAT,
	bbox JSON COMMENT '[x,y,w,h]',
	polygon JSON COMMENT '[[x,y],...]',
	mask_path VARCHAR(500),
	area_pixel FLOAT,
	area_real_um2 FLOAT,
	perimeter_pixel FLOAT,
	perimeter_real_um FLOAT,
	major_axis_pixel FLOAT,
	major_axis_real_um FLOAT,
	minor_axis_pixel FLOAT,
	minor_axis_real_um FLOAT,
	equivalent_diameter_um FLOAT,
	equivalent_diameter_pixel FLOAT COMMENT 'equivalent diameter (pixels), basis for physical-unit conversion',
	roundness FLOAT COMMENT '4A/(π·major²)',
	aspect_ratio FLOAT COMMENT 'major/minor (>=1)',
	circularity FLOAT COMMENT '4πA/P²',
	orientation_deg FLOAT COMMENT 'angle between major axis and x axis (degrees)',
	holes JSON COMMENT 'hole rings [[[x,y],...],...]; polygon is the bridged display polygon',
	source VARCHAR(20) COMMENT 'ai/manual/corrected/ai_prelabel',
	origin_model_id VARCHAR(80) COMMENT 'model that first produced this contour (empty if drawn manually); never changed after creation',
	origin_task_id VARCHAR(40) COMMENT 'task in which the object was first created; never changed after creation',
	origin_object_id VARCHAR(40) COMMENT 'original object ID when copied/imported from another task',
	review_status VARCHAR(20) COMMENT 'pending/accepted/rejected/uncertain',
	included BOOL COMMENT 'whether included in statistics',
	annotator VARCHAR(40),
	reviewer VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (object_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_object_filter ON detected_object (task_id, image_id, class_name);
CREATE INDEX idx_task_image_source ON detected_object (task_id, image_id, source);
CREATE INDEX ix_detected_object_class_name ON detected_object (class_name);
CREATE INDEX ix_detected_object_image_id ON detected_object (image_id);
CREATE INDEX ix_detected_object_origin_object_id ON detected_object (origin_object_id);
CREATE INDEX ix_detected_object_result_id ON detected_object (result_id);
CREATE INDEX ix_detected_object_task_id ON detected_object (task_id);

CREATE TABLE dict_microscope (
	id INTEGER NOT NULL AUTO_INCREMENT,
	code VARCHAR(40) NOT NULL COMMENT 'Code',
	name_zh VARCHAR(80) NOT NULL COMMENT 'Chinese name',
	name_en VARCHAR(80) COMMENT 'English name',
	description TEXT COMMENT 'Description',
	sort_order INTEGER,
	is_active BOOL,
	PRIMARY KEY (id),
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dict_organ (
	id INTEGER NOT NULL AUTO_INCREMENT,
	code VARCHAR(80) NOT NULL COMMENT 'Code (same as the display name)',
	name_zh VARCHAR(80) NOT NULL COMMENT 'Chinese name',
	name_en VARCHAR(80) COMMENT 'English name',
	sort_order INTEGER,
	is_active BOOL,
	created_by VARCHAR(50) COMMENT 'First registered by',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dict_sample_type (
	id INTEGER NOT NULL AUTO_INCREMENT,
	code VARCHAR(40) NOT NULL,
	name_zh VARCHAR(80) NOT NULL,
	name_en VARCHAR(80),
	parent_code VARCHAR(40) COMMENT 'Parent (optional, for building a hierarchy)',
	sort_order INTEGER,
	is_active BOOL,
	PRIMARY KEY (id),
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dict_target_type (
	id INTEGER NOT NULL AUTO_INCREMENT,
	code VARCHAR(60) NOT NULL,
	name_zh VARCHAR(80) NOT NULL,
	name_en VARCHAR(80),
	microscope_codes VARCHAR(255) COMMENT 'Applicable microscopes, comma separated',
	sample_type_codes VARCHAR(255) COMMENT 'Applicable samples, comma separated',
	annotation_types VARCHAR(255) COMMENT 'Supported annotation modes: polygon,mask,point,line',
	color VARCHAR(16) COMMENT 'UI color #RRGGBB',
	example_image_path VARCHAR(255) COMMENT 'Relative path of the example image',
	metric_config JSON COMMENT 'Measure system configuration',
	description TEXT,
	sort_order INTEGER,
	is_active BOOL,
	PRIMARY KEY (id),
	UNIQUE (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE dict_user_proposal (
	id INTEGER NOT NULL AUTO_INCREMENT,
	proposal_id VARCHAR(40) NOT NULL COMMENT 'Proposal ID',
	dict_type VARCHAR(20) NOT NULL COMMENT 'sample_type | target_type | organ',
	code VARCHAR(60) NOT NULL COMMENT 'Dictionary code',
	name_zh VARCHAR(80) NOT NULL COMMENT 'Chinese name',
	name_en VARCHAR(80) COMMENT 'English name',
	owner_user_id VARCHAR(50) NOT NULL COMMENT 'Submitting user',
	status VARCHAR(20) COMMENT 'pending|approved|rejected',
	reviewed_by VARCHAR(50) COMMENT 'Reviewer',
	reviewed_at DATETIME COMMENT 'Reviewed at',
	review_note VARCHAR(255) COMMENT 'Review note',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (proposal_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_dict_user_proposal_code ON dict_user_proposal (code);
CREATE INDEX ix_dict_user_proposal_dict_type ON dict_user_proposal (dict_type);
CREATE INDEX ix_dict_user_proposal_owner_user_id ON dict_user_proposal (owner_user_id);
CREATE INDEX ix_dict_user_proposal_status ON dict_user_proposal (status);

CREATE TABLE figure_template (
	id BIGINT NOT NULL AUTO_INCREMENT,
	template_id VARCHAR(40) NOT NULL,
	template_name VARCHAR(200),
	target_code VARCHAR(60),
	microscope_code VARCHAR(40),
	chart_config JSON,
	layout_config JSON,
	description TEXT,
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (template_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE group_statistics (
	id BIGINT NOT NULL AUTO_INCREMENT,
	group_stat_id VARCHAR(40) NOT NULL,
	statistics_task_id VARCHAR(40),
	project_id VARCHAR(40),
	group_name VARCHAR(200),
	target_code VARCHAR(1000),
	class_name VARCHAR(100) COMMENT 'Class',
	metric_name VARCHAR(60),
	stat_unit VARCHAR(20) COMMENT 'Statistical unit: replicate/image/object',
	unit_n INTEGER COMMENT 'Number of statistical units n (basis of SD/SE)',
	summary_stat VARCHAR(10) COMMENT 'Lower-level summary: mean/median',
	cv_value FLOAT,
	sample_count INTEGER,
	image_count INTEGER,
	object_count INTEGER,
	mean_value FLOAT,
	sd_value FLOAT,
	se_value FLOAT,
	median_value FLOAT,
	min_value FLOAT,
	max_value FLOAT,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (group_stat_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_group_filter ON group_statistics (statistics_task_id, metric_name);
CREATE INDEX ix_group_statistics_group_name ON group_statistics (group_name);
CREATE INDEX ix_group_statistics_statistics_task_id ON group_statistics (statistics_task_id);

CREATE TABLE image (
	id BIGINT NOT NULL AUTO_INCREMENT,
	image_id VARCHAR(40) NOT NULL COMMENT 'Business unique ID',
	image_name VARCHAR(255) NOT NULL COMMENT 'Original file name',
	file_path VARCHAR(500) NOT NULL COMMENT 'Path of the raw version',
	thumbnail_path VARCHAR(500) COMMENT 'Thumbnail path',
	width INTEGER,
	height INTEGER,
	file_md5 VARCHAR(64) COMMENT 'File MD5, used for deduplication',
	modality VARCHAR(10) NOT NULL COMMENT 'Imaging modality em/lm',
	channel_count INTEGER COMMENT 'Number of fluorescence channels, filled for multi-channel LM',
	slice_index INTEGER COMMENT 'Slice index within the SBFSEM stack',
	is_stack_representative BOOL COMMENT 'Whether this is the stack representative slice (the image library shows one per stack)',
	slice_total INTEGER COMMENT 'Total number of slices in the SBFSEM stack',
	microscope_code VARCHAR(40) COMMENT 'Microscope type code',
	sample_type_code VARCHAR(40) COMMENT 'Sample type code',
	species VARCHAR(100) COMMENT 'Species / material name',
	tissue VARCHAR(100) COMMENT 'Tissue / region',
	cell_level VARCHAR(100) COMMENT 'Cell level (cell / organelle, etc.)',
	organ VARCHAR(100) COMMENT 'Organ',
	treatment VARCHAR(255) COMMENT 'Treatment condition',
	replicate_id VARCHAR(80) COMMENT 'Biological replicate ID (images of the same individual / sample within a group share the same value)',
	magnification FLOAT COMMENT 'Magnification',
	target_codes VARCHAR(255) COMMENT 'Target structure codes, comma-separated',
	tags VARCHAR(500) COMMENT 'Business tags, comma-separated',
	project_id VARCHAR(40) COMMENT 'Owning project',
	research_group_id VARCHAR(40) COMMENT 'Owning research group; empty means unassigned',
	operator VARCHAR(100) COMMENT 'Operator',
	instrument_model VARCHAR(100) COMMENT 'Instrument model',
	stain_method VARCHAR(255),
	fixation_method VARCHAR(255),
	remark TEXT,
	upload_user VARCHAR(40),
	upload_time DATETIME DEFAULT (now()),
	upload_batch_id VARCHAR(48) COMMENT 'Owning upload batch ID',
	captured_at DATETIME COMMENT 'Capture time',
	status VARCHAR(30) COMMENT 'unorganized/archived/pending_label/annotated/qc_passed/used_in_training/ai_analyzed/report_generated',
	is_shared BOOL COMMENT 'Whether shared externally',
	is_teaching BOOL COMMENT 'Whether in the teaching library',
	teaching_exemplar BOOL COMMENT 'Whether recommended as a teaching case (high-quality representative image)',
	teaching_exemplar_by VARCHAR(40) COMMENT 'Recommender of the teaching case',
	teaching_exemplar_at DATETIME COMMENT 'Time the teaching case was recommended',
	teaching_exemplar_reason VARCHAR(500) COMMENT 'Reason for recommending the teaching case',
	training_used BOOL COMMENT 'Whether already used for model training',
	ai_review_status VARCHAR(20) COMMENT 'Image review: none/pending/passed/rejected/needs_annotation',
	admin_partition VARCHAR(80) COMMENT 'Administrator-defined partition',
	removed_at DATETIME COMMENT 'Archive (soft delete) time, NULL = normal',
	removed_by VARCHAR(40) COMMENT 'User who archived it',
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (image_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_image_filter ON image (microscope_code, sample_type_code, status);
CREATE INDEX ix_image_admin_partition ON image (admin_partition);
CREATE INDEX ix_image_ai_review_status ON image (ai_review_status);
CREATE INDEX ix_image_file_md5 ON image (file_md5);
CREATE INDEX ix_image_microscope_code ON image (microscope_code);
CREATE INDEX ix_image_project_id ON image (project_id);
CREATE INDEX ix_image_removed_at ON image (removed_at);
CREATE INDEX ix_image_replicate_id ON image (replicate_id);
CREATE INDEX ix_image_research_group_id ON image (research_group_id);
CREATE INDEX ix_image_sample_type_code ON image (sample_type_code);
CREATE INDEX ix_image_status ON image (status);
CREATE INDEX ix_image_tags ON image (tags);
CREATE INDEX ix_image_teaching_exemplar ON image (teaching_exemplar);
CREATE INDEX ix_image_upload_batch_id ON image (upload_batch_id);
CREATE INDEX ix_image_upload_user ON image (upload_user);

CREATE TABLE image_archive_backup (
	id BIGINT NOT NULL AUTO_INCREMENT,
	archive_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	snapshot_json JSON NOT NULL,
	file_path VARCHAR(500),
	thumbnail_path VARCHAR(500),
	research_group_id VARCHAR(40),
	project_id VARCHAR(40),
	archived_by VARCHAR(40),
	archived_at DATETIME DEFAULT (now()),
	purge_after DATETIME COMMENT 'Scheduled physical purge time',
	purged BOOL,
	restored_at DATETIME COMMENT 'Restore time',
	restored_by VARCHAR(40) COMMENT 'Restored by',
	PRIMARY KEY (id),
	UNIQUE (archive_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_archive_backup_image_id ON image_archive_backup (image_id);
CREATE INDEX ix_image_archive_backup_research_group_id ON image_archive_backup (research_group_id);

CREATE TABLE image_class_label (
	id BIGINT NOT NULL AUTO_INCREMENT,
	task_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	class_name VARCHAR(60) NOT NULL,
	updated_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_class_label_image_id ON image_class_label (image_id);
CREATE INDEX ix_image_class_label_task_id ON image_class_label (task_id);
CREATE UNIQUE INDEX uk_task_image ON image_class_label (task_id, image_id);

CREATE TABLE image_experiment_group (
	id BIGINT NOT NULL AUTO_INCREMENT,
	group_id VARCHAR(40) NOT NULL,
	set_id VARCHAR(40) NOT NULL,
	group_name VARCHAR(200) NOT NULL,
	sort_order INTEGER,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_experiment_group_set_id ON image_experiment_group (set_id);

CREATE TABLE image_experiment_group_member (
	id BIGINT NOT NULL AUTO_INCREMENT,
	group_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	CONSTRAINT uk_group_image UNIQUE (group_id, image_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_member_image ON image_experiment_group_member (image_id);

CREATE TABLE image_experiment_set (
	id BIGINT NOT NULL AUTO_INCREMENT,
	set_id VARCHAR(40) NOT NULL,
	set_name VARCHAR(200) NOT NULL,
	project_id VARCHAR(40),
	description TEXT,
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (set_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_experiment_set_project_id ON image_experiment_set (project_id);

CREATE TABLE image_metadata_edit (
	id BIGINT NOT NULL AUTO_INCREMENT,
	edit_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	user_id VARCHAR(40) NOT NULL,
	payload_json JSON NOT NULL COMMENT 'Field changes pending review',
	status VARCHAR(20) COMMENT 'pending/approved/rejected',
	reviewer_id VARCHAR(40),
	review_comment TEXT,
	created_at DATETIME DEFAULT (now()),
	reviewed_at DATETIME,
	PRIMARY KEY (id),
	UNIQUE (edit_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_metadata_edit_image_id ON image_metadata_edit (image_id);
CREATE INDEX ix_image_metadata_edit_status ON image_metadata_edit (status);

CREATE TABLE image_quality (
	id BIGINT NOT NULL AUTO_INCREMENT,
	image_id VARCHAR(40) NOT NULL,
	sharpness_score FLOAT COMMENT 'Sharpness (normalized Laplacian variance)',
	contrast_score FLOAT,
	noise_score FLOAT,
	brightness_score FLOAT,
	has_scale_bar BOOL,
	scale_bar_detected BOOL,
	metadata_complete BOOL,
	duplicate_check BOOL COMMENT 'Whether it duplicates an existing image',
	phash VARCHAR(32) COMMENT 'pHash perceptual hash',
	duplicate_of VARCHAR(40) COMMENT 'If duplicate, image_id of the counterpart',
	iqa_score FLOAT COMMENT 'Deep-learning IQA score 0-1',
	iqa_model_id VARCHAR(80) COMMENT 'IQA model version ID',
	quality_status VARCHAR(20) COMMENT 'pass/need_check/not_recommended',
	quality_comment TEXT,
	metrics_json JSON COMMENT 'Raw metrics JSON',
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE UNIQUE INDEX ix_image_quality_image_id ON image_quality (image_id);
CREATE INDEX ix_image_quality_phash ON image_quality (phash);
CREATE INDEX ix_image_quality_quality_status ON image_quality (quality_status);

CREATE TABLE image_scale (
	id BIGINT NOT NULL AUTO_INCREMENT,
	image_id VARCHAR(40) NOT NULL,
	scale_bar_pixel_length FLOAT COMMENT 'Scale bar segment length in pixels',
	scale_bar_real_length FLOAT COMMENT 'Actual scale bar length',
	scale_bar_unit VARCHAR(8) COMMENT 'nm/μm/mm',
	pixel_size_um FLOAT COMMENT 'Actual size of 1 pixel in um',
	calibration_method VARCHAR(20) COMMENT 'auto/manual',
	calibration_user VARCHAR(40),
	scale_verified BOOL COMMENT 'Whether the scale bar has been manually reviewed',
	scale_verified_by VARCHAR(40) COMMENT 'Scale bar reviewer',
	scale_verified_at DATETIME COMMENT 'Scale bar review time',
	calibration_time DATETIME DEFAULT (now()),
	reading_source VARCHAR(20) COMMENT 'Reading source ocr/preset/endpoint/manual/header/stack',
	ocr_raw_text VARCHAR(500) COMMENT 'OCR raw text',
	detect_strategy VARCHAR(40) COMMENT 'Strategy that matched in scale bar detection',
	bar_box JSON COMMENT 'Scale bar line coordinates {x,y,w,h} or two points',
	header_pixel_size_um FLOAT COMMENT 'Pixel size recorded in the file header (um/px)',
	review_status VARCHAR(20) COMMENT 'ok / needs_review',
	review_reason VARCHAR(500) COMMENT 'Reason it needs checking',
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE UNIQUE INDEX ix_image_scale_image_id ON image_scale (image_id);

CREATE TABLE image_statistics (
	id BIGINT NOT NULL AUTO_INCREMENT,
	stat_id VARCHAR(40) NOT NULL,
	statistics_task_id VARCHAR(40),
	image_id VARCHAR(40),
	target_code VARCHAR(1000),
	class_name VARCHAR(100) COMMENT 'Class of this row (one row per class per image)',
	group_name VARCHAR(200) COMMENT 'Experiment group',
	replicate_id VARCHAR(80) COMMENT 'Biological replicate ID',
	object_count INTEGER,
	total_area_um2 FLOAT,
	mean_area_um2 FLOAT,
	median_area_um2 FLOAT,
	area_ratio FLOAT,
	mean_major_axis_um FLOAT,
	mean_minor_axis_um FLOAT,
	mean_roundness FLOAT,
	mean_circularity FLOAT,
	mean_aspect_ratio FLOAT,
	object_density FLOAT,
	quality_flag VARCHAR(20),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (stat_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_statistics_image_id ON image_statistics (image_id);
CREATE INDEX ix_image_statistics_statistics_task_id ON image_statistics (statistics_task_id);

CREATE TABLE image_version (
	id BIGINT NOT NULL AUTO_INCREMENT,
	version_id VARCHAR(40) NOT NULL,
	image_id VARCHAR(40) NOT NULL,
	version_type VARCHAR(20) NOT NULL COMMENT 'original/normalized/thumbnail/analysis_copy',
	file_path VARCHAR(500) NOT NULL,
	processing_method VARCHAR(255) COMMENT 'Processing method description',
	file_size BIGINT,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (version_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_image_version_image_id ON image_version (image_id);

CREATE TABLE measurement_object (
	id BIGINT NOT NULL AUTO_INCREMENT,
	measurement_id VARCHAR(40) NOT NULL,
	statistics_task_id VARCHAR(40),
	object_id VARCHAR(40),
	image_id VARCHAR(40),
	class_name VARCHAR(60),
	source_task_id VARCHAR(40) COMMENT 'Analysis task the object came from',
	pixel_size_um FLOAT COMMENT 'Scale used for the statistics: um per pixel',
	calibration_method VARCHAR(40) COMMENT 'Scale source (manual/ocr/metadata...); empty = not calibrated',
	area_pixel FLOAT,
	area_real_um2 FLOAT,
	perimeter_pixel FLOAT,
	perimeter_real_um FLOAT,
	major_axis_um FLOAT,
	minor_axis_um FLOAT,
	equivalent_diameter_pixel FLOAT,
	equivalent_diameter_um FLOAT,
	roundness FLOAT,
	aspect_ratio FLOAT,
	circularity FLOAT COMMENT '4πA/P²',
	orientation_deg FLOAT,
	confidence FLOAT,
	review_status VARCHAR(20),
	included BOOL,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (measurement_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_measurement_object_image_id ON measurement_object (image_id);
CREATE INDEX ix_measurement_object_object_id ON measurement_object (object_id);
CREATE INDEX ix_measurement_object_statistics_task_id ON measurement_object (statistics_task_id);

CREATE TABLE model_version (
	id BIGINT NOT NULL AUTO_INCREMENT,
	model_id VARCHAR(80) NOT NULL COMMENT 'model_code+version',
	model_name VARCHAR(120) NOT NULL COMMENT 'e.g. chloroplast_seg',
	version VARCHAR(20) NOT NULL COMMENT 'v1.0/v1.1',
	model_type VARCHAR(40) COMMENT 'yolo_seg/mask_rcnn/sam/cellpose/unet',
	target_code VARCHAR(1000) COMMENT 'target structure code (may be multi-class)',
	microscope_code VARCHAR(40),
	sample_type_code VARCHAR(40),
	file_path VARCHAR(500) COMMENT 'model weight path',
	xal_server_model_id VARCHAR(80) COMMENT 'model service model ID',
	xal_config_path VARCHAR(500) COMMENT 'relative path of the auto_labeling yaml',
	dataset_id VARCHAR(40) COMMENT 'dataset ID used for training',
	metric_dice FLOAT,
	metric_iou FLOAT,
	metric_precision FLOAT,
	metric_recall FLOAT,
	metrics_json JSON COMMENT 'metric provenance list: name/value/source/eval set/image count/object count/date',
	is_mock BOOL COMMENT 'simulated training output; excluded from model list and inference',
	train_image_count INTEGER,
	published BOOL COMMENT 'whether published to module 3',
	research_group_id VARCHAR(40) COMMENT 'research group',
	visibility VARCHAR(20) COMMENT 'private/group/public',
	description TEXT,
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (model_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_model_version_published ON model_version (published);
CREATE INDEX ix_model_version_research_group_id ON model_version (research_group_id);
CREATE INDEX ix_model_version_target_code ON model_version (target_code);
CREATE INDEX ix_model_version_visibility ON model_version (visibility);

CREATE TABLE project (
	id BIGINT NOT NULL AUTO_INCREMENT,
	project_id VARCHAR(40) NOT NULL COMMENT 'Business unique ID',
	project_name VARCHAR(200) NOT NULL COMMENT 'Project name',
	principal_investigator VARCHAR(100) COMMENT 'Principal investigator',
	lab_name VARCHAR(200) COMMENT 'Laboratory',
	research_group_id VARCHAR(40) COMMENT 'Research group',
	description TEXT COMMENT 'Project description',
	visibility VARCHAR(20) COMMENT 'Visibility: public/private/lab',
	created_by VARCHAR(40) COMMENT 'Creator user_id',
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (project_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_project_research_group_id ON project (research_group_id);

CREATE TABLE representative_image (
	id BIGINT NOT NULL AUTO_INCREMENT,
	representative_id VARCHAR(40) NOT NULL,
	comparison_task_id VARCHAR(40),
	group_name VARCHAR(200),
	image_id VARCHAR(40),
	reason TEXT,
	mean_distance_score FLOAT,
	quality_score FLOAT,
	review_status VARCHAR(20),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (representative_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_representative_image_comparison_task_id ON representative_image (comparison_task_id);

CREATE TABLE research_group (
	id BIGINT NOT NULL AUTO_INCREMENT,
	group_id VARCHAR(40) NOT NULL COMMENT 'Research group business ID',
	group_name VARCHAR(200) NOT NULL COMMENT 'Research group name',
	description TEXT COMMENT 'Description',
	created_by VARCHAR(40) COMMENT 'Creator user_id',
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE research_group_member (
	id BIGINT NOT NULL AUTO_INCREMENT,
	group_id VARCHAR(40) NOT NULL,
	user_id VARCHAR(40) NOT NULL,
	member_role VARCHAR(20) COMMENT 'leader/member',
	joined_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	CONSTRAINT uk_group_user UNIQUE (group_id, user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_research_group_member_group_id ON research_group_member (group_id);
CREATE INDEX ix_research_group_member_user_id ON research_group_member (user_id);

CREATE TABLE `role` (
	id INTEGER NOT NULL AUTO_INCREMENT,
	role_code VARCHAR(20) NOT NULL COMMENT 'Role code',
	role_name_zh VARCHAR(50) NOT NULL COMMENT 'Chinese name',
	role_name_en VARCHAR(50) COMMENT 'English name',
	description TEXT COMMENT 'Description',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (role_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE role_permission (
	id BIGINT NOT NULL COMMENT 'Primary key' AUTO_INCREMENT,
	role_code VARCHAR(20) NOT NULL COMMENT 'Role code',
	permission_key VARCHAR(60) NOT NULL COMMENT 'Permission key',
	allowed BOOL NOT NULL COMMENT 'Whether allowed',
	created_at DATETIME COMMENT 'Created at' DEFAULT (now()),
	updated_at DATETIME COMMENT 'Updated at' DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_role_permission_role_code ON role_permission (role_code);

CREATE TABLE sample_statistics (
	id BIGINT NOT NULL AUTO_INCREMENT,
	sample_stat_id VARCHAR(40) NOT NULL,
	statistics_task_id VARCHAR(40),
	sample_id VARCHAR(80) COMMENT 'Biological replicate ID (image ID when there is no replicate ID)',
	project_id VARCHAR(40),
	target_code VARCHAR(1000),
	group_name VARCHAR(200) COMMENT 'Experiment group',
	class_name VARCHAR(100) COMMENT 'Class',
	summary_stat VARCHAR(10) COMMENT 'How image values are summarized: mean/median',
	image_count INTEGER,
	valid_image_count INTEGER,
	object_count INTEGER,
	mean_value FLOAT,
	sd_value FLOAT,
	se_value FLOAT,
	median_value FLOAT,
	cv_value FLOAT,
	metric_name VARCHAR(60) COMMENT 'Measure name for this sample',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (sample_stat_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_sample_statistics_sample_id ON sample_statistics (sample_id);
CREATE INDEX ix_sample_statistics_statistics_task_id ON sample_statistics (statistics_task_id);

CREATE TABLE sbfsem_label (
	id BIGINT NOT NULL AUTO_INCREMENT,
	stack_id VARCHAR(48) NOT NULL COMMENT 'Owning stack ID',
	label_id INTEGER NOT NULL COMMENT 'Label index within the stack (= mask pixel value)',
	name VARCHAR(120) NOT NULL COMMENT 'Label name',
	color VARCHAR(16) COMMENT 'Display color #RRGGBB',
	display_mode VARCHAR(16) COMMENT 'contour/fill/both',
	sort_order INTEGER NOT NULL COMMENT 'Sort order',
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	CONSTRAINT uk_sbfsem_label UNIQUE (stack_id, label_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_sbfsem_label_stack_id ON sbfsem_label (stack_id);

CREATE TABLE sbfsem_recon_job (
	id BIGINT NOT NULL AUTO_INCREMENT,
	job_id VARCHAR(64) NOT NULL COMMENT 'Reconstruction job business ID',
	stack_id VARCHAR(48) NOT NULL COMMENT 'Owning stack ID',
	job_type VARCHAR(32) NOT NULL COMMENT 'formal_reconstruction/preview_reconstruction, etc.',
	mask_version_id VARCHAR(64) COMMENT 'Linked mask version snapshot ID',
	parent_job_id VARCHAR(64) COMMENT 'Parent reconstruction job ID (traces derived/re-run jobs)',
	params_json JSON COMMENT 'Reconstruction parameters',
	status VARCHAR(20) NOT NULL COMMENT 'pending/running/completed/failed',
	progress INTEGER NOT NULL COMMENT 'Progress percent',
	manifest_path VARCHAR(500) COMMENT 'Result manifest path relative to data/',
	error_message TEXT COMMENT 'Failure message',
	created_by VARCHAR(40) COMMENT 'Creator',
	created_at DATETIME DEFAULT (now()),
	completed_at DATETIME COMMENT 'Completion time',
	PRIMARY KEY (id),
	UNIQUE (job_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_sbfsem_recon_job_stack_id ON sbfsem_recon_job (stack_id);

CREATE TABLE sbfsem_slice_mask (
	id BIGINT NOT NULL AUTO_INCREMENT,
	stack_id VARCHAR(48) NOT NULL COMMENT 'Owning stack ID',
	image_id VARCHAR(40) NOT NULL COMMENT 'Slice image_id',
	slice_index INTEGER NOT NULL COMMENT 'Slice index within the stack',
	mask_path VARCHAR(500) COMMENT 'Mask PNG path relative to data/',
	coverage_percent DOUBLE COMMENT 'Foreground coverage %%',
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	CONSTRAINT uk_sbfsem_slice_mask UNIQUE (stack_id, slice_index)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_sbfsem_slice_mask_image_id ON sbfsem_slice_mask (image_id);

CREATE TABLE sbfsem_stack (
	id BIGINT NOT NULL AUTO_INCREMENT,
	stack_id VARCHAR(48) NOT NULL COMMENT 'Stack business ID, defaults to project_id',
	name VARCHAR(255) COMMENT 'Stack name',
	project_id VARCHAR(40) COMMENT 'Owning project',
	research_group_id VARCHAR(40) COMMENT 'Owning research group',
	slice_count INTEGER NOT NULL COMMENT 'Number of slices',
	representative_image_id VARCHAR(40) COMMENT 'Representative slice image_id',
	pixel_um DOUBLE COMMENT 'Physical size per pixel in μm (XY)',
	slice_z_um DOUBLE COMMENT 'Slice spacing in μm (Z)',
	z_extent_um DOUBLE COMMENT 'Total physical Z thickness in μm (used to compute slice spacing)',
	calibration_slice_count INTEGER COMMENT 'Number of slices used for physical calibration (may differ from the uploaded count)',
	scale_image_path VARCHAR(500) COMMENT 'Scale bar reference image path relative to data/',
	scale_bar_pixel_length DOUBLE COMMENT 'Pixel length of the two-point calibration on the scale bar reference image',
	scale_bar_real_length DOUBLE COMMENT 'Real length value of the scale bar',
	scale_bar_unit VARCHAR(16) COMMENT 'Scale bar unit nm/μm/mm',
	calibration_method VARCHAR(32) COMMENT 'XY calibration method endpoint/manual/preset/default',
	calibration_user VARCHAR(40) COMMENT 'XY calibration operator (taken as slice image_scale.calibration_user)',
	alignment_json TEXT COMMENT 'Alignment result JSON',
	created_by VARCHAR(40) COMMENT 'Creator',
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (stack_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_sbfsem_stack_project_id ON sbfsem_stack (project_id);
CREATE INDEX ix_sbfsem_stack_research_group_id ON sbfsem_stack (research_group_id);

CREATE TABLE statistical_test_result (
	id BIGINT NOT NULL AUTO_INCREMENT,
	test_id VARCHAR(40) NOT NULL,
	comparison_task_id VARCHAR(40),
	metric_name VARCHAR(80),
	group_a VARCHAR(200),
	group_b VARCHAR(200),
	method VARCHAR(40),
	statistic FLOAT,
	p_value FLOAT,
	adjusted_p_value FLOAT,
	adjust_method VARCHAR(20) COMMENT 'Multiple-comparison adjustment method',
	family_size INTEGER COMMENT 'Adjustment family size (number of comparisons of the same metric and method)',
	stat_unit VARCHAR(20) COMMENT 'Stat unit replicate/image/object',
	class_name VARCHAR(100) COMMENT 'Class',
	effect_size FLOAT,
	significance_label VARCHAR(20) COMMENT 'ns / * / ** / ***',
	sample_count_a INTEGER,
	sample_count_b INTEGER,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (test_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_statistical_test_result_comparison_task_id ON statistical_test_result (comparison_task_id);

CREATE TABLE statistics_task (
	id BIGINT NOT NULL AUTO_INCREMENT,
	statistics_task_id VARCHAR(40) NOT NULL,
	project_id VARCHAR(40),
	analysis_task_id VARCHAR(40),
	target_code VARCHAR(1000) COMMENT 'Target classes, comma-separated (multiple allowed)',
	filter_config JSON COMMENT 'Exclusion rules, confidence threshold, etc.',
	statistics_config JSON COMMENT 'Measure selection, grouping rules',
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	status VARCHAR(20),
	result_path VARCHAR(500),
	PRIMARY KEY (id),
	UNIQUE (statistics_task_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_statistics_task_analysis_task_id ON statistics_task (analysis_task_id);
CREATE INDEX ix_statistics_task_project_id ON statistics_task (project_id);

CREATE TABLE training_job (
	id BIGINT NOT NULL AUTO_INCREMENT,
	training_id VARCHAR(40) NOT NULL,
	dataset_id VARCHAR(40),
	model_name VARCHAR(120),
	model_type VARCHAR(40),
	base_model VARCHAR(120),
	parameter_config JSON,
	gpu_id VARCHAR(20),
	status VARCHAR(20) COMMENT 'pending_approval/pending/running/completed/failed/cancelled/rejected',
	celery_task_id VARCHAR(100),
	started_time DATETIME,
	finished_time DATETIME,
	log_path VARCHAR(500),
	output_model_path VARCHAR(500),
	output_model_id VARCHAR(80) COMMENT 'Written to model_version.model_id after successful training',
	created_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (training_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_training_job_dataset_id ON training_job (dataset_id);

CREATE TABLE upload_batch (
	id BIGINT NOT NULL AUTO_INCREMENT,
	batch_id VARCHAR(48) NOT NULL COMMENT 'Batch business ID',
	creator_id VARCHAR(40) NOT NULL COMMENT 'Uploader user_id',
	research_group_id VARCHAR(40) COMMENT 'Research group',
	project_id VARCHAR(40) COMMENT 'Project',
	image_count INTEGER COMMENT 'Number of images ingested',
	raw_file_count INTEGER COMMENT 'Number of original files selected by the user',
	expanded_image_count INTEGER COMMENT 'Number of images after ZIP extraction',
	microscope_codes VARCHAR(255) COMMENT 'Microscope types, comma separated',
	sample_type_codes VARCHAR(255) COMMENT 'Sample types, comma separated',
	file_extensions VARCHAR(255) COMMENT 'File extensions, comma separated',
	species VARCHAR(500) COMMENT 'Species summary',
	organ VARCHAR(500) COMMENT 'Organ summary',
	tissue VARCHAR(500) COMMENT 'Tissue summary',
	source_mode VARCHAR(30) COMMENT 'files/zip/mixed',
	has_labels BOOL COMMENT 'Whether annotations have been imported',
	labeled_image_count INTEGER COMMENT 'Number of images matched to annotations',
	label_object_count INTEGER COMMENT 'Number of imported annotation objects',
	label_task_id VARCHAR(40) COMMENT 'Linked annotation task ID',
	label_task_name VARCHAR(200) COMMENT 'Annotation task name',
	inline_label_count INTEGER COMMENT 'Number of JSON files embedded in the ZIP',
	image_ids_json JSON COMMENT 'List of image_ids in this batch',
	remark TEXT,
	created_at DATETIME DEFAULT (now()),
	updated_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (batch_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_upload_batch_created_at ON upload_batch (created_at);
CREATE INDEX ix_upload_batch_creator_id ON upload_batch (creator_id);
CREATE INDEX ix_upload_batch_project_id ON upload_batch (project_id);

CREATE TABLE upload_batch_dismiss (
	id BIGINT NOT NULL AUTO_INCREMENT,
	batch_id VARCHAR(48) NOT NULL,
	dismissed_by VARCHAR(40),
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE UNIQUE INDEX ix_upload_batch_dismiss_batch_id ON upload_batch_dismiss (batch_id);

CREATE TABLE user (
	id BIGINT NOT NULL COMMENT 'Primary key' AUTO_INCREMENT,
	user_id VARCHAR(40) NOT NULL COMMENT 'Unique business ID',
	username VARCHAR(100) NOT NULL COMMENT 'Login name',
	email VARCHAR(200) COMMENT 'Email',
	password_hash VARCHAR(255) NOT NULL COMMENT 'Password bcrypt hash',
	full_name VARCHAR(200) COMMENT 'Full name',
	institution VARCHAR(200) COMMENT 'Institution',
	register_group_name VARCHAR(200) COMMENT 'Registration request: research group name',
	register_project_name VARCHAR(200) COMMENT 'Registration request: project name',
	register_group_leader_name VARCHAR(200) COMMENT 'Registration request: research group leader name',
	`role` VARCHAR(20) NOT NULL COMMENT 'Role: admin/engineer/tech/user/reviewer',
	status VARCHAR(20) NOT NULL COMMENT 'Status: active/inactive/banned',
	email_verified BOOL COMMENT 'Whether the email is verified',
	last_login_at DATETIME COMMENT 'Last login time',
	created_at DATETIME COMMENT 'Created at' DEFAULT (now()),
	updated_at DATETIME COMMENT 'Updated at' DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (user_id),
	UNIQUE (username),
	UNIQUE (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE user_microscope_scope (
	id BIGINT NOT NULL COMMENT 'Primary key' AUTO_INCREMENT,
	user_id VARCHAR(40) NOT NULL COMMENT 'User business ID',
	scope_code VARCHAR(20) NOT NULL COMMENT 'SEM / TEM',
	created_at DATETIME COMMENT 'Created at' DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_user_microscope_scope_scope_code ON user_microscope_scope (scope_code);
CREATE INDEX ix_user_microscope_scope_user_id ON user_microscope_scope (user_id);

CREATE TABLE user_notification (
	id BIGINT NOT NULL AUTO_INCREMENT,
	notification_id VARCHAR(40) NOT NULL,
	user_id VARCHAR(40) NOT NULL,
	title VARCHAR(200) NOT NULL,
	content TEXT NOT NULL,
	related_type VARCHAR(30),
	related_id VARCHAR(40),
	read_flag BOOL,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (notification_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_notify_user_created ON user_notification (user_id, created_at);
CREATE INDEX ix_user_notification_read_flag ON user_notification (read_flag);
CREATE INDEX ix_user_notification_related_type ON user_notification (related_type);
CREATE INDEX ix_user_notification_user_id ON user_notification (user_id);

CREATE TABLE user_usage_log (
	id BIGINT NOT NULL AUTO_INCREMENT,
	user_id VARCHAR(40) NOT NULL,
	action_type VARCHAR(30) NOT NULL COMMENT 'browse/analyze/upload/edit',
	duration_sec INTEGER,
	ref_type VARCHAR(40),
	ref_id VARCHAR(40),
	started_at DATETIME,
	ended_at DATETIME,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX idx_uul_user_action ON user_usage_log (user_id, action_type);
CREATE INDEX ix_user_usage_log_action_type ON user_usage_log (action_type);
CREATE INDEX ix_user_usage_log_user_id ON user_usage_log (user_id);

CREATE TABLE visualization_result (
	id BIGINT NOT NULL AUTO_INCREMENT,
	visualization_id VARCHAR(40) NOT NULL,
	comparison_task_id VARCHAR(40),
	chart_type VARCHAR(40) COMMENT 'bar/box/scatter/hist/violin/heatmap',
	chart_engine VARCHAR(20) COMMENT 'echarts/plotly',
	metric_name VARCHAR(80),
	group_name VARCHAR(200),
	chart_config JSON COMMENT 'Rendering configuration for the front end',
	figure_path VARCHAR(500),
	data_path VARCHAR(500),
	description TEXT,
	created_at DATETIME DEFAULT (now()),
	PRIMARY KEY (id),
	UNIQUE (visualization_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE INDEX ix_visualization_result_comparison_task_id ON visualization_result (comparison_task_id);

