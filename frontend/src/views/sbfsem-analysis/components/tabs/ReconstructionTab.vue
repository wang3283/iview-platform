<template>
  <div class="sbfsem-tab-panel reconstruction-tab">
    <el-alert
      v-if="ws.alignmentBreakText"
      type="warning"
      show-icon
      :closable="false"
      :title="ws.alignmentBreakText"
      style="margin-bottom: 8px"
    />
    <SbfsemTabSection
      :title="$t('sbfsem.tabs.reconstruction.sectionTitle')"
      :subtitle="reconstructionHeaderSubtitle"
    >
      <p
        v-if="ws.reconstruction3d.previewStale && ws.reconstruction3d.lastResult"
        class="field-hint reconstruction-stale-hint"
      >
        {{ ws.reconstruction3d.previewStaleReason || $t('sbfsem.tabs.reconstruction.staleHint') }}
      </p>
      <div v-if="ws.reconstructionProgressVisible" class="reconstruction-status-bar">
        <el-progress
          v-if="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading || ws.reconstruction3d.volumeLoading"
          :percentage="ws.reconstruction3d.volumeLoading
            ? Number((ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.percent) || 30)
            : ws.reconstructionProgressPercent"
          :indeterminate="ws.reconstruction3d.volumeLoading && !Number(ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.percent)"
          :status="ws.reconstructionProgressStatus"
        />
        <p class="field-hint">
          {{
            ws.reconstruction3d.volumeLoading
              ? ((ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.message)
                || 'Loading volume rendering data...')
              : ws.reconstructionProgressText
          }}
        </p>
        <el-button
          v-if="ws.reconstructionJobCancelable"
          size="small"
          type="warning"
          plain
          data-testid="sbfsem-recon-cancel-btn"
          @click="ws.cancelReconstructionJob"
        >
          {{ $t('sbfsem.reconstructionProgress.cancel') }}
        </el-button>
      </div>
    </SbfsemTabSection>

    <SbfsemTabSection
      :title="$t('sbfsem.sbfsem3d.featureNavTitle')"
      compact
      plain
    >
      <p class="field-hint">{{ $t('sbfsem.sbfsem3d.featureNavHint') }}</p>
      <div class="reconstruction-feature-nav">
        <el-button
          v-for="item in featureNavItems"
          :key="item.id"
          size="small"
          @click="scrollToFeatureSection(item.id)"
        >
          {{ item.label }}
        </el-button>
      </div>
    </SbfsemTabSection>

    <el-alert
      v-if="!hasReconstructionLabels"
      type="info"
      :closable="false"
      show-icon
      class="reconstruction-no-label-alert"
      :title="$t('sbfsem.sbfsem3d.noLabelTitle')"
    >
      <template #default>
        <p class="reconstruction-no-label-text">{{ $t('sbfsem.sbfsem3d.noLabelHint') }}</p>
        <el-button size="small" type="primary" plain @click="openStackSegmentTab">
          {{ $t('sbfsem.sbfsem3d.openSegmentTab') }}
        </el-button>
      </template>
    </el-alert>

    <div id="recon-sec-roi" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.reconstructionRoi.sectionTitle')"
        compact
        plain
      >
        <ReconstructionRoiPanel />
      </SbfsemTabSection>
    </div>

    <div id="recon-sec-explorer" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.componentExplorer.sectionTitle')"
        compact
        plain
      >
        <ComponentExplorerPanel />
      </SbfsemTabSection>
    </div>

    <template v-if="hasReconstructionLabels">
      <div v-if="hasReconstructionLabels" id="recon-sec-labels" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.tabs.reconstruction.displayTypes')"
        compact
      >
        <el-checkbox-group
          v-model="ws.reconstruction3d.labelIds"
          class="reconstruction-label-checkboxes"
          :disabled="ws.reconstruction3d.loading"
        >
          <div
            v-for="label in ws.reconstructionSelectedLabelRows"
            :key="`reconstruction-label-style-${label.id}`"
            class="reconstruction-label-style-row"
          >
            <el-checkbox :value="label.id">
              <span class="reconstruction-label-option">
                <i
                  class="reconstruction-label-swatch"
                  :style="{ backgroundColor: label.color }"
                />
                {{ label.name }}
              </span>
            </el-checkbox>
            <el-radio-group
              :model-value="ws.getLabelDisplayStyle(label.id)"
              size="small"
              @change="(value) => ws.setLabelDisplayStyle(label.id, value)"
            >
              <el-radio-button value="fill">{{ $t('sbfsem.tabs.common.displayFill') }}</el-radio-button>
              <el-radio-button value="contour">{{ $t('sbfsem.tabs.common.displayContour') }}</el-radio-button>
              <el-radio-button value="both">{{ $t('sbfsem.tabs.common.displayBothAlt') }}</el-radio-button>
            </el-radio-group>
          </div>
        </el-checkbox-group>
        <div v-if="ws.reconstruction3d.spacing" class="compact-meta">
          Z {{ formatSpacingUm(ws.reconstruction3d.spacing.z) }} μm / XY {{ formatSpacingUm(ws.reconstruction3d.spacing.y) }} μm
        </div>
      </SbfsemTabSection>
      </div>

      <div v-if="hasReconstructionLabels" id="recon-sec-mask-version" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.maskVersion.sectionTitle')"
        compact
        plain
      >
        <MaskVersionPanel />
      </SbfsemTabSection>
      </div>

      <div id="recon-sec-build" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.tabs.reconstruction.buildOptions')"
        compact
        plain
      >
        <div class="reconstruction-options-grid">
          <div class="reconstruction-option-block">
            <div class="reconstruction-option-label">{{ $t('sbfsem.tabs.reconstruction.meshEngine') }}</div>
            <el-radio-group
              v-model="ws.reconstruction3d.meshEngine"
              size="small"
              :disabled="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading"
              @change="ws.handleReconstructionBuildOptionChange(true)"
            >
              <el-radio-button value="surface_nets">SurfaceNets</el-radio-button>
              <el-radio-button value="skimage">Marching cubes</el-radio-button>
            </el-radio-group>
            <div class="field-hint reconstruction-option-hint">
              {{ $t('sbfsem.tabs.reconstruction.meshEngineHint') }}
            </div>
          </div>
          <div class="reconstruction-option-block">
            <div class="reconstruction-option-label">{{ $t('sbfsem.tabs.reconstruction.keepComponents') }}</div>
            <div class="reconstruction-range-control">
              <el-slider
                v-model="ws.reconstruction3d.componentKeepCount"
                :min="0"
                :max="ws.reconstructionComponentKeepMax"
                :step="1"
                :disabled="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading"
                @change="ws.handleReconstructionBuildOptionChange"
              />
              <el-input-number
                v-model="ws.reconstruction3d.componentKeepCount"
                :min="0"
                :max="ws.reconstructionComponentKeepMax"
                :step="1"
                size="small"
                controls-position="right"
                :disabled="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading"
                @change="ws.handleReconstructionBuildOptionChange"
              />
            </div>
            <div class="field-hint reconstruction-option-hint">
              {{ $t('sbfsem.tabs.reconstruction.keepComponentsHint') }}
            </div>
          </div>
          <div class="reconstruction-option-block">
            <div class="reconstruction-option-label">{{ $t('sbfsem.tabs.reconstruction.minZSlices') }}</div>
            <div class="reconstruction-range-control">
              <el-slider
                v-model="ws.reconstruction3d.componentMinSlices"
                :min="0"
                :max="ws.reconstructionComponentMinSliceMax"
                :step="1"
                :disabled="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading"
                @change="ws.handleReconstructionBuildOptionChange(true)"
              />
              <el-input-number
                v-model="ws.reconstruction3d.componentMinSlices"
                :min="0"
                :max="ws.reconstructionComponentMinSliceMax"
                :step="1"
                size="small"
                controls-position="right"
                :disabled="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading"
                @change="ws.handleReconstructionBuildOptionChange(true)"
              />
            </div>
            <div class="field-hint reconstruction-option-hint">
              {{ $t('sbfsem.tabs.reconstruction.minZSlicesHint') }}
            </div>
          </div>
          <div class="reconstruction-check-list">
            <el-checkbox
              v-model="ws.reconstruction3d.cropToForeground"
              @change="ws.handleReconstructionBuildOptionChange"
            >
              {{ $t('sbfsem.tabs.reconstruction.cropForeground') }}
            </el-checkbox>
            <el-checkbox
              v-model="ws.reconstruction3d.solidifyVolume"
              @change="ws.handleReconstructionBuildOptionChange(true)"
            >
              {{ $t('sbfsem.tabs.reconstruction.solidifyVolume') }}
            </el-checkbox>
            <el-checkbox
              v-model="ws.reconstruction3d.bridgeZGaps"
              @change="ws.handleReconstructionBuildOptionChange(true)"
            >
              {{ $t('sbfsem.tabs.reconstruction.bridgeZGaps') }}
            </el-checkbox>
            <el-checkbox v-model="ws.reconstruction3d.generateMesh">
              {{ $t('sbfsem.tabs.reconstruction.saveMesh') }}
            </el-checkbox>
          </div>
        </div>
        <div class="reconstruction-action-row">
                  <el-button
                    :type="ws.reconstruction3d.previewStale ? 'primary' : 'default'"
                    :loading="ws.reconstruction3d.previewLoading"
                    :disabled="!ws.canRunReconstruction3d || ws.reconstruction3d.loading"
                    :title="ws.stackWritable ? '' : $t('common.demoReadonly.banner')"
                    @click="ws.runReconstructionPreview"
                  >
                    {{ ws.reconstructionPreviewActionLabel }}
                  </el-button>
                  <el-button
                    v-if="ws.stackWritable"
                    type="primary"
                    :loading="ws.reconstruction3d.loading"
                    :disabled="!ws.canRunReconstruction3d || ws.reconstruction3d.previewLoading"
                    data-testid="sbfsem-recon-save-btn"
                    @click="ws.runReconstruction3d"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.saveResult') }}
                  </el-button>
        </div>
        <div class="field-hint reconstruction-action-hint">
          {{ $t('sbfsem.tabs.reconstruction.actionHint') }}
        </div>
      </SbfsemTabSection>
      </div>
    </template>

    <div
      v-if="(ws.reconstruction3d.lastResult || ws.reconstruction3d.activeJobName)"
      id="recon-sec-download"
      class="reconstruction-anchor"
    >
      <SbfsemTabSection
        :title="$t('sbfsem.reconstructionDownload.sectionTitle')"
        compact
        plain
      >
        <ReconstructionDownloadPanel />
      </SbfsemTabSection>
    </div>

    <div
      v-if="ws.reconstruction3d.lastResult"
      id="recon-sec-preview"
      class="reconstruction-anchor"
    >
      <SbfsemTabSection
        :title="$t('sbfsem.tabs.reconstruction.previewTitle')"
        compact
      >
                <div class="reconstruction-preview-meta">
                  <span v-if="ws.reconstruction3d.activeJobName" class="reconstruction-job-tag">
                    {{ $t('sbfsem.tabs.reconstruction.historyJob', { name: ws.reconstruction3d.activeJobName }) }}
                  </span>
                  <span v-else class="reconstruction-job-tag reconstruction-job-tag-live">
                    {{ $t('sbfsem.tabs.reconstruction.livePreview') }}
                  </span>
                </div>
                <div
                  v-for="meshItem in ws.reconstructionResultMeshes"
                  :key="`reconstruction-mesh-${meshItem.labelId}`"
                  class="reconstruction-mesh-block"
                >
                  <div class="reconstruction-mesh-title">
                    <i
                      class="reconstruction-label-swatch"
                      :style="{ backgroundColor: meshItem.color }"
                    />
                    {{ reconLabel(meshItem.labelName) }}
                  </div>
                  <div class="reconstruction-metrics">
                    <div>{{ $t('sbfsem.tabs.reconstruction.sliceCountUsed', { count: meshItem.sliceCount }) }}</div>
                    <div>{{ $t('sbfsem.tabs.reconstruction.volume', { value: meshItem.measurements.volumeUm3Formatted }) }}</div>
                    <div
                      v-if="meshItem.measurements.volumeMethod === 'cavalieri'"
                      class="reconstruction-metric-note"
                    >
                      {{ $t('sbfsem.tabs.reconstruction.volumeCavalieri', { n: meshItem.measurements.zSampling && meshItem.measurements.zSampling.intervalLayers }) }}
                    </div>
                    <div
                      v-if="meshItem.measurements.calibrated === false"
                      class="reconstruction-metric-note reconstruction-metric-note--warn"
                    >
                      {{ $t('sbfsem.tabs.reconstruction.uncalibrated') }}
                    </div>
                    <div>{{ $t('sbfsem.tabs.reconstruction.surfaceArea', { value: meshItem.measurements.surfaceAreaUm2Formatted }) }}</div>
                  </div>
                </div>
                <div class="reconstruction-stat-actions">
                  <el-button size="small" @click="ws.exportCurrentReconstructionStatisticsCsv">
                    {{ $t('sbfsem.tabs.reconstruction.exportStatsCsv') }}
                  </el-button>
                  <el-button
                    v-if="ws.reconstruction3d.lastResult && ws.reconstruction3d.lastResult.files && ws.reconstruction3d.lastResult.files.statisticsXlsx"
                    size="small"
                    link
                    type="primary"
                    @click="ws.openReconstructionStatisticsXlsx"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.openStatsXlsx') }}
                  </el-button>
                  <el-button
                    v-if="ws.reconstruction3d.lastResult && ws.reconstruction3d.lastResult.files && ws.reconstruction3d.lastResult.files.statisticsCsv"
                    size="small"
                    link
                    type="primary"
                    @click="ws.openReconstructionStatisticsFile"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.openStatsCsv') }}
                  </el-button>
                </div>
      </SbfsemTabSection>
    </div>

    <div id="recon-sec-history" class="reconstruction-anchor">
      <SbfsemTabSection
        :title="$t('sbfsem.tabs.reconstruction.historyTitle')"
        compact
        plain
        collapsible
        default-collapsed
      >
        <div class="reconstruction-history-toolbar">
          <div class="reconstruction-history-search">
                  <el-input
                    v-model="ws.reconstruction3d.historyQuery.keyword"
                    size="small"
                    clearable
                    :placeholder="$t('sbfsem.tabs.reconstruction.searchPlaceholder')"
                    class="reconstruction-history-keyword"
                    @keyup.enter="ws.handleHistorySearch"
                    @clear="ws.handleHistorySearch"
                  />
                  <el-select
                    v-model="ws.reconstruction3d.historyQuery.labelId"
                    size="small"
                    clearable
                    :placeholder="$t('sbfsem.tabs.reconstruction.labelFilter')"
                    class="reconstruction-history-label-filter"
                    @change="ws.handleHistorySearch"
                  >
                    <el-option
                      v-for="label in ws.segment.labels"
                      :key="`history-label-${label.id}`"
                      :label="label.name"
                      :value="label.id"
                    />
                  </el-select>
                  <el-button size="small" @click="ws.handleHistorySearch">
                    {{ $t('sbfsem.tabs.common.query') }}
                  </el-button>
          </div>
          <div class="reconstruction-history-actions">
                  <el-button
                    size="small"
                    type="primary"
                    :disabled="ws.reconstruction3d.historySelected.length !== 1"
                    @click="ws.loadSelectedHistoryJob"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.loadSelected') }}
                  </el-button>
                  <el-button
                    size="small"
                    :loading="ws.reconstruction3d.historyExporting"
                    :disabled="!ws.reconstruction3d.historySelected.length"
                    @click="ws.exportSelectedHistoryJobs"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.exportZip') }}
                  </el-button>
                  <el-button
                    size="small"
                    :disabled="ws.reconstruction3d.historySelected.length !== 2"
                    @click="ws.compareSelectedHistoryJobs"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.compareSelected') }}
                  </el-button>
                  <el-button
                    size="small"
                    type="danger"
                    :loading="ws.reconstruction3d.historyDeleting"
                    :disabled="!ws.reconstruction3d.historySelected.length"
                    @click="ws.deleteSelectedHistoryJobs"
                  >
                    {{ $t('sbfsem.tabs.reconstruction.deleteSelected') }}
                  </el-button>
          </div>
        </div>
                <div class="em-table-scroll-wrap">
                <el-table
                  ref="reconstructionHistoryTable"
                  v-loading="ws.reconstruction3d.historyLoading"
                  :data="ws.reconstruction3d.historyJobs"
                  row-key="jobName"
                  size="small"
                  class="reconstruction-history-table"
                  :row-class-name="ws.reconstructionHistoryRowClass"
                  @selection-change="ws.handleHistorySelectionChange"
                  @sort-change="ws.handleHistorySortChange"
                  @row-dblclick="ws.loadReconstructionFromJob"
                >
                  <el-table-column type="selection" width="42" />
                  <el-table-column
                    prop="labelName"
                    :label="$t('sbfsem.tabs.reconstruction.colLabel')"
                    min-width="120"
                    sortable="custom"
                    show-overflow-tooltip
                  >
                    <template #default="{ row }">
                      {{ reconLabel(row.labelName) }}
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="jobName"
                    :label="$t('sbfsem.tabs.reconstruction.colJobDir')"
                    min-width="150"
                    sortable="custom"
                    show-overflow-tooltip
                    class-name="em-col-hide-mobile"
                    label-class-name="em-col-hide-mobile"
                  />
                  <el-table-column
                    prop="methodSummary"
                    :label="$t('sbfsem.tabs.reconstruction.colMethod')"
                    min-width="200"
                    show-overflow-tooltip
                    class-name="em-col-hide-mobile"
                    label-class-name="em-col-hide-mobile"
                  >
                    <template #default="{ row }">
                      {{ reconMethod(row.methodSummary) }}
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="maskVersionId"
                    :label="$t('sbfsem.maskVersion.colMaskVersion')"
                    min-width="130"
                    show-overflow-tooltip
                  >
                    <template #default="{ row }">
                      {{ row.maskVersionId || '—' }}
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="createdAt"
                    :label="$t('sbfsem.tabs.reconstruction.colTime')"
                    width="155"
                    sortable="custom"
                    class-name="em-col-hide-mobile"
                    label-class-name="em-col-hide-mobile"
                  >
                    <template #default="{ row }">
                      {{ ws.formatReconstructionJobTime(row.createdAt) }}
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="sliceCount"
                    :label="$t('sbfsem.tabs.reconstruction.colSlices')"
                    width="72"
                    sortable="custom"
                    align="center"
                  />
                  <el-table-column
                    prop="volumeUm3"
                    :label="$t('sbfsem.tabs.reconstruction.colVolume')"
                    width="110"
                    sortable="custom"
                    align="right"
                    class-name="em-col-hide-mobile"
                    label-class-name="em-col-hide-mobile"
                  >
                    <template #default="{ row }">
                      {{ row.volumeUm3 != null ? Number(row.volumeUm3).toFixed(2) : '—' }}
                    </template>
                  </el-table-column>
                  <el-table-column
                    prop="meshCount"
                    :label="$t('sbfsem.tabs.reconstruction.colMeshCount')"
                    width="72"
                    align="center"
                    class-name="em-col-hide-mobile"
                    label-class-name="em-col-hide-mobile"
                  />
                  <el-table-column :label="$t('sbfsem.tabs.reconstruction.colActions')" width="72" fixed="right">
                    <template #default="{ row }">
                      <el-button
                        link
                        type="primary"
                        size="small"
                        :loading="ws.reconstruction3d.historyLoadingJob === row.jobName"
                        @click="ws.loadReconstructionFromJob(row)"
                      >
                        {{ $t('sbfsem.tabs.common.load') }}
                      </el-button>
                    </template>
                  </el-table-column>
                </el-table>
                </div>
                <div class="reconstruction-history-pagination">
                  <el-pagination
                    v-model:current-page="ws.reconstruction3d.historyQuery.page"
                    v-model:page-size="ws.reconstruction3d.historyQuery.pageSize"
                    :total="ws.reconstruction3d.historyTotal"
                    :page-sizes="[10, 20, 50]"
                    layout="total, sizes, prev, pager, next"
                    size="small"
                    @current-change="ws.loadReconstructionHistory"
                    @size-change="ws.handleHistoryPageSizeChange"
                  />
                </div>
      </SbfsemTabSection>

      <el-dialog
        v-model="ws.reconstruction3d.historyCompareVisible"
        :title="$t('sbfsem.tabs.reconstruction.compareDialogTitle')"
        width="720px"
        destroy-on-close
      >
                <div v-if="ws.reconstruction3d.historyCompareResult" class="reconstruction-compare-dialog">
                  <div class="reconstruction-compare-summary">
                    <div>
                      <div class="reconstruction-compare-job-title">{{ $t('sbfsem.tabs.reconstruction.compareJobA') }}</div>
                      <div>{{ ws.reconstruction3d.historyCompareResult.jobA.jobName }}</div>
                      <div class="field-hint">
                        {{ reconLabel(ws.reconstruction3d.historyCompareResult.jobA.labelName) }}
                        · {{ ws.formatReconstructionJobTime(ws.reconstruction3d.historyCompareResult.jobA.createdAt) }}
                      </div>
                    </div>
                    <div>
                      <div class="reconstruction-compare-job-title">{{ $t('sbfsem.tabs.reconstruction.compareJobB') }}</div>
                      <div>{{ ws.reconstruction3d.historyCompareResult.jobB.jobName }}</div>
                      <div class="field-hint">
                        {{ reconLabel(ws.reconstruction3d.historyCompareResult.jobB.labelName) }}
                        · {{ ws.formatReconstructionJobTime(ws.reconstruction3d.historyCompareResult.jobB.createdAt) }}
                      </div>
                    </div>
                  </div>
                  <div class="em-table-scroll-wrap">
                  <el-table
                    :data="ws.reconstruction3d.historyCompareResult.labelDiffs"
                    size="small"
                    class="reconstruction-compare-table"
                  >
                    <el-table-column prop="labelName" :label="$t('sbfsem.tabs.reconstruction.colLabel')" min-width="100" />
                    <el-table-column :label="$t('sbfsem.tabs.reconstruction.compareVolA')" width="110" align="right">
                      <template #default="{ row }">
                        {{ ws.formatCompareVolume(row.jobA && row.jobA.volumeUm3) }}
                      </template>
                    </el-table-column>
                    <el-table-column :label="$t('sbfsem.tabs.reconstruction.compareVolB')" width="110" align="right">
                      <template #default="{ row }">
                        {{ ws.formatCompareVolume(row.jobB && row.jobB.volumeUm3) }}
                      </template>
                    </el-table-column>
                    <el-table-column :label="$t('sbfsem.tabs.reconstruction.compareDelta')" width="100" align="right">
                      <template #default="{ row }">
                        {{ row.volumeDeltaUm3 != null ? row.volumeDeltaUm3.toFixed(2) : '—' }}
                      </template>
                    </el-table-column>
                    <el-table-column :label="$t('sbfsem.tabs.reconstruction.compareDeltaPct')" width="90" align="right">
                      <template #default="{ row }">
                        {{ row.volumeDeltaPercent != null ? `${row.volumeDeltaPercent}%` : '—' }}
                      </template>
                    </el-table-column>
                  </el-table>
                  </div>
                </div>
      </el-dialog>
    </div>
  </div>
</template>

<script>
import SbfsemTabSection from '../SbfsemTabSection.vue'
import { localizeLabelNames, localizeMethodSummary } from '../../utils/reconTextI18n.js'
import ComponentExplorerPanel from '../ComponentExplorerPanel.vue'
import ReconstructionDownloadPanel from '../ReconstructionDownloadPanel.vue'
import ReconstructionRoiPanel from '../ReconstructionRoiPanel.vue'
import MaskVersionPanel from '../MaskVersionPanel.vue'

export default {
  name: 'ReconstructionTab',
  components: {
    SbfsemTabSection,
    ComponentExplorerPanel,
    ReconstructionDownloadPanel,
    ReconstructionRoiPanel,
    MaskVersionPanel
  },
  inject: ['ws'],
  computed: {
    /**
     * Whether segmentation labels exist (precondition for mesh reconstruction).
     */
    hasReconstructionLabels () {
      return Boolean(
        this.ws.segment.initialized &&
        this.ws.segment.labels &&
        this.ws.segment.labels.length
      )
    },
    /**
     * Subtitle of the 3D reconstruction block.
     */
    reconstructionHeaderSubtitle () {
      if (!this.hasReconstructionLabels) {
        return this.$t('sbfsem.sbfsem3d.headerNoLabels')
      }
      const count = Number(this.ws.reconstructionMaskedSliceCount) || 0
      const range = this.ws.reconstructionSliceRangeText
      const key = count === 1
        ? 'sbfsem.tabs.reconstruction.headerAnnotatedOne'
        : 'sbfsem.tabs.reconstruction.headerAnnotatedMany'
      const text = this.$t(key, { count, range })
      if (text && text !== key) return text
      return this.$t('sbfsem.tabs.reconstruction.headerAnnotated', { count, range })
    },
    /**
     * Right-panel navigation button list.
     */
    featureNavItems () {
      const label = (key) => this.$t(`sbfsem.sbfsem3d.${key}`)
      const items = [
        { id: 'recon-sec-roi', label: label('navRoi') },
        { id: 'recon-sec-explorer', label: label('navExplorer') }
      ]
      if (this.hasReconstructionLabels) {
        items.push(
          { id: 'recon-sec-labels', label: label('navLabels') },
          { id: 'recon-sec-mask-version', label: label('navMaskVersion') },
          { id: 'recon-sec-build', label: label('navBuild') }
        )
      }
      if (this.ws.reconstruction3d.lastResult || this.ws.reconstruction3d.activeJobName) {
        items.push({ id: 'recon-sec-download', label: label('navDownload') })
      }
      if (this.ws.reconstruction3d.lastResult) {
        items.push({ id: 'recon-sec-preview', label: label('navPreview') })
      }
      items.push({ id: 'recon-sec-history', label: label('navHistory') })
      return items
    }
  },
  methods: {
    /** Display multiple label names per language */
    reconLabel (name) {
      return localizeLabelNames(name, this.$i18n.locale)
    },
    /** Display the method summary per language */
    reconMethod (text) {
      return localizeMethodSummary(text, this.$i18n.locale)
    },
    /**
     * Voxel spacing display (4 significant digits, floating-point noise removed)
     *
     * Parameters:
     *   value: spacing in μm
     */
    formatSpacingUm (value) {
      const n = Number(value)
      if (!Number.isFinite(n)) return '—'
      return String(Number(n.toPrecision(4)))
    },
    /**
     * Scroll to a given section of the right panel.
     *
     * Parameters:
     *   sectionId: anchor element id
     */
    scrollToFeatureSection (sectionId) {
      const root = this.$el
      if (!root || !sectionId) {
        return
      }
      const target = root.querySelector(`#${sectionId}`)
      if (target) {
        target.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    },
    /**
     * Jump to the segmentation tab of the stack analysis to finish annotation.
     */
    openStackSegmentTab () {
      const stackId = String(this.ws.stackId || '').trim()
      if (!stackId) {
        return
      }
      this.$router.push({
        path: `/sbfsem-analysis/${encodeURIComponent(stackId)}`,
        query: { tab: 'segment' }
      })
    }
  }
}
</script>

<style scoped>
.reconstruction-feature-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.reconstruction-no-label-alert {
  margin-bottom: 10px;
}

.reconstruction-no-label-text {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--em-text-secondary, #64748b);
}

.reconstruction-anchor {
  scroll-margin-top: 12px;
}
</style>
