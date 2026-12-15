<!-- Image library home page (filters + card list + state transitions) -->
<template>
  <div class="image-db-page" :class="{ 'with-group-dock': groupDialog }">
    <div class="page-head">
      <div>
        <div class="em-page-title">{{ $t('imageDb.title') }}</div>
      </div>
      <div class="head-actions">
        <el-segmented v-model="viewMode" :options="viewOptions" size="small" />
        <el-button size="small" @click="refresh">{{ $t('common.refresh') }}</el-button>
        <el-button size="small" type="primary" @click="goUpload">{{ $t('imageDb.uploadImages') }}</el-button>
      </div>
    </div>

    <!-- In-page status filter: independent of the sidebar instrument category, synced via query.status_tab -->
    <div class="status-tabs-row">
      <el-segmented
        :model-value="statusTab"
        :options="statusTabOptions"
        size="small"
        @change="onStatusTabChange"
      />
    </div>

    <el-alert
      v-if="pickMode"
      type="info"
      show-icon
      :closable="false"
      class="pick-for-annotation-banner"
      :title="pickModeBannerTitle"
    >
      <p class="pick-for-annotation-desc">
        {{ pickModeBannerDesc }}
      </p>
      <div class="pick-for-annotation-actions">
        <el-button size="small" @click="returnFromPickMode">
          {{ pickModeBackEmptyLabel }}
        </el-button>
        <el-button
          size="small"
          type="primary"
          :disabled="!selected.length"
          @click="confirmPickReturn"
        >
          {{ pickModeConfirmLabel }}
        </el-button>
      </div>
    </el-alert>

    <el-alert
      v-if="highlightImageIds.length"
      type="warning"
      show-icon
      closable
      class="metadata-highlight-banner"
      :title="$t('imageDb.metadataHighlightTitle', { count: highlightImageIds.length })"
      @close="clearHighlightBanner"
    >
      <p class="em-muted">{{ $t('imageDb.metadataHighlightDesc') }}</p>
    </el-alert>

    <el-card shadow="never" class="em-card filter-card">
      <div class="filter-row primary-filter">
        <el-input v-model="filters.keyword" :placeholder="$t('imageDb.filter.keyword')"
                  size="small"
                  class="keyword-input" clearable @keyup.enter="refresh" />
        <el-select v-model="filters.microscope_code" :placeholder="$t('imageDb.filter.microscope')" clearable
                   size="small" class="filter-select" @change="refresh">
          <el-option v-for="opt in dictMicroscope" :key="opt.code"
                     :label="microscopeDictLabel(opt)" :value="opt.code" />
        </el-select>
        <el-select v-model="filters.sample_type_code" :placeholder="$t('imageDb.filter.sampleType')" clearable
                   size="small" class="filter-select" @change="refresh">
          <el-option v-for="opt in dictSampleType" :key="opt.code"
                     :label="dictOptionLabel(opt)" :value="opt.code" />
        </el-select>
        <el-select v-model="filters.target_code" :placeholder="$t('imageDb.filter.target')" clearable
                   size="small" class="filter-select" @change="refresh">
          <el-option v-for="opt in dictTarget" :key="opt.code"
                     :label="dictOptionLabel(opt)" :value="opt.code" />
        </el-select>
        <el-select v-model="filters.status" :placeholder="$t('imageDb.filter.status')" clearable
                   size="small" class="filter-select sm" @change="refresh">
          <el-option v-for="s in statusOptions" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-select v-model="filters.calibrated" :placeholder="$t('imageDb.filter.scaleStatus')" clearable
                   size="small" class="filter-select sm" @change="refresh">
          <el-option :label="$t('imageDb.filter.noScale')" :value="false" />
          <el-option :label="$t('imageDb.filter.calibratedYes')" :value="true" />
        </el-select>
        <el-select v-if="researchGroups.length" v-model="filters.research_group_id"
                   :placeholder="$t('imageDb.filter.group')" clearable size="small" class="filter-select"
                   @change="onResearchGroupFilterChange">
          <el-option :label="$t('imageDb.notAssigned')" value="__none__" />
          <el-option v-for="g in researchGroups" :key="g.group_id"
                     :label="g.group_name" :value="g.group_id" />
        </el-select>
        <el-select v-model="filters.project_id"
                   :placeholder="$t('imageDb.filter.project')" clearable filterable
                   size="small" class="filter-select" @change="refresh">
          <el-option v-for="p in projects" :key="p.project_id"
                     :label="p.project_name" :value="p.project_id" />
        </el-select>
        <el-button size="small" type="primary" @click="refresh">{{ $t('imageDb.search') }}</el-button>
        <el-button size="small" @click="resetFilters">{{ $t('imageDb.reset') }}</el-button>
        <el-button size="small" :disabled="!items.length" @click="selectCurrentPage">{{ $t('imageDb.selectPage') }}</el-button>
        <el-button size="small"
                   :disabled="!total"
                   :loading="selectingAll"
                   @click="selectAllQueryResults">
          {{ $t('imageDb.selectAllQuery') }}<span v-if="total">({{ total }})</span>
        </el-button>
        <el-button size="small" text @click="advancedOpen = !advancedOpen">
          {{ advancedOpen ? $t('imageDb.advancedToggleOpen') : $t('imageDb.advancedToggleClosed') }}
        </el-button>
        <el-button size="small" :type="groupDialog ? 'primary' : ''" @click="toggleGroupDock">{{ $t('imageDb.group.experiment') }}</el-button>
        <el-button size="small" @click="groupManageDialog = true">{{ $t('imageDb.group.manage') }}</el-button>
      </div>

      <!-- Advanced search: tags / annotation / magnification and scale bar value ranges -->
      <div v-if="advancedOpen" class="filter-row advanced">
        <el-input v-model="filters.fulltext" :placeholder="$t('imageDb.filter.fulltext')"
                  style="width: 260px" clearable @keyup.enter="refresh" />
        <el-input v-model="filters.tags" :placeholder="$t('imageDb.filter.tags')"
                  style="width: 200px" clearable @keyup.enter="refresh" />
        <el-select v-model="filters.has_annotation" :placeholder="$t('imageDb.filter.hasAnnotation')" clearable
                   style="width: 150px" @change="refresh">
          <el-option :label="$t('imageDb.filter.annotated')" :value="true" />
          <el-option :label="$t('imageDb.filter.notAnnotated')" :value="false" />
        </el-select>
        <el-select v-if="partitions.length" v-model="filters.admin_partition"
                   :placeholder="$t('imageDb.filter.adminPartition')" clearable style="width: 140px" @change="refresh">
          <el-option v-for="p in partitions" :key="p" :label="p" :value="p" />
        </el-select>
        <el-input-number v-model="filters.magnification_min" :min="0" :step="1000"
                         :placeholder="$t('imageDb.filter.magMin')" controls-position="right"
                         style="width: 130px" />
        <el-input-number v-model="filters.magnification_max" :min="0" :step="1000"
                         :placeholder="$t('imageDb.filter.magMax')" controls-position="right"
                         style="width: 130px" />
        <el-input-number v-model="filters.scale_bar_um_min" :min="0" :step="1"
                         :placeholder="$t('imageDb.filter.scaleBarUmMin')" controls-position="right"
                         style="width: 130px" @change="refresh" />
        <el-input-number v-model="filters.scale_bar_um_max" :min="0" :step="1"
                         :placeholder="$t('imageDb.filter.scaleBarUmMax')" controls-position="right"
                         style="width: 130px" @change="refresh" />
        <el-input-number v-model="filters.pixel_size_um_min" :min="0" :step="0.001"
                         :placeholder="$t('imageDb.filter.pixelSizeUmMin')" controls-position="right"
                         style="width: 130px" @change="refresh" />
        <el-input-number v-model="filters.pixel_size_um_max" :min="0" :step="0.001"
                         :placeholder="$t('imageDb.filter.pixelSizeUmMax')" controls-position="right"
                         style="width: 130px" @change="refresh" />
      </div>
    </el-card>

    <div v-if="viewMode !== 'table'" v-loading="loading" class="grid" :class="'grid-' + viewMode">
      <el-empty v-if="!loading && !items.length" :description="$t('imageDb.empty')" />
      <div v-for="item in items" :key="item.image_id" class="em-card card"
               :class="{
                 'is-selected': isSelected(item.image_id),
                 'is-group-assigned': !!groupTagFor(item.image_id),
                 'is-metadata-highlight': isMetadataHighlight(item.image_id)
               }"
               :style="groupRingStyle(item.image_id)">
        <el-checkbox class="select-cb"
                     :model-value="isSelected(item.image_id)"
                     @change="toggleSelect(item.image_id)" @click.stop />
        <div class="thumb" @click="goDetail(item.image_id)">
          <span v-if="groupTagFor(item.image_id)" class="group-badge"
                :title="$t('imageDb.group.badgeTitle', { name: groupTagFor(item.image_id).name })">
            <i class="group-badge-dot" :style="{ background: groupTagFor(item.image_id).color }" />{{ groupTagFor(item.image_id).name }}
          </span>
          <span
            v-if="item.has_structure_labels"
            class="structure-badge"
            :title="$t('imageDb.badge.annotatedHint')"
          >{{ $t('imageDb.badge.annotated') }}</span>
          <span
            v-if="isSbfsemRepresentative(item)"
            class="sbfsem-badge"
            :title="sbfsemBadgeTitle(item)"
          >{{ $t('imageDb.badge.sbfsem') }}</span>
          <span
            v-if="scaleBadgeText(item)"
            class="scale-badge"
            :class="{ 'scale-badge--muted': !item.is_scale_calibrated }"
            :title="scaleBadgeTitle(item)"
          >{{ scaleBadgeText(item) }}</span>
          <img v-if="cardThumbUrl(item)" :src="cardThumbUrl(item)" alt="" />
          <div v-else class="thumb-empty">
            <el-icon class="camera-icon"><Picture /></el-icon>
            <span class="no-thumb-text">{{ $t('imageDb.noThumbnail') }}</span>
          </div>
          <div class="name-overlay" :title="item.image_name">{{ item.image_name || item.image_id }}</div>
        </div>
        <div class="info" @click="goDetail(item.image_id)">
          <div class="meta">
            <span class="mini-chip">{{ microscopeLabel(item) }}</span>
            <span class="mini-chip">{{ sampleTypeChipLabel(item) || $t('imageDb.unspecified') }}</span>
            <span class="mini-chip accent">{{ statusLabel(item.status) }}</span>
          </div>
          <div class="meta species-info em-muted">
            <el-icon><InfoFilled /></el-icon>
            <span class="species-text">{{ item.species || 'N/A' }} / {{ item.tissue || 'N/A' }}</span>
            <span v-if="item.research_group_name" class="dot-sep">·</span>
            <span v-if="item.research_group_name" class="group-inline">{{ item.research_group_name }}</span>
          </div>
        </div>
      </div>
    </div>

    <el-card v-else shadow="never" class="em-card table-card">
      <div class="em-table-scroll-wrap">
      <el-table v-loading="loading" :data="items" size="small" stripe class="dense-table">
        <el-table-column width="44">
          <template #header>
            <el-checkbox :model-value="allPageSelected"
                         :indeterminate="pagePartialSelected"
                         :disabled="!selectablePageIds.length"
                         @change="toggleSelectPage" />
          </template>
          <template #default="scope">
            <el-checkbox :model-value="isSelected(scope.row.image_id)"
                         @change="toggleSelect(scope.row.image_id)" />
          </template>
        </el-table-column>
        <el-table-column v-if="groupDialog" :label="$t('imageDb.group.colGroup')" width="110">
          <template #default="scope">
            <span v-if="groupTagFor(scope.row.image_id)" class="group-badge group-badge--table">
              <i class="group-badge-dot" :style="{ background: groupTagFor(scope.row.image_id).color }" />{{ groupTagFor(scope.row.image_id).name }}
            </span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('imageDb.table.image')" width="82">
          <template #default="scope">
            <div class="table-thumb" @click="goDetail(scope.row.image_id)">
              <span
                v-if="scope.row.has_structure_labels"
                class="structure-badge structure-badge--table"
                :title="$t('imageDb.badge.annotatedHint')"
              >{{ $t('imageDb.badge.annotated') }}</span>
              <span
                v-if="scaleBadgeText(scope.row)"
                class="scale-badge scale-badge--table"
                :class="{ 'scale-badge--muted': !scope.row.is_scale_calibrated }"
                :title="scaleBadgeTitle(scope.row)"
              >{{ scaleBadgeText(scope.row) }}</span>
              <img v-if="cardThumbUrl(scope.row)" :src="cardThumbUrl(scope.row)" alt="" />
              <el-icon v-else><Picture /></el-icon>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="image_name" :label="$t('imageDb.table.name')" min-width="220" show-overflow-tooltip>
          <template #default="scope">
            <span class="table-name" @click="goDetail(scope.row.image_id)">
              {{ scope.row.image_name || scope.row.image_id }}
            </span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('imageDb.table.microscope')" width="108" show-overflow-tooltip>
          <template #default="scope">
            {{ microscopeLabel(scope.row) }}
          </template>
        </el-table-column>
        <el-table-column prop="sample_type_code" :label="$t('imageDb.table.sample')" width="110" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            {{ sampleTypeChipLabel(scope.row) || scope.row.sample_type_code || $t('imageDb.dash') }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('imageDb.table.scale')" width="96" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            <span :class="{ 'em-muted': !scope.row.is_scale_calibrated }">
              {{ scaleBadgeText(scope.row) || $t('imageDb.dash') }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="status" :label="$t('imageDb.table.status')" width="110" show-overflow-tooltip>
          <template #default="scope">
            <span>{{ statusLabel(scope.row.status) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="research_group_name" :label="$t('imageDb.table.group')" width="140" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column prop="project_name" :label="$t('imageDb.table.project')" width="140" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            {{ scope.row.project_name || $t('imageDb.dash') }}
          </template>
        </el-table-column>
        <el-table-column prop="species" :label="$t('imageDb.table.species')" width="120" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column prop="tissue" :label="$t('imageDb.table.tissue')" width="120" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column :label="$t('imageDb.table.tags')" min-width="160" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            <span>{{ splitTags(scope.row.tags).join(', ') || $t('imageDb.dash') }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('imageDb.table.actions')" width="88" fixed="right">
          <template #default="scope">
            <el-button size="small" text type="primary" @click="goDetail(scope.row.image_id)">{{ $t('imageDb.viewDetail') }}</el-button>
          </template>
        </el-table-column>
      </el-table>
      </div>
    </el-card>

    <el-pagination class="pager"
                   background
                   layout="prev, pager, next, total"
                   :page-size="pageSize"
                   :current-page="page"
                   :total="total"
                   @current-change="onPageChange" />

    <!-- Batch action bar (appears after selection) -->
    <div v-if="selected.length" class="batch-bar">
      <div class="batch-info">
        {{ $t('imageDb.selectedCount', { count: selected.length }) }}
        <el-button text @click="clearSelection">{{ $t('imageDb.clearSelection') }}</el-button>
      </div>
      <div class="batch-actions">
        <el-button size="small" @click="batchDialog.tags = true">{{ $t('imageDb.batch.tags') }}</el-button>
        <el-button size="small" @click="batchDialog.project = true">{{ $t('imageDb.batch.project') }}</el-button>
        <el-button size="small" @click="openGroupDialog">{{ $t('imageDb.batch.group') }}</el-button>
        <el-button size="small" @click="batchDialog.status = true">{{ $t('imageDb.batch.status') }}</el-button>
        <el-button size="small" type="primary" @click="onQuickAnnotate">{{ $t('imageDb.batch.quickAnnotate') }}</el-button>
        <el-button
          size="small"
          type="primary"
          plain
          @click="pickMode ? confirmPickReturn() : openCreateAnnotationTask()"
        >
          {{ pickModeConfirmShortLabel }}
        </el-button>
        <el-button size="small" type="success" plain @click="openCreateTrainingDataset">
          {{ $t('imageDb.batch.createTrainingDataset') }}
        </el-button>
        <el-dropdown trigger="click" @command="(cmd) => onExportAnnotations(cmd)">
          <el-button size="small" type="primary" plain :loading="exportingAnnotations">
            {{ $t('imageDb.batch.exportAnnotations') }}
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="labelme">{{ $t('imageDb.batch.exportLabelme') }}</el-dropdown-item>
              <el-dropdown-item command="labelme_no_image">{{ $t('imageDb.batch.exportLabelmeNoImg') }}</el-dropdown-item>
              <el-dropdown-item command="coco">{{ $t('imageDb.batch.exportCoco') }}</el-dropdown-item>
              <el-dropdown-item command="coco_no_image">{{ $t('imageDb.batch.exportCocoNoImg') }}</el-dropdown-item>
              <el-dropdown-item command="yolo">{{ $t('imageDb.batch.exportYolo') }}</el-dropdown-item>
              <el-dropdown-item command="yolo_no_image">{{ $t('imageDb.batch.exportYoloNoImg') }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button size="small" type="danger" plain @click="onBatchDelete">{{ $t('imageDb.batch.delete') }}</el-button>
        <el-button v-if="isAdmin" size="small" @click="batchDialog.partition = true">{{ $t('imageDb.batch.partition') }}</el-button>
      </div>
    </div>

    <!-- Batch tagging dialog -->
    <el-dialog v-model="batchDialog.tags" :title="$t('imageDb.batch.tagsDialogTitle')" width="420px">
      <el-form label-width="80px">
        <el-form-item :label="$t('imageDb.batch.addTags')">
          <el-input v-model="batchForm.addTags" :placeholder="$t('imageDb.batch.addTagsPlaceholder')" />
        </el-form-item>
        <el-form-item :label="$t('imageDb.batch.removeTags')">
          <el-input v-model="batchForm.removeTags" :placeholder="$t('imageDb.batch.removeTagsPlaceholder')" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDialog.tags = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" @click="onBatchTags">{{ applyToSelected() }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchDialog.project" :title="$t('imageDb.batch.projectDialogTitle')" width="420px">
      <el-form label-width="80px">
        <el-form-item :label="$t('imageDb.batch.project')">
          <el-select v-model="batchForm.projectId" clearable :placeholder="$t('imageDb.batch.projectClear')"
                     filterable style="width: 100%">
            <el-option v-for="p in projects" :key="p.project_id"
                       :label="p.project_name" :value="p.project_id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDialog.project = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" @click="onBatchProject">{{ applyToSelected() }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchDialog.status" :title="$t('imageDb.batch.statusDialogTitle')" width="420px">
      <el-form label-width="80px">
        <el-form-item :label="$t('imageDb.batch.targetStatus')">
          <el-select v-model="batchForm.status" :placeholder="$t('imageDb.batch.selectStatus')" style="width: 100%">
            <el-option v-for="s in statusOptions" :key="s.value" :label="s.label" :value="s.value" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('imageDb.force')">
          <el-switch v-model="batchForm.force" />
          <span class="em-muted" style="margin-left:8px">{{ $t('imageDb.forceSkipFsm') }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDialog.status = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" @click="onBatchStatus">{{ applyToSelected() }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="batchDialog.partition" :title="$t('imageDb.batch.partitionDialogTitle')" width="420px">
      <el-input v-model="batchForm.adminPartition" :placeholder="$t('imageDb.batch.partitionPlaceholder')" clearable />
      <template #footer>
        <el-button @click="batchDialog.partition = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" @click="onBatchPartition">{{ applyToSelected() }}</el-button>
      </template>
    </el-dialog>

    <!-- Docked panel instead of a 640px modal: the library can still be scrolled, paged and checked -->
    <aside v-if="groupDialog" class="group-dock">
      <div class="group-dock-head">
        <span class="group-dock-title">{{ $t('imageDb.group.dialogTitle') }}</span>
        <span v-if="groupDirty" class="group-dock-dirty">{{ $t('imageDb.group.unsaved') }}</span>
        <el-button size="small" text @click="groupDialog = false">{{ $t('imageDb.group.collapse') }}</el-button>
      </div>
      <p class="group-dialog-hint">{{ $t('imageDb.group.dockHint') }}</p>
      <div class="group-dock-body">
        <ExperimentGroupEditor ref="groupEditor"
                               v-model:groups="groupForm.groups"
                               v-model:set-name="groupForm.setName"
                               v-model:set-id="groupForm.setId"
                               :seed-image-ids="selected"
                               :default-group-count="2"
                               :image-name-map="seenImageNames"
                               :allow-library-pick="false"
                               seed-moves
                               show-colors
                               @saved="onGroupSetSaved"
                               @deleted="onGroupSetDeleted"
                               @seed-applied="onGroupSeedApplied" />
      </div>
      <div class="group-dock-foot">
        <el-button size="small" type="primary" plain :disabled="!groupForm.setId"
                   @click="goCompareWithSavedGroup(false)">
          {{ $t('imageDb.group.goCompare') }}
        </el-button>
        <el-button size="small" type="primary" plain :disabled="!groupForm.setId"
                   @click="goCompareWithSavedGroup(true)">
          {{ $t('imageDb.group.goStats') }}
        </el-button>
        <el-button size="small" type="primary" :disabled="!groupForm.setId" @click="goAiAnalysisWithGroup">
          {{ $t('imageDb.group.goAi') }}
        </el-button>
        <el-button size="small" @click="groupManageDialog = true">{{ $t('imageDb.group.manageAll') }}</el-button>
      </div>
    </aside>

    <el-dialog v-model="groupManageDialog" :title="$t('imageDb.group.manageDialogTitle')" width="760px" destroy-on-close>
      <p class="group-dialog-hint">
        {{ $t('imageDb.group.manageDesc') }}
      </p>
      <GroupSetManager @load="onLoadGroupSetFromManager"
                       @deleted="onGroupSetsBatchDeleted" />
    </el-dialog>

    <QuickAnnotateDialog ref="quickAnnotateRef" />

    <el-dialog v-model="trainDatasetDialog"
               :title="$t('imageDb.batch.createTrainingDatasetTitle')"
               width="760px"
               destroy-on-close>
      <el-form label-width="96px">
        <el-form-item :label="$t('imageDb.batch.datasetName')">
          <el-input v-model="trainDatasetForm.dataset_name" />
        </el-form-item>
        <el-form-item :label="$t('imageDb.batch.datasetVersion')">
          <el-input v-model="trainDatasetForm.version" />
        </el-form-item>
        <el-form-item :label="$t('imageDb.batch.labelSource')">
          <el-select v-model="trainDatasetForm.label_source" style="width: 100%" @change="onTrainLabelSourceChange">
            <el-option
              v-for="opt in labelSourceOptions"
              :key="opt.value"
              :label="labelSourceLabel(opt.value)"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item v-if="isMetadataLabelSource(trainDatasetForm.label_source)">
          <el-button size="small" @click="onPreviewTrainMetadataLabels">
            {{ $t('imageDb.batch.previewMetadataLabels') }}
          </el-button>
        </el-form-item>
        <MetadataGapPanel
          v-if="trainDatasetLabelPreview && isMetadataLabelSource(trainDatasetForm.label_source)"
          :preview="trainDatasetLabelPreview"
          :label-source="trainDatasetForm.label_source"
          @remove-one="onRemoveOneMissingFromTrainSelection"
          @remove-all="onRemoveMissingFromTrainSelection"
          @supplement="onGoSupplementTrainMetadata"
        />
        <p class="em-muted train-dataset-hint">
          {{ $t('imageDb.batch.createTrainingDatasetHint', { count: selected.length }) }}
        </p>
      </el-form>
      <template #footer>
        <el-button @click="trainDatasetDialog = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" :loading="trainDatasetLoading" @click="onSubmitTrainingDataset">
          {{ $t('imageDb.batch.createTrainingDataset') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import { getCurrentUser } from '../../utils/auth.js'
import ExperimentGroupEditor from '../../components/group/ExperimentGroupEditor.vue'
import GroupSetManager from '../../components/group/GroupSetManager.vue'
import QuickAnnotateDialog from '../../components/annotation/QuickAnnotateDialog.vue'
import MetadataGapPanel from '../../components/annotation/MetadataGapPanel.vue'
import {
  workflowStatusLabel
} from '../../utils/imageI18n.js'
import { IMAGE_STATUS_LIST } from '../../utils/imageStatus.js'
import {
  IMAGE_DB_MODALITY_CATEGORIES,
  IMAGE_DB_STATUS_CATEGORIES
} from '../../config/navigation.js'

import imageDbMethodsMixin from './mixins/imageDbMethodsMixin.js'
import { groupColor } from '../../utils/groupColors.js'

export default {
  name: 'ImageDb',
  components: { ExperimentGroupEditor, GroupSetManager, QuickAnnotateDialog, MetadataGapPanel },
  mixins: [imageDbMethodsMixin],
  data () {
    return {
      loading: false,
      selectingAll: false,
      items: [],
      total: 0,
      page: 1,
      pageSize: 30,
      viewMode: localStorage.getItem('emview.imageDbView') || 'grid',
      microscopeCodeNotIn: null,
      representativeOnly: false,
      filters: {
        microscope_code: null,
        sample_type_code: null,
        target_code: null,
        status: null,
        keyword: '',
        fulltext: '',
        tags: '',
        has_annotation: null,
        has_structure_labels: null,
        calibrated: null,
        magnification_min: null,
        magnification_max: null,
        scale_bar_um_min: null,
        scale_bar_um_max: null,
        pixel_size_um_min: null,
        pixel_size_um_max: null,
        research_group_id: null,
        project_id: null,
        admin_partition: null
      },
      advancedOpen: false,
      researchGroups: [],
      partitions: [],
      dictMicroscope: [],
      dictSampleType: [],
      dictTarget: [],
      projects: [],
      selected: [],
      batchDialog: { tags: false, project: false, status: false, partition: false },
      batchForm: {
        addTags: '',
        removeTags: '',
        projectId: null,
        status: null,
        force: false,
        adminPartition: ''
      },
      isAdmin: false,
      groupDialog: false,
      groupManageDialog: false,
      groupForm: {
        setName: '',
        setId: '',
        groups: []
      },
      // Group panel: image names seen so far (kept across pages, members show names instead of IDs); grouping snapshot at last save/load
      seenImageNames: {},
      groupSnapshot: '',
      // Loading flag for batch annotation export
      exportingAnnotations: false,
      trainDatasetDialog: false,
      trainDatasetLoading: false,
      trainDatasetForm: {
        dataset_name: '',
        version: 'v1.0',
        label_source: 'segmentation'
      },
      labelSourceOptions: [],
      trainDatasetLabelPreview: null,
      highlightImageIds: []
    }
  },
  watch: {
    viewMode (val) {
      localStorage.setItem('emview.imageDbView', val)
    },
    '$route.query.category' () {
      this.applyCategoryTabFilters(false)
      this.page = 1
      this.refresh()
    },
    '$route.query.status_tab' () {
      this.applyCategoryTabFilters(false)
      this.page = 1
      this.refresh()
    },
    // Grouped images can be checked (adding to another group moves them); selection is no longer filtered
    items (list) {
      ;(list || []).forEach((it) => {
        if (it && it.image_id && it.image_name) this.seenImageNames[it.image_id] = it.image_name
      })
    },
    'groupForm.setId' () {
      this.$nextTick(() => { this.groupSnapshot = this.groupSig() })
    },
    '$route.query.group_set_id' () {
      this.applyGroupDockFromRoute()
    }
  },
  computed: {
    viewOptions () {
      return [
        { label: this.$t('imageDb.view.compact'), value: 'grid' },
        { label: this.$t('imageDb.view.large'), value: 'large' },
        { label: this.$t('imageDb.view.table'), value: 'table' }
      ]
    },
    statusOptions () {
      return IMAGE_STATUS_LIST.map((value) => ({
        value,
        label: workflowStatusLabel(this.$t.bind(this), value)
      }))
    },
    /** Sidebar instrument category (query.category, modality dimension only) */
    modalityTab () {
      const cat = String(this.$route.query.category || 'all')
      const allowed = IMAGE_DB_MODALITY_CATEGORIES.map((item) => item.category)
      if (allowed.includes(cat)) {
        return cat
      }
      return 'all'
    },
    /** In-page status tab (query.status_tab, independent of modality) */
    statusTab () {
      const tab = String(this.$route.query.status_tab || '')
      const allowed = IMAGE_DB_STATUS_CATEGORIES.map((item) => item.category)
      if (tab && allowed.includes(tab)) {
        return tab
      }
      return ''
    },
    /** @deprecated kept for old references, same as modalityTab */
    categoryTab () {
      return this.modalityTab
    },
    /** In-page status tab options (including "All") */
    statusTabOptions () {
      return [
        { label: this.$t('imageDb.statusTab.all'), value: '' },
        ...IMAGE_DB_STATUS_CATEGORIES.map((item) => ({
          label: this.$t(item.labelKey),
          value: item.category
        }))
      ]
    },
    /** When the group panel is open: image_id -> { name, color } (card badge) */
    groupTagMap () {
      const map = {}
      if (!this.groupDialog) return map
      ;(this.groupForm.groups || []).forEach((g, idx) => {
        const tag = { name: g.group_name || String(idx + 1), color: groupColor(idx) }
        ;(g.image_ids || []).forEach((id) => { map[id] = tag })
        ;(g.images || []).forEach((img) => { if (img && img.image_id) map[img.image_id] = tag })
      })
      return map
    },
    /** Groups contain images and differ from the last save/load */
    groupDirty () {
      const hasImages = (this.groupForm.groups || []).some((g) => (g.image_ids || []).length)
      return hasImages && this.groupSig() !== this.groupSnapshot
    },
    /** IDs checkable on the current page (grouped images are checkable too) */
    selectablePageIds () {
      return this.items.map((item) => item.image_id)
    },
    /** Whether all items on this page are selected */
    allPageSelected () {
      const ids = this.selectablePageIds
      return ids.length > 0 && ids.every((id) => this.isSelected(id))
    },
    /** Some items on this page selected (header indeterminate state) */
    pagePartialSelected () {
      const ids = this.selectablePageIds
      if (!ids.length) return false
      const n = ids.filter((id) => this.isSelected(id)).length
      return n > 0 && n < ids.length
    },
    /** Image picking mode entered from a workflow page: annotation / dataset */
    pickMode () {
      const v = String(this.$route.query.pick_for || '')
      if (v === 'annotation' || v === 'dataset') return v
      return ''
    },
    pickForAnnotation () {
      return this.pickMode === 'annotation'
    },
    pickModeBannerTitle () {
      if (this.pickMode === 'dataset') return this.$t('imageDb.pickForDatasetTitle')
      if (this.pickMode === 'annotation') return this.$t('imageDb.pickForAnnotationTitle')
      return ''
    },
    pickModeBannerDesc () {
      if (this.pickMode === 'dataset') return this.$t('imageDb.pickForDatasetDesc')
      if (this.pickMode === 'annotation') return this.$t('imageDb.pickForAnnotationDesc')
      return ''
    },
    pickModeConfirmLabel () {
      const count = this.selected.length
      if (this.pickMode === 'dataset') {
        return this.$t('imageDb.pickForDatasetConfirm', { count })
      }
      if (this.pickMode === 'annotation') {
        return this.$t('imageDb.pickForAnnotationConfirm', { count })
      }
      return ''
    },
    pickModeBackEmptyLabel () {
      if (this.pickMode === 'dataset') return this.$t('imageDb.pickForDatasetBackEmpty')
      if (this.pickMode === 'annotation') return this.$t('imageDb.pickForAnnotationBackEmpty')
      return ''
    },
    pickModeConfirmShortLabel () {
      if (!this.pickMode) return this.$t('imageDb.batch.createAnnotationTask')
      if (this.pickMode === 'dataset') return this.$t('imageDb.pickForDatasetConfirmShort')
      return this.$t('imageDb.pickForAnnotationConfirmShort')
    }
  },
  mounted () {
    const u = getCurrentUser()
    this.isAdmin = u && u.role === 'admin'
    this.normalizeLegacyCategoryQuery()
    this.applyRouteFilters()
    this.applyHighlightFromRoute()
    this.applyCategoryTabFilters(false)
    this.loadDicts()
    this.refresh()
    this.applyQuickAnnotateFromRoute()
    this.applyGroupDockFromRoute()
  },
  // Confirm before leaving the library when groups have unsaved changes
  beforeRouteLeave (to, from, next) {
    if (!this.groupDialog || !this.groupDirty) {
      next()
      return
    }
    this.$confirm(this.$t('imageDb.group.unsavedLeave'), this.$t('imageDb.group.dialogTitle'), {
      type: 'warning',
      confirmButtonText: this.$t('imageDb.group.leaveAnyway'),
      cancelButtonText: this.$t('imageDb.cancel')
    }).then(() => next()).catch(() => next(false))
  }
}
</script>

<style scoped>
.image-db-page {
  padding-bottom: 56px;
}

.pick-for-annotation-banner {
  margin-bottom: 10px;
}

.pick-for-annotation-desc {
  margin: 0 0 10px;
  font-size: var(--em-font-sm);
  line-height: 1.5;
  color: var(--em-text-secondary);
}

.pick-for-annotation-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
}

.page-head .em-page-title {
  margin-bottom: 0;
  min-height: 28px;
}

.status-tabs-row {
  margin-bottom: 8px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.status-tabs-row :deep(.el-segmented) {
  --el-border-radius-base: var(--em-radius-sm);
}

.head-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px;
}

.filter-card {
  margin-bottom: 8px;
  padding: 8px 10px !important;
}

.filter-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.primary-filter {
  row-gap: 6px;
}

.keyword-input {
  flex: 1 1 200px;
  min-width: 180px;
  max-width: 300px;
}

.filter-select {
  width: 128px;
}

.filter-select.sm {
  width: 108px;
}

.filter-row.advanced {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px dashed var(--em-border-base);
}

.filter-card :deep(.el-input__wrapper),
.filter-card :deep(.el-select__wrapper) {
  min-height: 30px;
}

.filter-card :deep(.el-button) {
  height: 30px;
  padding: 0 11px;
}

.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(166px, 204px));
  gap: 10px;
  justify-content: start;
}

.grid-large {
  grid-template-columns: repeat(auto-fill, minmax(240px, 300px));
  gap: 14px;
}

.card {
  position: relative;
  cursor: pointer;
  padding: 0 !important;
  transition: border-color 0.2s, background-color 0.2s, transform 0.2s;
  background: var(--em-bg-card) !important;
  border: 1px solid var(--em-border-base) !important;
  overflow: hidden;
}

.card:hover {
  transform: translateY(-1px);
  border-color: var(--em-border-light) !important;
}

.card.is-selected {
  border-color: var(--em-color-accent) !important;
}

.card.is-selected::after {
  content: '';
  position: absolute;
  inset: 0;
  border: 1px solid var(--em-color-accent);
  pointer-events: none;
  z-index: 4;
}

.card.is-metadata-highlight {
  border-color: var(--em-color-warning) !important;
  box-shadow: 0 0 0 1px var(--em-color-warning-ring);
}

/* Grouped cards: group color outline + group name badge */
.card.is-group-assigned {
  box-shadow: inset 0 0 0 2px var(--group-ring, transparent);
}

.group-badge {
  position: absolute;
  left: 6px;
  bottom: 28px;
  z-index: 6;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: calc(100% - 12px);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  line-height: 16px;
  padding: 1px 6px;
  border-radius: 4px;
  background: rgba(0, 0, 0, 0.66);
  color: #fff;
}

.group-badge--table {
  position: static;
  max-width: 100%;
}

.group-badge-dot {
  flex: 0 0 auto;
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.card.is-group-assigned .scale-badge {
  bottom: 48px;
}

.image-db-page.with-group-dock {
  padding-right: 392px;
}

.group-dock {
  position: fixed;
  top: 64px;
  right: 8px;
  bottom: 8px;
  width: 376px;
  z-index: 25;
  display: flex;
  flex-direction: column;
  padding: 10px 12px;
  background: var(--em-fixed-bar-bg);
  border: 1px solid var(--em-border-strong);
  box-shadow: var(--em-shadow-elevated);
  backdrop-filter: blur(18px);
}

.group-dock-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.group-dock-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--em-text-primary);
}

.group-dock-dirty {
  font-size: 12px;
  color: var(--em-color-warning);
}

.group-dock-head .el-button {
  margin-left: auto;
}

.group-dock-body {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
}

.group-dock-foot {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--em-border-base);
}

.group-dock-foot .el-button + .el-button {
  margin-left: 0;
}

/* When the panel is open the action bar sits left of the panel, clear of the left navigation */
.with-group-dock .batch-bar {
  left: auto;
  right: 400px;
  transform: none;
  width: min(760px, calc(100vw - 660px));
}

@media (max-width: 1100px) {
  .image-db-page.with-group-dock {
    padding-right: 0;
    padding-bottom: calc(52vh + 16px);
  }

  .group-dock {
    top: auto;
    left: 8px;
    width: auto;
    height: 50vh;
  }

  .with-group-dock .batch-bar {
    left: 50%;
    right: auto;
    transform: translateX(-50%);
    bottom: calc(50vh + 16px);
    width: min(860px, calc(100vw - 32px));
  }
}

.select-cb {
  position: absolute;
  left: 8px;
  top: 8px;
  z-index: 6;
  background: var(--em-float-control-bg);
  border-radius: var(--em-radius-sm);
  border: 1px solid var(--em-border-base);
  padding: 3px;
}

.structure-badge {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 5;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  padding: 3px 6px;
  border-radius: 4px;
  color: var(--em-accent-emphasis-text);
  background: var(--em-color-accent-soft);
  border: 1px solid var(--em-border-accent);
  pointer-events: none;
  box-shadow: var(--em-shadow-soft);
}

.structure-badge--table {
  top: 3px;
  right: 3px;
  font-size: 9px;
  padding: 2px 4px;
}

.sbfsem-badge {
  position: absolute;
  top: 6px;
  left: 6px;
  z-index: 5;
  font-size: 10px;
  font-weight: 700;
  line-height: 1;
  padding: 3px 6px;
  border-radius: 4px;
  color: var(--em-color-primary);
  background: rgba(29, 111, 184, 0.12);
  border: 1px solid rgba(29, 111, 184, 0.35);
  pointer-events: none;
  box-shadow: var(--em-shadow-soft);
}

.scale-badge {
  position: absolute;
  left: 6px;
  bottom: 28px;
  z-index: 5;
  font-size: 10px;
  font-weight: 600;
  line-height: 1;
  padding: 3px 6px;
  border-radius: 4px;
  color: var(--em-scale-badge-text);
  background: var(--em-scale-badge-bg);
  border: 1px solid var(--em-scale-badge-border);
  pointer-events: none;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}

.scale-badge--muted {
  color: var(--em-scale-badge-muted-text);
  background: var(--em-scale-badge-muted-bg);
  border-color: var(--em-scale-badge-muted-border);
}

.scale-badge--table {
  left: 3px;
  bottom: 3px;
  font-size: 9px;
  padding: 2px 4px;
}

.thumb {
  width: 100%;
  aspect-ratio: 16 / 10;
  background: var(--em-bg-scrollbar-track);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  position: relative;
  border-bottom: 1px solid var(--em-border-base);
}

.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transition: transform 0.35s;
}

.card:hover .thumb img {
  transform: scale(1.035);
}

.name-overlay {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  min-height: 28px;
  padding: 6px 8px;
  color: var(--em-thumb-overlay-text);
  font-size: 12px;
  font-weight: 700;
  background: var(--em-thumb-overlay);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.thumb-empty {
  color: var(--em-text-placeholder);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
}

.camera-icon {
  font-size: 30px;
  color: var(--em-icon-faint);
}

.no-thumb-text {
  font-size: 10px;
  letter-spacing: 0.08em;
}

.info {
  min-height: 52px;
  padding: 7px 8px;
  position: relative;
  z-index: 3;
}

.meta {
  margin-top: 0;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  align-items: center;
}

.mini-chip {
  max-width: 100%;
  min-height: 18px;
  padding: 2px 5px;
  border: 1px solid var(--em-border-base);
  background: var(--em-badge-chip-bg);
  color: var(--em-text-secondary);
  border-radius: var(--em-radius-sm);
  font-size: 10px;
  line-height: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mini-chip.accent {
  color: var(--em-accent-emphasis-text);
  border-color: var(--em-border-accent);
  background: var(--em-color-accent-soft);
}

.tag-line {
  display: none;
}

.tag-more {
  color: var(--em-text-secondary);
  font-size: 11px;
}

.species-info {
  margin-top: 4px;
  font-size: 10px;
  display: flex;
  align-items: center;
  gap: 4px;
}

.species-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dot-sep,
.group-inline {
  flex-shrink: 0;
}

.group-inline {
  max-width: 42%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.table-card {
  padding: 0 !important;
  overflow: hidden;
}

.table-thumb {
  position: relative;
  width: 56px;
  height: 42px;
  display: grid;
  place-items: center;
  background: var(--em-bg-field);
  border: 1px solid var(--em-border-base);
  cursor: pointer;
  overflow: hidden;
}

.table-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.table-name {
  color: var(--em-text-primary);
  font-weight: 650;
  cursor: pointer;
}

.pager {
  margin-top: 16px;
  display: flex;
  justify-content: center;
}

.batch-bar {
  position: fixed;
  left: 50%;
  bottom: 18px;
  transform: translateX(-50%);
  z-index: 20;
  width: min(860px, calc(100vw - 32px));
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 10px 14px;
  background: var(--em-fixed-bar-bg);
  border: 1px solid var(--em-border-strong);
  box-shadow: var(--em-shadow-elevated);
  backdrop-filter: blur(18px);
}

.batch-info {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--em-text-primary);
}

.batch-info b {
  color: var(--em-accent-emphasis-text);
  font-size: 16px;
  margin: 0 4px;
}

.batch-actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 6px;
}

.group-dialog-hint {
  font-size: 12px;
  color: var(--em-text-secondary);
  margin: 0 0 12px;
}

@media (max-width: 980px) {
  .page-head {
    align-items: stretch;
    flex-direction: column;
  }

  .head-actions {
    justify-content: flex-start;
  }

  .grid {
    grid-template-columns: repeat(auto-fill, minmax(158px, 1fr));
  }
}

@media (max-width: 767px) {
  .status-tabs-row {
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
  }

  .head-actions {
    flex-wrap: wrap;
  }

  .filter-row.primary-filter {
    flex-direction: column;
    align-items: stretch;
  }
}

@media (max-width: 640px) {
  .filter-select,
  .filter-select.sm,
  .keyword-input {
    width: 100%;
    max-width: none;
    flex-basis: 100%;
  }

  .filter-row .el-button {
    width: 100%;
  }

  .image-db-page {
    max-width: 100%;
    overflow-x: hidden;
  }

  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }

  .grid-large {
    grid-template-columns: 1fr;
  }

  .info {
    min-height: 60px;
    padding: 8px;
  }

  .batch-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .batch-actions {
    justify-content: flex-start;
  }
}

.train-dataset-hint {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
}
</style>
