<template>

    <!-- Create dataset -->
    <el-card class="em-card dataset-create-card" shadow="never">
      <div class="dataset-create-head">
<div class="em-section-title">{{ $t('annotation.dataset.createTitle') }}</div>
<p class="dataset-create-desc em-muted">{{ $t('annotation.dataset.createDesc') }}</p>
      </div>

      <el-alert
v-if="vm.ds.source_task_id"
type="success"
show-icon
:closable="false"
class="dataset-prefill-hint"
:title="$t('annotation.dataset.prefilled', { id: vm.ds.source_task_id })"
:description="$t('annotation.dataset.prefillDesc')"
      />

      <el-form
:model="vm.ds"
:label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '130px' : '96px'"
label-position="right"
class="dataset-create-form"
@submit.prevent
      >
<div class="dataset-form-section">
  <div class="dataset-form-section-title">{{ $t('annotation.dataset.sectionBasic') }}</div>
  <div class="dataset-form-grid">
    <el-form-item :label="$t('annotation.dataset.name')">
      <el-input v-model="vm.ds.dataset_name" class="dataset-input-name" />
    </el-form-item>
    <el-form-item :label="$t('annotation.dataset.version')">
      <el-input v-model="vm.ds.version" class="em-mono-input dataset-input-version" />
    </el-form-item>
    <el-form-item :label="$t('annotation.dataset.splitBy')">
      <el-select v-model="vm.ds.split_by" class="dataset-input-select">
        <el-option value="image" :label="$t('annotation.dataset.splitByImage')" />
        <el-option value="replicate" :label="$t('annotation.dataset.splitByReplicate')" />
      </el-select>
    </el-form-item>
    <el-form-item :label="$t('annotation.dataset.splitSeed')">
      <el-input
        v-model="vm.ds.split_seed"
        class="em-mono-input dataset-input-version"
        :placeholder="$t('annotation.dataset.splitSeedPlaceholder')"
      />
    </el-form-item>
  </div>
  <p class="em-muted dataset-create-desc">{{ $t('annotation.dataset.labelRuleHint') }}</p>
</div>

<div class="dataset-form-section">
  <div class="dataset-form-section-title">{{ $t('annotation.dataset.sectionImages') }}</div>
  <el-form-item :label="$t('annotation.dataset.imageIds')" class="dataset-images-item">
    <div class="create-images-wrap dataset-images-wrap">
      <el-input
        v-model="vm.ds.image_ids_text"
        type="textarea"
        :rows="3"
        :placeholder="$t('annotation.dataset.imageIdsPlaceholder')"
        class="em-mono-input create-images-input"
      />
      <div class="create-images-actions">
        <el-button size="small" @click="vm.openDatasetImagePicker">
          {{ $t('annotation.create.pickFromLibrary') }}
        </el-button>
        <el-button size="small" plain @click="vm.goImageDbForDatasetPick">
          {{ $t('annotation.create.goImageDb') }}
        </el-button>
        <span class="dataset-selected-badge">
          {{ $t('annotation.create.selectedSummary', { count: vm.selectedDatasetImageCount }) }}
        </span>
      </div>
    </div>
  </el-form-item>
</div>

<div class="dataset-form-section">
  <div class="dataset-form-section-title">{{ $t('annotation.dataset.sectionLabel') }}</div>
  <el-form-item :label="$t('annotation.dataset.labelSource')">
    <div class="dataset-label-row">
      <el-select
        v-model="vm.ds.label_source"
        class="dataset-label-select"
        @change="vm.onDatasetLabelSourceChange"
      >
        <el-option
          v-for="opt in vm.datasetLabelSourceOptions"
          :key="opt.value"
          :label="vm.labelSourceLabel(opt.value)"
          :value="opt.value"
        />
      </el-select>
      <el-button
        v-if="vm.isMetadataLabelSource(vm.ds.label_source)"
        size="small"
        plain
        @click="vm.onPreviewDatasetMetadataLabels"
      >
        {{ $t('annotation.dataset.previewMetadataLabels') }}
      </el-button>
    </div>
  </el-form-item>
  <div v-if="vm.ds.labelPreview && vm.isMetadataLabelSource(vm.ds.label_source)" class="dataset-metadata-panel">
    <MetadataGapPanel
      ref="datasetMetadataGapRef"
      :preview="vm.ds.labelPreview"
      :label-source="vm.ds.label_source"
      @remove-one="vm.onRemoveOneMissingFromDataset"
      @remove-all="vm.onRemoveMissingFromDataset"
      @supplement="vm.onGoSupplementDatasetMetadata"
    />
  </div>
</div>

<div class="dataset-form-footer">
  <el-button type="primary" @click="vm.onCreateDataset">
    <el-icon><FolderAdd /></el-icon>
    {{ $t('annotation.dataset.submit') }}
  </el-button>
</div>
      </el-form>
    </el-card>

    <!-- Dataset management list -->
    <el-card class="em-card">
      <div class="em-section-title">
{{ $t('annotation.dataset.listTitle') }}
      </div>
      <div class="table-toolbar dataset-list-toolbar">
<el-input
  v-model="vm.datasetFilter.keyword"
  clearable
  size="small"
  :placeholder="$t('annotation.dataset.searchPlaceholder')"
  class="em-mono-input"
  style="width: 220px"
  @keyup.enter="vm.fetchDatasets(1)"
  @clear="vm.fetchDatasets(1)"
/>
<el-select
  v-model="vm.datasetFilter.target_code"
  clearable
  size="small"
  :placeholder="$t('annotation.dataset.targetFilter')"
  style="width: 140px"
  @change="vm.fetchDatasets(1)"
>
  <el-option v-for="o in vm.dictTarget" :key="o.code"
             :label="vm.targetLabel(o.code)" :value="o.code" />
</el-select>
<el-select
  v-model="vm.datasetFilter.status"
  clearable
  size="small"
  :placeholder="$t('annotation.dataset.statusFilter')"
  style="width: 120px"
  @change="vm.fetchDatasets(1)"
>
  <el-option
    v-for="s in vm.datasetStatusOptions"
    :key="s"
    :label="vm.datasetStatusLabel(s)"
    :value="s"
  />
</el-select>
<el-button size="small" @click="vm.fetchDatasets(1)">
  {{ $t('annotation.dataset.query') }}
</el-button>
<el-button size="small" @click="vm.fetchDatasets()">
  <el-icon><Refresh /></el-icon> {{ $t('annotation.dataset.refresh') }}
</el-button>
      </div>
      <div v-if="vm.selectedDatasetIds.length" class="batch-bar">
<span>{{ $t('annotation.dataset.selected', { count: vm.selectedDatasetIds.length }) }}</span>
<el-button
  size="small"
  type="danger"
  plain
  :loading="vm.datasetDeleteLoading"
  @click="vm.onBatchDeleteDatasets"
>
  {{ $t('annotation.dataset.delete') }}
</el-button>
<el-button size="small" link @click="vm.clearDatasetSelection">
  {{ $t('annotation.dataset.clearSelection') }}
</el-button>
      </div>
      <el-table
ref="datasetTableRef"
:data="vm.datasets"
stripe
size="small"
style="margin-top: 14px"
:default-sort="{ prop: vm.datasetSort.prop, order: vm.datasetSort.order }"
@selection-change="vm.onDatasetSelectionChange"
@sort-change="vm.onDatasetSortChange"
      >
<template #empty>
  <span>{{ $t('annotation.dataset.empty') }}</span>
</template>
<el-table-column type="selection" width="42" />
<el-table-column prop="dataset_id" :label="$t('annotation.dataset.colId')" width="130" sortable="custom">
  <template #default="s">
    <code>{{ s.row.dataset_id }}</code>
  </template>
</el-table-column>
<el-table-column prop="dataset_name" :label="$t('annotation.dataset.colName')" min-width="140" sortable="custom" show-overflow-tooltip />
<el-table-column prop="target_code" :label="$t('annotation.dataset.colTarget')" width="110">
  <template #default="s">
    <span class="hud-tag">{{ vm.targetLabel(s.row.target_code) }}</span>
  </template>
</el-table-column>
<el-table-column prop="image_count" :label="$t('annotation.dataset.colImages')" width="150" sortable="custom" align="right">
  <template #default="s">
    <span>{{ s.row.image_count || 0 }}</span>
    <span class="em-muted dataset-split-hint">
      ({{ $t('annotation.dataset.splitShort', {
        train: s.row.train_count || 0,
        val: s.row.val_count || 0,
        test: s.row.test_count || 0
      }) }})
    </span>
  </template>
</el-table-column>
<el-table-column prop="version" :label="$t('annotation.dataset.colVersion')" width="90" sortable="custom" />
<el-table-column prop="status" :label="$t('annotation.dataset.colStatus')" width="100" sortable="custom">
  <template #default="s">
    <span :class="'sig-badge ' + vm.datasetStatusClass(s.row.status) + '-sig'">
      {{ vm.datasetStatusLabel(s.row.status) }}
    </span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.dataset.colCreator')" width="130" show-overflow-tooltip>
  <template #default="s">
    {{ vm.formatDatasetCreator(s.row) }}
  </template>
</el-table-column>
<el-table-column prop="created_at" :label="$t('annotation.dataset.colCreated')" width="170" sortable="custom">
  <template #default="s">
    <code>{{ vm.formatDatetime(s.row.created_at) }}</code>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.dataset.colRefs')" width="100" align="center">
  <template #default="s">
    <span class="em-muted" style="font-size: 11px">
      {{ $t('annotation.dataset.refCounts', {
        train: s.row.training_count || 0,
        model: s.row.model_count || 0
      }) }}
    </span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.dataset.colActions')" width="200" fixed="right">
  <template #default="s">
    <el-button size="small" text @click="vm.openDatasetDetail(s.row.dataset_id)">
      {{ $t('annotation.dataset.viewDetail') }}
    </el-button>
    <el-button size="small" text type="primary" @click="vm.useDatasetForTrain(s.row)">
      {{ $t('annotation.dataset.useForTrain') }}
    </el-button>
  </template>
</el-table-column>
      </el-table>
      <el-pagination
v-model:current-page="vm.datasetPage"
v-model:page-size="vm.datasetPageSize"
:total="vm.datasetTotal"
:page-sizes="[10, 20, 50, 100]"
layout="total, sizes, prev, pager, next"
size="small"
class="task-pagination"
@size-change="vm.fetchDatasets(1)"
@current-change="vm.fetchDatasets"
      />
    </el-card>

</template>

<script>
/**
 */
import MetadataGapPanel from '../../../components/annotation/MetadataGapPanel.vue'

export default {
  name: 'AnnotationTabDataset',
  components: {
    MetadataGapPanel
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
