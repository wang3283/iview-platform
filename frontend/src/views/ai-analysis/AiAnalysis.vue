<template>
  <div class="ai-analysis-container academic">
    <div class="page-head">
      <h1 class="page-title">{{ $t('aiAnalysis.title') }}</h1>
      <div class="page-actions">
        <el-button size="small" link type="primary" @click="batchDialog = true">{{ $t('aiAnalysis.batchAnalysis') }}</el-button>
      </div>
    </div>

    <el-tabs v-model="pageTab" class="em-page-tabs compact-tabs">
      <el-tab-pane :label="$t('aiAnalysis.tabs.create')" name="create">
        <el-card class="em-card compact-card" shadow="never" :body-style="{ padding: '12px 14px' }">
          <el-form :model="form" size="small" :label-width="compactFormLabelWidth" class="compact-form">
            <el-row :gutter="12">
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.project')">
                  <div class="project-field-row">
                    <el-select
                      v-model="form.project_id"
                      filterable
                      clearable
                      :placeholder="$t('aiAnalysis.form.selectProject')"
                      style="flex: 1"
                      @change="onFormProjectChange"
                    >
                      <el-option
                        v-for="p in projects"
                        :key="p.project_id"
                        :label="p.project_name"
                        :value="p.project_id"
                      />
                    </el-select>
                    <el-button size="small" link type="primary" @click="openProjectCreate">
                      {{ $t('aiAnalysis.form.newProject') }}
                    </el-button>
                  </div>
                  <p v-if="!projects.length" class="field-hint warn">
                    {{ $t('aiAnalysis.form.noProjectHint') }}
                  </p>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.taskName')">
                  <el-input v-model="form.task_name" :placeholder="$t('aiAnalysis.form.taskNamePlaceholder')" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.model')">
                  <el-select v-model="form.model_id" filterable :placeholder="$t('aiAnalysis.form.selectModel')" style="width: 100%">
                    <el-option v-for="m in publishedModels" :key="m.model_id"
                               :label="modelOptionLabel(m)" :value="m.model_id" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.imageIds')">
                  <div class="image-id-row">
                    <el-input v-model="form.image_ids_text" :placeholder="$t('aiAnalysis.form.imageIdsPlaceholder')"
                              class="em-mono-input" />
                    <el-button size="small" @click="imagePickerVisible = true">{{ $t('aiAnalysis.form.pickFromGallery') }}</el-button>
                    <el-button size="small" link type="primary" @click="groupDrawer = true">{{ $t('aiAnalysis.form.groups') }}</el-button>
                  </div>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.detectMode')">
                  <el-radio-group v-model="form.detect_mode">
                    <el-radio value="all">{{ $t('aiAnalysis.form.detectAll') }}</el-radio>
                    <el-radio value="single">{{ $t('aiAnalysis.form.detectSingle') }}</el-radio>
                  </el-radio-group>
                </el-form-item>
              </el-col>
              <el-col v-if="form.detect_mode === 'single'" :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.targetClass')">
                  <el-select v-model="form.target_code" filterable allow-create default-first-option
                             :placeholder="$t('aiAnalysis.form.targetCodePlaceholder')" style="width: 100%">
                    <el-option v-for="o in dictTargetOptions" :key="o.code" :label="o.label" :value="o.code" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col v-else :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.preferredTarget')">
                  <el-select v-model="form.preferred_target" clearable filterable allow-create
                             :placeholder="$t('aiAnalysis.form.optional')" style="width: 100%">
                    <el-option :label="$t('aiAnalysis.form.plantOrganelleAll')" value="plant_organelle" />
                    <el-option v-for="o in dictTargetOptions" :key="'p-' + o.code"
                               :label="o.label" :value="o.code" />
                  </el-select>
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item :label="$t('aiAnalysis.form.confidence')">
                  <el-input-number v-model="form.params.conf" :min="0" :max="1" :step="0.05"
                                   controls-position="right" style="width: 100%" />
                </el-form-item>
              </el-col>
              <el-col :xs="24" :sm="12" :md="8">
                <el-form-item label=" ">
                  <el-button type="primary" @click="onCreate">{{ $t('aiAnalysis.form.submitTask') }}</el-button>
                </el-form-item>
              </el-col>
            </el-row>
          </el-form>
        </el-card>

        <el-card v-if="currentTaskId" class="em-card compact-card progress-card" shadow="never"
                 :body-style="{ padding: '10px 14px' }">
          <div class="progress-compact">
            <span class="progress-id">{{ currentTaskId }}</span>
            <el-progress :percentage="progressPct" :stroke-width="8" style="flex: 1; min-width: 120px" />
            <span class="progress-meta">
              {{ progress.finished_count || 0 }}/{{ progress.image_count || 0 }}
              <template v-if="progress.failed_count"> · {{ $t('aiAnalysis.form.failedCount', { count: progress.failed_count }) }}</template>
            </span>
            <span class="status-text">{{ taskStatusText(progress.status) }}</span>
            <el-button size="small" type="primary" link @click="goTaskDetail">{{ $t('aiAnalysis.form.detail') }}</el-button>
          </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="$t('aiAnalysis.tabs.models')" name="models">
        <el-card class="em-card compact-card" shadow="never" :body-style="{ padding: '10px 12px' }">
      <div class="model-filter-row">
        <el-input
          v-model="modelFilter.keyword"
          size="small"
          clearable
          :placeholder="$t('aiAnalysis.modelFilter.keyword')"
          style="width: 200px"
          @keyup.enter="fetchModels"
        />
        <el-select v-model="modelFilter.published" size="small" clearable :placeholder="$t('aiAnalysis.modelFilter.status')" style="width: 120px">
          <el-option :label="$t('aiAnalysis.modelTable.published')" :value="true" />
          <el-option :label="$t('aiAnalysis.modelTable.draft')" :value="false" />
        </el-select>
        <el-select v-model="modelFilter.visibility" size="small" clearable :placeholder="$t('aiAnalysis.modelFilter.visibility')" style="width: 120px">
          <el-option :label="visibilityLabel('private')" value="private" />
          <el-option :label="visibilityLabel('group')" value="group" />
          <el-option :label="visibilityLabel('public')" value="public" />
        </el-select>
        <el-select v-model="modelFilter.model_type" size="small" clearable :placeholder="$t('aiAnalysis.modelFilter.type')" style="width: 140px">
          <el-option label="YOLO26 seg" value="yolo26_seg" />
          <el-option label="YOLO26 detect" value="yolo26_detect" />
          <el-option label="nnUNet v2 seg" value="nnunetv2_seg" />
          <el-option label="yolo_seg (legacy)" value="yolo_seg" />
        </el-select>
        <el-select v-model="modelFilter.sort" size="small" style="width: 140px" @change="fetchModels">
          <el-option :label="$t('aiAnalysis.modelFilter.sortNewest')" value="newest" />
          <el-option :label="$t('aiAnalysis.modelFilter.sortName')" value="name" />
          <el-option :label="$t('aiAnalysis.modelFilter.sortPrecision')" value="precision" />
          <el-option :label="$t('aiAnalysis.modelFilter.sortRecall')" value="recall" />
          <el-option :label="$t('aiAnalysis.modelFilter.sortDice')" value="dice" />
          <el-option :label="$t('aiAnalysis.modelFilter.sortIou')" value="iou" />
        </el-select>
        <el-button size="small" @click="fetchModels">{{ $t('common.actions.refresh') }}</el-button>
      </div>
      <p class="model-metrics-hint em-muted">{{ $t('aiAnalysis.modelTable.valMetricsHint') }}</p>
      <div v-if="selectedModelIds.length" class="batch-bar">
        <span>{{ $t('aiAnalysis.batchBar.modelsSelected', { count: selectedModelIds.length }) }}</span>
        <el-button size="small" type="danger" plain :loading="modelDeleteLoading" @click="onBatchDeleteModels">
          {{ $t('aiAnalysis.batchBar.delete') }}
        </el-button>
        <el-button size="small" link @click="clearModelSelection">{{ $t('aiAnalysis.batchBar.clearSelection') }}</el-button>
      </div>
      <el-table
        ref="modelTableRef"
        :data="models"
        stripe
        size="small"
        :default-sort="{ prop: 'created_at', order: 'descending' }"
        @selection-change="onModelSelectionChange"
        @sort-change="onModelSortChange"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column prop="model_id" :label="$t('aiAnalysis.modelTable.modelId')" width="180" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="model_name" :label="$t('aiAnalysis.modelTable.modelName')" min-width="140" sortable="custom">
          <template #default="scope">
            {{ localizedModelName(scope.row) }}
          </template>
        </el-table-column>
        <el-table-column prop="target_code" :label="$t('aiAnalysis.modelTable.target')" width="100">
          <template #default="scope">
            {{ targetLabel(scope.row.target_code) }}
          </template>
        </el-table-column>
        <el-table-column prop="model_type" :label="$t('aiAnalysis.modelTable.backbone')" width="110" show-overflow-tooltip sortable="custom" />
        <el-table-column prop="created_by" :label="$t('aiAnalysis.modelTable.createdBy')" width="120" show-overflow-tooltip />
        <el-table-column prop="description" :label="$t('aiAnalysis.modelTable.description')" min-width="160" show-overflow-tooltip>
          <template #default="scope">
            {{ localizedModelDescription(scope.row) }}
          </template>
        </el-table-column>
        <el-table-column prop="precision" :label="$t('aiAnalysis.modelTable.valPrecision')" width="100" sortable="custom">
          <template #default="scope">
            {{ formatMetric(scope.row.precision) }}
          </template>
        </el-table-column>
        <el-table-column prop="recall" :label="$t('aiAnalysis.modelTable.valRecall')" width="100" sortable="custom">
          <template #default="scope">
            {{ formatMetric(scope.row.recall) }}
          </template>
        </el-table-column>
        <el-table-column prop="dice" label="Dice" width="90" sortable="custom">
          <template #default="scope">
            {{ formatMetric(scope.row.dice) }}
          </template>
        </el-table-column>
        <el-table-column prop="iou" label="IoU" width="90" sortable="custom">
          <template #default="scope">
            {{ formatMetric(scope.row.iou) }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.modelTable.status')" width="72">
          <template #default="scope">
            <span class="status-text">{{ scope.row.published ? $t('aiAnalysis.modelTable.published') : $t('aiAnalysis.modelTable.draft') }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.modelTable.visibility')" width="88">
          <template #default="scope">
            {{ visibilityLabel(scope.row.visibility) }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.modelTable.group')" min-width="120" show-overflow-tooltip>
          <template #default="scope">
            {{ scope.row.research_group_name || '—' }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.modelTable.edit')" width="72" fixed="right">
          <template #default="scope">
            <el-button
              v-if="scope.row.can_edit"
              size="small"
              text
              type="primary"
              @click.stop="openModelEdit(scope.row)"
            >
              {{ $t('aiAnalysis.modelTable.edit') }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.modelTable.submittedAt')" width="170" prop="created_at" sortable="custom">
          <template #default="scope">
            {{ formatDatetime(scope.row.created_at) }}
          </template>
        </el-table-column>
      </el-table>
    </el-card>

      </el-tab-pane>

      <el-tab-pane :label="$t('aiAnalysis.tabs.tasks')" name="tasks">
        <el-card class="em-card compact-card" shadow="never" :body-style="{ padding: '10px 12px' }">
      <div class="model-filter-row">
        <el-input
          v-model="taskFilter.keyword"
          size="small"
          clearable
          :placeholder="$t('aiAnalysis.taskFilter.keyword')"
          style="width: 200px"
          @keyup.enter="onTaskFilterChange"
        />
        <el-select v-model="taskFilter.status" size="small" clearable :placeholder="$t('aiAnalysis.taskFilter.status')" style="width: 120px">
          <el-option :label="$t('aiAnalysis.taskStatus.pending')" value="pending" />
          <el-option :label="$t('aiAnalysis.taskStatus.running')" value="running" />
          <el-option :label="$t('aiAnalysis.taskStatus.completed')" value="completed" />
          <el-option :label="$t('aiAnalysis.taskStatus.failed')" value="failed" />
          <el-option :label="$t('aiAnalysis.taskStatus.cancelled')" value="cancelled" />
        </el-select>
        <el-select v-model="taskFilter.project_id" size="small" clearable filterable :placeholder="$t('aiAnalysis.taskFilter.project')" style="width: 160px">
          <el-option v-for="p in projects" :key="p.project_id" :label="p.project_name" :value="p.project_id" />
        </el-select>
        <el-select v-model="taskFilter.sortBy" size="small" style="width: 140px" @change="onTaskFilterChange">
          <el-option :label="$t('aiAnalysis.taskFilter.sortNewest')" value="created_at" />
          <el-option :label="$t('aiAnalysis.taskFilter.sortName')" value="task_name" />
          <el-option :label="$t('aiAnalysis.taskFilter.sortStatus')" value="status" />
          <el-option :label="$t('aiAnalysis.taskFilter.sortImages')" value="image_count" />
        </el-select>
        <el-checkbox v-model="taskActiveOnly" size="small" @change="onTaskFilterChange">
          {{ $t('aiAnalysis.taskFilter.activeOnly') }}
        </el-checkbox>
        <el-button size="small" @click="onTaskFilterChange">{{ $t('common.actions.refresh') }}</el-button>
      </div>
      <div v-if="selectedTaskIds.length" class="batch-bar">
        <span>{{ $t('aiAnalysis.batchBar.tasksSelected', { count: selectedTaskIds.length }) }}</span>
        <el-button size="small" type="danger" plain :loading="taskDeleteLoading" @click="onBatchDeleteTasks">
          {{ $t('aiAnalysis.batchBar.delete') }}
        </el-button>
        <el-button size="small" link @click="clearTaskSelection">{{ $t('aiAnalysis.batchBar.clearSelection') }}</el-button>
      </div>
      <el-table
        ref="taskTableRef"
        :data="tasks"
        stripe
        size="small"
        :default-sort="{ prop: taskSortProp, order: taskFilter.sortOrder }"
        @row-click="openTask"
        @selection-change="onTaskSelectionChange"
        @sort-change="onTaskSortChange"
      >
        <el-table-column type="selection" width="42" />
        <el-table-column :label="$t('aiAnalysis.taskTable.taskName')" prop="task_name" min-width="180" show-overflow-tooltip sortable="custom" />
        <el-table-column :label="$t('aiAnalysis.taskTable.project')" width="140" show-overflow-tooltip>
          <template #default="scope">
            {{ projectNameById(scope.row.project_id) || '—' }}
          </template>
        </el-table-column>
        <el-table-column prop="task_id" :label="$t('aiAnalysis.taskTable.taskId')" width="168" show-overflow-tooltip sortable="custom" />
        <el-table-column :label="$t('aiAnalysis.taskTable.target')" width="110">
          <template #default="scope">
            {{ targetLabel(scope.row.target_code) }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.taskTable.progress')" prop="image_count" width="120" sortable="custom">
          <template #default="scope">
            {{ scope.row.finished_count || 0 }} / {{ scope.row.image_count || 0 }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.taskTable.status')" prop="status" width="88" sortable="custom">
          <template #default="scope">
            <span class="status-text">{{ taskStatusText(scope.row.status) }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.taskTable.createdBy')" width="120" show-overflow-tooltip>
          <template #default="scope">
            {{ scope.row.creator_full_name || scope.row.creator_username || scope.row.created_by || '—' }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('aiAnalysis.taskTable.createdAt')" width="170" prop="created_at" sortable="custom">
          <template #default="scope">
            {{ formatDatetime(scope.row.created_at) }}
          </template>
        </el-table-column>
      </el-table>
      <div class="table-pagination">
        <el-pagination
          v-model:current-page="taskPage.page"
          v-model:page-size="taskPage.pageSize"
          :total="taskPage.total"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          size="small"
          background
          @size-change="fetchTasks"
          @current-change="fetchTasks"
        />
      </div>
    </el-card>

      </el-tab-pane>
    </el-tabs>

    <!-- Batch analysis dialog -->
    <el-dialog v-model="batchDialog" :title="$t('aiAnalysis.batch.title')" width="600px">
      <el-form :model="batch" label-width="100px">
        <el-form-item :label="$t('aiAnalysis.batch.taskNaming')">
          <el-input v-model="batch.task_name" :placeholder="$t('aiAnalysis.form.taskNamePlaceholder')" />
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.loadModel')">
          <el-select v-model="batch.model_id" filterable style="width: 100%">
            <el-option v-for="m in publishedModels" :key="m.model_id"
                       :label="modelOptionLabel(m)" :value="m.model_id" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.form.detectMode')">
          <el-radio-group v-model="batch.detect_mode">
            <el-radio value="all">{{ $t('aiAnalysis.batch.detectAll') }}</el-radio>
            <el-radio value="single">{{ $t('aiAnalysis.batch.detectSingle') }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="batch.detect_mode === 'single'" :label="$t('aiAnalysis.batch.detectClass')">
          <el-select v-model="batch.target_code" filterable allow-create default-first-option style="width: 100%">
            <el-option v-for="o in dictTargetOptions" :key="o.code" :label="o.label" :value="o.code" />
          </el-select>
        </el-form-item>
        <el-form-item v-else :label="$t('aiAnalysis.batch.preferred')">
          <el-select v-model="batch.preferred_target" clearable filterable allow-create style="width: 100%">
            <el-option :label="$t('aiAnalysis.form.plantOrganelleAll')" value="plant_organelle" />
            <el-option v-for="o in dictTargetOptions" :key="'b-' + o.code" :label="o.label" :value="o.code" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.project')">
          <el-select v-model="batch.project_id" clearable filterable style="width: 100%"
                     @change="onBatchProjectChange">
            <el-option v-for="p in projects" :key="p.project_id"
                       :label="p.project_name" :value="p.project_id" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.microscopeSample')">
          <div style="display: flex; gap: 12px; width: 100%">
            <el-select v-model="batch.microscope_code" clearable :placeholder="$t('aiAnalysis.batch.microscopePlaceholder')" style="flex: 1">
              <el-option v-for="o in dictMicroscope" :key="o.code"
                         :label="microscopeDictLabel(o)" :value="o.code" />
            </el-select>
            <el-select v-model="batch.sample_type_code" clearable :placeholder="$t('aiAnalysis.batch.samplePlaceholder')" style="flex: 1">
              <el-option v-for="o in dictSampleType" :key="o.code"
                         :label="dictItemLabel(o)" :value="o.code" />
            </el-select>
          </div>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.filterTags')">
          <el-input v-model="batch.tags" :placeholder="$t('aiAnalysis.batch.tagsPlaceholder')" />
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.sampleStatus')">
          <el-select v-model="batch.status_in" multiple clearable
                     :placeholder="$t('aiAnalysis.batch.statusPlaceholder')" style="width: 100%">
            <el-option v-for="s in statusList" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.qualityFilter')">
          <el-checkbox v-model="batch.calibrated_only">
            {{ $t('aiAnalysis.batch.calibratedOnly') }}
          </el-checkbox>
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.batch.extraIds')">
          <el-input v-model="batch.extra_ids_text" :placeholder="$t('aiAnalysis.batch.extraIdsPlaceholder')" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="batchDialog = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" :loading="batchLoading" @click="onBatchCreate">{{ $t('aiAnalysis.batch.createTask') }}</el-button>
      </template>
    </el-dialog>

    <ImageMultiPicker :visible="imagePickerVisible" :title="$t('aiAnalysis.picker.title')"
                      :initial-ids="parsedImageIds"
                      @update:visible="imagePickerVisible = $event"
                      @confirm="onImagePickerConfirm" />

    <el-drawer v-model="groupDrawer" :title="$t('aiAnalysis.groupDrawer.title')" size="520px" destroy-on-close>
      <p class="drawer-hint">
        {{ $t('aiAnalysis.groupDrawer.hint') }}
        <template v-if="taskGroupSetId">{{ $t('aiAnalysis.groupDrawer.currentSet') }} <code class="em-mono">{{ taskGroupSetId }}</code></template>
        <template v-if="currentTaskId"> · {{ $t('aiAnalysis.groupDrawer.currentTask') }} <code class="em-mono">{{ currentTaskId }}</code></template>
      </p>
      <ExperimentGroupEditor ref="taskGroupEditor"
                             v-model:groups="taskGroups"
                             v-model:set-name="taskGroupSetName"
                             v-model:set-id="taskGroupSetId"
                             :project-id="form.project_id || ''"
                             pick-only
                             :default-group-count="2"
                             @saved="onTaskGroupSetSaved"
                             @deleted="onTaskGroupSetDeleted" />
      <div class="drawer-foot">
        <el-button size="small" @click="groupManageDialog = true">{{ $t('aiAnalysis.groupDrawer.manageAll') }}</el-button>
        <el-button v-if="currentTaskId" type="primary" plain
                   :loading="groupSaving" @click="saveGroupsToCurrentTask">
          {{ $t('aiAnalysis.groupDrawer.saveToTask') }}
        </el-button>
        <el-button type="primary" @click="applyAllGroupsToTask">{{ $t('aiAnalysis.groupDrawer.fillAll') }}</el-button>
        <el-dropdown trigger="click" @command="applyOneGroupToTask">
          <el-button>{{ $t('aiAnalysis.groupDrawer.fillOne') }}</el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-for="g in taskGroups" :key="g.group_name"
                                :command="g.group_name">
                {{ g.group_name }} ({{ (g.image_ids || []).length }})
              </el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </el-drawer>

    <el-dialog v-model="projectCreateDialog" :title="$t('aiAnalysis.projectCreate.title')" width="420px" destroy-on-close>
      <el-form :model="projectCreateForm" label-width="72px" size="small">
        <el-form-item :label="$t('aiAnalysis.projectCreate.name')" required>
          <el-input v-model="projectCreateForm.project_name" :placeholder="$t('aiAnalysis.projectCreate.namePlaceholder')" />
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.projectCreate.pi')">
          <el-input v-model="projectCreateForm.principal_investigator" />
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.projectCreate.lab')">
          <el-input v-model="projectCreateForm.lab_name" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="projectCreateDialog = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" :loading="projectCreateLoading" @click="onCreateProject">
          {{ $t('aiAnalysis.projectCreate.create') }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="groupManageDialog" :title="$t('aiAnalysis.groupManage.title')" width="760px" destroy-on-close>
      <GroupSetManager @load="onLoadGroupSetFromManager"
                       @deleted="onGroupSetsBatchDeleted" />
    </el-dialog>

    <el-dialog v-model="modelEditDialog" :title="$t('aiAnalysis.modelEdit.title')" width="480px" destroy-on-close>
      <el-form v-if="modelEditForm" :model="modelEditForm" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '160px' : '96px'" size="small">
        <el-form-item :label="$t('aiAnalysis.modelEdit.description')">
          <el-input v-model="modelEditForm.description" type="textarea" :rows="3" />
        </el-form-item>
        <el-form-item :label="$t('aiAnalysis.modelEdit.visibility')">
          <el-select v-model="modelEditForm.visibility" style="width: 100%">
            <el-option :label="visibilityLabel('private')" value="private" />
            <el-option :label="visibilityLabel('group')" value="group" />
            <el-option :label="visibilityLabel('public')" value="public" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="isPlatformOperator" :label="$t('aiAnalysis.modelEdit.published')">
          <el-switch v-model="modelEditForm.published" />
          <p class="em-muted form-hint">{{ $t('aiAnalysis.modelEdit.publishedHint') }}</p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="modelEditDialog = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" :loading="modelEditLoading" @click="saveModelEdit">
          {{ $t('aiAnalysis.modelEdit.save') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import { formatMetric } from '../../utils/format.js'
import { sanitizeTargetCode } from '../../utils/targetCode.js'
import { classLabel } from '../../utils/classLabel.js'
import { aiTaskStatusLabel } from '../../utils/taskStatusI18n.js'
import ImageMultiPicker from '../../components/group/ImageMultiPicker.vue'
import ExperimentGroupEditor from '../../components/group/ExperimentGroupEditor.vue'
import GroupSetManager from '../../components/group/GroupSetManager.vue'
import { IMAGE_STATUS_LIST } from '../../utils/imageStatus.js'
import { getCurrentUser } from '../../utils/auth.js'
import { dictLabel, dictLabelWithCode } from '../../utils/dictLabel.js'
import { formatMicroscopeDictOption } from '../../utils/microscopeLabel.js'

const GENERIC_TASK_NAMES = new Set([
  '', 'AI analysis', 'AI Analysis', 'Batch AI analysis', 'Batch AI Analysis', 'Detection task', 'Batch detection task',
  'AI task', 'Batch AI task'
])

export default {
  name: 'AiAnalysis',
  components: { ImageMultiPicker, ExperimentGroupEditor, GroupSetManager },
  data () {
    return {
      pageTab: 'create',
      isPlatformOperator: false,
      models: [],
      dictTarget: [],
      dictMicroscope: [],
      dictSampleType: [],
      projects: [],
      statusList: IMAGE_STATUS_LIST,
      form: {
        task_name: '',
        project_id: null,
        model_id: null,
        detect_mode: 'all',
        target_code: null,
        preferred_target: null,
        image_ids_text: '',
        params: { conf: 0.25 }
      },
      currentTaskId: null,
      progress: {},
      tasks: [],
      selectedTaskIds: [],
      selectedModelIds: [],
      modelFilter: {
        keyword: '',
        published: null,
        visibility: null,
        model_type: null,
        sort: 'newest',
        sortOrder: 'descending'
      },
      modelEditDialog: false,
      modelEditLoading: false,
      modelEditForm: null,
      taskDeleteLoading: false,
      modelDeleteLoading: false,
      modelSortProp: 'created_at',
      pollTimer: null,
      taskStatusFilter: '',
      taskActiveOnly: false,
      taskFilter: {
        keyword: '',
        status: '',
        project_id: null,
        sortBy: 'created_at',
        sortOrder: 'descending'
      },
      taskSortProp: 'created_at',
      taskPage: {
        page: 1,
        pageSize: 20,
        total: 0
      },
      // Batch
      batchDialog: false,
      batchLoading: false,
      batch: {
        task_name: '',
        model_id: null,
        detect_mode: 'all',
        target_code: null,
        preferred_target: null,
        project_id: null,
        microscope_code: null,
        sample_type_code: null,
        tags: '',
        status_in: [],
        quality_status: null,
        calibrated_only: true,
        extra_ids_text: ''
      },
      imagePickerVisible: false,
      groupDrawer: false,
      groupManageDialog: false,
      taskGroups: [],
      taskGroupSetName: '',
      taskGroupSetId: '',
      groupSaving: false,
      projectCreateDialog: false,
      projectCreateLoading: false,
      projectCreateForm: {
        project_name: '',
        principal_investigator: '',
        lab_name: ''
      }
    }
  },
  computed: {
    /**
     * Create-task form label width: English "Detection mode / Preferred class" needs more width to avoid wrapping
     */
    compactFormLabelWidth () {
      const en = String((this.$i18n && this.$i18n.locale) || '').toLowerCase().startsWith('en')
      return en ? '128px' : '72px'
    },
    parsedImageIds () {
      return this.form.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
    },
    dictTargetOptions () {
      const locale = this.$i18n && this.$i18n.locale
      return (this.dictTarget || []).map((o) => ({
        code: o.code,
        label: dictLabelWithCode(o, locale, { withCode: true })
      }))
    },
    publishedModels () {
      return (this.models || []).filter((m) => m.published)
    },
    progressPct () {
      const p = this.progress || {}
      if (!p.image_count) return 0
      return Math.floor(100 * (p.finished_count || 0) / p.image_count)
    },
  },
  watch: {
    '$i18n.locale' () {
      if (!this.form.task_name || this.isAutoTaskName(this.form.task_name)
        || GENERIC_TASK_NAMES.has(this.form.task_name)) {
        this.form.task_name = this.defaultTaskName(this.form.project_id, 'single')
      }
      if (!this.batch.task_name || this.isAutoTaskName(this.batch.task_name)
        || GENERIC_TASK_NAMES.has(this.batch.task_name)) {
        this.batch.task_name = this.defaultTaskName(this.batch.project_id, 'batch')
      }
    },
    groupDrawer (val) {
      if (val) {
        this.$nextTick(() => this.refreshTaskGroupEditorSets())
      }
    },
    '$route.query.group_set_id' (val) {
      if (val) {
        this.applyGroupSetFromRoute()
      }
    }
  },
  mounted () {
    const u = getCurrentUser()
    this.isPlatformOperator = u && ['admin', 'engineer', 'tech'].includes(u.role)
    this.fetchModels()
    this.fetchTasks()
    this.$api.system.listTargetType().then((r) => { this.dictTarget = r.data || [] })
    this.$api.system.listMicroscope().then((r) => { this.dictMicroscope = r.data || [] })
    this.$api.system.listSampleType().then((r) => { this.dictSampleType = r.data || [] })
    this.fetchProjects().then(() => this.applyGroupSetFromRoute())
    if (this.$route.query.image_id && !this.$route.query.group_set_id) {
      this.form.image_ids_text = String(this.$route.query.image_id)
    }
    if (this.$route.query.task_status) {
      this.taskStatusFilter = String(this.$route.query.task_status)
    }
    if (this.$route.query.task_filter === 'active' || this.$route.query.task_active === '1') {
      this.taskActiveOnly = true
    }
  },
  beforeUnmount () {
    if (this.pollTimer) clearInterval(this.pollTimer)
  },
  methods: {
    formatMetric,
    /**
     * Locale-aware display name of a dictionary item.
     */
    dictItemLabel (item) {
      return dictLabel(item, this.$i18n && this.$i18n.locale)
    },
    /**
     * Display name of a microscope dictionary item (including preset aliases).
     */
    microscopeDictLabel (opt) {
      return formatMicroscopeDictOption(opt, this.$i18n && this.$i18n.locale)
    },
    localizedModelName (m) {
      if (!m) return ''
      const mid = String(m.model_id || '')
      const keyById = `aiAnalysis.modelNames.${mid}`
      const t1 = this.$t(keyById)
      if (t1 && t1 !== keyById) return t1
      const base = mid.includes('__') ? mid.split('__')[0] : mid
      const keyByBase = `aiAnalysis.modelNames.${base}`
      const t2 = this.$t(keyByBase)
      if (t2 && t2 !== keyByBase) return t2
      return m.model_name || mid
    },
    localizedModelDescription (m) {
      if (!m) return ''
      const mid = String(m.model_id || '')
      const keyById = `aiAnalysis.modelDescriptions.${mid}`
      const t1 = this.$t(keyById)
      if (t1 && t1 !== keyById) return t1
      const base = mid.includes('__') ? mid.split('__')[0] : mid
      const keyByBase = `aiAnalysis.modelDescriptions.${base}`
      const t2 = this.$t(keyByBase)
      if (t2 && t2 !== keyByBase) return t2
      return m.description || ''
    },
    modelOptionLabel (m) {
      if (!m) return ''
      const arch = (m.model_type || '').startsWith('nnunetv2')
        ? 'nnUNet v2'
        : ((m.model_type || '').startsWith('yolo') ? 'YOLO26' : (m.model_type || ''))
      const verRaw = String(m.version || '').trim()
      const ver = verRaw.replace(/^v/i, '')
      const name = this.localizedModelName(m)
      return ver ? `${name} v${ver} · ${arch}` : `${name} · ${arch}`
    },
    formatDatetime (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    visibilityLabel (v) {
      const key = (v || 'group').toLowerCase()
      const path = `system.visibility.${key}`
      const text = this.$t(path)
      return text !== path ? text : key
    },
    openModelEdit (row) {
      if (!row || !row.can_edit) return
      this.modelEditForm = {
        model_id: row.model_id,
        description: row.description || '',
        visibility: row.visibility || 'group',
        published: !!row.published
      }
      this.modelEditDialog = true
    },
    saveModelEdit () {
      if (!this.modelEditForm || !this.modelEditForm.model_id) return
      const payload = {
        description: this.modelEditForm.description,
        visibility: this.modelEditForm.visibility
      }
      if (this.isPlatformOperator) {
        payload.published = this.modelEditForm.published
      }
      this.modelEditLoading = true
      return this.$api.analysis.updateModel(this.modelEditForm.model_id, payload)
        .then(() => {
          this.$message.success(this.$t('aiAnalysis.messages.modelUpdated'))
          this.modelEditDialog = false
          return this.fetchModels()
        })
        .catch(() => {})
        .finally(() => { this.modelEditLoading = false })
    },
    targetLabel: classLabel,
    projectNameById (projectId) {
      if (!projectId) return ''
      const p = (this.projects || []).find((x) => x.project_id === projectId)
      return (p && p.project_name) || ''
    },
    /**
     * Default task name (follows the UI language)
     * @param {string} projectId project ID
     * @param {string} kind single | batch
     */
    defaultTaskName (projectId, kind) {
      const batch = kind === 'batch'
      const name = this.projectNameById(projectId)
      if (name) {
        return `${name}${this.$t(batch ? 'aiAnalysis.defaults.batchSuffix' : 'aiAnalysis.defaults.taskSuffix')}`
      }
      return this.$t(batch ? 'aiAnalysis.defaults.batchTaskName' : 'aiAnalysis.defaults.taskName')
    },
    resolveTaskName (rawName, projectId, kind) {
      const n = (rawName || '').trim()
      if (!n || GENERIC_TASK_NAMES.has(n) || this.isAutoTaskName(n)) {
        return this.defaultTaskName(projectId, kind)
      }
      return n
    },
    /** Whether this is an auto-generated "project name + suffix" default name (can be regenerated after a language switch) */
    isAutoTaskName (n) {
      return [' · Detection task', ' · Batch detection', ' · AI task', ' · Batch AI task']
        .some((suf) => String(n || '').endsWith(suf))
    },
    taskDisplayName (row) {
      if (!row) return '-'
      const n = (row.task_name || '').trim()
      if (n && !GENERIC_TASK_NAMES.has(n)) return n
      const pn = this.projectNameById(row.project_id)
      return pn || n || row.task_id || '-'
    },
    applyDefaultProjects () {
      if (!this.projects.length) return
      const first = this.projects[0].project_id
      if (!this.form.project_id) {
        this.form.project_id = first
      }
      if (!this.form.task_name) {
        this.form.task_name = this.defaultTaskName(this.form.project_id, 'single')
      }
      if (!this.batch.project_id) {
        this.batch.project_id = first
      }
      if (!this.batch.task_name) {
        this.batch.task_name = this.defaultTaskName(this.batch.project_id, 'batch')
      }
    },
    onFormProjectChange (projectId) {
      this.form.task_name = this.defaultTaskName(projectId, 'single')
      this.refreshTaskGroupEditorSets()
    },
    onBatchProjectChange (projectId) {
      this.batch.task_name = this.defaultTaskName(projectId, 'batch')
    },
    refreshTaskGroupEditorSets () {
      const editor = this.$refs.taskGroupEditor
      if (editor && editor.fetchSavedSets) {
        editor.fetchSavedSets()
      }
    },
    applyGroupSetFromRoute () {
      const q = this.$route.query || {}
      const setId = q.group_set_id ? String(q.group_set_id).trim() : ''
      const imageIds = q.image_ids ? String(q.image_ids).trim() : ''
      if (imageIds) {
        this.form.image_ids_text = imageIds
      }
      if (q.project_id) {
        this.form.project_id = String(q.project_id)
      }
      const openDrawer = q.open_groups === '1'
      if (!setId) {
        if (openDrawer) this.groupDrawer = true
        return Promise.resolve()
      }
      return this.loadGroupSetById(setId).then(() => {
        if (openDrawer) {
          this.groupDrawer = true
        }
        this.$message.success(this.$t('aiAnalysis.messages.groupSetLoaded', { name: this.taskGroupSetName || setId }))
      })
    },
    loadGroupSetById (setId) {
      const sid = (setId || '').trim()
      if (!sid) return Promise.resolve()
      return this.$api.image.getGroupSet(sid).then((r) => {
        const data = (r && r.data) || {}
        this.taskGroupSetId = data.set_id || sid
        this.taskGroupSetName = data.set_name || ''
        this.taskGroups = (data.groups || []).map((g) => ({
          group_name: g.group_name,
          image_ids: g.image_ids || [],
          images: (g.images || []).map((i) => ({
            image_id: i.image_id,
            image_name: i.image_name || i.image_id
          }))
        }))
        const idSet = new Set()
        this.taskGroups.forEach((g) => {
          ;(g.image_ids || []).forEach((id) => idSet.add(id))
          ;(g.images || []).forEach((i) => {
            if (i && i.image_id) idSet.add(i.image_id)
          })
        })
        const allIds = Array.from(idSet)
        if (allIds.length) {
          this.form.image_ids_text = allIds.join(', ')
        }
        if (data.project_id) {
          this.form.project_id = data.project_id
        }
      }).catch(() => {
        this.$message.warning(this.$t('aiAnalysis.messages.groupSetLoadFailed'))
      })
    },
    openProjectCreate () {
      this.projectCreateForm = {
        project_name: '',
        principal_investigator: '',
        lab_name: ''
      }
      this.projectCreateDialog = true
    },
    onCreateProject () {
      const name = (this.projectCreateForm.project_name || '').trim()
      if (!name) {
        this.$message.warning(this.$t('aiAnalysis.messages.projectNameRequired'))
        return
      }
      this.projectCreateLoading = true
      this.$api.system.createProject({
        project_name: name,
        principal_investigator: this.projectCreateForm.principal_investigator || null,
        lab_name: this.projectCreateForm.lab_name || null
      }).then((r) => {
        const pid = (r && r.data && r.data.project_id) || null
        this.$message.success(this.$t('aiAnalysis.messages.projectCreated'))
        this.projectCreateDialog = false
        return this.fetchProjects().then(() => pid)
      }).then((pid) => {
        if (pid) {
          this.form.project_id = pid
          this.batch.project_id = pid
          this.onFormProjectChange(pid)
        }
      }).finally(() => { this.projectCreateLoading = false })
    },
    fetchProjects () {
      return this.$api.system.listProject({ page_size: 200 }).then((r) => {
        this.projects = (r && r.data && r.data.items) || []
        this.applyDefaultProjects()
      })
    },
    fetchModels () {
      const params = {}
      if (this.modelFilter.keyword) params.keyword = this.modelFilter.keyword
      if (this.modelFilter.published != null) params.published = this.modelFilter.published
      if (this.modelFilter.visibility) params.visibility = this.modelFilter.visibility
      if (this.modelFilter.model_type) params.model_type = this.modelFilter.model_type
      if (this.modelFilter.sort) params.sort = this.modelFilter.sort
      this.$api.analysis.listModels(params)
        .then((r) => {
          let rows = (r && r.data) || []
          rows = this.sortModelRows(rows)
          this.models = rows
        })
    },
    sortModelRows (rows) {
      const list = [...(rows || [])]
      const prop = this.modelSortProp || 'created_at'
      const order = this.modelFilter.sortOrder || 'descending'
      const dir = order === 'ascending' ? 1 : -1
      const metricProps = ['precision', 'recall', 'dice', 'iou']
      list.sort((a, b) => {
        let va = a[prop]
        let vb = b[prop]
        if (metricProps.includes(prop)) {
          va = va == null ? -1 : Number(va)
          vb = vb == null ? -1 : Number(vb)
          return (va - vb) * dir
        }
        if (prop === 'created_at') {
          va = va ? String(va) : ''
          vb = vb ? String(vb) : ''
          return va.localeCompare(vb) * dir
        }
        va = va == null ? '' : String(va)
        vb = vb == null ? '' : String(vb)
        return va.localeCompare(vb, undefined, { numeric: true }) * dir
      })
      return list
    },
    onModelSortChange ({ prop, order }) {
      const sortMap = {
        model_name: 'name',
        precision: 'precision',
        recall: 'recall',
        dice: 'dice',
        iou: 'iou',
        created_at: 'newest',
        model_id: 'newest',
        model_type: 'name'
      }
      this.modelSortProp = prop || 'created_at'
      this.modelFilter.sortOrder = order || 'descending'
      if (!order) {
        this.modelFilter.sort = 'newest'
        this.modelSortProp = 'created_at'
      } else if (sortMap[prop]) {
        this.modelFilter.sort = sortMap[prop]
      }
      this.fetchModels()
    },
    fetchTasks () {
      const params = {
        page: this.taskPage.page,
        page_size: this.taskPage.pageSize,
        sort_by: this.taskFilter.sortBy || 'created_at',
        sort_order: this.taskFilter.sortOrder === 'ascending' ? 'asc' : 'desc'
      }
      const statusVal = this.taskFilter.status || this.taskStatusFilter
      if (statusVal) {
        params.status = statusVal
      }
      if (this.taskFilter.project_id) {
        params.project_id = this.taskFilter.project_id
      }
      if ((this.taskFilter.keyword || '').trim()) {
        params.keyword = this.taskFilter.keyword.trim()
      }
      this.$api.analysis.listTasks(params)
        .then((r) => {
          const data = (r && r.data) || {}
          let rows = data.items || []
          if (this.taskActiveOnly) {
            rows = rows.filter((t) => ['pending', 'running'].includes(t.status))
          }
          this.tasks = rows
          this.taskPage.total = data.total || 0
        })
    },
    onTaskFilterChange () {
      this.taskPage.page = 1
      this.fetchTasks()
    },
    onTaskSortChange ({ prop, order }) {
      const sortMap = {
        task_name: 'task_name',
        task_id: 'created_at',
        image_count: 'image_count',
        status: 'status',
        created_at: 'created_at'
      }
      this.taskSortProp = prop || 'created_at'
      this.taskFilter.sortOrder = order || 'descending'
      if (!order) {
        this.taskFilter.sortBy = 'created_at'
        this.taskSortProp = 'created_at'
      } else if (sortMap[prop]) {
        this.taskFilter.sortBy = sortMap[prop]
      }
      this.onTaskFilterChange()
    },
    onTaskSelectionChange (rows) {
      this.selectedTaskIds = (rows || []).map((r) => r.task_id).filter(Boolean)
    },
    onModelSelectionChange (rows) {
      this.selectedModelIds = (rows || []).map((r) => r.model_id).filter(Boolean)
    },
    clearTaskSelection () {
      this.selectedTaskIds = []
      const ref = this.$refs.taskTableRef
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    clearModelSelection () {
      this.selectedModelIds = []
      const ref = this.$refs.modelTableRef
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    onBatchDeleteTasks () {
      if (!this.selectedTaskIds.length) return
      this.$confirm(
        this.$t('aiAnalysis.confirm.deleteTasks', { count: this.selectedTaskIds.length }),
        this.$t('aiAnalysis.confirm.deleteTasksTitle'),
        { type: 'warning' }
      ).then(() => {
        this.taskDeleteLoading = true
        return this.$api.analysis.batchDeleteTasks({ task_ids: this.selectedTaskIds })
      }).then((r) => {
        const d = (r && r.data) || {}
        const n = d.affected || 0
        const skipped = d.skipped || []
        if (skipped.length) {
          this.$message.warning(this.$t('aiAnalysis.messages.tasksDeletedPartial', { n, skipped: skipped.length }))
        } else {
          this.$message.success(this.$t('aiAnalysis.messages.tasksDeleted', { n }))
        }
        if (this.currentTaskId && this.selectedTaskIds.indexOf(this.currentTaskId) >= 0) {
          this.currentTaskId = null
          this.progress = {}
        }
        this.clearTaskSelection()
        this.fetchTasks()
      }).catch(() => {}).finally(() => { this.taskDeleteLoading = false })
    },
    onBatchDeleteModels () {
      if (!this.selectedModelIds.length) return
      this.$confirm(
        this.$t('aiAnalysis.confirm.deleteModels', { count: this.selectedModelIds.length }),
        this.$t('aiAnalysis.confirm.deleteModelsTitle'),
        { type: 'warning' }
      ).then(() => {
        this.modelDeleteLoading = true
        return this.$api.analysis.batchDeleteModels({ model_ids: this.selectedModelIds })
      }).then((r) => {
        const n = (r && r.data && r.data.affected) || 0
        this.$message.success(this.$t('aiAnalysis.messages.modelsDeleted', { n }))
        this.clearModelSelection()
        this.fetchModels()
      }).catch(() => {}).finally(() => { this.modelDeleteLoading = false })
    },
    openTask (row) {
      if (!row || !row.task_id) return
      this.$router.push(`/ai-analysis/${row.task_id}`)
    },
    taskStatusClass (status) {
      if (status === 'completed') return 'success-sig'
      if (status === 'running') return 'warning-sig'
      if (status === 'failed') return 'danger-sig'
      return 'regular-sig'
    },
    taskStatusText (status) {
      return aiTaskStatusLabel(this.$t.bind(this), status)
    },
    normalizeTargetCode (raw) {
      return sanitizeTargetCode(raw)
    },
    buildAiTaskPayload (base) {
      const detectMode = base.detect_mode || 'all'
      const params = { ...(base.params || {}), detect_mode: detectMode }
      let targetCode = null
      if (detectMode === 'single') {
        targetCode = this.normalizeTargetCode(base.target_code)
        if (!targetCode) {
          return null
        }
      } else {
        const hint = this.normalizeTargetCode(base.preferred_target)
        if (hint) params.preferred_target = hint
        targetCode = '__all__'
      }
      return {
        task_name: base.task_name,
        model_id: base.model_id,
        target_code: targetCode,
        params
      }
    },
    onCreate () {
      const ids = this.form.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) {
        this.$message.warning(this.$t('aiAnalysis.messages.imageIdsRequired'))
        return
      }
      if (!this.form.model_id) {
        this.$message.warning(this.$t('aiAnalysis.messages.modelRequired'))
        return
      }
      const core = this.buildAiTaskPayload(this.form)
      if (!core) {
        this.$message.warning(this.$t('aiAnalysis.messages.singleTargetRequired'))
        return
      }
      const taskName = this.resolveTaskName(this.form.task_name, this.form.project_id, 'single')
      const groupPayload = this.buildTaskGroupsPayload(taskName)
      this.$api.analysis.createTask({
        ...core,
        task_name: taskName,
        project_id: this.form.project_id || null,
        image_ids: ids,
        groups: groupPayload.groups,
        group_set_name: groupPayload.set_name,
        group_set_id: groupPayload.set_id
      }).then((resp) => {
        const tid = (resp && resp.data && resp.data.task_id) || null
        this.currentTaskId = tid
        // The back end saves groups when the create call already carries them; avoids a duplicate PUT causing a concurrent 502
        if (groupPayload.groups) {
          return Promise.resolve()
        }
        return this.persistTaskGroupsAfterCreate(tid, taskName)
      }).then(() => {
        this.$message.success(groupPayload.groups
          ? this.$t('aiAnalysis.messages.taskWithGroupsSubmitted')
          : this.$t('aiAnalysis.messages.taskSubmitted'))
        this.startPolling()
        this.fetchTasks()
      }).catch(() => {})
    },
    buildTaskGroupsPayload (taskName) {
      const hasMembers = (this.taskGroups || []).some((g) =>
        ((g.image_ids || []).length) || ((g.images || []).length)
      )
      if (!hasMembers) {
        return { groups: null, set_name: null, set_id: null }
      }
      const groups = (this.taskGroups || []).map((g) => ({
        group_name: g.group_name,
        image_ids: (g.image_ids && g.image_ids.length)
          ? g.image_ids
          : (g.images || []).map((i) => i.image_id)
      }))
      const sid = (this.taskGroupSetId || '').trim()
      return {
        groups,
        set_name: (this.taskGroupSetName || '').trim()
          || this.$t('aiAnalysis.defaults.groupSetName', {
            name: taskName || this.$t('aiAnalysis.defaults.taskWord')
          }),
        set_id: sid || null
      }
    },
    saveGroupsToCurrentTask () {
      const tid = (this.currentTaskId || '').trim()
      if (!tid) {
        this.$message.warning(this.$t('aiAnalysis.messages.submitTaskFirst'))
        return
      }
      const payload = this.buildTaskGroupsPayload(this.form.task_name)
      if (!payload.groups) {
        this.$message.warning(this.$t('aiAnalysis.messages.noImagesInGroups'))
        return
      }
      this.groupSaving = true
      this.$api.analysis.saveTaskGroups(tid, {
        set_name: payload.set_name,
        set_id: payload.set_id,
        groups: payload.groups
      }).then(() => {
        this.$message.success(this.$t('aiAnalysis.messages.groupsSaved'))
        this.groupDrawer = false
      }).finally(() => { this.groupSaving = false })
    },
    /** After creating a task, save the groups if the back end did not (compatible with older back ends) */
    persistTaskGroupsAfterCreate (taskId, taskName) {
      const tid = (taskId || '').trim()
      if (!tid) return Promise.resolve()
      const payload = this.buildTaskGroupsPayload(taskName)
      if (!payload.groups) return Promise.resolve()
      return this.$api.analysis.saveTaskGroups(tid, {
        set_name: payload.set_name,
        set_id: payload.set_id,
        groups: payload.groups
      }).catch(() => {
        this.$message.warning(this.$t('aiAnalysis.messages.groupsSaveFailed'))
      })
    },
    onImagePickerConfirm (items) {
      const ids = (items || []).map((i) => (typeof i === 'string' ? i : i && i.image_id)).filter(Boolean)
      this.form.image_ids_text = ids.join(', ')
      this.$message.success(this.$t('aiAnalysis.messages.imagesSelected', { count: ids.length }))
    },
    applyAllGroupsToTask () {
      const editor = this.$refs.taskGroupEditor
      const ids = editor ? editor.getAllImageIds() : []
      if (!ids.length) {
        this.$message.warning(this.$t('aiAnalysis.messages.noImagesInGroups'))
        return
      }
      this.form.image_ids_text = ids.join(', ')
      this.groupDrawer = false
      this.$message.success(this.$t('aiAnalysis.messages.idsFilled', { count: ids.length }))
    },
    applyOneGroupToTask (groupName) {
      const g = (this.taskGroups || []).find((x) => x.group_name === groupName)
      const ids = g ? (g.image_ids || []) : []
      if (!ids.length) {
        this.$message.warning(this.$t('aiAnalysis.messages.noImagesInGroup'))
        return
      }
      this.form.image_ids_text = ids.join(', ')
      this.groupDrawer = false
      this.$message.success(this.$t('aiAnalysis.messages.groupFilled', { name: groupName, count: ids.length }))
    },
    onTaskGroupSetSaved (data) {
      if (data && data.set_id) {
        this.taskGroupSetId = data.set_id
      }
    },
    onTaskGroupSetDeleted (setId) {
      if (this.taskGroupSetId === setId) {
        this.taskGroupSetId = ''
        this.taskGroupSetName = ''
      }
    },
    onLoadGroupSetFromManager (setId) {
      if (!setId) return
      this.groupManageDialog = false
      this.loadGroupSetById(setId).then(() => {
        this.groupDrawer = true
      })
    },
    onGroupSetsBatchDeleted (ids) {
      const removed = new Set(ids || [])
      if (this.taskGroupSetId && removed.has(this.taskGroupSetId)) {
        this.taskGroupSetId = ''
        this.taskGroupSetName = ''
        this.taskGroups = []
      }
    },
    startPolling () {
      if (this.pollTimer) clearInterval(this.pollTimer)
      this.pollTimer = setInterval(() => {
        if (!this.currentTaskId) return
        this.$api.analysis.progress(this.currentTaskId).then((r) => {
          this.progress = (r && r.data) || {}
          if (['completed', 'failed', 'cancelled'].includes(this.progress.status)) {
            clearInterval(this.pollTimer)
            this.fetchTasks()
          }
        }).catch(() => {})
      }, 2000)
    },
    goTaskDetail () {
      if (!this.currentTaskId) return
      this.$router.push(`/ai-analysis/${this.currentTaskId}`)
    },

    // ===== Batch analysis =====
    onBatchCreate () {
      if (!this.batch.model_id) {
        this.$message.warning(this.$t('aiAnalysis.messages.modelRequired'))
        return
      }
      const core = this.buildAiTaskPayload(this.batch)
      if (!core) {
        this.$message.warning(this.$t('aiAnalysis.messages.singleTargetRequired'))
        return
      }
      const payload = {
        task_name: this.resolveTaskName(this.batch.task_name, this.batch.project_id, 'batch'),
        model_id: this.batch.model_id,
        target_code: core.target_code,
        params: core.params,
        project_id: this.batch.project_id || null,
        microscope_code: this.batch.microscope_code || null,
        sample_type_code: this.batch.sample_type_code || null,
        tags: this.batch.tags || null,
        status_in: this.batch.status_in && this.batch.status_in.length
          ? this.batch.status_in : null,
        calibrated_only: this.batch.calibrated_only,
        extra_image_ids: this.batch.extra_ids_text
          ? this.batch.extra_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
          : null
      }
      this.batchLoading = true
      this.$api.analysis.createBatch(payload)
        .then((resp) => {
          const data = (resp && resp.data) || {}
          const tid = data.task_id || data.analysis_task_id
          this.$message.success(this.$t('aiAnalysis.messages.batchCreated', { count: data.image_count || 0 }))
          if (tid) {
            this.currentTaskId = tid
            this.startPolling()
          }
          this.batchDialog = false
          this.fetchTasks()
        })
        .catch(() => {})
        .finally(() => { this.batchLoading = false })
    }
  }
}
</script>

<style scoped>
.ai-analysis-container.academic {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.page-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.page-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
}

.page-actions {
  display: flex;
  gap: 4px;
}

.compact-tabs :deep(.el-tabs__header) {
  margin-bottom: 8px;
}

.compact-card {
  margin-bottom: 8px;
}

.compact-form :deep(.el-form-item) {
  margin-bottom: 10px;
}

.compact-form :deep(.el-form-item__label) {
  white-space: nowrap;
  line-height: 32px;
  height: 32px;
}

.progress-compact {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}

.progress-id {
  font-family: var(--em-font-mono);
  color: var(--em-text-secondary);
  max-width: 200px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.progress-meta,
.status-text {
  color: var(--em-text-secondary);
  font-size: 12px;
}

.model-filter-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 6px;
  align-items: center;
}

.model-metrics-hint {
  margin: 0 0 10px;
  font-size: 12px;
  line-height: 1.5;
}

.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  padding: 6px 10px;
  background: var(--em-batch-danger-bg);
  border: 1px solid var(--em-batch-danger-border);
  border-radius: var(--em-radius-sm);
  font-size: 12px;
}

.drawer-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.progress-card {
  border-color: var(--em-border) !important;
  box-shadow: none !important;
}

.image-id-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  width: 100%;
}
.image-id-row .el-input {
  flex: 1;
  min-width: 120px;
}
.project-field-row {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
}
.field-hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--em-text-muted);
}
.field-hint.warn {
  color: var(--em-color-warning);
}
.drawer-hint {
  font-size: 12px;
  color: var(--em-text-muted);
  margin: 0 0 12px;
}
.drawer-foot {
  margin-top: 16px;
  display: flex;
  gap: 8px;
}

@media (max-width: 767px) {
  .page-head {
    flex-direction: column;
    align-items: stretch;
  }

  .page-actions {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .batch-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .model-filter-row {
    flex-direction: column;
    align-items: stretch;
  }

  .model-filter-row .el-input,
  .model-filter-row .el-select {
    width: 100% !important;
  }

  .image-id-row,
  .project-field-row {
    flex-direction: column;
    align-items: stretch;
  }

  .image-id-row .el-input {
    width: 100%;
  }

  .drawer-foot {
    flex-wrap: wrap;
  }
}
</style>
