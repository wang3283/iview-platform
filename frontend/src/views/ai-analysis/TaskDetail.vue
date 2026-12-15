<template>
  <div v-loading="loading" class="task-detail-container compact">
    <div v-if="taskId" class="page-header">
      <div class="page-header-main">
        <h1 class="page-title">{{ pageTitle }}</h1>
        <span :class="taskStatusClass">{{ statusLabel }}</span>
        <span class="header-meta">{{ progress.finished_count || 0 }}/{{ progress.image_count || 0 }} {{ $t('aiAnalysis.taskDetail.imagesUnit') }}</span>
        <span
          v-for="c in classSummary"
          :key="c.dict_code"
          class="class-chip"
          @click="onClassTagClick(c.dict_code)"
        >
          {{ classLabel(c.dict_code || c.class_name) }} {{ c.count }}
        </span>
      </div>
      <div class="page-header-actions">
        <el-button type="primary" size="small" @click="goStats">{{ $t('aiAnalysis.taskDetail.goStats') }}</el-button>
        <el-button size="small" @click="goCompareAnalysis">{{ $t('aiAnalysis.taskDetail.goCompare') }}</el-button>
        <el-button size="small" :loading="scaleLoading" @click="onRefreshMetrics">{{ $t('aiAnalysis.taskDetail.recalcArea') }}</el-button>
      </div>
    </div>

    <el-alert
      v-if="scaleMissingCount > 0"
      type="warning"
      show-icon
      :closable="false"
      class="scale-alert"
      :title="$t('aiAnalysis.taskDetail.scaleAlertTitle')"
      :description="scaleAlertText"
    />

    <el-alert
      v-if="!results.length && !loading"
      type="warning"
      show-icon
      :closable="false"
      :title="$t('aiAnalysis.taskDetail.noResultsTitle')"
      :description="$t('aiAnalysis.taskDetail.noResultsDesc')"
    />

    <el-tabs v-else v-model="pageTab" class="em-page-tabs compact-tabs">
      <el-tab-pane :label="$t('aiAnalysis.taskDetail.tabReview')" name="review">
        <div class="review-toolbar">
          <span v-if="selectedRow" class="review-stats">{{ reviewStatsText }}</span>
          <el-radio-group v-model="imageReviewFilter" size="small" class="image-filter-group">
            <el-radio-button value="all">{{ $t('aiAnalysis.taskDetail.filterAllImages') }}</el-radio-button>
            <el-radio-button value="pending">{{ $t('aiAnalysis.taskDetail.filterPendingImages') }}</el-radio-button>
            <el-radio-button value="scale">{{ $t('aiAnalysis.taskDetail.filterScaleImages') }}</el-radio-button>
          </el-radio-group>
          <el-button
            size="small"
            type="success"
            :disabled="!selectedImage || !currentImagePendingCount"
            :loading="batchReviewLoading"
            @click="onBatchKeepPending"
          >
            {{ $t('aiAnalysis.taskDetail.batchKeepPending') }}
          </el-button>
          <el-button
            size="small"
            :disabled="!selectedImage || !currentImagePendingCount"
            :loading="batchReviewLoading"
            @click="onBatchRejectPending"
          >
            {{ $t('aiAnalysis.taskDetail.batchRejectPending') }}
          </el-button>
          <el-button size="small" :disabled="!hasNextAttentionImage" @click="goNextAttentionImage">
            {{ $t('aiAnalysis.taskDetail.nextPendingImage') }}
          </el-button>
          <span v-if="selectedImage" class="review-group-chip">
            {{ $t('aiAnalysis.taskDetail.group') }}
            <span class="group-name-readonly">{{ groupNameForImage(selectedImage) || $t('aiAnalysis.taskDetail.ungrouped') }}</span>
          </span>
          <el-button size="small" @click="openGroupDrawer">{{ $t('aiAnalysis.taskDetail.editGroups') }}</el-button>
          <el-button type="primary" size="small" :disabled="!selectedImage" @click="goAddObject">
            {{ $t('aiAnalysis.taskDetail.addObject') }}
          </el-button>
        </div>
        <el-row v-if="selectedRow" :gutter="12" class="review-layout">
          <el-col :xs="24" :lg="16" class="review-image-col">
            <el-card class="em-card compact-card" :body-style="{ padding: '8px' }">
              <ObjectReviewViewer
                v-if="rawImageUrl"
                ref="reviewViewerRef"
                compact
                :image-url="rawImageUrl"
                :objects="objects"
                :highlight-id="highlightObjectId"
                @toggle="toggleObject"
                @select="selectObject"
                @edit="onReviewImageEdit"
              />
              <div v-else-if="selectedRow" class="review-loading em-muted">{{ $t('aiAnalysis.taskDetail.loadingRawImage') }}</div>
              <el-empty v-else :description="$t('aiAnalysis.taskDetail.noOverlay')" />
            </el-card>
            <el-card
              class="em-card compact-card scale-card scale-under-image"
              :body-style="{ padding: '10px 12px' }"
            >
              <div class="scale-foot-bar">
                <div class="image-nav-bar">
                  <el-button size="small" :disabled="!canGoPrevImage" @click="goPrevImage">{{ $t('aiAnalysis.taskDetail.prevImage') }}</el-button>
                  <el-select
                    v-model="selectedImage"
                    filterable
                    size="small"
                    :placeholder="$t('aiAnalysis.taskDetail.selectImage')"
                    class="image-select"
                    @change="onImageSelectChange"
                  >
                    <el-option
                      v-for="row in filteredResultsForSelect"
                      :key="row.image_id"
                      :label="imageOptionLabel(row)"
                      :value="row.image_id"
                    />
                  </el-select>
                  <el-button size="small" type="primary" :disabled="!canGoNextImage" @click="goNextImage">
                    {{ $t('aiAnalysis.taskDetail.nextImage') }}
                  </el-button>
                  <span v-if="results.length" class="image-nav-index">
                    {{ imageNavIndexText }}
                  </span>
                </div>
                <ScaleLabelPanel
                  :image-id="selectedImage"
                  :scale="selectedScaleInfo"
                  :image-url="rawImageUrl"
                  :task-id="taskId"
                  compact
                  @updated="onScaleLabelUpdated"
                />
              </div>
            </el-card>
          </el-col>
          <el-col :xs="24" :lg="8">
            <el-card class="em-card compact-card" :body-style="{ padding: '8px 12px' }">
              <div class="em-table-scroll-wrap">
              <el-table
                :data="numberedObjects"
                stripe
                size="small"
                max-height="520"
                highlight-current-row
                :row-class-name="quickRowClass"
                @row-click="onQuickRowClick"
              >
                <el-table-column label="#" width="40" align="center">
                  <template #default="scope">
                    <span class="idx-badge sm">{{ scope.row.displayIndex }}</span>
                  </template>
                </el-table-column>
                <el-table-column prop="class_name" :label="$t('aiAnalysis.taskDetail.colClass')" min-width="72">
                  <template #default="scope">
                    <span class="hud-tag">{{ classLabel(scope.row.class_name) }}</span>
                  </template>
                </el-table-column>
                <el-table-column prop="confidence" :label="$t('aiAnalysis.taskDetail.colConfShort')" width="64">
                  <template #default="scope">{{ formatConf(scope.row.confidence) }}</template>
                </el-table-column>
                <el-table-column prop="area_real_um2" label="μm²" width="80">
                  <template #default="scope">{{ formatMetric(scope.row.area_real_um2) }}</template>
                </el-table-column>
                <el-table-column :label="$t('aiAnalysis.taskDetail.colStatus')" width="80" align="center">
                  <template #default="scope">
                    <span :class="statusBadgeClass(scope.row)">{{ objectStatusLabel(scope.row) }}</span>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('aiAnalysis.taskDetail.colActions')" width="100" align="center">
                  <template #default="scope">
                    <el-button link type="primary" size="small" @click.stop="goEditObject(scope.row)">
                      {{ $t('aiAnalysis.taskDetail.refine') }}
                    </el-button>
                    <el-button
                      link
                      :type="isKept(scope.row) ? 'danger' : 'success'"
                      size="small"
                      @click.stop="toggleObject(scope.row.object_id)"
                    >
                      {{ isKept(scope.row) ? $t('aiAnalysis.taskDetail.discardShort') : $t('aiAnalysis.taskDetail.keepShort') }}
                    </el-button>
                  </template>
                </el-table-column>
              </el-table>
              </div>
            </el-card>
          </el-col>
        </el-row>
        <el-empty v-else :description="$t('aiAnalysis.taskDetail.noImageResults')" />
      </el-tab-pane>

      <el-tab-pane :label="$t('aiAnalysis.taskDetail.tabObjects')" name="objects">
        <el-card class="em-card compact-card">
          <div class="objects-detail-head">
            <div class="em-section-title">{{ $t('aiAnalysis.taskDetail.detectedObjects') }}</div>
            <div class="objects-detail-toolbar">
              <el-button size="small" @click="openGroupDrawer">{{ $t('aiAnalysis.taskDetail.editGroups') }}</el-button>
            <el-select
              v-model="objectsClassFilter"
              clearable
              filterable
              size="small"
              :placeholder="$t('aiAnalysis.taskDetail.filterClass')"
              style="width: 160px"
            >
              <el-option
                v-for="c in classSummary"
                :key="'cls-' + c.dict_code"
                :label="classLabel(c.dict_code) + ' (' + c.count + ')'"
                :value="c.dict_code"
              />
            </el-select>
            <el-select
              v-model="objectsImageFilter"
              clearable
              filterable
              size="small"
              :placeholder="$t('aiAnalysis.taskDetail.filterImage')"
              style="width: 200px"
            >
              <el-option
                v-for="row in results"
                :key="row.image_id"
                :label="imageOptionLabel(row)"
                :value="row.image_id"
              />
            </el-select>
              <span class="objects-table-summary em-muted">{{ $t('aiAnalysis.taskDetail.totalObjects', { n: detailTableTotal }) }}</span>
            </div>
          </div>
          <div class="em-table-scroll-wrap">
          <el-table
            v-loading="taskObjectsLoading"
            :data="detailTableObjects"
            stripe
            size="small"
            row-key="object_id"
            max-height="560"
            highlight-current-row
            :row-class-name="detailRowClass"
            @row-click="onDetailRowClick"
          >
            <el-table-column :label="$t('aiAnalysis.taskDetail.colImage')" width="200" fixed show-overflow-tooltip>
              <template #default="scope">
                <span class="image-name-cell" :title="scope.row.image_id">
                  {{ imageDisplayName(scope.row.image_id, scope.row) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('aiAnalysis.taskDetail.colExperimentGroup')" width="120" fixed>
              <template #default="scope">
                <span class="group-name-readonly">{{ groupNameForImage(scope.row.image_id) || $t('aiAnalysis.taskDetail.ungrouped') }}</span>
              </template>
            </el-table-column>
            <el-table-column label="#" width="48" align="center">
              <template #default="scope">
                <span class="idx-badge sm">{{ scope.row.displayIndex }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="class_name" :label="$t('aiAnalysis.taskDetail.colClass')" width="100">
              <template #default="scope">
                <span class="hud-tag">{{ classLabel(scope.row.class_name) }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="confidence" :label="$t('aiAnalysis.taskDetail.colConfidence')" width="100">
              <template #default="scope">{{ formatConf(scope.row.confidence) }}</template>
            </el-table-column>
            <el-table-column prop="area_real_um2" label="μm²" width="90">
              <template #default="scope">{{ formatMetric(scope.row.area_real_um2) }}</template>
            </el-table-column>
            <el-table-column :label="$t('aiAnalysis.taskDetail.colStatus')" width="80" align="center">
              <template #default="scope">
                <span :class="statusBadgeClass(scope.row)">{{ objectStatusLabel(scope.row) }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('aiAnalysis.taskDetail.colOperator')" min-width="88" show-overflow-tooltip>
              <template #default="scope">
                <span class="em-muted" :title="scope.row.annotator || ''">{{ formatAnnotator(scope.row) }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('aiAnalysis.taskDetail.colActions')" width="140" fixed="right">
              <template #default="scope">
                <el-button size="small" link type="primary" @click.stop="goEditObject(scope.row)">{{ $t('aiAnalysis.taskDetail.refine') }}</el-button>
                <el-button size="small" link type="success" @click.stop="onReview(scope.row.object_id, 'accepted', true)">{{ $t('aiAnalysis.taskDetail.keepShort') }}</el-button>
                <el-button size="small" link type="danger" @click.stop="onReview(scope.row.object_id, 'rejected', false)">{{ $t('aiAnalysis.taskDetail.discardShort') }}</el-button>
              </template>
            </el-table-column>
          </el-table>
          </div>
          <div v-if="detailTableTotal > 0" class="objects-table-foot">
            <el-pagination
              background
              layout="total, sizes, prev, pager, next"
              :total="detailTableTotal"
              :current-page="objectsPage"
              :page-size="objectsPageSize"
              :page-sizes="[20, 50, 100]"
              @current-change="onObjectsPageChange"
              @size-change="onObjectsPageSizeChange"
            />
          </div>
          <el-empty v-if="!taskObjectsLoading && !detailTableTotal" :description="$t('aiAnalysis.taskDetail.noObjects')" />
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="$t('aiAnalysis.taskDetail.tabEditContour')" name="edit">
        <el-card class="em-card compact-card">
          <div class="edit-toolbar">
            <el-button v-if="pageTab === 'edit'" link type="primary" size="small" @click="pageTab = 'review'">
              {{ $t('aiAnalysis.taskDetail.backToReview') }}
            </el-button>
            <el-button
              v-if="selectedImage"
              type="primary"
              size="small"
              :loading="continueAnnotLoading"
              @click="goContinueInAnnotation"
            >
              {{ $t('aiAnalysis.taskDetail.continueInAnnotation') }}
            </el-button>
            <span v-if="annotationLink.annotation_task_id" class="em-muted edit-link-hint">
              {{ $t('aiAnalysis.taskDetail.linkedAnnotationTask') }}
              <code class="em-mono">{{ annotationLink.annotation_task_id }}</code>
            </span>
          </div>
          <p class="contour-rule-hint em-muted">{{ $t('aiAnalysis.taskDetail.contourRuleHint') }}</p>

          <template v-if="selectedImage && (editObject || editMode === 'create')">
            <div v-if="editMode === 'create'" class="create-class-row">
              <el-radio-group v-model="manualClassPickMode" size="small">
                <el-radio-button value="dict">{{ $t('aiAnalysis.taskDetail.sourceDict') }}</el-radio-button>
                <el-radio-button value="custom">{{ $t('aiAnalysis.taskDetail.sourceCustom') }}</el-radio-button>
              </el-radio-group>
              <el-select
                v-if="manualClassPickMode === 'dict'"
                v-model="newObjectClassName"
                filterable
                size="small"
                :placeholder="$t('aiAnalysis.taskDetail.addClassPlaceholder')"
                style="width: 220px"
              >
                <el-option-group v-if="suggestedClassOptions.length" :label="$t('aiAnalysis.taskDetail.optionGroupRelated')">
                  <el-option
                    v-for="opt in suggestedClassOptions"
                    :key="'s-' + opt.value"
                    :label="opt.label"
                    :value="opt.value"
                  />
                </el-option-group>
                <el-option-group :label="$t('aiAnalysis.taskDetail.optionGroupDict')">
                  <el-option
                    v-for="opt in dictClassOptions"
                    :key="'d-' + opt.value"
                    :label="opt.label"
                    :value="opt.value"
                  />
                </el-option-group>
              </el-select>
              <el-input
                v-else
                v-model="manualCustomClassCode"
                size="small"
                :placeholder="$t('aiAnalysis.taskDetail.customCodePlaceholder')"
                class="em-mono-input custom-class-input"
              />
              <el-button
                v-if="editMode === 'create'"
                type="success"
                size="small"
                @click="finishAddObjects"
              >
                {{ $t('aiAnalysis.taskDetail.finishAdd') }}
              </el-button>
            </div>
            <div v-else-if="editObject" class="edit-object-title">
              #{{ editDisplayIndex }} {{ classLabel(editObject.class_name) }}
              <span v-if="isRejected(editObject)" class="em-muted rejected-edit-tag">{{ $t('aiAnalysis.taskDetail.discardedTag') }}</span>
            </div>
            <ObjectPolygonEditor
              v-if="rawImageUrl"
              :image-url="rawImageUrl"
              :mode="editMode"
              :object-item="editObject"
              :peer-objects="objects"
              :display-index="editDisplayIndex"
              :class-name="manualClassName"
              :task-id="taskId"
              :image-id="selectedImage"
              @saved="onGeometrySaved"
              @created="onManualObjectCreated"
            />
            <el-empty v-else :description="$t('aiAnalysis.taskDetail.loadingRawImage')" />
          </template>
          <el-empty v-else :description="$t('aiAnalysis.taskDetail.editHintEmpty')" />
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-drawer v-model="groupDrawer" :title="$t('aiAnalysis.taskDetail.groupDrawerTitle')" size="560px" destroy-on-close>
      <p v-if="groupContext.set_name" class="drawer-hint em-muted">
        {{ $t('aiAnalysis.taskDetail.groupSetLabel', { name: groupContext.set_name }) }}
        <code v-if="groupContext.set_id" class="em-mono">{{ groupContext.set_id }}</code>
      </p>
      <ExperimentGroupEditor
        ref="taskGroupEditor"
        v-model:groups="taskEditorGroups"
        v-model:set-name="taskGroupSetName"
        v-model:set-id="taskGroupSetId"
        pick-only
        :allow-save="false"
      />
      <div class="drawer-foot">
        <el-button type="primary" :loading="groupSaving" :disabled="!taskGroupSetId" @click="saveTaskGroupEditor">
          {{ $t('aiAnalysis.taskDetail.bindSet') }}
        </el-button>
      </div>
    </el-drawer>
  </div>
</template>
<script>
/**
 * methods are split into mixins; this file keeps template/style/data/computed/watch/lifecycle.
 */
import ObjectReviewViewer from '../../components/analysis/ObjectReviewViewer.vue'
import ObjectPolygonEditor from '../../components/analysis/ObjectPolygonEditor.vue'
import ScaleLabelPanel from '../../components/image/ScaleLabelPanel.vue'
import ExperimentGroupEditor from '../../components/group/ExperimentGroupEditor.vue'
// Import aiTaskStatusLabel, used by statusLabel
import { aiTaskStatusLabel } from '../../utils/taskStatusI18n.js'

import taskDetailMethodsMixin from './mixins/taskDetailMethodsMixin.js'

export default {
  name: 'TaskDetail',
  components: { ObjectReviewViewer, ObjectPolygonEditor, ScaleLabelPanel, ExperimentGroupEditor },
  mixins: [taskDetailMethodsMixin],
  data () {
    return {
      loading: false,
      pageTab: 'review',
      progress: {},
      results: [],
      objects: [],
      taskObjects: [],
      taskObjectsLoading: false,
      objectsImageFilter: '',
      objectsClassFilter: '',
      objectsPage: 1,
      objectsPageSize: 50,
      selectedImage: null,
      selectedRow: null,
      classSummary: [],
      taskSummary: {},
      highlightObjectId: '',
      rawImageUrl: '',
      editObjectId: '',
      editMode: 'edit',
      newObjectClassName: '',
      manualClassPickMode: 'dict',
      manualCustomClassCode: '',
      dictTarget: [],
      imageReviewFilter: 'all',
      batchReviewLoading: false,
      reviewKeyHandler: null,
      scaleLoading: false,
      groupContext: {},
      groupDrawer: false,
      groupSaving: false,
      taskEditorGroups: [],
      taskGroupSetName: '',
      taskGroupSetId: '',
      annotationLink: {},
      continueAnnotLoading: false
    }
  },
  computed: {
    taskId () { return this.$route.params.taskId },
    groupOptions () {
      return (this.groupContext && this.groupContext.groups) || []
    },
    imageGroupMap () {
      return (this.groupContext && this.groupContext.image_groups) || {}
    },
    scaleMissingCount () {
      return (this.results || []).filter((r) => !r.scale_calibrated).length
    },
    scaleAlertText () {
      const rows = (this.results || []).filter((r) => !r.scale_calibrated)
      if (!rows.length) return ''
      const preview = rows.slice(0, 3).map((r) => this.imageDisplayName(r.image_id, r)).join(', ')
      const more = rows.length > 3
        ? this.$t('aiAnalysis.taskDetail.scaleUncalibratedMore', { count: rows.length })
        : ''
      return this.$t('aiAnalysis.taskDetail.scaleUncalibrated', { preview, more })
    },
    selectedScaleRow () {
      if (!this.selectedImage) return null
      return (this.results || []).find((r) => r.image_id === this.selectedImage) || null
    },
    selectedScaleInfo () {
      const row = this.selectedScaleRow
      if (!row) return null
      return {
        is_calibrated: !!row.scale_calibrated,
        pixel_size_um: row.pixel_size_um,
        scale_bar_pixel_length: row.scale_bar_pixel_length,
        scale_bar_real_length: row.scale_bar_real_length,
        scale_bar_unit: row.scale_bar_unit,
        calibration_method: row.calibration_method
      }
    },
    selectedScaleCalibrated () {
      if (!this.selectedImage) return true
      const row = (this.results || []).find((r) => r.image_id === this.selectedImage)
      return row ? !!row.scale_calibrated : true
    },
    selectedImageIndex () {
      if (!this.selectedImage || !this.results.length) return -1
      return this.results.findIndex((r) => r.image_id === this.selectedImage)
    },
    canGoNextImage () {
      const i = this.selectedImageIndex
      return i >= 0 && i < this.results.length - 1
    },
    canGoPrevImage () {
      return this.selectedImageIndex > 0
    },
    imageNavIndexText () {
      const i = this.selectedImageIndex
      if (i < 0) return ''
      return `${i + 1} / ${this.results.length}`
    },
    imageScaleMap () {
      const map = {}
      ;(this.results || []).forEach((r) => {
        map[r.image_id] = r
      })
      return map
    },
    pageTitle () {
      const name = (this.progress.task_name || this.taskSummary.task_name || '').trim()
      return name || this.taskId
    },
    taskStatusClass () {
      const s = (this.progress.status || '').toLowerCase()
      if (s === 'completed') return 'sig-badge success-sig'
      if (s === 'failed') return 'sig-badge danger-sig'
      if (s === 'running') return 'sig-badge warning-sig'
      return 'sig-badge regular-sig'
    },
    statusLabel () {
      return aiTaskStatusLabel(this.$t.bind(this), this.progress.status)
    },
    numberedObjects () {
      return (this.objects || []).map((o, idx) => ({
        ...o,
        displayIndex: idx + 1
      }))
    },
    reviewStatsText () {
      let kept = 0
      let rejected = 0
      let pending = 0
      ;(this.objects || []).forEach((o) => {
        if (this.isRejected(o)) {
          rejected += 1
        } else if (o.review_status === 'accepted') {
          kept += 1
        } else {
          pending += 1
        }
      })
      return this.$t('aiAnalysis.taskDetail.imageObjectSummary', {
        total: this.objects.length,
        kept,
        rejected,
        pending
      })
    },
    detailTableTotal () {
      return this.filteredDetailObjects.length
    },
    filteredDetailObjects () {
      const counter = {}
      let list = (this.taskObjects || []).map((o) => {
        const img = o.image_id || ''
        counter[img] = (counter[img] || 0) + 1
        return { ...o, displayIndex: counter[img] }
      })
      if (this.objectsImageFilter) {
        list = list.filter((o) => o.image_id === this.objectsImageFilter)
      }
      if (this.objectsClassFilter) {
        list = list.filter((o) => (o.class_name || '') === this.objectsClassFilter
          || (o.class_name || '').toLowerCase() === this.objectsClassFilter.toLowerCase())
      }
      return list
    },
    detailTableObjects () {
      const start = (this.objectsPage - 1) * this.objectsPageSize
      return this.filteredDetailObjects.slice(start, start + this.objectsPageSize)
    },
    editObject () {
      if (!this.editObjectId) return null
      return (this.objects || []).find((o) => o.object_id === this.editObjectId) || null
    },
    editDisplayIndex () {
      const idx = (this.numberedObjects || []).findIndex((o) => o.object_id === this.editObjectId)
      return idx >= 0 ? idx + 1 : 0
    },
    suggestedClassCodes () {
      const codes = new Set()
      const tc = (this.progress.target_code || '').trim()
      if (tc && !NON_OBJECT_CLASS_CODES.has(tc)) {
        codes.add(tc)
      }
      if (['__all__', 'all', 'plant_organelle'].includes(tc)) {
        PLANT_ORGANELLE_CLASSES.forEach((c) => codes.add(c))
      }
      ;(this.classSummary || []).forEach((c) => {
        if (c.dict_code) codes.add(c.dict_code)
        if (c.class_name) codes.add(c.class_name)
      })
      ;(this.objects || []).forEach((o) => {
        if (o.class_name) codes.add(o.class_name)
      })
      return Array.from(codes).filter((c) => c && !NON_OBJECT_CLASS_CODES.has(c))
    },
    suggestedClassOptions () {
      return this.buildClassOptionList(this.suggestedClassCodes)
    },
    dictClassOptions () {
      const dictCodes = (this.dictTarget || [])
        .map((d) => (d.code || '').trim())
        .filter((c) => c && !NON_OBJECT_CLASS_CODES.has(c))
      return this.buildClassOptionList(dictCodes)
    },
    manualClassName () {
      if (this.manualClassPickMode === 'custom') {
        return (this.manualCustomClassCode || '').trim()
      }
      return (this.newObjectClassName || '').trim()
    },
    defaultClassName () {
      const suggested = this.suggestedClassCodes
      if (suggested.length) return suggested[0]
      const dictFirst = (this.dictClassOptions[0] && this.dictClassOptions[0].value) || ''
      return dictFirst || 'chloroplast'
    }
  },
  mounted () {
    this.fetch()
    this.$api.system.listTargetType().then((r) => { this.dictTarget = (r && r.data) || [] })
    this.reviewKeyHandler = (e) => this.onReviewKeydown(e)
    window.addEventListener('keydown', this.reviewKeyHandler)
  },
  beforeUnmount () {
    if (this.reviewKeyHandler) {
      window.removeEventListener('keydown', this.reviewKeyHandler)
    }
  },
  watch: {
    objectsImageFilter () {
      this.objectsPage = 1
    },
    objectsClassFilter () {
      this.objectsPage = 1
    },
    detailTableTotal (total) {
      const maxPage = Math.max(1, Math.ceil(total / this.objectsPageSize) || 1)
      if (this.objectsPage > maxPage) {
        this.objectsPage = maxPage
      }
    },
    pageTab (val) {
      if (val === 'objects' && !this.taskObjects.length && !this.taskObjectsLoading) {
        this.loadAllTaskObjects()
      }
      if (val === 'review') {
        this.$nextTick(() => this.focusReviewViewer())
      }
    }
  },
}
</script>

<style scoped>
.task-detail-container.compact {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.page-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 14px;
  background: var(--em-bg-card);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
}

.page-header-main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.page-title {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.3;
}

.header-meta {
  font-size: 12px;
  color: var(--em-text-secondary);
  font-family: var(--em-font-mono);
}

.class-chip {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: var(--em-radius-sm);
  background: var(--em-glow-primary-bg);
  border: 1px solid var(--em-glow-primary-border);
  color: var(--em-tag-accent-text);
  cursor: pointer;
}

.class-chip:hover {
  opacity: 0.85;
}

.page-header-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.compact-tabs :deep(.el-tabs__header) {
  margin-bottom: 8px;
}

.compact-card {
  margin-bottom: 0;
}

.review-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}

.image-select {
  width: min(320px, 100%);
}

.review-stats {
  font-size: 12px;
  color: var(--em-text-secondary);
  font-family: var(--em-font-mono);
}

.review-layout {
  align-items: flex-start;
}

.review-loading {
  padding: 48px 16px;
  text-align: center;
  font-size: 13px;
}

.hud-tag {
  font-family: var(--em-font-mono);
  font-size: 11px;
  background-color: var(--em-badge-chip-bg);
  border: 1px solid var(--em-glow-primary-border);
  color: var(--em-tag-accent-text);
  padding: 2px 6px;
  border-radius: var(--em-radius-sm);
}

.idx-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 26px;
  height: 26px;
  border-radius: 50%;
  font-family: var(--em-font-mono);
  font-size: 12px;
  font-weight: 700;
  color: var(--em-text-primary);
  background: var(--em-float-badge-bg);
  border: 1px solid var(--em-border-strong);
}

.idx-badge.sm {
  min-width: 22px;
  height: 22px;
  font-size: 11px;
}

:deep(.row-highlight td) {
  background: var(--em-table-hover-bg) !important;
}

:deep(.row-rejected td) {
  opacity: 0.55;
}

.objects-detail-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  margin-bottom: 10px;
}

.objects-detail-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.objects-table-summary {
  font-size: 12px;
  margin-left: 4px;
}

.objects-table-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 10px;
}

.image-id-cell {
  font-size: 11px;
  color: var(--em-text-secondary);
}

.edit-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.contour-rule-hint {
  margin: 0 0 10px;
  font-size: 12px;
  line-height: 1.5;
}

.edit-link-hint {
  font-size: 12px;
}

.create-class-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.custom-class-input {
  width: 200px;
}

.edit-object-title {
  font-size: 13px;
  font-weight: 600;
  margin-bottom: 8px;
}

.rejected-edit-tag {
  margin-left: 6px;
  font-size: 12px;
  font-weight: normal;
}

.review-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.image-nav-index {
  font-size: 12px;
  color: var(--em-text-secondary);
  min-width: 48px;
}

.scale-under-image {
  margin-top: 8px;
}

.scale-foot-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 12px 16px;
}

.image-nav-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  min-width: min(100%, 360px);
}

.scale-foot-bar :deep(.scale-label-panel) {
  flex: 1 1 280px;
  min-width: 0;
}

.review-image-col {
  display: flex;
  flex-direction: column;
}

.image-name-cell {
  font-size: 12px;
  color: var(--em-text-primary);
  word-break: break-all;
}

.review-group-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--em-text-secondary);
}

.inline-group-select {
  width: 110px;
}

.group-name-readonly {
  color: var(--em-text-primary);
}

.drawer-hint {
  margin: 0 0 12px;
  font-size: 12px;
}

.drawer-foot {
  margin-top: 16px;
}

.scale-alert {
  margin-bottom: 10px;
}
.scale-card {
  margin-bottom: 10px;
}
.scale-inline-card {
  margin-bottom: 12px;
  border: 1px solid var(--em-border-base);
}
.scale-dialog-hint {
  font-size: 12px;
  color: var(--em-text-muted);
  margin: 0 0 12px;
}

@media (max-width: 767px) {
  .page-header {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }

  .page-header-main {
    flex-direction: column;
    align-items: flex-start;
  }

  .page-header-actions {
    justify-content: flex-start;
    flex-wrap: wrap;
  }

  .review-toolbar,
  .edit-toolbar,
  .objects-detail-toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .review-toolbar .el-select,
  .image-select {
    width: 100% !important;
  }

  .custom-class-input {
    width: 100%;
    max-width: none;
  }

  .objects-table-foot {
    flex-direction: column;
    align-items: stretch;
  }

  .inline-group-select {
    width: 100%;
  }
}
</style>
