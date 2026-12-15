
<template>

    <!-- Jump from the image library: short hint, no large description area -->
    <el-alert
      v-if="vm.fromImageJump"
      type="success"
      show-icon
      closable
      class="jump-hint"
      :title="$t('annotation.jump.title')"
      :description="vm.jumpHintText"
    />

    <el-collapse v-model="vm.hintsCollapseActive" class="hints-collapse">
      <el-collapse-item name="hints" :title="$t('annotation.hints.collapse')">
<el-alert
  type="info"
  show-icon
  :closable="false"
  class="workflow-intro"
  :title="$t('annotation.hints.workflowTitle')"
  :description="$t('annotation.hints.workflowDesc')"
/>

<el-alert
  v-if="vm.xalServerInfo"
  :type="vm.xalServerReady ? 'success' : 'warning'"
  show-icon
  :closable="false"
  class="workflow-intro"
  :title="vm.xalServerReady ? $t('annotation.hints.xalReady') : $t('annotation.hints.xalNotReady')"
>
  <p v-if="vm.xalServerReady" class="xal-server-line">
    {{ vm.xalModelsLine }}
  </p>
  <p v-else class="xal-server-line">
    {{ vm.xalServerInfo.message || $t('annotation.hints.xalOffline') }}
  </p>
</el-alert>
      </el-collapse-item>
    </el-collapse>

    <!-- 1. Create annotation task -->
    <el-card class="em-card">
      <div class="em-section-title">
{{ $t('annotation.create.title') }}
      </div>
      <el-form :model="vm.form" label-width="96px" class="create-task-form">
<div class="create-task-row">
  <el-form-item :label="$t('annotation.create.taskName')">
    <el-input v-model="vm.form.task_name" style="width: 200px" />
  </el-form-item>
  <el-form-item :label="$t('annotation.create.targetClass')">
    <el-select
      v-model="vm.form.target_codes_arr"
      multiple
      filterable
      allow-create
      default-first-option
      collapse-tags
      collapse-tags-tooltip
      :placeholder="$t('annotation.create.targetPlaceholder')"
      style="width: 260px"
    >
      <el-option
        v-for="o in vm.dictTargetOptions"
        :key="o.code"
        :label="o.label"
        :value="o.code"
      />
    </el-select>
  </el-form-item>
  <el-form-item :label="$t('annotation.create.annoType')">
    <el-select v-model="vm.form.annotation_type" style="width: 180px">
      <el-option v-for="o in vm.annoTypeOptions" :key="o.value" :label="o.label" :value="o.value" />
    </el-select>
  </el-form-item>
</div>

<el-form-item :label="$t('annotation.create.imageIds')" class="create-images-item">
  <div class="create-images-wrap">
    <el-input
      v-model="vm.form.image_ids_text"
      type="textarea"
      :rows="2"
      :placeholder="$t('annotation.create.imageIdsPlaceholder')"
      class="em-mono-input create-images-input"
    />
    <div class="create-images-actions">
      <el-button size="small" @click="vm.openImagePicker">
        {{ $t('annotation.create.pickFromLibrary') }}
      </el-button>
      <span class="em-muted">{{ $t('annotation.create.selectedSummary', { count: vm.selectedImageCount }) }}</span>
      <el-button link type="primary" @click="vm.goImageDbForPick">
        {{ $t('annotation.create.goImageDb') }}
      </el-button>
    </div>
    <p class="em-muted create-image-db-hint">{{ $t('annotation.create.goImageDbHint') }}</p>
  </div>
</el-form-item>

<el-alert
  v-if="vm.form.annotation_type !== 'classification'"
  type="info"
  show-icon
  :closable="false"
  class="create-ai-hint"
  :title="$t('annotation.create.aiEditorHint')"
/>

<el-form-item
  v-if="vm.form.annotation_type !== 'classification'"
  :label="$t('annotation.create.runPrelabelAfter')"
>
  <el-checkbox v-model="vm.form.run_prelabel_after_create">
    {{ $t('annotation.create.runPrelabelCheckbox') }}
  </el-checkbox>
</el-form-item>
<el-form-item
  v-if="vm.form.run_prelabel_after_create"
  :label="$t('annotation.create.prelabelModel')"
>
  <el-select
    v-model="vm.form.prelabel_model_id"
    clearable
    filterable
    :placeholder="$t('annotation.create.prelabelModelPlaceholder')"
    style="width: 320px"
  >
    <el-option
      v-for="m in vm.models"
      :key="m.model_id"
      :label="m.model_name + '@' + m.version"
      :value="m.model_id"
    />
  </el-select>
  <p class="create-prelabel-hint em-muted">{{ $t('annotation.create.prelabelModelHint') }}</p>
</el-form-item>

<el-form-item>
  <el-button type="primary" :loading="vm.createLoading" @click="vm.onCreate">
    <el-icon><Plus /></el-icon> {{ $t('annotation.create.submit') }}
  </el-button>
</el-form-item>
      </el-form>
    </el-card>

    <!-- 2. Task list (in_progress / history) -->
    <el-card class="em-card">
      <div class="task-list-head">
<div class="em-section-title">
  {{ vm.taskListTitle }}
  <span v-if="vm.fromImageJump && !vm.listAllTasks" class="task-list-filter-hint">
    · {{ $t('annotation.jump.filterHint') }}
  </span>
</div>
<div class="task-list-head-actions">
  <el-radio-group
    v-model="vm.taskListScope"
    size="small"
    @change="vm.onTaskScopeChange"
  >
    <el-radio-button value="active">
      {{ $t('annotation.taskList.scopeActive') }}
    </el-radio-button>
    <el-radio-button value="history">
      {{ $t('annotation.taskList.scopeHistory') }}
    </el-radio-button>
  </el-radio-group>
  <el-checkbox
    v-if="vm.fromImageJump"
    v-model="vm.listAllTasks"
    class="task-list-show-all"
    @change="vm.fetchTasks(1)"
  >
    {{ $t('annotation.jump.showAll') }}
  </el-checkbox>
</div>
      </div>
      <div class="table-toolbar task-list-toolbar">
<el-input
  v-model="vm.taskFilter.keyword"
  clearable
  size="small"
  :placeholder="$t('annotation.taskList.searchPlaceholder')"
  class="em-mono-input"
  style="width: 200px"
  @keyup.enter="vm.fetchTasks(1)"
  @clear="vm.fetchTasks(1)"
/>
<el-select
  v-model="vm.taskFilter.status"
  clearable
  size="small"
  :placeholder="$t('annotation.taskList.statusFilter')"
  style="width: 120px"
  @change="vm.fetchTasks(1)"
>
  <el-option
    v-for="s in vm.taskStatusFilterOptions"
    :key="s"
    :label="vm.taskStatusLabel(s)"
    :value="s"
  />
</el-select>
<el-button size="small" @click="vm.fetchTasks(1)">
  {{ $t('annotation.taskList.query') }}
</el-button>
<el-button size="small" @click="vm.fetchTasks()">
  <el-icon><Refresh /></el-icon> {{ $t('annotation.taskList.refresh') }}
</el-button>
      </div>
      <div v-if="vm.selectedTaskIds.length" class="batch-bar">
<span>{{ $t('annotation.taskList.selected', { count: vm.selectedTaskIds.length }) }}</span>
<el-button
  size="small"
  type="danger"
  plain
  :loading="vm.taskDeleteLoading"
  @click="vm.onBatchDeleteTasks"
>
  {{ $t('annotation.taskList.delete') }}
</el-button>
<el-button size="small" link @click="vm.clearTaskSelection">{{ $t('annotation.taskList.clearSelection') }}</el-button>
      </div>
      <el-table
ref="taskTableRef"
:data="vm.tasks"
stripe
size="small"
:default-sort="{ prop: vm.taskSort.prop, order: vm.taskSort.order }"
@selection-change="vm.onTaskSelectionChange"
@sort-change="vm.onTaskSortChange"
      >
<template #empty>
  <span v-if="vm.taskListScope === 'history'">
    {{ $t('annotation.taskList.emptyHistory') }}
  </span>
  <span v-else>{{ $t('annotation.taskList.emptyActive') }}</span>
</template>
<el-table-column type="selection" width="42" />
<el-table-column prop="task_id" :label="$t('annotation.taskList.colId')" width="180" sortable="custom">
  <template #default="scope">
    <code>{{ scope.row.task_id }}</code>
  </template>
</el-table-column>
<el-table-column prop="task_name" :label="$t('annotation.taskList.colName')" min-width="140" sortable="custom" show-overflow-tooltip />
<el-table-column prop="target_codes" :label="$t('annotation.taskList.colTarget')" width="160">
  <template #default="scope">
    <span class="hud-tag">{{ scope.row.target_codes }}</span>
  </template>
</el-table-column>
<el-table-column prop="annotation_type" :label="$t('annotation.taskList.colType')" width="110">
  <template #default="scope">
    {{ scope.row.annotation_type.toUpperCase() }}
  </template>
</el-table-column>
<el-table-column prop="image_count" :label="$t('annotation.taskList.colImages')" width="110" sortable="custom" align="right">
  <template #default="scope">
    {{ scope.row.image_count }} {{ $t('annotation.taskList.imagesUnit') }}
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.taskList.colProgress')" width="100">
  <template #default="scope">
    <span class="em-muted" style="font-size: 11px">
      {{ vm.taskProgressText(scope.row.task_id) }}
    </span>
  </template>
</el-table-column>
<el-table-column prop="status" :label="$t('annotation.taskList.colStatus')" width="120" sortable="custom">
  <template #default="scope">
    <span :class="'sig-badge ' + vm.taskStatusClass(scope.row.status)">
      {{ vm.taskStatusLabel(scope.row.status) }}
    </span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.taskList.colCreator')" width="140" show-overflow-tooltip>
  <template #default="scope">
    <span>{{ vm.formatTaskCreator(scope.row) }}</span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.taskList.colAnnotator')" width="140" show-overflow-tooltip>
  <template #default="scope">
    <span>{{ vm.formatTaskAnnotator(scope.row) }}</span>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.taskList.colObjectCount')" width="100" align="right">
  <template #default="scope">
    <span>{{ Number(scope.row.object_count || 0) }}</span>
  </template>
</el-table-column>
<el-table-column prop="created_at" :label="$t('annotation.taskList.colCreated')" width="170" sortable="custom" show-overflow-tooltip>
  <template #default="scope">
    <code>{{ vm.formatDatetime(scope.row.created_at) }}</code>
  </template>
</el-table-column>
<el-table-column :label="$t('annotation.taskList.colActions')" width="300" fixed="right">
  <template #default="scope">
    <el-button size="small" class="inline-btn" @click="vm.onEdit(scope.row.task_id)">
      {{ $t('annotation.taskList.webEdit') }}
    </el-button>
    <el-dropdown trigger="click" @command="(cmd) =>vm.onTaskMore(cmd, scope.row)">
      <el-button size="small">{{ $t('annotation.taskList.more') }}</el-button>
      <template #dropdown>
        <el-dropdown-menu>
          <el-dropdown-item command="import">{{ $t('annotation.taskList.importLabelme') }}</el-dropdown-item>
          <el-dropdown-item divided command="coco_import">{{ $t('annotation.taskList.importCoco') }}</el-dropdown-item>
          <el-dropdown-item command="coco_export">{{ $t('annotation.taskList.exportCoco') }}</el-dropdown-item>
          <el-dropdown-item divided command="conflict">{{ $t('annotation.taskList.conflict') }}</el-dropdown-item>
        </el-dropdown-menu>
      </template>
    </el-dropdown>
    <!-- Show "Generate summary" for every task whose annotation has started -->
    <el-button
      v-if="!['unassigned', 'pending_label'].includes(scope.row.status)"
      size="small"
      type="success"
      link
      @click="vm.goCreateStatistics(scope.row.task_id)"
    >
      {{ $t('annotation.taskList.createStatistics') }}
    </el-button>
    <el-button
      v-if="scope.row.status === 'done'"
      size="small"
      type="primary"
      link
      @click="vm.onFillDatasetFromTask(scope.row.task_id)"
    >
      {{ $t('annotation.taskList.createDataset') }}
    </el-button>
  </template>
</el-table-column>
      </el-table>
      <el-pagination
v-model:current-page="vm.taskPage"
v-model:page-size="vm.taskPageSize"
:total="vm.taskTotal"
:page-sizes="[10, 20, 50, 100]"
layout="total, sizes, prev, pager, next"
size="small"
class="task-pagination"
@size-change="vm.fetchTasks(1)"
@current-change="vm.fetchTasks"
      />
    </el-card>

</template>

<script>
export default {
  name: 'AnnotationTabTasks',
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
