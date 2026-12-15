<template>

    <!-- 4. Training tasks -->
    <el-card class="em-card">
      <div class="em-section-title">
{{ $t('annotation.training.listTitle') }}
<el-button size="small" type="primary" style="margin-left: 12px"
           @click="vm.openTrainDialog">
  <el-icon><Plus /></el-icon> {{ $t('annotation.training.newTrain') }}
</el-button>
      </div>
      <div class="table-toolbar dataset-list-toolbar">
<el-input
  v-model="vm.trainFilter.keyword"
  clearable
  size="small"
  :placeholder="$t('annotation.training.searchPlaceholder')"
  class="em-mono-input"
  style="width: 220px"
  @keyup.enter="vm.fetchTrainings(1)"
  @clear="vm.fetchTrainings(1)"
/>
<el-select
  v-model="vm.trainFilter.status"
  clearable
  size="small"
  :placeholder="$t('annotation.training.statusFilter')"
  style="width: 120px"
  @change="vm.fetchTrainings(1)"
>
  <el-option
    v-for="s in vm.trainStatusOptions"
    :key="s"
    :label="vm.trainStatusLabel(s)"
    :value="s"
  />
</el-select>
<el-input
  v-model="vm.trainFilter.model_type"
  clearable
  size="small"
  :placeholder="$t('annotation.training.modelTypeFilter')"
  style="width: 140px"
  @keyup.enter="vm.fetchTrainings(1)"
  @clear="vm.fetchTrainings(1)"
/>
<el-button size="small" @click="vm.fetchTrainings(1)">
  {{ $t('annotation.training.query') }}
</el-button>
<el-button size="small" @click="vm.fetchTrainings()">
  <el-icon><Refresh /></el-icon> {{ $t('annotation.training.refresh') }}
</el-button>
      </div>
      <div v-if="vm.selectedTrainingIds.length" class="batch-bar">
<span>{{ $t('annotation.training.selected', { count: vm.selectedTrainingIds.length }) }}</span>
<el-button
  size="small"
  type="danger"
  plain
  :loading="vm.trainDeleteLoading"
  @click="vm.onBatchDeleteTrainings"
>
  {{ $t('annotation.training.delete') }}
</el-button>
<el-button size="small" link @click="vm.clearTrainingSelection">
  {{ $t('annotation.training.clearSelection') }}
</el-button>
      </div>
      <el-table
ref="trainingTableRef"
:data="vm.trainings"
row-key="training_id"
stripe
size="small"
style="margin-top: 14px"
:default-sort="{ prop: vm.trainSort.prop, order: vm.trainSort.order }"
@selection-change="vm.onTrainingSelectionChange"
@sort-change="vm.onTrainingSortChange"
      >
<template #empty>
  <span>{{ $t('annotation.training.empty') }}</span>
</template>
<el-table-column type="selection" width="42" :reserve-selection="true" />
<el-table-column prop="training_id" :label="$t('annotation.training.colId')" width="170" sortable="custom">
  <template #default="s">
    <code>{{ s.row.training_id }}</code>
  </template>
</el-table-column>
<el-table-column prop="model_name" :label="$t('annotation.training.colName')" min-width="120" sortable="custom" show-overflow-tooltip />
<el-table-column prop="model_type" :label="$t('annotation.training.colModelType')" width="110" show-overflow-tooltip />
<el-table-column prop="dataset_id" :label="$t('annotation.training.colDataset')" width="150" show-overflow-tooltip>
  <template #default="s">
    <code>{{ s.row.dataset_id }}</code>
    <span v-if="s.row.dataset_name" class="em-muted"> · {{ s.row.dataset_name }}</span>
  </template>
</el-table-column>
<el-table-column prop="status" :label="$t('annotation.training.colStatus')" width="100" sortable="custom">
  <template #default="s">
    <span :class="'sig-badge ' + vm.trainStatusType(s.row.status) + '-sig'">
      {{ vm.trainStatusLabel(s.row.status) }}
    </span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.training.colProgress')" width="180">
  <template #default="s">
    <el-progress
      :percentage="vm.trainProgressPct(s.row)"
      :status="s.row.status === 'failed' ? 'exception' : (
        s.row.status === 'completed' ? 'success' : '')"
    />
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.training.colCreator')" width="120" show-overflow-tooltip>
  <template #default="s">
    {{ vm.formatTrainingCreator(s.row) }}
  </template>
</el-table-column>
<el-table-column prop="created_at" :label="$t('annotation.training.colCreated')" width="165" sortable="custom">
  <template #default="s">
    <code>{{ vm.formatDatetime(s.row.created_at) }}</code>
  </template>
</el-table-column>
<el-table-column prop="started_time" :label="$t('annotation.training.colStarted')" width="165" sortable="custom">
  <template #default="s">
    <code>{{ vm.formatDatetime(s.row.started_time) }}</code>
  </template>
</el-table-column>
<el-table-column prop="finished_time" :label="$t('annotation.training.colFinished')" width="165" sortable="custom">
  <template #default="s">
    <code>{{ vm.formatDatetime(s.row.finished_time) }}</code>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.training.colActions')" width="220" fixed="right">
  <template #default="s">
    <el-button size="small" text @click="vm.openTrainStatus(s.row.training_id)">
      {{ $t('annotation.training.viewDetail') }}
    </el-button>
    <el-button
      v-if="['pending_approval', 'pending', 'running'].includes(s.row.status)"
      size="small"
      text
      type="danger"
      :loading="vm.trainCancelLoading === s.row.training_id"
      @click="vm.onCancelTraining(s.row.training_id)"
    >
      {{ $t('annotation.training.cancel') }}
    </el-button>
    <el-button
      v-if="vm.isOperator && vm.trainingCanPublish(s.row)"
      size="small"
      text
      type="primary"
      class="success-btn"
      @click="vm.openModelDrawer(s.row.model_id || s.row.output_model_id)"
    >
      {{ $t('annotation.training.publish') }}
    </el-button>
    <el-button
      v-else-if="vm.isOperator && vm.trainingIsPublished(s.row)"
      size="small"
      text
      @click="vm.openModelDrawer(s.row.model_id || s.row.output_model_id)"
    >
      {{ $t('annotation.training.viewModel') }}
    </el-button>
  </template>
</el-table-column>
      </el-table>
      <el-pagination
v-if="vm.trainTotal > vm.trainPageSize"
class="dataset-pager"
background
layout="prev, pager, next, total"
:page-size="vm.trainPageSize"
:current-page="vm.trainPage"
:total="vm.trainTotal"
@current-change="vm.fetchTrainings"
      />
    </el-card>

</template>

<script>
export default {
  name: 'AnnotationTabTraining',
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
