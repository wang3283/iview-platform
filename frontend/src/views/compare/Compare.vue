<template>
  <div>
    <div class="em-page-title">{{ $t('compare.pageTitle') }}</div>

    <el-tabs v-model="pageTab" class="em-page-tabs compare-tabs">
      <el-tab-pane :label="$t('compare.tabs.setup')" name="setup">
        <Statistics
          embedded
          forced-tab="manage"
          @task-id-change="onStatsTaskIdChange"
          @start-compare="onStartCompare"
          @summary-created="onSummaryCreated"
        />
      </el-tab-pane>

      <el-tab-pane :label="$t('compare.tabs.detail')" name="detail" :disabled="!activeStatsTaskId">
        <el-empty v-if="!activeStatsTaskId"
                  :description="$t('compare.empty.selectSummary')">
          <el-button type="primary" @click="pageTab = 'setup'">{{ $t('compare.empty.goSetup') }}</el-button>
        </el-empty>
        <Statistics
          v-else
          embedded
          forced-tab="analysis"
          :external-task-id="activeStatsTaskId"
          @task-id-change="onStatsTaskIdChange"
          @start-compare="onStartCompare"
          @summary-created="onSummaryCreated"
        />
      </el-tab-pane>

      <el-tab-pane :label="$t('compare.tabs.result')" name="result" lazy>
        <el-empty v-if="!activeStatsTaskId"
                  :description="$t('compare.empty.needSummary')">
          <el-button type="primary" @click="pageTab = 'setup'">{{ $t('compare.empty.goSetup') }}</el-button>
        </el-empty>

        <template v-else>
          <el-card class="em-card compare-settings-card" shadow="never">
            <div class="panel-head">
              <div class="em-section-title">{{ $t('compare.settings.title') }}</div>
              <el-button type="primary" size="small" :loading="compareRunning" @click="onRun">
                <el-icon><Cpu /></el-icon> {{ $t('compare.settings.runCompare') }}
              </el-button>
            </div>
            <p v-if="activeStatsTaskId" class="current-st-banner">
              {{ $t('compare.settings.currentSummary') }}<code>{{ activeStatsTaskId }}</code>
              <el-button link type="primary" size="small" @click="pageTab = 'detail'">{{ $t('compare.settings.viewDetail') }}</el-button>
            </p>
            <el-form :model="form" inline size="small" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '110px' : '88px'" class="compare-form">
              <el-form-item :label="$t('compare.settings.dataLevel')">
                <el-radio-group v-model="form.data_level" @change="syncAggregateLevel">
                  <el-radio-button value="object">{{ $t('compare.settings.levelObject') }}</el-radio-button>
                  <el-radio-button value="image">{{ $t('compare.settings.levelImage') }}</el-radio-button>
                </el-radio-group>
              </el-form-item>
              <el-form-item :label="$t('compare.settings.testMethod')">
                <el-select v-model="form.statistical_method" style="width: 200px">
                  <el-option :label="$t('compare.settings.tTest')" value="t_test" />
                  <el-option :label="$t('compare.settings.mannWhitney')" value="mann_whitney" />
                  <el-option :label="$t('compare.settings.anovaTukey')" value="multi_comparison" />
                  <el-option :label="$t('compare.settings.kruskalDunn')" value="kruskal" />
                </el-select>
              </el-form-item>
              <el-form-item :label="$t('compare.settings.adjustMethod')" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '230px' : '88px'">
                <el-select v-model="form.adjust_method" style="width: 140px">
                  <el-option label="Holm" value="holm" />
                  <el-option label="Bonferroni" value="bonferroni" />
                  <el-option label="FDR (BH)" value="fdr_bh" />
                  <el-option :label="$t('compare.stats.noCorrection')" value="none" />
                </el-select>
              </el-form-item>
            </el-form>
            <div v-if="groupTags.length" class="group-tags-row">
              <span class="group-tags-label">{{ $t('compare.settings.groupsFromSummary') }}</span>
              <el-tag v-for="g in groupTags" :key="g.name" size="small" class="group-tag">
                {{ g.name }} · {{ g.count }} {{ $t('compare.settings.imagesUnit') }}
              </el-tag>
            </div>
            <el-alert v-else type="warning" show-icon :closable="false" class="group-empty-hint">
              {{ $t('compare.settings.noGroups') }}
            </el-alert>
            <div class="metric-pick-row">
              <span class="metric-pick-label">{{ $t('compare.settings.metrics') }}</span>
              <el-checkbox-group v-model="selectedMetrics" class="metric-check-group">
                <el-checkbox v-for="m in morphMetricOptions" :key="m.value"
                             :label="m.value">{{ m.label }}</el-checkbox>
              </el-checkbox-group>
            </div>
            <p class="level-hint">{{ dataLevelHint }}</p>
            <div v-if="taskId" class="compare-run-row">
              <span v-if="taskId" class="current-cmp-hint">
                {{ $t('compare.settings.currentCompare') }} <code>{{ taskId }}</code>
              </span>
            </div>
          </el-card>

          <el-empty v-if="!taskId" :description="$t('compare.empty.runCompare')" />

          <template v-if="taskId">
            <el-card class="em-card chart-main-card" shadow="never">
              <div class="panel-head chart-panel-head">
                <div class="em-section-title">
                  {{ $t('compare.chart.title') }}
                  <span v-if="aggregateAgg" class="em-muted result-sub">
                    {{ aggregateTargetLabel }} · {{ morphMetricLabel(aggregateCtrl.metric) }}
                  </span>
                </div>
                <el-button size="small" @click="onExportCurrentPng">
                  <el-icon><Picture /></el-icon> {{ $t('compare.chart.exportPng') }}
                </el-button>
              </div>
              <el-alert v-if="aggregateEmptyGroupHint" class="compare-data-hint"
                        :title="aggregateEmptyGroupHint" type="warning"
                        show-icon :closable="false" />
              <div class="aggregate-toolbar">
                <el-select v-model="aggregateCtrl.chart_type" size="small" style="width: 150px"
                           @change="onAggregateRefresh">
                  <el-option v-for="o in aggregateChartOptions" :key="o.value"
                             :label="o.label" :value="o.value" />
                </el-select>
                <el-select v-model="aggregateCtrl.target_code" size="small" style="width: 140px"
                           :placeholder="$t('compare.chart.detectClass')" @change="onAggregateRefresh">
                  <el-option :label="$t('compare.chart.allTargets')" value="__all_targets__" />
                  <el-option v-for="t in targetOptions" :key="t.code"
                             :label="classLabel(t.code)" :value="t.code" />
                </el-select>
                <el-select v-model="aggregateCtrl.metric" size="small" style="width: 160px"
                           @change="onAggregateRefresh">
                  <el-option v-for="m in chartMetricOptions" :key="m.value"
                             :label="m.label" :value="m.value" />
                </el-select>
                <el-select v-model="aggregateCtrl.stat_method" size="small" style="width: 130px"
                           @change="onAggregateRefresh">
                  <el-option :label="$t('compare.chart.aggregateTTest')" value="t_test" />
                  <el-option :label="$t('compare.settings.mannWhitney')" value="mann_whitney" />
                  <el-option :label="$t('compare.chart.tukey')" value="multi_comparison" />
                  <el-option :label="$t('compare.settings.kruskalDunn')" value="kruskal" />
                </el-select>
                <el-button type="primary" size="small" :loading="aggregateLoading"
                           @click="onAggregateRefresh">
                  {{ $t('compare.chart.refresh') }}
                </el-button>
              </div>
              <div v-if="aggregateLoading" class="chart-loading">{{ $t('compare.chart.loading') }}</div>
              <EChartsWrapper v-else-if="aggregateUsesEcharts"
                              ref="aggregateEchartsRef"
                              :option="aggregateEchartsOption"
                              height="380px"
                              class="actual-plot" />
              <el-empty
                v-else-if="aggregateChart && aggregateChart.engine && aggregateChart.engine !== 'echarts'"
                :description="$t('compare.gallery.echartsOnlyHint')"
                :image-size="64"
              />
              <div v-if="aggregateUnitLine" class="em-muted aggregate-unit-line">{{ aggregateUnitLine }}</div>
              <el-alert v-for="(w, wi) in aggregateWarnings" :key="'w' + wi" class="compare-data-hint"
                        :title="w" type="warning" :closable="false" show-icon />
              <div v-if="aggregateStatsRows.length" class="aggregate-stats">
                <div class="em-section-title" style="margin-top: 12px">{{ $t('compare.chart.sigSummary') }}</div>
                <el-table :data="aggregateStatsRows" stripe size="small">
                  <el-table-column prop="group_a" :label="$t('compare.chart.groupA')" />
                  <el-table-column prop="group_b" :label="$t('compare.chart.groupB')" />
                  <el-table-column prop="method" :label="$t('compare.chart.method')" width="100">
                    <template #default="s">{{ compareMethodLabel(s.row.method) }}</template>
                  </el-table-column>
                  <el-table-column prop="p_value" :label="$t('compare.chart.pValue')" width="110">
                    <template #default="s">{{ fmtP(s.row.p_value) }}</template>
                  </el-table-column>
                  <el-table-column prop="p_adjusted" :label="$t('compare.chart.adjP')" width="120">
                    <template #default="s">
                      <span :class="{ 'sig-glowing': s.row.p_adjusted < 0.05 }">
                        {{ fmtNum(s.row.p_adjusted, 5) }}
                      </span>
                    </template>
                  </el-table-column>
                  <el-table-column :label="$t('compare.chart.colN')" width="90">
                    <template #default="s">{{ s.row.n_a ?? '-' }} / {{ s.row.n_b ?? '-' }}</template>
                  </el-table-column>
                  <el-table-column prop="label" :label="$t('compare.chart.significance')" width="80">
                    <template #default="s">
                      <span class="sig-badge" :class="sigClass(s.row.label)">{{ s.row.label || 'ns' }}</span>
                    </template>
                  </el-table-column>
                </el-table>
              </div>
            </el-card>

            <CompareGallery ref="compareGalleryRef"
                            :task-id="taskId"
                            :statistics-task-id="activeStatsTaskId"
                            :aggregate-ctrl="aggregateCtrl"
                            :selected-metrics="selectedMetrics" />

            <el-card class="em-card" shadow="never">
              <div class="em-section-title">{{ $t('compare.chart.fullTestsTitle') }}</div>
              <el-table :data="tests" stripe size="small">
                <el-table-column prop="metric_name" :label="$t('compare.chart.colMetric')">
                  <template #default="s">{{ morphMetricLabel(s.row.metric_name) }}</template>
                </el-table-column>
                <el-table-column prop="class_name" :label="$t('compare.chart.colClass')" width="110">
                  <template #default="s">{{ s.row.class_name ? classLabel(s.row.class_name) : '-' }}</template>
                </el-table-column>
                <el-table-column prop="group_a" :label="$t('compare.chart.groupA')" />
                <el-table-column prop="group_b" :label="$t('compare.chart.groupB')" />
                <el-table-column prop="method" :label="$t('compare.chart.colTest')" width="110">
                  <template #default="s">{{ compareMethodLabel(s.row.method) }}</template>
                </el-table-column>
                <el-table-column prop="p_value" :label="$t('compare.chart.pValue')" width="110">
                  <template #default="s">{{ fmtP(s.row.p_value) }}</template>
                </el-table-column>
                <el-table-column prop="adjusted_p_value" :label="$t('compare.chart.adjP')" width="120">
                  <template #default="s">
                    <span :class="{ 'sig-glowing': s.row.adjusted_p_value < 0.05 }">
                      {{ fmtP(s.row.adjusted_p_value) }}
                    </span>
                  </template>
                </el-table-column>
                <el-table-column prop="adjust_method" :label="$t('compare.chart.colAdjust')" width="110">
                  <template #default="s">{{ s.row.adjust_method || '-' }}<span v-if="s.row.family_size"> (k={{ s.row.family_size }})</span></template>
                </el-table-column>
                <el-table-column prop="stat_unit" :label="$t('compare.chart.colUnit')" width="100">
                  <template #default="s">{{ unitLabel(s.row.stat_unit) }}</template>
                </el-table-column>
                <el-table-column :label="$t('compare.chart.colN')" width="80">
                  <template #default="s">{{ s.row.n_a ?? '-' }} / {{ s.row.n_b ?? '-' }}</template>
                </el-table-column>
                <el-table-column prop="significance" :label="$t('compare.chart.significance')" width="88">
                  <template #default="s">
                    <span class="sig-badge" :class="sigClass(s.row.significance || pToLabel(s.row.adjusted_p_value ?? s.row.p_value))">
                      {{ s.row.significance || pToLabel(s.row.adjusted_p_value ?? s.row.p_value) }}
                    </span>
                  </template>
                </el-table-column>
              </el-table>
              <div class="em-flex action-row" style="margin-top: 14px">
                <el-button type="primary" @click="onExportExcel">
                  <el-icon><Download /></el-icon> {{ $t('compare.exportActions.excel') }}
                </el-button>
                <el-button @click="onExportCsv">
                  <el-icon><Download /></el-icon> {{ $t('compare.exportActions.csv') }}
                </el-button>
                <el-button @click="onExportPng">
                  <el-icon><Picture /></el-icon> {{ $t('compare.exportActions.pngAll') }}
                </el-button>
                <el-button :loading="pdfExporting" @click="onExportPdfReport">
                  <el-icon><Document /></el-icon> {{ $t('compare.exportActions.pdfPage') }}
                </el-button>
              </div>
            </el-card>

          </template>
        </template>
      </el-tab-pane>

      <el-tab-pane :label="$t('compare.tabs.history')" name="history" lazy>
        <el-card class="em-card compare-history-card" shadow="never" v-loading="historyLoading">
          <div class="panel-head">
            <div class="em-section-title">{{ $t('compare.history.title') }}</div>
          </div>
          <div class="history-toolbar">
            <el-checkbox v-model="historyFilterByStats" @change="fetchCompareHistory(1)">
              {{ $t('compare.history.filterByStats') }}
              <span v-if="activeStatsTaskId" class="history-filter-hint">
                (<code>{{ activeStatsTaskId }}</code>)
              </span>
            </el-checkbox>
            <div class="history-toolbar-actions">
              <el-button size="small" @click="fetchCompareHistory()">{{ $t('compare.history.refresh') }}</el-button>
              <el-button size="small" type="danger" plain
                         :disabled="!selectedHistoryIds.length"
                         :loading="historyDeleteLoading"
                         @click="onBatchDeleteHistory">
                {{ $t('compare.history.deleteSelected', { count: selectedHistoryIds.length }) }}
              </el-button>
            </div>
          </div>
          <el-table ref="historyTableRef" :data="historyList" stripe size="small"
                    class="history-table" row-key="comparison_task_id"
                    @selection-change="onHistorySelectionChange">
            <el-table-column type="selection" width="42" />
            <template #empty>
              <span v-if="historyFilterByStats && activeStatsTaskId">
                {{ $t('compare.history.emptyFiltered') }}
              </span>
              <span v-else>{{ $t('compare.history.emptyAll') }}</span>
            </template>
            <el-table-column prop="comparison_task_id" :label="$t('compare.history.cmpId')" min-width="168" show-overflow-tooltip />
            <el-table-column prop="statistics_task_id" :label="$t('compare.history.statsId')" min-width="168" show-overflow-tooltip />
            <el-table-column :label="$t('compare.history.testMethod')" width="120">
              <template #default="scope">
                {{ compareMethodLabel(scope.row.statistical_method) }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('compare.history.dataLevel')" width="96">
              <template #default="scope">
                {{ historyUnitText(scope.row) }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('compare.history.status')" width="88">
              <template #default="scope">
                <span :class="'status-dot status-' + (scope.row.status || '')">
                  {{ compareStatusLabel(scope.row.status) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('compare.history.createdAt')" width="160" show-overflow-tooltip>
              <template #default="scope">
                {{ formatDatetime(scope.row.created_at) }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('compare.history.actions')" width="108" fixed="right">
              <template #default="scope">
                <el-button link type="primary" size="small" @click="openHistoryCompare(scope.row)">
                  {{ $t('compare.history.viewResult') }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          <el-pagination v-model:current-page="historyPage" v-model:page-size="historyPageSize"
                         :total="historyTotal" :page-sizes="[10, 20, 50]"
                         layout="total, sizes, prev, pager, next"
                         size="small" class="history-pagination"
                         @size-change="fetchCompareHistory(1)"
                         @current-change="fetchCompareHistory" />
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script>
import EChartsWrapper from '../../components/charts/EChartsWrapper.vue'
import CompareGallery from '../../components/compare/CompareGallery.vue'
import Statistics from '../statistics/Statistics.vue'
import { formatMetric, formatPValue } from '../../utils/format.js'
import { openMediaDownload } from '../../utils/download.js'
import { classLabel } from '../../utils/classLabel.js'
import {
  MORPHOMETRY_METRICS,
  DEFAULT_COMPARE_METRICS,
  morphMetricLabel
} from '../../utils/morphMetrics.js'
import {
  COMPARE_GROUP_CHART_TYPES,
  COMPARE_MAIN_EXTRA_TYPES,
  chartTypeOptions
} from '../../utils/compareChartTypes.js'
import { getLocale, LOCALE_CHANGE_EVENT } from '../../utils/locale.js'
import { translateStatWarnings } from '../../utils/statWarnings.js'

export default {
  name: 'Compare',
  components: { EChartsWrapper, CompareGallery, Statistics },
  data () {
    return {
      pageTab: 'setup',
      activeStatsTaskId: '',
      statsTaskOptions: [],
      loadedGroups: {},
      selectedMetrics: DEFAULT_COMPARE_METRICS.slice(),
      form: {
        statistical_method: 't_test',
        data_level: 'image',
        adjust_method: 'holm'
      },
      compareRunning: false,
      taskId: '',
      tests: [],
      targetOptions: [],
      aggregateLoading: false,
      aggregateAgg: null,
      aggregateChart: { engine: 'echarts', config: {} },
      aggregateCtrl: {
        chart_type: 'scatter_bar',
        target_code: '',
        metric: 'area_real_um2',
        stat_method: 't_test',
        level: 'image',
        adjust_method: 'holm'
      },
      historyList: [],
      historyLoading: false,
      historyPage: 1,
      historyPageSize: 20,
      historyTotal: 0,
      historyFilterByStats: false,
      selectedHistoryIds: [],
      historyDeleteLoading: false,
      pdfExporting: false
    }
  },
  computed: {
    groupTags () {
      const groups = this.loadedGroups || {}
      return Object.keys(groups).map((name) => ({
        name,
        count: (groups[name] || []).length
      }))
    },
    morphMetricOptions () {
      return MORPHOMETRY_METRICS.map((m) => ({
        value: m.value,
        label: morphMetricLabel(m.value)
      }))
    },
    chartMetricOptions () {
      const picked = new Set(this.selectedMetrics || [])
      return this.morphMetricOptions.filter((m) => picked.has(m.value))
    },
    aggregateChartOptions () {
      return chartTypeOptions(
        this.$t.bind(this),
        COMPARE_GROUP_CHART_TYPES.concat(COMPARE_MAIN_EXTRA_TYPES)
      )
    },
    aggregateStatsRows () {
      const stats = this.aggregateAgg && this.aggregateAgg.stats
      if (!stats) return []
      return (stats.pairwise || []).concat(
        (stats.omnibus || []).map((o) => ({
          group_a: '—',
          group_b: '—',
          method: o.method,
          p_value: o.p_value,
          p_adjusted: o.p_adjusted,
          n_a: o.n_a,
          label: o.label
        }))
      )
    },
    /** Description line for the statistical unit and per-group n */
    aggregateUnitLine () {
      const stats = this.aggregateAgg && this.aggregateAgg.stats
      if (!stats || !stats.stat_unit) return ''
      const ns = (stats.groups || []).map((g) => `${g.name}: n=${g.n}`).join(', ')
      return this.$t('compare.chart.unitLine', {
        unit: this.unitLabel(stats.stat_unit),
        adjust: stats.adjust_method || '-',
        ns
      })
    },
    /** Warnings such as statistical unit fallback and insufficient sample size */
    aggregateWarnings () {
      const stats = this.aggregateAgg && this.aggregateAgg.stats
      // Backend warnings are in Chinese; the English UI translates them by pattern
      return translateStatWarnings((...a) => this.$t(...a), this.$i18n.locale, (stats && stats.warnings) || [])
    },
    dataLevelHint () {
      if (this.form.data_level === 'image') {
        return this.$t('compare.settings.dataLevelHintImage')
      }
      return this.$t('compare.settings.dataLevelHintObject')
    },
    aggregateTargetLabel () {
      const tc = (this.aggregateAgg && this.aggregateAgg.target_code)
        || this.aggregateCtrl.target_code
        || ''
      return classLabel(tc)
    },
    aggregateEmptyGroupHint () {
      const gv = this.aggregateAgg && this.aggregateAgg.group_values
      if (!gv || typeof gv !== 'object') return ''
      const empty = []
      const tc = this.aggregateAgg.target_code
      if (tc === '__all_targets__') {
        Object.keys(gv).forEach((target) => {
          const inner = gv[target] || {}
          Object.keys(inner).forEach((g) => {
            if (!inner[g] || !inner[g].length) {
              empty.push(`${classLabel(target)}·${g}`)
            }
          })
        })
      } else {
        Object.keys(gv).forEach((g) => {
          if (!gv[g] || !gv[g].length) empty.push(g)
        })
      }
      if (!empty.length) return ''
      return this.$t('compare.aggregateEmptyGroups', { groups: empty.join(', ') })
    },
    /** The aggregate main chart uses ECharts (including radar/heatmap/density etc.) */
    aggregateUsesEcharts () {
      const ch = this.aggregateChart
      return !!(ch && ch.engine === 'echarts' && ch.config
        && Array.isArray(ch.config.series) && ch.config.series.length)
    },
    /** Strip engine, then hand over to EChartsWrapper */
    aggregateEchartsOption () {
      const ch = this.aggregateChart
      if (!ch || ch.engine !== 'echarts' || !ch.config) return null
      const opt = { ...ch.config }
      delete opt.engine
      return opt
    }
  },
  mounted () {
    this.syncPageTabFromRoute()
    const routeTab = String(this.$route.query.tab || '').trim()
    const hasSummary = !!(this.$route.query.statistics_task_id || '').trim()
    const stayOnDetailOrResult = hasSummary
      || routeTab === 'detail' || routeTab === 'result' || routeTab === 'analysis'
    if (this.$route.query.group_set_id && !stayOnDetailOrResult) {
      this.pageTab = 'setup'
    } else if (!stayOnDetailOrResult
      && (this.$route.query.analysis_task_id
        || this.$route.query.annotation_task_id)) {
      this.pageTab = 'setup'
    }
    if (this.$route.query.comparison_task_id) {
      this.taskId = String(this.$route.query.comparison_task_id)
      this.pageTab = 'result'
    }
    if (this.$route.query.statistics_task_id) {
      this.activeStatsTaskId = String(this.$route.query.statistics_task_id)
    }
    if (this.pageTab === 'history') {
      this.fetchCompareHistory()
    }
    this.fetchStatsTasks().then(() => {
      if (this.taskId) {
        // Read the task's own data level / test method first, then draw the chart (avoids recomputing with the page default image)
        return this.adoptTaskSettings(this.taskId)
          .then(() => this.fetch())
          .then(() => this.loadAggregateChart())
          .then(() => this.resolveActiveStatsTaskId())
          .then(() => this.callGalleryBuild())
      }
      return null
    })
    window.addEventListener(LOCALE_CHANGE_EVENT, this.onLocaleOrThemeChange)
    window.addEventListener('emview-theme-change', this.onLocaleOrThemeChange)
  },
  beforeUnmount () {
    window.removeEventListener(LOCALE_CHANGE_EVENT, this.onLocaleOrThemeChange)
    window.removeEventListener('emview-theme-change', this.onLocaleOrThemeChange)
  },
  watch: {
    '$route.query.tab' () {
      this.syncPageTabFromRoute()
      if (this.pageTab === 'history') {
        this.fetchCompareHistory()
      }
    },
    pageTab (val) {
      if (val === 'history') {
        this.fetchCompareHistory()
        return
      }
      if (val === 'detail') {
        if (this.activeStatsTaskId) {
          this.loadStatsContext(this.activeStatsTaskId)
        }
        this.syncStatsRouteQuery()
        return
      }
      if (val === 'result') {
        this.syncStatsRouteQuery()
        if (this.taskId) {
          this.syncResultRouteQuery()
          this.ensureResultCharts()
        }
      }
    }
  },
  methods: {
    fmtNum: formatMetric,
    fmtP: formatPValue,
    classLabel,
    morphMetricLabel,
    pToLabel (p) {
      if (p == null) return 'ns'
      if (p < 0.001) return '***'
      if (p < 0.01) return '**'
      if (p < 0.05) return '*'
      return 'ns'
    },
    syncPageTabFromRoute () {
      const tab = String(this.$route.query.tab || '').trim()
      const mapLegacy = {
        component: 'result',
        list: 'result',
        create: 'result',
        summary: 'setup',
        analysis: 'detail'
      }
      const resolved = mapLegacy[tab] || tab
      const allowed = ['setup', 'detail', 'result', 'history']
      if (allowed.includes(resolved)) {
        this.pageTab = resolved
      }
    },
    /** One-time jump parameters (auto-created summary etc.); remove from the URL after leaving the summary settings */
    stripOneShotRouteFlags (nextQuery) {
      const q = nextQuery || { ...this.$route.query }
      delete q.ensure_summary
      if (this.pageTab !== 'setup') {
        delete q.open_groups
      }
      return q
    },
    /** Write the summary task ID / tab to the URL, so the summary detail reopens after refresh */
    syncStatsRouteQuery () {
      const sid = (this.activeStatsTaskId || '').trim()
      let nextQuery = this.stripOneShotRouteFlags({ ...this.$route.query })
      if (sid) {
        nextQuery.statistics_task_id = sid
      } else {
        delete nextQuery.statistics_task_id
      }
      if (this.pageTab === 'detail') {
        nextQuery.tab = 'detail'
      } else if (this.pageTab === 'result') {
        nextQuery.tab = 'result'
      } else if (nextQuery.tab === 'detail' || nextQuery.tab === 'analysis') {
        delete nextQuery.tab
      }
      const curSid = String(this.$route.query.statistics_task_id || '')
      const curTab = String(this.$route.query.tab || '')
      if (curSid === (nextQuery.statistics_task_id || '') && curTab === (nextQuery.tab || '')) {
        return
      }
      this.$router.replace({ path: this.$route.path, query: nextQuery }).catch(() => {})
    },
    /** Write the comparison result tab to the URL (comparison task ID + summary task ID) */
    syncResultRouteQuery () {
      const cmpId = (this.taskId || '').trim()
      const sid = (this.activeStatsTaskId || '').trim()
      const nextQuery = this.stripOneShotRouteFlags({ ...this.$route.query })
      nextQuery.tab = 'result'
      if (cmpId) {
        nextQuery.comparison_task_id = cmpId
      } else {
        delete nextQuery.comparison_task_id
      }
      if (sid) {
        nextQuery.statistics_task_id = sid
      } else {
        delete nextQuery.statistics_task_id
      }
      const curCmp = String(this.$route.query.comparison_task_id || '')
      const curSid = String(this.$route.query.statistics_task_id || '')
      const curTab = String(this.$route.query.tab || '')
      if (curCmp === (nextQuery.comparison_task_id || '') &&
          curSid === (nextQuery.statistics_task_id || '') &&
          curTab === (nextQuery.tab || '')) {
        return
      }
      this.$router.replace({ path: this.$route.path, query: nextQuery }).catch(() => {})
    },
    formatDatetime (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    /**
     * Test method display name
     * @param {string} method t_test / mann_whitney / anova / kruskal / tukey / dunn / multi_comparison
     */
    compareMethodLabel (method) {
      if (method === 'multi_comparison') return this.$t('compare.settings.anovaTukey')
      const key = `compare.stats.testMethods.${method}`
      const label = this.$t(key)
      return label === key ? (method || '-') : label
    },
    /**
     * Statistical unit display name
     * @param {string} unit replicate / image / object
     */
    unitLabel (unit) {
      if (!unit) return '-'
      const key = `compare.units.${unit}`
      const label = this.$t(key)
      return label === key ? unit : label
    },
    /**
     * History table "statistical unit" column: prefer the stored unit codes shown in the current language, then fall back to the requested level
     * @param {object} row comparison task row
     */
    historyUnitText (row) {
      const codes = (row && row.stat_unit_codes) || []
      if (codes.length) return codes.map((c) => this.unitLabel(c)).join(', ')
      return this.compareLevelLabel(row && row.data_level)
    },
    compareLevelLabel (level) {
      if (level === 'object') return this.$t('compare.settings.levelObject')
      if (level === 'image') return this.$t('compare.settings.levelImage')
      return level || '-'
    },
    compareStatusLabel (status) {
      const key = `compare.statsTaskStatus.${status}`
      const label = this.$t(key)
      return label === key ? (status || '-') : label
    },
    /** Fetch the historical comparison task list by page */
    fetchCompareHistory (page) {
      if (page) this.historyPage = page
      this.historyLoading = true
      const params = {
        page: this.historyPage,
        page_size: this.historyPageSize
      }
      if (this.historyFilterByStats && this.activeStatsTaskId) {
        params.statistics_task_id = this.activeStatsTaskId
      }
      return this.$api.compare.listTasks(params)
        .then((r) => {
          const data = (r && r.data) || {}
          this.historyList = data.items || []
          this.historyTotal = data.total || 0
        })
        .catch(() => {
          this.historyList = []
          this.historyTotal = 0
        })
        .finally(() => { this.historyLoading = false })
    },
    onHistorySelectionChange (rows) {
      this.selectedHistoryIds = (rows || [])
        .map((r) => r.comparison_task_id)
        .filter(Boolean)
    },
    clearHistorySelection () {
      this.selectedHistoryIds = []
      const ref = this.$refs.historyTableRef
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    onBatchDeleteHistory () {
      if (!this.selectedHistoryIds.length) return
      this.$confirm(
        this.$t('compare.history.confirmDelete', { count: this.selectedHistoryIds.length }),
        this.$t('compare.history.warnTitle'),
        { type: 'warning' }
      ).then(() => {
        this.historyDeleteLoading = true
        return this.$api.compare.batchDeleteTasks({
          comparison_task_ids: this.selectedHistoryIds
        })
      }).then((r) => {
        const n = (r && r.data && r.data.affected) || 0
        this.$message.success(this.$t('compare.messages.compareDeleted', { n }))
        if (this.taskId && this.selectedHistoryIds.indexOf(this.taskId) >= 0) {
          this.taskId = ''
          this.tests = []
          this.aggregateAgg = null
          this.aggregateChart = { engine: 'echarts', config: {} }
        }
        this.clearHistorySelection()
        return this.fetchCompareHistory(this.historyPage)
      }).catch(() => {}).finally(() => { this.historyDeleteLoading = false })
    },
    /** Open the comparison result tab from history and load the charts */
    openHistoryCompare (row) {
      if (!row || !row.comparison_task_id) return
      this.taskId = row.comparison_task_id
      if (row.statistics_task_id) {
        this.activeStatsTaskId = row.statistics_task_id
      }
      if (row.data_level) {
        this.form.data_level = row.data_level
        this.syncAggregateLevel()
      }
      if (row.statistical_method) {
        this.form.statistical_method = row.statistical_method
      }
      this.pageTab = 'result'
      this.syncResultRouteQuery()
      const ctxPromise = row.statistics_task_id
        ? Promise.resolve(this.loadStatsContext(row.statistics_task_id))
        : Promise.resolve()
      return ctxPromise
        .then(() => this.resolveActiveStatsTaskId())
        .then(() => this.fetch())
        .then(() => this.$api.compare.listTargets(this.taskId, { lang: getLocale() }))
        .then((r) => {
          this.targetOptions = (r && r.data) || []
          if (!this.aggregateCtrl.target_code && this.targetOptions.length) {
            this.aggregateCtrl.target_code = this.targetOptions[0].code
          }
          return Promise.all([
            this.loadAggregateChart(),
            this.callGalleryBuild()
          ])
        })
    },
    /**
     * When going directly to a comparison task, adopt that task's own data level and test method
     * @param {string} taskId comparison task ID
     */
    adoptTaskSettings (taskId) {
      return this.$api.compare.listTasks({ comparison_task_id: taskId, page: 1, page_size: 1 })
        .then((r) => {
          const row = ((r && r.data && r.data.items) || [])[0]
          if (!row) return
          if (row.data_level) this.form.data_level = row.data_level
          if (row.statistical_method) this.form.statistical_method = row.statistical_method
          if (row.statistics_task_id && !this.activeStatsTaskId) {
            this.activeStatsTaskId = row.statistics_task_id
          }
          this.syncAggregateLevel()
        })
        .catch(() => {})
    },
    /** Look up the summary ST from the comparison task (only when the URL carries CMP) */
    resolveActiveStatsTaskId () {
      const sid = (this.activeStatsTaskId || '').trim()
      if (sid) return Promise.resolve(sid)
      const cmp = (this.taskId || '').trim()
      if (!cmp) return Promise.resolve('')
      return this.$api.compare.listTasks({ page: 1, page_size: 100 })
        .then((r) => {
          const items = (r && r.data && r.data.items) || []
          const hit = items.find((t) => t.comparison_task_id === cmp)
          if (hit && hit.statistics_task_id) {
            this.activeStatsTaskId = hit.statistics_task_id
            return hit.statistics_task_id
          }
          return ''
        })
        .catch(() => '')
    },
    /** Call the atlas child component to generate charts */
    callGalleryBuild () {
      const ref = this.$refs.compareGalleryRef
      if (ref && ref.buildGalleryCharts) {
        return ref.buildGalleryCharts()
      }
      return Promise.resolve()
    },
    /** Comparison result tab: load the main chart + atlas (fetched on direct URL access or tab switch) */
    ensureResultCharts () {
      if (!this.taskId) return Promise.resolve()
      const gRef = this.$refs.compareGalleryRef
      const hasGallery = gRef && gRef.galleryItems && gRef.galleryItems.length
      if (this.aggregateAgg && hasGallery) {
        return Promise.resolve()
      }
      return this.resolveActiveStatsTaskId()
        .then(() => this.fetch())
        .then(() => this.$api.compare.listTargets(this.taskId, { lang: getLocale() }))
        .then((r) => {
          this.targetOptions = (r && r.data) || []
          if (!this.aggregateCtrl.target_code && this.targetOptions.length) {
            this.aggregateCtrl.target_code = this.targetOptions[0].code
          }
          return Promise.all([
            this.loadAggregateChart(),
            this.callGalleryBuild()
          ])
        })
        .catch(() => {})
    },
    fetchStatsTasks () {
      return this.$api.statistics.listTasks({ page: 1, page_size: 100 })
        .then((r) => {
          this.statsTaskOptions = (r && r.data && r.data.items) || []
          const sid = (this.activeStatsTaskId || '').trim()
          if (!sid) return
          const hit = (this.statsTaskOptions || []).find(
            (t) => t.statistics_task_id === sid
          )
          if (hit) {
            this.loadStatsContext(sid)
            return
          }
          // The current task may not be in the first-page list; query by exact ID to avoid wrongly clearing activeStatsTaskId
          return this.$api.statistics.listTasks({ keyword: sid, page: 1, page_size: 5 })
            .then((resp) => {
              const items = (resp && resp.data && resp.data.items) || []
              const row = items.find((t) => t.statistics_task_id === sid)
              if (row) {
                const exists = (this.statsTaskOptions || []).some(
                  (t) => t.statistics_task_id === sid
                )
                if (!exists) {
                  this.statsTaskOptions = [row].concat(this.statsTaskOptions || [])
                }
                this.loadStatsContext(sid)
                return
              }
              this.activeStatsTaskId = ''
              this.loadedGroups = {}
            })
        })
    },
    onStatsTaskIdChange (id) {
      const val = (id || '').trim()
      if (val && val !== this.activeStatsTaskId) {
        this.activeStatsTaskId = val
        this.loadStatsContext(val)
        this.syncStatsRouteQuery()
      }
    },
    /** Whether the group dict has at least one group containing image_id */
    hasUsableGroups (groups) {
      const g = groups || {}
      return Object.keys(g).some((name) => Array.isArray(g[name]) && g[name].length > 0)
    },
    /** Convert the analysis.taskGroups response to group_config */
    normalizeGroupConfigFromApi (data) {
      const groupOpts = (data && data.groups) || []
      const imageGroups = (data && data.image_groups) || {}
      const cfg = {}
      groupOpts.forEach((g) => {
        const gname = (g.group_name || '').trim()
        if (!gname) return
        const ids = []
        Object.keys(imageGroups).forEach((imgId) => {
          const info = imageGroups[imgId]
          if (info && info.group_name === gname) ids.push(imgId)
        })
        if (ids.length) cfg[gname] = ids
      })
      return cfg
    },
    /** Read the summary task groups; fall back to the AI task experiment groups when the groups are empty shells */
    loadStatsContext (stId) {
      const sid = (stId || '').trim()
      if (!sid) return Promise.resolve()
      const row = (this.statsTaskOptions || []).find((t) => t.statistics_task_id === sid)
      const applyGroups = (groups, analysisTaskId) => {
        if (this.hasUsableGroups(groups)) {
          this.loadedGroups = groups
          return Promise.resolve()
        }
        const aid = (analysisTaskId || '').trim()
        // Read task groups only for AI tasks, so annotation tasks do not report "analysis task does not exist"
        if (!aid || !/^AI-/i.test(aid)) {
          this.loadedGroups = groups || {}
          return Promise.resolve()
        }
        return this.$api.analysis.taskGroups(aid)
          .then((r) => {
            const cfg = this.normalizeGroupConfigFromApi((r && r.data) || {})
            this.loadedGroups = this.hasUsableGroups(cfg) ? cfg : (groups || {})
          })
          .catch(() => {
            this.loadedGroups = groups || {}
          })
      }
      if (row) {
        return applyGroups(row.groups, row.analysis_task_id)
      }
      return this.$api.statistics.listTasks({ keyword: sid, page: 1, page_size: 5 })
        .then((r) => {
          const items = (r && r.data && r.data.items) || []
          const hit = items.find((t) => t.statistics_task_id === sid)
          if (hit) {
            const exists = (this.statsTaskOptions || []).some(
              (t) => t.statistics_task_id === sid
            )
            if (!exists) {
              this.statsTaskOptions = [hit].concat(this.statsTaskOptions || [])
            }
            return applyGroups(hit.groups, hit.analysis_task_id)
          }
          this.loadedGroups = {}
          return Promise.resolve()
        })
    },
    onSummaryCreated (payload) {
      const stId = (payload && payload.statistics_task_id) || ''
      if (stId) {
        this.activeStatsTaskId = stId
        this.fetchStatsTasks().then(() => this.loadStatsContext(stId))
      } else {
        this.fetchStatsTasks()
      }
      if (this.pageTab !== 'result') {
        this.pageTab = 'detail'
      }
      this.syncStatsRouteQuery()
    },
    onStartCompare (payload) {
      const stId = (payload && payload.statistics_task_id) || this.activeStatsTaskId
      if (stId) {
        this.activeStatsTaskId = stId
      }
      this.pageTab = 'result'
      this.syncStatsRouteQuery()
      this.syncResultRouteQuery()
      Promise.resolve(stId ? this.loadStatsContext(stId) : null)
    },
    syncAggregateLevel () {
      this.aggregateCtrl.level = this.form.data_level
      this.aggregateCtrl.adjust_method = this.form.adjust_method
      this.aggregateCtrl.stat_method = this.form.statistical_method
    },
    sigClass (label) {
      if (label === '***') return 'danger-sig'
      if (label === '**') return 'warning-sig'
      if (label === '*') return 'success-sig'
      return 'regular-sig'
    },
    loadAggregateChart () {
      if (!this.taskId) return Promise.resolve()
      this.aggregateLoading = true
      return this.$api.compare.listTargets(this.taskId, { lang: getLocale() })
        .then((r) => {
          this.targetOptions = (r && r.data) || []
          if (!this.aggregateCtrl.target_code && this.targetOptions.length) {
            this.aggregateCtrl.target_code = this.targetOptions[0].code
          }
          return this.$api.compare.aggregate(this.taskId, {
            chart_type: this.aggregateCtrl.chart_type,
            metric: this.aggregateCtrl.metric,
            level: this.aggregateCtrl.level,
            target_code: this.aggregateCtrl.target_code || undefined,
            stat_method: this.aggregateCtrl.stat_method,
            adjust_method: this.aggregateCtrl.adjust_method,
            locale: getLocale()
          })
        })
        .then((r) => {
          const data = (r && r.data) || {}
          this.aggregateAgg = data
          this.aggregateChart = {
            engine: data.chart_engine || 'echarts',
            config: data.chart_config || {}
          }
          if (data.metric) this.aggregateCtrl.metric = data.metric
          if (data.target_code) this.aggregateCtrl.target_code = data.target_code
        })
        .catch(() => {
          this.aggregateAgg = null
          this.aggregateChart = { engine: 'echarts', config: {} }
        })
        .finally(() => { this.aggregateLoading = false })
    },
    onAggregateRefresh () {
      this.loadAggregateChart()
    },
    onLocaleOrThemeChange () {
      if (this.pageTab !== 'result' || !this.taskId) return
      this.loadAggregateChart()
      this.callGalleryBuild()
    },
    onRun () {
      if (!this.activeStatsTaskId) {
        this.$message.warning(this.$t('compare.messages.selectSummaryFirst'))
        return
      }
      const metrics = (this.selectedMetrics || []).slice()
      if (!metrics.length) {
        this.$message.warning(this.$t('compare.messages.selectMetric'))
        return
      }
      this.syncAggregateLevel()
      this.compareRunning = true
      Promise.resolve(this.loadStatsContext(this.activeStatsTaskId))
        .then(() => {
          const groups = this.loadedGroups || {}
          if (!this.hasUsableGroups(groups)) {
            this.$message.warning(this.$t('compare.messages.noGroupsInSummary'))
            return null
          }
          return this.$api.compare.createTask({
            statistics_task_id: this.activeStatsTaskId,
            group_config: groups,
            metric_config: metrics,
            statistical_method: this.form.statistical_method,
            data_level: this.form.data_level,
            adjust_method: this.form.adjust_method
          })
        })
        .then((r) => {
          if (!r) return
          this.taskId = (r && r.data && r.data.comparison_task_id) || ''
          this.$message.success(this.$t('compare.messages.compareDone'))
          this.syncResultRouteQuery()
          return this.fetch()
        })
        .then(() => {
          if (!this.taskId) return
          return this.$api.compare.listTargets(this.taskId, { lang: getLocale() })
        })
        .then((r) => {
          if (!this.taskId) return
          this.targetOptions = (r && r.data) || []
          if (!this.aggregateCtrl.target_code && this.targetOptions.length) {
            this.aggregateCtrl.target_code = this.targetOptions[0].code
          }
          return Promise.all([
            this.loadAggregateChart(),
            this.callGalleryBuild()
          ])
        })
        .then(() => {
          if (this.taskId) return this.fetchCompareHistory()
        })
        .finally(() => {
          this.compareRunning = false
        })
    },
    fetch () {
      if (!this.taskId) return Promise.resolve()
      return this.$api.compare.tests(this.taskId)
        .then((r) => { this.tests = (r && r.data) || [] })
    },
    downloadDataUrl (dataUrl, filename) {
      if (!dataUrl) return false
      const a = document.createElement('a')
      a.href = dataUrl
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      return true
    },
    onExportCurrentPng () {
      const filename = `iview-${this.aggregateCtrl.metric || 'chart'}-${Date.now()}.png`
      const echartsRef = this.$refs.aggregateEchartsRef
      if (echartsRef && echartsRef.getDataUrl) {
        const url = echartsRef.getDataUrl({ type: 'png', pixelRatio: 2 })
        if (url) {
          if (this.downloadDataUrl(url, filename)) {
            this.$message.success(this.$t('compare.messages.chartExported'))
          }
          return
        }
      }
      this.$message.warning(this.$t('compare.messages.chartNotReady'))
    },
    onExportExcel () {
      if (!this.taskId) return
      this.$api.compare.exportResult(this.taskId, 'xlsx')
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.messages.downloadStarted', { path: data.file_path }))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
    },
    onExportCsv () {
      if (!this.taskId) return
      this.$api.compare.exportResult(this.taskId, 'csv')
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.messages.csvStarted'))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
    },
    onExportPng () {
      if (!this.taskId) return
      this.$api.compare.exportResult(this.taskId, 'png')
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.messages.zipStarted'))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
        .catch(() => {})
    },
    onExportPdfReport () {
      if (!this.taskId) return
      this.pdfExporting = true
      this.$api.compare.exportResult(this.taskId, 'pdf')
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.gallery.reportDone'))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
        .catch((err) => {
          this.$message.warning((err && err.message) || this.$t('compare.gallery.failed'))
        })
        .finally(() => { this.pdfExporting = false })
    }
  }
}
</script>

<style scoped>
.compare-tabs :deep(.el-tabs__header) {
  margin-bottom: 8px;
}
.em-card {
  margin-bottom: 12px;
}
.compare-settings-card {
  border: 1px solid var(--em-border-base);
}
.aggregate-unit-line {
  margin: 8px 0 4px;
  font-size: 12px;
}

.compare-data-hint {
  margin-bottom: 10px;
}
.compare-history-card {
  border: 1px solid var(--em-border-base);
}
.history-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.history-toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.history-filter-hint {
  font-size: 12px;
  color: var(--em-text-secondary);
}
.history-filter-hint code {
  color: var(--em-color-primary);
}
.history-table {
  margin-bottom: 10px;
}
.history-pagination {
  justify-content: flex-end;
}
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 8px;
}
.panel-head .em-section-title {
  margin-bottom: 0;
}
.chart-panel-head {
  align-items: flex-start;
}
.settings-desc,
.level-hint {
  margin: 0 0 10px;
  font-size: 12px;
  color: var(--em-text-secondary);
  line-height: 1.5;
}
.current-st-banner {
  margin: 0 0 8px;
  font-size: 13px;
  color: var(--em-text-secondary);
}
.current-st-banner code {
  color: var(--em-color-primary);
  margin: 0 4px;
}
.group-tags-row,
.metric-pick-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px;
  margin: 8px 0;
}
.group-empty-hint {
  margin: 8px 0 4px;
}
.group-tags-label,
.metric-pick-label {
  font-size: 12px;
  color: var(--em-text-secondary);
  min-width: 120px;
  padding-top: 4px;
}
.metric-check-group {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
}
.group-tag {
  margin-right: 4px;
}
.compare-run-row {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 4px;
}
.current-cmp-hint {
  font-size: 12px;
  color: var(--em-text-secondary);
}
.current-cmp-hint code {
  color: var(--em-color-primary);
}
.sig-glowing {
  color: var(--em-color-success) !important;
  font-weight: bold;
}
.spec-toolbar {
  background-color: var(--em-panel-inset-bg);
  border: 1px solid var(--em-panel-inset-border);
  padding: 10px var(--em-space-md);
  border-radius: var(--em-radius-sm);
  margin-bottom: 12px;
}
.charts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.chart-box {
  padding: 12px;
  min-height: 400px;
  background-color: var(--em-bg-field);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
  overflow: hidden;
}
.chart-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
  font-size: 12px;
  line-height: 1.4;
  word-break: break-word;
}
.actual-plot {
  width: 100%;
  min-height: 340px;
  background-color: transparent !important;
}
.rep-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
  margin-top: 10px;
}
.rep-card {
  padding: 12px !important;
}
.rep-meta {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.rep-id {
  margin: 8px 0;
  font-size: 12px;
}
.hud-badge {
  font-size: 10px;
  padding: 2px 6px;
  border-radius: var(--em-radius-sm);
}
.blue-glow {
  background-color: var(--em-glow-primary-bg);
  color: var(--em-color-primary);
  border: 1px solid var(--em-glow-primary-border);
}
.green-glow {
  background-color: var(--em-glow-success-bg);
  color: var(--em-color-success);
  border: 1px solid var(--em-glow-success-border);
}
.aggregate-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  margin-bottom: 8px;
}
.chart-main-card {
  min-height: 430px;
}
.chart-loading {
  padding: 80px 0;
  text-align: center;
  color: var(--em-text-secondary);
}
.gallery-desc {
  margin: 0 0 10px;
  font-size: 12px;
}
.gallery-error-alert {
  margin-bottom: 8px;
}
.result-sub {
  font-weight: 400;
  margin-left: 8px;
  font-size: 12px;
}
.extra-panels {
  margin-top: 4px;
}
:deep(.current-task-row) {
  background-color: var(--em-current-row-bg) !important;
}

@media (max-width: 860px) {
  .panel-head {
    align-items: stretch;
    flex-direction: column;
  }

  .charts {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 767px) {
  .compare-form :deep(.el-form) {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }

  .compare-form :deep(.el-form-item) {
    margin-right: 0;
    width: 100%;
  }

  .compare-form :deep(.el-select) {
    width: 100% !important;
  }

  .aggregate-toolbar :deep(.el-select) {
    flex: 1 1 calc(50% - 4px);
    min-width: 120px;
    width: auto !important;
  }

  .group-tags-label,
  .metric-pick-label {
    min-width: 0;
    width: 100%;
    padding-top: 0;
  }

  .chart-panel-head .result-sub {
    display: block;
    margin-left: 0;
    margin-top: 4px;
  }

  .chart-main-card {
    min-height: 320px;
  }

  .spec-toolbar {
    padding: 8px 10px;
  }

  .history-pagination {
    justify-content: center;
  }
}

@media print {
  :global(body) {
    background: var(--em-print-bg) !important;
    color: var(--em-print-text) !important;
  }

  :deep(.layout-sidebar),
  :deep(.top-bar),
  :deep(.el-tabs__header),
  .compare-settings-card,
  .aggregate-toolbar,
  .action-row {
    display: none !important;
  }

  .em-card,
  .chart-box {
    break-inside: avoid;
    box-shadow: none !important;
    border-color: var(--em-print-border) !important;
    background: var(--em-print-bg) !important;
  }

  .actual-plot {
    background: var(--em-print-bg) !important;
  }
}
</style>
