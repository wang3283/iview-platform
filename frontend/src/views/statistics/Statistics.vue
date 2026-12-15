
















<template>
  <div :class="embedded ? 'statistics-embedded' : 'statistics-container'">
    <div v-if="!embedded" class="em-page-title">
      {{ $t('compare.stats.pageTitle') }}
    </div>

    <el-tabs v-model="visiblePageTab" class="em-page-tabs"
             :class="{ 'stats-forced-tab': !!forcedTab }">
      <el-tab-pane :label="$t('compare.stats.tabManage')" name="manage">
        <div class="stats-manage-panel">
          <div v-if="aiContext" class="ai-context-bar">
            <span class="ctx-main">
              <strong>{{ aiContext.task_name || aiContext.task_id }}</strong>
              <span v-if="aiContext.task_name" class="ctx-id">{{ aiContext.task_id }}</span>
              · {{ aiContext.image_count || 0 }} {{ $t('compare.stats.imagesUnit') }}
              · {{ aiContext.object_total || 0 }} {{ $t('compare.stats.objectsUnit') }}
            </span>
            <span v-if="aiContext.class_text" class="ctx-classes">{{ aiContext.class_text }}</span>
            <div class="ctx-actions">
              <el-button v-if="!latestStatsForAi && aiContext.object_total > 0"
                         type="primary" size="small" :loading="creatingSummary"
                         @click="onCreate">
                {{ $t('compare.stats.genSummary') }}
              </el-button>
              <el-button link type="primary" @click="goSourceDetail">{{ $t('compare.stats.sourceDetail') }}</el-button>
            </div>
          </div>

          <el-card class="em-card compact-card" shadow="never">
            <el-form :model="form" inline size="small" class="compact-form" :label-width="compactFormLabelWidth">
              <el-form-item :label="$t('compare.stats.sourceTask')">
                <el-select v-model="form.analysis_task_id" filterable clearable
                           :placeholder="$t('compare.stats.sourceTaskPlaceholder')" class="em-mono-input"
                           style="width: 280px" @change="onSourceTaskChange">
                  <el-option v-for="t in recentSourceTasks" :key="t.task_id"
                             :label="sourceTaskOptionLabel(t)" :value="t.task_id" />
                </el-select>
              </el-form-item>
              <el-form-item :label="$t('compare.stats.targetClass')">
                <el-select v-model="form.target_codes" multiple filterable collapse-tags
                           collapse-tags-tooltip :placeholder="$t('compare.stats.detectedPlaceholder')" style="width: 220px">
                  <el-option v-for="o in targetOptions" :key="o.value"
                             :label="o.label" :value="o.value" />
                </el-select>
                <el-button v-if="detectedClasses.length" link type="primary" @click="selectAllDetected">
                  {{ $t('compare.stats.selectAll') }}
                </el-button>
              </el-form-item>
              <el-form-item :label="$t('compare.stats.minConf')">
                <el-input-number v-model="filterMinConf" :min="0" :max="1" :step="0.05"
                                 controls-position="right" style="width: 96px" />
              </el-form-item>
              <el-form-item>
                <el-tooltip :content="$t('compare.stats.onlyReviewedHint')" placement="top">
                  <el-checkbox v-model="filterOnlyReviewed">{{ $t('compare.stats.onlyReviewed') }}</el-checkbox>
                </el-tooltip>
              </el-form-item>
              <el-form-item>
                <el-button type="primary" :loading="creatingSummary" @click="onCreate">{{ $t('compare.stats.createSummary') }}</el-button>
              </el-form-item>
            </el-form>
            <p v-if="scaleHint" class="form-hint">{{ scaleHint }}</p>
            <!-- When embedded in Compare "summary config", stay on this tab and show creation progress here -->
            <div v-if="creatingSummary" class="create-summary-progress">
              <el-alert type="info" :closable="false" show-icon>
                <template #title>
                  {{ createProgressText || $t('compare.stats.submitting') }}
                </template>
                <p v-if="taskId" class="create-progress-id">
                  {{ $t('compare.stats.summaryId') }}<code>{{ taskId }}</code>
                </p>
              </el-alert>
              <el-progress
                :percentage="createProgressPercent"
                :status="createProgressStatus"
                :indeterminate="createProgressIndeterminate"
                :stroke-width="10"
                class="create-progress-bar"
              />
            </div>
            <el-collapse v-model="statsGroupOpen" class="stats-group-collapse">
              <el-collapse-item :title="$t('compare.stats.groupCollapse')" name="groups">
                <!-- Only pick group sets saved in the image library; create/edit groups in the library -->
                <ExperimentGroupEditor ref="statsGroupEditor"
                                       v-model:groups="statsGroups"
                                       v-model:set-name="statsGroupSetName"
                                       v-model:set-id="statsGroupSetId"
                                       pick-only
                                       :default-group-count="2" />
              </el-collapse-item>
            </el-collapse>
          </el-card>

          <!-- Also show the summary list (with batch delete) when embedded in Compare "summary config" -->
          <el-card v-if="!embedded || forcedTab === 'manage'" class="em-card compact-card task-list-card" shadow="never">
            <div class="task-list-head">
              <span class="task-list-title">{{ $t('compare.stats.taskList') }}</span>
              <span v-if="form.analysis_task_id" class="task-list-filter-hint">
                {{ $t('compare.stats.filteredAi') }}{{ form.analysis_task_id }}
                <el-button link type="primary" @click="clearAiFilter">{{ $t('compare.stats.showAll') }}</el-button>
              </span>
            </div>
            <div class="table-toolbar compact-toolbar">
              <el-input v-model="taskFilter.keyword" clearable size="small"
                        :placeholder="$t('compare.stats.searchTaskId')" class="em-mono-input" style="width: 160px"
                        @keyup.enter="fetchTasks(1)" />
              <el-select v-model="taskFilter.status" clearable size="small" :placeholder="$t('compare.stats.status')"
                         style="width: 100px" @change="fetchTasks(1)">
                <el-option v-for="s in taskStatusOptions" :key="s"
                           :label="taskStatusLabel(s)" :value="s" />
              </el-select>
              <el-button size="small" @click="fetchTasks(1)">{{ $t('compare.stats.query') }}</el-button>
            </div>
            <div v-if="selectedStatsTaskIds.length" class="batch-bar">
              <span>{{ $t('compare.stats.selectedTasks', { count: selectedStatsTaskIds.length }) }}</span>
              <el-button size="small" type="danger" plain :loading="statsDeleteLoading" @click="onBatchDeleteStatsTasks">
                {{ $t('compare.stats.delete') }}
              </el-button>
              <el-button size="small" link @click="clearStatsSelection">{{ $t('compare.stats.clearSelection') }}</el-button>
            </div>
            <div class="em-table-scroll-wrap">
            <el-table
              ref="statsTaskTableRef"
              :data="tasks"
              stripe
              size="small"
              height="240"
              highlight-current-row
              @row-click="openTask"
              @sort-change="onTaskSortChange"
              @selection-change="onStatsTaskSelectionChange"
            >
              <el-table-column type="selection" width="42" />
              <template #empty>
                <span v-if="form.analysis_task_id">
                  {{ $t('compare.stats.emptyFilteredAi') }}
                </span>
                <span v-else>{{ $t('compare.stats.emptyNoTasks') }}</span>
              </template>
              <el-table-column prop="statistics_task_id" :label="$t('compare.stats.colSummaryId')" width="168" show-overflow-tooltip />
              <el-table-column :label="$t('compare.stats.colAiTask')" min-width="160" show-overflow-tooltip>
                <template #default="scope">
                  {{ scope.row.analysis_task_name || aiTaskLabel({ task_id: scope.row.analysis_task_id }) }}
                </template>
              </el-table-column>
              <el-table-column prop="object_count" :label="$t('compare.stats.colObjects')" width="64" align="right" />
              <el-table-column prop="image_count" :label="$t('compare.stats.colImages')" width="64" align="right" />
              <el-table-column :label="$t('compare.stats.colClasses')" min-width="100" show-overflow-tooltip>
                <template #default="scope">
                  {{ classLabel(scope.row.target_code) || scope.row.target_label }}
                </template>
              </el-table-column>
              <el-table-column prop="status" :label="$t('compare.stats.colStatus')" width="80">
                <template #default="scope">
                  <span :class="'status-dot status-' + (scope.row.status || '')">
                    {{ taskStatusLabel(scope.row.status) }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column :label="$t('compare.stats.colCreated')" width="150" show-overflow-tooltip>
                <template #default="scope">
                  {{ formatDatetime(scope.row.created_at) }}
                </template>
              </el-table-column>
            </el-table>
            </div>
            <el-pagination v-model:current-page="taskPage" v-model:page-size="taskPageSize"
                           :total="taskTotal" :page-sizes="[10, 20, 50]"
                           layout="total, sizes, prev, pager, next"
                           size="small" class="task-pagination"
                           @size-change="fetchTasks(1)"
                           @current-change="fetchTasks" />
          </el-card>
        </div>
      </el-tab-pane>

      <el-tab-pane :label="$t('compare.stats.tabAnalysis')" name="analysis">
        <el-skeleton v-if="creatingSummary" :rows="8" animated class="summary-waiting">
          <template #template>
            <div class="summary-waiting-title">{{ createProgressText || $t('compare.stats.creatingWait') }}</div>
            <el-skeleton-item variant="p" style="width: 40%" />
            <el-skeleton-item variant="p" style="width: 85%" />
            <el-skeleton-item variant="p" style="width: 82%" />
            <el-skeleton-item variant="p" style="width: 88%" />
            <el-skeleton-item variant="p" style="width: 76%" />
          </template>
        </el-skeleton>
        <el-empty v-else-if="!taskId" :description="$t('compare.stats.selectSummaryFirst')" />

    <div v-if="taskId && !creatingSummary" v-loading="summaryLoading" :element-loading-text="$t('compare.stats.loadingDetail')" class="stats-analysis-panel">
      <div class="analysis-head">
        <div>
          <span class="analysis-title">{{ $t('compare.stats.analysisTitle', { id: taskId }) }}</span>
          <span v-if="currentTaskMeta" class="analysis-meta">
            AI {{ currentTaskMeta.analysis_task_name || aiTaskLabel({ task_id: currentTaskMeta.analysis_task_id }) }}
            · {{ currentTaskMeta.object_count || 0 }} {{ $t('compare.stats.objectsMeta') }}
            · {{ currentTaskMeta.image_count || 0 }} {{ $t('compare.stats.imagesMeta') }}
          </span>
        </div>
        <div class="analysis-head-actions">
          <el-button size="small" @click="pageTab = 'manage'">{{ $t('compare.stats.backToSetup') }}</el-button>
          <el-button size="small" type="primary" @click="goCompare">{{ $t('compare.stats.startCompare') }}</el-button>
        </div>
      </div>

    <el-card class="em-card compact-card" shadow="never">
      <div class="summary-export-toolbar">
        <span class="export-label">{{ $t('compare.stats.exportSummary') }}</span>
        <el-button type="primary" size="small" @click="onExport">
          <el-icon><Download /></el-icon> Excel
        </el-button>
        <el-button size="small" @click="onExportCsv">
          <el-icon><Download /></el-icon> CSV
        </el-button>
      </div>
      <el-tabs v-model="activeTab" class="analysis-inner-tabs">
        <el-tab-pane :label="$t('compare.stats.tabObject')" name="object">
          <div class="em-table-scroll-wrap">
          <el-table :data="objects" stripe size="small" height="320">
            <el-table-column prop="object_id" :label="$t('compare.stats.colObjectId')" width="160">
              <template #default="s">
                <code>{{ s.row.object_id.substring(0, 12) }}...</code>
              </template>
            </el-table-column>
            <el-table-column prop="group_name" :label="$t('compare.stats.colGroup')" width="100" show-overflow-tooltip>
              <template #default="s">
                <span v-if="s.row.group_name">{{ s.row.group_name }}</span>
                <span v-else class="em-muted">—</span>
              </template>
            </el-table-column>
            <el-table-column prop="image_name" :label="$t('compare.stats.colImage')" min-width="120" show-overflow-tooltip>
              <template #default="s">
                {{ s.row.image_name || s.row.image_id }}
              </template>
            </el-table-column>
            <el-table-column prop="image_id" :label="$t('compare.stats.colImageId')" width="120" show-overflow-tooltip />
            <el-table-column :label="$t('compare.stats.colClass')" width="100" show-overflow-tooltip>
              <template #default="s">
                {{ classLabel(s.row.class_name) || s.row.class_label }}
              </template>
            </el-table-column>
            <el-table-column prop="area_real_um2" :label="$t('compare.stats.areaUm2')" width="120">
              <template #default="s">
                {{ formatNum(s.row.area_real_um2, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="major_axis_um" :label="$t('compare.stats.majorAxis')" width="110">
              <template #default="s">
                {{ formatNum(s.row.major_axis_um, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="roundness" :label="$t('compare.stats.roundness')" width="90">
              <template #default="s">
                {{ formatNum(s.row.roundness, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="circularity" :label="$t('compare.stats.circularity')" width="90">
              <template #default="s">
                {{ formatNum(s.row.circularity, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="aspect_ratio" :label="$t('compare.stats.aspectRatio')" width="90">
              <template #default="s">
                {{ formatNum(s.row.aspect_ratio, 3) }}
              </template>
            </el-table-column>
            <el-table-column prop="confidence" :label="$t('compare.stats.confidence')">
              <template #default="s">
                {{ formatNum(s.row.confidence, 4) }}
              </template>
            </el-table-column>
          </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('compare.stats.tabImage')" name="image">
          <div class="em-table-scroll-wrap">
          <el-table :data="imageRows" stripe size="small" height="320">
            <el-table-column prop="group_name" :label="$t('compare.stats.colGroup')" width="100" show-overflow-tooltip />
            <el-table-column prop="replicate_id" :label="$t('compare.stats.colReplicate')" width="90" show-overflow-tooltip />
            <el-table-column prop="class_name" :label="$t('compare.stats.colClass')" width="100" show-overflow-tooltip />
            <el-table-column prop="image_name" :label="$t('compare.stats.colImage')" min-width="120" show-overflow-tooltip>
              <template #default="s">
                {{ s.row.image_name || s.row.image_id }}
              </template>
            </el-table-column>
            <el-table-column prop="image_id" :label="$t('compare.stats.colImageId')" width="120" show-overflow-tooltip />
            <el-table-column prop="object_count" :label="$t('compare.stats.objectCount')" width="90" />
            <el-table-column prop="total_area_um2" :label="$t('compare.stats.totalArea')" width="140">
              <template #default="s">
                {{ formatNum(s.row.total_area_um2, 3) }}
              </template>
            </el-table-column>
            <el-table-column prop="mean_area_um2" :label="$t('compare.stats.meanArea')" width="130">
              <template #default="s">
                {{ formatNum(s.row.mean_area_um2, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="mean_major_axis_um" :label="$t('compare.stats.meanMajor')">
              <template #default="s">
                {{ formatNum(s.row.mean_major_axis_um, 4) }}
              </template>
            </el-table-column>
          </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('compare.stats.tabSample')" name="sample">
          <div class="em-table-scroll-wrap">
          <el-table :data="sampleRows" stripe size="small" height="280">
            <el-table-column prop="sample_id" :label="$t('compare.stats.sampleId')" />
            <el-table-column prop="group_name" :label="$t('compare.stats.colGroup')" width="110" show-overflow-tooltip />
            <el-table-column prop="class_name" :label="$t('compare.stats.colClass')" width="100" show-overflow-tooltip />
            <el-table-column prop="image_count" :label="$t('compare.stats.imageCountN')" width="80" />
            <el-table-column prop="object_count" :label="$t('compare.stats.objectCountN')" width="90" />
            <el-table-column prop="mean" :label="$t('compare.stats.mean')" width="110">
              <template #default="s">
                {{ formatNum(s.row.mean, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="sd" :label="$t('compare.stats.sd')" width="100">
              <template #default="s">
                {{ formatNum(s.row.sd, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="median" :label="$t('compare.stats.median')" width="100">
              <template #default="s">
                {{ formatNum(s.row.median, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="cv" :label="$t('compare.stats.cv')">
              <template #default="s">
                {{ formatNum(s.row.cv, 4) }}
              </template>
            </el-table-column>
          </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('compare.stats.tabGroup')" name="group">
          <div class="em-table-scroll-wrap">
          <el-table :data="groupRows" stripe size="small" height="280">
            <el-table-column prop="group_name" :label="$t('compare.stats.colGroup')" />
            <el-table-column prop="class_name" :label="$t('compare.stats.colClass')" width="100" show-overflow-tooltip />
            <el-table-column prop="metric_name" :label="$t('compare.stats.metric')" width="140" />
            <el-table-column prop="stat_unit" :label="$t('compare.stats.statUnit')" width="100">
              <template #default="s">{{ unitLabel(s.row.stat_unit) }}</template>
            </el-table-column>
            <el-table-column prop="unit_n" label="n" width="60" />
            <el-table-column prop="sample_count" :label="$t('compare.stats.sampleCount')" width="90" />
            <el-table-column prop="object_count" :label="$t('compare.stats.objectCount')" width="90" />
            <el-table-column prop="mean" :label="$t('compare.stats.mean')" width="100">
              <template #default="s">
                {{ formatNum(s.row.mean, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="sd" :label="$t('compare.stats.sdShort')" width="100">
              <template #default="s">
                {{ formatNum(s.row.sd, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="min" :label="$t('compare.stats.min')" width="100">
              <template #default="s">
                {{ formatNum(s.row.min, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="max" :label="$t('compare.stats.max')">
              <template #default="s">
                {{ formatNum(s.row.max, 4) }}
              </template>
            </el-table-column>
          </el-table>
          </div>
        </el-tab-pane>

        <!-- Option 5: outlier objects -->
        <el-tab-pane :label="$t('compare.stats.tabOutliers')" name="outliers">
          <div class="em-table-scroll-wrap">
          <el-table :data="outliers" stripe size="small">
            <el-table-column prop="object_id" :label="$t('compare.stats.colObjectId')" width="160">
              <template #default="s">
                <code>{{ s.row.object_id.substring(0, 13) }}...</code>
              </template>
            </el-table-column>
            <el-table-column prop="image_id" :label="$t('compare.stats.colImageId')" width="130" />
            <el-table-column prop="group_name" :label="$t('compare.stats.colGroup')" width="110" show-overflow-tooltip />
            <el-table-column prop="class_name" :label="$t('compare.stats.colClass')" width="100" show-overflow-tooltip />
            <el-table-column prop="value" :label="$t('compare.stats.metricValue')" width="120">
              <template #default="s">
                {{ formatNum(s.row.value, 4) }}
              </template>
            </el-table-column>
            <el-table-column prop="z_score" :label="$t('compare.stats.zScore')">
              <template #default="s">
                <span class="sig-badge danger-sig">{{ formatNum(s.row.z_score, 2) }}</span>
              </template>
            </el-table-column>
          </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('compare.stats.tabTests')" name="tests">
          <el-form :model="testForm" inline label-width="80px" class="test-form">
            <el-form-item :label="$t('compare.stats.testMetric')">
              <el-select v-model="testForm.metric_name" style="width: 160px">
                <el-option :label="$t('compare.stats.areaUm2')" value="area_real_um2" />
                <el-option :label="$t('compare.stats.majorAxis')" value="major_axis_real_um" />
                <el-option :label="$t('compare.stats.roundness')" value="roundness" />
                <el-option :label="$t('compare.stats.aspectRatio')" value="aspect_ratio" />
                <el-option :label="$t('compare.stats.circularity')" value="circularity" />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('compare.stats.testMethodLabel')">
              <el-checkbox-group v-model="testForm.methods" class="test-checkbox-group">
                <el-checkbox value="t_test">{{ $t('compare.stats.testMethods.t_test') }}</el-checkbox>
                <el-checkbox value="mann_whitney">{{ $t('compare.stats.testMethods.mann_whitney') }}</el-checkbox>
                <el-checkbox value="anova">{{ $t('compare.stats.testMethods.anova') }}</el-checkbox>
                <el-checkbox value="kruskal">{{ $t('compare.stats.testMethods.kruskal') }}</el-checkbox>
                <el-checkbox value="tukey">{{ $t('compare.stats.testMethods.tukey') }}</el-checkbox>
                <el-checkbox value="dunn">{{ $t('compare.stats.testMethods.dunn') }}</el-checkbox>
              </el-checkbox-group>
            </el-form-item>
            <el-form-item :label="$t('compare.stats.colClass')">
              <el-select v-model="testForm.class_name" clearable style="width: 140px"
                         :placeholder="$t('compare.stats.firstClass')">
                <el-option v-for="c in testClassOptions" :key="c" :label="c" :value="c" />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('compare.stats.statUnit')">
              <el-select v-model="testForm.level" style="width: 170px">
                <el-option :label="$t('compare.stats.levelAuto')" value="auto" />
                <el-option :label="$t('compare.units.image')" value="image" />
                <el-option :label="$t('compare.stats.levelObjectWarn')" value="object" />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('compare.stats.summaryStat')">
              <el-select v-model="testForm.summary_stat" style="width: 110px">
                <el-option :label="$t('compare.stats.mean')" value="mean" />
                <el-option :label="$t('compare.stats.median')" value="median" />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('compare.stats.correction')">
              <el-select v-model="testForm.adjust_method" style="width: 140px">
                <el-option label="Holm" value="holm" />
                <el-option label="Bonferroni" value="bonferroni" />
                <el-option label="FDR (BH)" value="fdr_bh" />
                <el-option :label="$t('compare.stats.noCorrection')" value="none" />
              </el-select>
            </el-form-item>
            <el-button type="primary" :loading="testLoading" @click="onRunTests">
              {{ $t('compare.stats.runTest') }}
            </el-button>
          </el-form>

          <div v-if="testResult" class="test-result-board">
            <el-descriptions :column="3" border size="small">
              <el-descriptions-item :label="$t('compare.stats.metric')">{{ testResult.metric_name }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.groupCount')">{{ testResult.group_count }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.statUnit')">
                {{ unitLabel(testResult.stat_unit) }} (n = {{ testResult.n_total }})
              </el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.colClass')">{{ testResult.class_name || '-' }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.summaryStat')">{{ testResult.summary_stat }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.groupN')">
                <span v-for="g in testResult.groups || []" :key="g.name" class="group-n-item">{{ g.name }}: {{ g.n }}</span>
              </el-descriptions-item>
            </el-descriptions>
            <el-alert v-for="(w, wi) in testResult.warnings || []" :key="'tw' + wi" :title="warnText(w)"
                      type="warning" :closable="false" show-icon class="test-warning" />

            <div v-for="(rows, method) in groupedResults" :key="method" class="test-section">
              <div class="test-method-title">
                {{ methodLabel(method) }} · {{ $t('compare.stats.correctionPrefix') }}{{ rows[0] && rows[0].adjust_method }}
                <span v-if="rows[0] && rows[0].family_size > 1">(k = {{ rows[0].family_size }})</span>
              </div>
              <div class="em-table-scroll-wrap">
              <el-table :data="rows" stripe size="small">
                <el-table-column prop="comparison" :label="$t('compare.stats.comparison')" />
                <el-table-column prop="statistic" :label="$t('compare.stats.statistic')" width="100">
                  <template #default="s">
                    {{ formatNum(s.row.statistic, 4) }}
                  </template>
                </el-table-column>
                <el-table-column prop="p_value" :label="$t('compare.stats.pValue')" width="100">
                  <template #default="s">
                    {{ formatP(s.row.p_value) }}
                  </template>
                </el-table-column>
                <el-table-column prop="p_adjusted" :label="$t('compare.stats.adjP')" width="110">
                  <template #default="s">
                    <span :class="'sig-badge ' + pClass(s.row.p_adjusted) + '-sig'">
                      {{ formatP(s.row.p_adjusted) }}
                    </span>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('compare.stats.significance')" width="80">
                  <template #default="s">
                    <span :class="'p-asterisk ' + pClass(s.row.p_adjusted)">
                      {{ pAsterisk(s.row.p_adjusted) }}
                    </span>
                  </template>
                </el-table-column>
                <el-table-column prop="effect_size" :label="$t('compare.stats.effectSize')" width="90">
                  <template #default="s">
                    {{ formatNum(s.row.effect_size, 4) }}
                  </template>
                </el-table-column>
                <el-table-column prop="significant" :label="$t('compare.stats.conclusion')" width="88">
                  <template #default="s">
                    <span v-if="s.row.significant" class="sig-badge success-sig">{{ $t('compare.stats.sigYes') }}</span>
                    <span v-else class="sig-badge regular-sig">{{ $t('compare.stats.sigNo') }}</span>
                  </template>
                </el-table-column>
              </el-table>
              </div>
            </div>
          </div>
          <el-empty v-else :description="$t('compare.stats.testEmptyHint')" />
        </el-tab-pane>

        <el-tab-pane :label="$t('compare.stats.tabPca')" name="pca">
          <div class="pca-toolbar">
            <el-form inline label-width="90px">
              <el-form-item :label="$t('compare.stats.pcaClustersK')">
                <el-input-number v-model="pcaForm.n_clusters" :min="2" :max="12" />
              </el-form-item>
              <el-button type="primary" :loading="pcaLoading" @click="onPcaCluster">
                {{ $t('compare.stats.genPcaScatter') }}
              </el-button>
            </el-form>
          </div>
          <div v-if="pcaResult" class="pca-result-board">
            <el-descriptions :column="4" border size="small">
              <el-descriptions-item :label="$t('compare.stats.pcaSamples')">{{ pcaResult.n_samples }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.pcaClusterK')">{{ pcaResult.n_clusters }}</el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.pcaPc1Var')">
                {{ pcaVarianceText(0) }}
              </el-descriptions-item>
              <el-descriptions-item :label="$t('compare.stats.pcaPc2Var')">
                {{ pcaVarianceText(1) }}
              </el-descriptions-item>
            </el-descriptions>
            <div ref="pcaPlotRef" class="pca-plot-host">
              <EChartsWrapper v-if="pcaEchartsOption"
                              :option="pcaEchartsOption"
                              height="420px" />
            </div>
            <div class="em-table-scroll-wrap">
            <el-table :data="pcaResult.points || []" stripe size="small"
                      style="margin-top: 12px" max-height="220">
              <el-table-column prop="image_id" :label="$t('compare.stats.colImageId')" width="180">
                <template #default="s"><code>{{ s.row.image_id }}</code></template>
              </el-table-column>
              <el-table-column prop="cluster" :label="$t('compare.stats.colCluster')" width="70" />
              <el-table-column prop="pc1" :label="$t('compare.stats.colPc1')" width="100" />
              <el-table-column prop="pc2" :label="$t('compare.stats.colPc2')" width="100" />
              <el-table-column prop="object_count" :label="$t('compare.stats.particleCount')" width="90" />
              <el-table-column prop="mean_area_um2" :label="$t('compare.stats.meanAreaShort')" />
            </el-table>
            </div>
          </div>
          <el-empty v-else :description="$t('compare.stats.pcaEmptyHint')" />
        </el-tab-pane>
      </el-tabs>

    </el-card>
    </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>
<script>
/**
 * Statistics methods are split into Format/Source/Task/Results mixins; this file keeps template/style/data/computed/watch/lifecycle.
 */
import EChartsWrapper from '../../components/charts/EChartsWrapper.vue'
import ExperimentGroupEditor from '../../components/group/ExperimentGroupEditor.vue'
import statsMethodsMixin from './mixins/statsMethodsMixin.js'

export default {
  name: 'Statistics',
  components: { EChartsWrapper, ExperimentGroupEditor },
  mixins: [statsMethodsMixin],
  props: {
    /** True when embedded in the "Compare and visualize" page; hides the page-level title */
    embedded: {
      type: Boolean,
      default: false
    },
    /** When embedded, the parent page specifies which single section (manage / analysis) to show */
    forcedTab: {
      type: String,
      default: ''
    },
    /** Summary task ID passed from the parent page (syncs the summary details section) */
    externalTaskId: {
      type: String,
      default: ''
    }
  },
  emits: ['task-id-change', 'start-compare', 'summary-created'],
  data () {
    return {
      pageTab: 'manage',
      form: { analysis_task_id: '', target_codes: [] },
      filterMinConf: 0.25,
      // Count only manually annotated / corrected or approved objects; when off (default) the result notes how many unreviewed AI objects were included
      filterOnlyReviewed: false,
      metric: 'area_real_um2',
      statsGroupOpen: [],
      statsGroups: [],
      statsGroupSetName: '',
      statsGroupSetId: '',
      taskId: '',
      tasks: [],
      selectedStatsTaskIds: [],
      statsDeleteLoading: false,
      taskPage: 1,
      taskPageSize: 10,
      taskTotal: 0,
      taskFilter: { keyword: '', status: '' },
      recentSourceTasks: [],
      sourceHints: null,
      detectedClasses: [],
      dictTarget: [],
      activeTab: 'object',
      objects: [],
      imageRows: [],
      sampleRows: [],
      groupRows: [],
      outliers: [],
      // V2
      testForm: {
        metric_name: 'area_real_um2',
        methods: ['t_test', 'anova', 'tukey'],
        adjust_method: 'holm',
        class_name: '',
        level: 'auto',
        summary_stat: 'mean'
      },
      testLoading: false,
      testResult: null,
      pcaForm: { n_clusters: 3 },
      pcaLoading: false,
      pcaResult: null,
      creatingSummary: false,
      summaryLoading: false,
      ensureSummaryPending: false,
      statsPollTimer: null,
      createProgressText: '',
      createProgressPercent: 0
    }
  },
  computed: {
    /**
     * Compact form label width: English labels are longer, avoiding wrapped text covering the hint below
     */
    compactFormLabelWidth () {
      const en = String((this.$i18n && this.$i18n.locale) || '').toLowerCase().startsWith('en')
      return en ? '110px' : '72px'
    },
    /**
     * PCA scatter ECharts option (built from points, independent of backend plotly chart_config).
     */
    pcaEchartsOption () {
      const res = this.pcaResult
      const points = res && res.points
      if (!points || !points.length) return null
      const ev = res.explained_variance || []
      const useGroup = (res.label_mode || 'cluster') === 'group'
      const palette = [
        '#0072B2', '#E69F00', '#009E73', '#CC79A7',
        '#56B4E9', '#D55E00', '#F0E442', '#999999'
      ]
      const buckets = new Map()
      points.forEach((p) => {
        let key
        if (useGroup) {
          key = p.group || '—'
        } else {
          const c = Number.isFinite(p.cluster) ? p.cluster : 0
          key = `Cluster ${c + 1}`
        }
        if (!buckets.has(key)) buckets.set(key, [])
        buckets.get(key).push(p)
      })
      const legend = Array.from(buckets.keys())
      const series = legend.map((name, i) => {
        const subset = buckets.get(name) || []
        return {
          name,
          type: 'scatter',
          symbolSize: 10,
          itemStyle: {
            color: palette[i % palette.length],
            opacity: 0.85
          },
          data: subset.map((p) => ({
            value: [p.pc1, p.pc2],
            image_id: p.image_id,
            cluster: p.cluster,
            group: p.group
          }))
        }
      })
      const pc1 = ev.length ? `PC1 (${(ev[0] * 100).toFixed(1)}%)` : 'PC1'
      const pc2 = ev.length > 1 ? `PC2 (${(ev[1] * 100).toFixed(1)}%)` : 'PC2'
      const titleText = useGroup
        ? this.$t('compare.stats.tabPca') + ` · n=${res.n_samples}`
        : this.$t('compare.stats.tabPca') + ` · k=${res.n_clusters} · n=${res.n_samples}`
      return {
        title: { text: titleText, left: 'center', textStyle: { fontSize: 13 } },
        tooltip: {
          trigger: 'item',
          formatter (params) {
            const d = params.data || {}
            const xy = d.value || params.value || []
            const id = d.image_id || ''
            return `${id}<br/>${params.seriesName || ''}<br/>PC1: ${xy[0]}<br/>PC2: ${xy[1]}`
          }
        },
        legend: {
          data: legend,
          top: 28,
          type: 'scroll'
        },
        grid: { left: 56, right: 28, top: 72, bottom: 48 },
        xAxis: {
          type: 'value',
          name: pc1,
          nameLocation: 'middle',
          nameGap: 28,
          scale: true
        },
        yAxis: {
          type: 'value',
          name: pc2,
          nameLocation: 'middle',
          nameGap: 40,
          scale: true
        },
        series
      }
    },
    /** Test class options (from image-level summaries) */
    testClassOptions () {
      const out = []
      ;(this.imageRows || []).forEach((r) => {
        if (r.class_name && !out.includes(r.class_name)) out.push(r.class_name)
      })
      return out
    },
    groupedResults () {
      const out = {}
      if (!this.testResult || !this.testResult.results) return out
      this.testResult.results.forEach((r) => {
        const m = r.method || 'other'
        if (!out[m]) out[m] = []
        out[m].push(r)
      })
      return out
    },
    targetOptions () {
      const opts = []
      const seen = new Set()
      if (!seen.has('plant_organelle')) {
        seen.add('plant_organelle')
        opts.push({
          value: 'plant_organelle',
          label: this.$t('compare.stats.plantOrganellesAll')
        })
      }
      ;(this.detectedClasses || []).forEach((c) => {
        const code = c.dict_code || c.class_name
        if (!code || seen.has(code)) return
        seen.add(code)
        const name = this.classLabel(code)
        opts.push({
          value: code,
          label: this.$t('compare.stats.detectedClassOption', {
            name,
            code,
            count: c.count
          })
        })
      })
      ;(this.dictTarget || []).forEach((d) => {
        if (!d.code || seen.has(d.code)) return
        seen.add(d.code)
        const name = this.dictItemLabel
          ? this.dictItemLabel(d)
          : (this.classLabel(d.code) || d.name_en || d.name_zh || d.code)
        opts.push({
          value: d.code,
          label: name
        })
      })
      return opts
    },
    scaleHint () {
      const st = this.sourceHints && this.sourceHints.scale_status
      if (st && st.total > 0) {
        if ((st.missing_image_ids || []).length) {
          const missing = st.missing_image_ids.slice(0, 3).join(', ')
          const extra = st.missing_image_ids.length > 3
            ? ` (${st.missing_image_ids.length} images in total)`
            : ''
          return `Scale bar not calibrated for these images: ${missing}${extra}. OCR runs automatically after upload; use two-point calibration if it is inaccurate.`
        }
      }
      return this.$t('compare.stats.scaleHintText')
    },
    aiContext () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid || !this.sourceHints) return null
      const classes = this.sourceHints.detected_classes || []

      const classText = classes.map((c) => this.classLabel(c)).join(' · ')
      return {
        task_id: aid,
        task_name: this.sourceHints.task_name,
        task_type: this.sourceHints.task_type,
        image_count: this.sourceHints.image_count,
        object_total: this.sourceHints.object_count,
        class_text: classText
      }
    },
    latestStatsForAi () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) return null
      const rows = (this.tasks || []).filter((t) =>
        t.analysis_task_id === aid && (t.object_count || 0) > 0
      )
      return rows.length ? rows[0] : null
    },
    currentTaskMeta () {
      return (this.tasks || []).find((t) => t.statistics_task_id === this.taskId) || null
    },
    taskStatusOptions () {
      const set = new Set()
      ;(this.tasks || []).forEach((t) => {
        if (t.status) set.add(t.status)
      })
      return Array.from(set)
    },
    visiblePageTab: {
      get () {
        const forced = (this.forcedTab || '').trim()
        if (forced === 'manage' || forced === 'analysis') return forced
        return this.pageTab
      },
      set (val) {
        if (!this.forcedTab) this.pageTab = val
      }
    },
    createProgressStatus () {
      if (this.createProgressPercent >= 100) return 'success'
      return undefined
    },
    createProgressIndeterminate () {
      return this.creatingSummary && this.createProgressPercent < 100
    }
  },
  mounted () {
    this.applyRouteQuery()
    // When embedded in Compare "summary details", the task ID comes from props; sync once more in mounted (complements route)
    this.syncExternalTaskId()
    this.$api.system.listTargetType()
      .then((r) => { this.dictTarget = (r && r.data) || [] })
      .catch(() => {})
    this.fetchRecentSourceTasks()
    this.fetchSourceHints()
    this.fetchTasks(1)
  },
  beforeUnmount () {
    this.stopStatsPolling()
  },
  watch: {
    '$route.query': {
      handler () {
        this.applyRouteQuery()
      },
      deep: true
    },
  externalTaskId: {
    handler (val) {
      this.syncExternalTaskId(val)
    },
    immediate: true
  },
    taskId (val) {
      this.$emit('task-id-change', val || '')
    }
  },
}
</script>

<style scoped>
.statistics-container,
.statistics-embedded {
  display: flex;
  flex-direction: column;
  gap: var(--em-space-md);
}

.statistics-embedded .em-page-tabs {
  margin-top: 0;
}

.statistics-embedded {
  gap: 8px;
}

.statistics-embedded :deep(.el-tabs__header) {
  margin-bottom: 8px;
}

/* Only hide the duplicated outer tab bar; a descendant selector also hid inner tabs (object details / image summary / group summary) */
.stats-forced-tab > :deep(.el-tabs__header) {
  display: none;
}

.stats-forced-tab :deep(.el-tabs__content) {
  padding-top: 0;
}

.stats-manage-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ai-context-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  padding: 8px 12px;
  background: var(--em-bg-subtle);
  border: 1px solid var(--em-border);
  border-radius: 6px;
  font-size: 13px;
}

.ctx-id {
  margin-left: 8px;
  font-size: 12px;
  color: var(--em-text-secondary);
  font-family: var(--em-font-mono);
}

.ctx-classes {
  color: var(--em-text-secondary);
  font-size: 12px;
}

.ctx-actions {
  margin-left: auto;
  display: flex;
  gap: 4px;
}

.compact-card {
  margin-bottom: 0;
}

.compact-card :deep(.el-card__body) {
  padding: 12px 14px;
}

.compact-form :deep(.el-form-item) {
  margin-bottom: 6px;
  margin-right: 10px;
}

.compact-form :deep(.el-form-item__label) {
  white-space: nowrap;
  line-height: 32px;
  height: 32px;
}

.form-hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--em-text-secondary);
}
.create-summary-progress {
  margin: 10px 0 4px;
}
.create-progress-id {
  margin: 6px 0 0;
  font-size: 12px;
}
.create-progress-id code {
  color: var(--em-color-primary);
}
.create-progress-bar {
  margin-top: 10px;
}

.task-list-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 8px;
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
  font-size: 13px;
}

.task-list-title {
  font-weight: 600;
  font-size: 14px;
}

.task-list-filter-hint {
  font-size: 12px;
  color: var(--em-text-secondary);
}

.compact-toolbar {
  margin-bottom: 8px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.task-pagination {
  margin-top: 8px;
  justify-content: flex-end;
}

.status-dot {
  font-size: 12px;
}

.analysis-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.analysis-title {
  font-weight: 600;
  font-size: 14px;
  margin-right: 8px;
}

.analysis-meta {
  font-size: 12px;
  color: var(--em-text-secondary);
}

.compact-actions {
  margin-top: 10px;
  flex-wrap: wrap;
  gap: 8px;
}

.stats-analysis-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.analysis-inner-tabs :deep(.el-tabs__header) {
  margin-bottom: 8px;
}

.em-card {
  margin-bottom: 8px;
}

.em-hud-form :deep(.el-form-item__label) {
  font-family: var(--em-font-mono);
  font-size: 10px;
  color: var(--em-text-secondary);
}

.glow-btn {
  height: 34px;
}

.hud-sub-btn {
  height: 34px;
}

.inline-btn {
  vertical-align: middle;
}

.hud-tabs :deep(.el-tabs__item) {
  font-family: var(--em-font-mono);
  font-size: 11px;
}

/* Significance comparison form */
.test-form {
  padding-bottom: 12px;
  border-bottom: 1px dashed var(--em-border-dashed);
}

.hud-checkbox-group :deep(.el-checkbox__label) {
  font-family: var(--em-font-mono);
  font-size: 10px;
  color: var(--em-text-regular);
}

.hud-checkbox-group :deep(.el-checkbox__inner) {
  background-color: var(--em-bg-field) !important;
  border-color: var(--em-border-base) !important;
}

.hud-checkbox-group :deep(.el-checkbox__input.is-checked .el-checkbox__inner) {
  background-color: var(--em-color-primary) !important;
  border-color: var(--em-color-primary) !important;
}

.group-n-item {
  margin-right: 12px;
}

.test-warning {
  margin-top: 8px;
}

.test-result-board {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.em-hud-descriptions {
  background-color: var(--em-bg-field) !important;
}
.em-hud-descriptions :deep(.el-descriptions__cell) {
  background-color: var(--em-bg-field) !important;
  border-color: var(--em-border-base) !important;
  color: var(--em-text-primary) !important;
}

.test-section {
  background-color: var(--em-hud-panel-bg);
  border: 1px solid var(--em-panel-inset-border);
  border-radius: var(--em-radius-sm);
  padding: 14px;
}

.test-method-title {
  font-family: var(--em-font-mono);
  font-size: 11px;
  font-weight: bold;
  color: var(--em-color-primary);
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.pulse-dot {
  width: 6px;
  height: 6px;
  background-color: var(--em-color-primary);
  border-radius: 50%;
  box-shadow: none;
  animation: pulse-light 2s infinite;
}

@keyframes pulse-light {
  0% { opacity: 0.4; }
  50% { opacity: 1; }
  100% { opacity: 0.4; }
}

/* Fluorescent significance asterisks */
.p-asterisk {
  font-family: var(--em-font-mono);
  font-size: 11px;
  font-weight: bold;
}
.p-asterisk.p-sig3 {
  color: var(--em-p-sig3-text);
  text-shadow: none;
}
.p-asterisk.p-sig2 {
  color: var(--em-p-sig2-text);
  text-shadow: none;
}
.p-asterisk.p-sig1 {
  color: var(--em-color-success);
  text-shadow: none;
}
.p-asterisk.p-ns {
  color: var(--em-text-placeholder);
}

/* Neon score tag (p-value style kept) */
.p-sig3-sig {
  background-color: var(--em-p-sig3-bg);
  color: var(--em-p-sig3-text);
  border: 1px solid var(--em-p-sig3-border);
}
.p-sig2-sig {
  background-color: var(--em-p-sig2-bg);
  color: var(--em-p-sig2-text);
  border: 1px solid var(--em-p-sig2-border);
}
.p-sig1-sig {
  background-color: var(--em-p-sig1-bg);
  color: var(--em-color-success);
  border: 1px solid var(--em-p-sig1-border);
}
.p-ns-sig {
  background-color: var(--em-p-ns-bg);
  color: var(--em-text-placeholder);
  border: 1px solid var(--em-p-ns-border);
}

.action-row {
  display: flex;
  gap: 12px;
  margin-top: 14px;
}

.summary-waiting {
  padding: 18px;
  border: 1px solid var(--em-border-base);
  background: var(--em-bg-card);
  border-radius: var(--em-radius-md);
}

.summary-waiting-title {
  margin-bottom: 12px;
  color: var(--em-text-primary);
  font-size: 14px;
  font-weight: 650;
}

@media (max-width: 767px) {
  .task-list-head {
    flex-direction: column;
    align-items: stretch;
  }

  .analysis-head {
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }

  .ai-context-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .ctx-actions {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .action-row {
    flex-wrap: wrap;
  }

  .compact-toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .summary-export-toolbar,
  .test-form,
  .pca-toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .test-checkbox-group {
    flex-wrap: wrap;
  }
}
</style>
