<template>
  <div class="editor-layout">
    <div class="canvas-panel">
      <el-card class="em-card workspace-card workspace-card--busy-host">
        <div v-show="!vm.focusMode" class="workspace-toolbar workspace-toolbar--primary">
          <div v-if="vm.imageNavVisible" class="toolbar-group toolbar-group--image">
            <span class="toolbar-label">{{ $t('annotation.editorUi.currentImage') }}</span>
            <el-button-group>
              <el-button size="small" :disabled="!vm.canGoPrevImage" :loading="vm.imageNavLoading" @click="vm.goPrevImage">
                {{ $t('annotation.editorUi.prevImage') }}
              </el-button>
              <el-button size="small" :disabled="!vm.canGoNextImage" :loading="vm.imageNavLoading" @click="vm.goNextImage">
                {{ $t('annotation.editorUi.nextImage') }}
              </el-button>
            </el-button-group>
            <span class="image-nav-pos em-muted">{{ vm.imageNavPositionText }}</span>
            <el-select
              v-if="vm.imageNavMode === 'task'"
              v-model="vm.currentImageId"
              filterable
              size="small"
              class="toolbar-image-select"
              @change="vm.onImagePick"
            >
              <el-option v-for="id in vm.taskImageIds" :key="id" :label="id" :value="id" />
            </el-select>
          </div>
          <div class="toolbar-group toolbar-group--class">
            <span class="toolbar-label">{{ $t('annotation.editorUi.canvasTargetLabel') }}</span>
            <el-radio-group v-model="vm.classPickMode" size="small" class="class-mode-inline">
              <el-radio-button value="dict">{{ $t('annotation.editorUi.dict') }}</el-radio-button>
              <el-radio-button value="custom">{{ $t('annotation.editorUi.custom') }}</el-radio-button>
            </el-radio-group>
            <el-select
              v-if="vm.classPickMode === 'dict'"
              v-model="vm.currentClass"
              filterable
              clearable
              size="small"
              :placeholder="$t('annotation.editorUi.canvasTargetPlaceholder')"
              class="toolbar-class-input"
            >
              <el-option v-for="o in vm.classOptions" :key="o.code" :label="o.label" :value="o.code" />
            </el-select>
            <el-input
              v-else
              v-model="vm.customClassCode"
              size="small"
              :placeholder="$t('annotation.editorUi.customCodePlaceholder')"
              class="toolbar-class-input em-mono-input"
            />
            <el-tag v-if="vm.effectiveClass" size="small" type="success" effect="plain">
              {{ vm.classLabelText(vm.effectiveClass) }}
            </el-tag>
            <el-color-picker
              v-if="vm.effectiveClass"
              :model-value="vm.effectiveClassColor"
              size="small"
              class="toolbar-class-color"
              :disabled="vm.classColorSaving"
              :title="$t('annotation.editorUi.classColorHint')"
              @change="vm.onClassColorChange"
            />
          </div>
          <div v-if="vm.currentImageId" class="toolbar-group toolbar-group--scale">
            <ScaleLabelPanel
              :image-id="vm.currentImageId"
              :scale="vm.currentScaleInfo"
              :image-url="vm.previewImageUrl"
              inline
              compact
              @updated="vm.onScaleUpdated"
            />
            <el-tag
              size="small"
              :type="vm.scaleCalibrated ? 'success' : 'warning'"
              effect="plain"
            >
              {{ vm.scaleCalibrated ? $t('annotation.editorUi.scaleBadgeOk') : $t('annotation.editorUi.scaleBadgeNeed') }}
            </el-tag>
          </div>
        </div>

        <div v-show="!vm.focusMode" class="workspace-toolbar workspace-toolbar--secondary">
          <el-radio-group v-model="vm.editMode" size="small" :disabled="vm.samModeActive" @change="vm.onEditModeChange">
            <el-radio-button value="pick">{{ $t('annotation.editorUi.modePick') }}</el-radio-button>
            <el-radio-button value="create">{{ $t('annotation.editorUi.modeCreate') }}</el-radio-button>
            <el-radio-button value="edit" :disabled="!vm.editObject">{{ $t('annotation.editorUi.modeEdit') }}</el-radio-button>
          </el-radio-group>
          <template v-if="vm.editMode === 'pick' && vm.pickedObjectIds.length">
            <el-tag size="small" type="info" effect="plain">{{ $t('annotation.editorUi.pickedCount', { count: vm.pickedObjectIds.length }) }}</el-tag>
            <el-button size="small" type="danger" plain @click="vm.onDeletePicked">{{ $t('annotation.editorUi.deleteSelected') }}</el-button>
            <el-button size="small" link @click="vm.clearPicked">{{ $t('annotation.editorUi.clearPick') }}</el-button>
            <el-button
              v-if="vm.pickedObjectIds.length === 1 && vm.editObject"
              size="small"
              type="primary"
              plain
              @click="vm.editMode = 'edit'"
            >
              {{ $t('annotation.editorUi.refineContour') }}
            </el-button>
          </template>
          <template v-else-if="vm.editObject && vm.editMode === 'edit'">
            <el-tag size="small" type="info" effect="plain">{{ vm.classLabelText(vm.editObject.class_name) }}</el-tag>
            <el-tag
              v-if="vm.formatAnnotator(vm.editObject) !== '-'"
              size="small"
              type="info"
              effect="plain"
              :title="vm.editObject.annotator || ''"
            >
              {{ $t('annotation.editorUi.operatorTag', { name: vm.formatAnnotator(vm.editObject) }) }}
            </el-tag>
            <el-button size="small" type="danger" plain @click="vm.onDeleteObject(vm.editObject)">{{ $t('annotation.editorUi.delete') }}</el-button>
          </template>
          <span v-if="vm.canvasStatusText" class="canvas-status em-muted">{{ vm.canvasStatusText }}</span>
          <div class="history-actions">
            <el-button
              size="small"
              :type="vm.imageAdjustOpen || vm.imageAdjustParams ? 'primary' : 'default'"
              :plain="!vm.imageAdjustOpen"
              :disabled="!vm.previewImageUrl"
              @click="vm.imageAdjustOpen = !vm.imageAdjustOpen"
            >
              {{ $t('imageDb.detailPage.adjustToggle') }}
            </el-button>
            <el-button size="small" type="primary" plain @click="vm.toggleFocusMode">
              {{ $t('annotation.editorUi.enterFocusMode') }}
            </el-button>
            <el-button size="small" link type="primary" @click="vm.resetPreviewLayout">
              {{ $t('annotation.editorUi.resetPreviewSize') }}
            </el-button>
            <el-button size="small" :disabled="!vm.canUndoEdit" :title="$t('annotation.editorUi.undoHint')" @click="vm.undoEdit">
              {{ $t('annotation.editorUi.undo') }}
            </el-button>
            <el-button size="small" :disabled="!vm.canRedoEdit" :title="$t('annotation.editorUi.redoHint')" @click="vm.redoEdit">
              {{ $t('annotation.editorUi.redo') }}
            </el-button>
          </div>
        </div>

        <!-- Quick-action bar for click/refine in fullscreen mode -->
        <div
          v-if="vm.focusMode && ((vm.editMode === 'pick' && vm.pickedObjectIds.length) || (vm.editObject && vm.editMode === 'edit'))"
          class="focus-action-bar"
        >
          <template v-if="vm.editMode === 'pick' && vm.pickedObjectIds.length">
            <el-tag size="small" type="info" effect="plain">{{ $t('annotation.editorUi.pickedCount', { count: vm.pickedObjectIds.length }) }}</el-tag>
            <el-button size="small" type="danger" plain @click="vm.onDeletePicked">{{ $t('annotation.editorUi.deleteSelected') }}</el-button>
            <el-button size="small" link @click="vm.clearPicked">{{ $t('annotation.editorUi.clearPick') }}</el-button>
            <el-button
              v-if="vm.pickedObjectIds.length === 1 && vm.editObject"
              size="small"
              type="primary"
              plain
              @click="vm.editMode = 'edit'"
            >
              {{ $t('annotation.editorUi.refineContour') }}
            </el-button>
          </template>
          <template v-else-if="vm.editObject && vm.editMode === 'edit'">
            <el-tag size="small" type="info" effect="plain">{{ vm.classLabelText(vm.editObject.class_name) }}</el-tag>
            <el-tag
              v-if="vm.formatAnnotator(vm.editObject) !== '-'"
              size="small"
              type="info"
              effect="plain"
              :title="vm.editObject.annotator || ''"
            >
              {{ $t('annotation.editorUi.operatorTag', { name: vm.formatAnnotator(vm.editObject) }) }}
            </el-tag>
            <el-button size="small" type="danger" plain @click="vm.onDeleteObject(vm.editObject)">{{ $t('annotation.editorUi.delete') }}</el-button>
          </template>
        </div>

        <el-alert
          v-if="vm.previewImageUrl && !vm.effectiveClass"
          type="warning"
          :closable="false"
          show-icon
          :title="$t('annotation.editorUi.selectClassBanner')"
          class="target-banner"
        />

        <div
          ref="canvasResizeWrap"
          class="canvas-resize-wrap"
          :style="vm.canvasWrapStyle"
        >
          <div class="canvas-host">
            <ObjectPolygonEditor
              v-if="vm.previewImageUrl"
              ref="polyEditor"
              :key="vm.editorKey"
              :image-url="vm.previewImageUrl"
              :mode="vm.editorPolygonMode"
              :object-item="vm.editMode === 'edit' ? vm.editObject : null"
              :peer-objects="vm.displayPeerObjects"
              :display-index="vm.editDisplayIndex"
              :class-name="vm.effectiveClass"
              save-context="annotation"
              :annotation-task-id="vm.taskId"
              :task-id="vm.taskId"
              :image-id="vm.currentImageId"
              :interaction-mode="vm.interactionMode"
              :interaction-markers="vm.interactionMarkers"
              :sam-brush-size="vm.samBrushSize"
              :sam-brush-tool="vm.samBrushTool"
              :interaction-locked="vm.samRunning || vm.aiPredictBusy || vm.canvasImageLoading"
              :peer-overlay-strong="true"
              :object-pick-mode="vm.objectPickModeEnabled"
              :highlight-object-ids="vm.canvasHighlightObjectIds"
              :fill-parent="true"
              :class-color-map="vm.classColorMap"
              :image-adjust="vm.imageAdjustParams"
              :initial-view-state="vm.currentViewState"
              @created="vm.onObjectCreated"
              @saved="vm.onObjectSaved"
              @interaction-point="vm.onInteractionPoint"
              @interaction-rect="vm.onInteractionRect"
              @interaction-brush="vm.onInteractionBrush"
              @interaction-polygon="vm.onInteractionPolygon"
              @interaction-line="vm.onInteractionLine"
              @peer-pick="vm.onPeerPick"
              @view-state-change="vm.onViewStateChange"
              @update:sam-brush-tool="vm.samBrushTool = $event"
              @image-load-start="vm.onCanvasImageLoadStart"
              @image-load-end="vm.onCanvasImageLoadEnd"
            />
            <div
              v-if="vm.canvasImageLoading"
              class="canvas-image-loading"
            >
              <div class="canvas-image-loading-text">
                {{ $t('annotation.editorUi.previewLoadingLarge') }}
              </div>
            </div>
          </div>
          <div class="resize-handle handle-n" :title="$t('annotation.editorUi.resizePreviewN')" @mousedown.prevent="vm.startCanvasResize('n', $event)" />
          <div class="resize-handle handle-e" :title="$t('annotation.editorUi.resizePreviewE')" @mousedown.prevent="vm.startCanvasResize('e', $event)" />
          <div class="resize-handle handle-s" :title="$t('annotation.editorUi.resizePreviewS')" @mousedown.prevent="vm.startCanvasResize('s', $event)" />
          <div class="resize-handle handle-w" :title="$t('annotation.editorUi.resizePreviewW')" @mousedown.prevent="vm.startCanvasResize('w', $event)" />
          <div class="resize-handle handle-ne" :title="$t('annotation.editorUi.resizePreview')" @mousedown.prevent="vm.startCanvasResize('ne', $event)" />
          <div class="resize-handle handle-se" :title="$t('annotation.editorUi.resizePreview')" @mousedown.prevent="vm.startCanvasResize('se', $event)" />
          <div class="resize-handle handle-sw" :title="$t('annotation.editorUi.resizePreview')" @mousedown.prevent="vm.startCanvasResize('sw', $event)" />
          <div class="resize-handle handle-nw" :title="$t('annotation.editorUi.resizePreview')" @mousedown.prevent="vm.startCanvasResize('nw', $event)" />
        </div>
        <div v-if="vm.previewImageUrl" v-show="vm.imageAdjustOpen" class="canvas-adjust-float">
          <el-button class="canvas-adjust-close" size="small" link @click="vm.imageAdjustOpen = false">
            {{ $t('imageDb.close') }}
          </el-button>
          <ImageAdjustPanel
            :image-url="vm.previewImageUrl"
            keep-params
            :show-export="false"
            :extra-hint="$t('annotation.xalPanel.displayAdjustNote')"
            @update:params="vm.imageAdjustParams = $event"
          />
        </div>
        <AiPredictBusyOverlay
          v-if="vm.aiPredictBusy"
          :title="vm.aiPredictBusy.title"
          :hint="vm.aiPredictBusy.hint"
          :eta-hint="vm.aiPredictBusy.etaHint"
          :elapsed-sec="vm.aiPredictBusy.elapsedSec"
        />
        <el-empty v-else-if="!vm.previewLoading && !vm.previewImageUrl" :description="$t('annotation.editorUi.noPreview')" />
        <div v-else-if="vm.previewLoading" class="preview-loading em-muted">{{ $t('annotation.editorUi.previewLoading') }}</div>
      </el-card>
    </div>

    <div
      v-show="!vm.focusMode"
      class="layout-splitter-v"
      :title="$t('annotation.editorUi.resizeToolPanel')"
      @mousedown.prevent="vm.startToolPanelResize"
      @dblclick.prevent="vm.resetToolPanelWidth"
    />

    <aside
      class="tool-panel"
      :class="{
        'is-mobile-sheet-open': vm.mobileToolPanelOpen && vm.isMobileViewport,
        'is-focus-float': vm.focusMode,
        'is-focus-float-open': vm.focusMode && vm.focusFloatOpen
      }"
      :style="vm.toolPanelInlineStyle"
    >
      <el-tabs v-model="vm.sideTab" class="side-tool-tabs">
        <el-tab-pane :label="vm.objectsTabLabel" name="objects">
          <div class="tool-pane tool-pane--objects">
            <div class="tool-pane-head">
              <el-button size="small" type="primary" plain @click="vm.startCreate">{{ $t('annotation.editorUi.addObject') }}</el-button>
              <el-button size="small" link @click="vm.loadTaskObjects">{{ $t('annotation.editorUi.refresh') }}</el-button>
              <el-button
                v-if="vm.pickedObjectIds.length"
                size="small"
                type="danger"
                plain
                @click="vm.onDeletePicked"
              >
                {{ $t('annotation.editorUi.deleteSelected') }} ({{ vm.pickedObjectIds.length }})
              </el-button>
            </div>
            <p v-if="vm.objectsLoadTruncated" class="objects-truncated-hint em-muted">
              {{ $t('annotation.editorUi.truncatedHint', { shown: vm.taskObjects.length }) }}
            </p>
            <div class="object-filter-row">
              <el-input
                v-model="vm.objectKeyword"
                size="small"
                clearable
                class="object-keyword-input"
                :placeholder="$t('annotation.editorUi.objectKeywordPh')"
                @clear="vm.onObjectFilterChange"
                @keyup.enter="vm.onObjectFilterChange"
              />
              <el-select
                v-model="vm.objectFilterClass"
                clearable
                :placeholder="$t('annotation.editorUi.filterClass')"
                size="small"
                @change="vm.onObjectFilterChange"
              >
                <el-option :label="$t('annotation.editorUi.allClasses')" value="" />
                <el-option v-for="c in vm.objectClassOptions" :key="c" :label="vm.classLabelText(c)" :value="c" />
              </el-select>
              <el-select
                v-model="vm.objectFilterSource"
                clearable
                :placeholder="$t('annotation.editorUi.filterSource')"
                size="small"
                @change="vm.onObjectFilterChange"
              >
                <el-option :label="$t('annotation.editorUi.allSources')" value="" />
                <el-option :label="$t('annotation.editorUi.sourceAi')" value="ai" />
                <el-option :label="$t('annotation.editorUi.sourceManual')" value="manual" />
                <el-option :label="$t('annotation.editorUi.sourceCorrected')" value="corrected" />
              </el-select>
            </div>
            <p v-if="vm.filteredObjectTotal !== vm.taskObjects.length" class="filter-result-hint em-muted">
              {{ $t('annotation.editorUi.filterCount', { filtered: vm.filteredObjectTotal, total: vm.taskObjects.length }) }}
            </p>
            <div class="object-table-wrap">
              <el-table
                ref="objectTable"
                :data="vm.pagedTaskObjects"
                size="small"
                stripe
                height="100%"
                highlight-current-row
                row-key="object_id"
                :row-class-name="vm.objectRowClassName"
                @row-click="vm.onObjectRowClick"
                @selection-change="vm.onObjectTableSelectionChange"
                @sort-change="vm.onObjectTableSortChange"
              >
                <el-table-column type="selection" width="36" reserve-selection />
                <el-table-column
                  prop="class_name"
                  :label="$t('annotation.editorUi.colClass')"
                  min-width="72"
                  sortable="custom"
                  show-overflow-tooltip
                >
                  <template #default="s">
                    <span class="class-cell">
                      <span
                        class="class-swatch"
                        :style="{ background: vm.classColorOf(s.row.class_name) }"
                      />
                      <span class="hud-tag">{{ vm.classLabelText(s.row.class_name) }}</span>
                    </span>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="confidence"
                  :label="$t('annotation.editorUi.colConf')"
                  width="64"
                  align="right"
                  sortable="custom"
                >
                  <template #default="s">
                    <span class="em-muted">{{ vm.formatConf(s.row.confidence) }}</span>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="source"
                  :label="$t('annotation.editorUi.colSource')"
                  width="64"
                  sortable="custom"
                >
                  <template #default="s">
                    <span class="em-muted">{{ vm.sourceLabel(s.row.source) }}</span>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="annotator_sort"
                  :label="$t('annotation.editorUi.colOperator')"
                  min-width="72"
                  sortable="custom"
                  show-overflow-tooltip
                >
                  <template #default="s">
                    <span class="em-muted" :title="s.row.annotator || ''">{{ vm.formatAnnotator(s.row) }}</span>
                  </template>
                </el-table-column>
                <el-table-column :label="$t('annotation.editorUi.colActions')" width="88" fixed="right">
                  <template #default="s">
                    <el-button size="small" link type="primary" @click.stop="vm.startEdit(s.row)">{{ $t('annotation.editorUi.refine') }}</el-button>
                    <el-button size="small" link type="danger" @click.stop="vm.onDeleteObject(s.row)">{{ $t('annotation.editorUi.delete') }}</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </div>
            <div v-if="vm.filteredObjectTotal > 0" class="object-pagination">
              <el-pagination
                small
                background
                layout="total, sizes, prev, pager, next"
                :total="vm.filteredObjectTotal"
                :page-size="vm.objectPageSize"
                :current-page="vm.objectPage"
                :page-sizes="[10, 20, 50, 100]"
                @size-change="vm.onObjectPageSizeChange"
                @current-change="vm.onObjectPageChange"
              />
            </div>
            <div v-if="!vm.taskObjects.length" class="em-muted object-empty">{{ $t('annotation.editorUi.emptyObjects') }}</div>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('annotation.xalPanel.title')" name="ai">
          <div class="tool-pane tool-pane--ai">
            <XalPredictPanel
              ref="xalPanel"
              embedded
              :task-id="vm.taskId"
              :image-id="vm.currentImageId"
              :default-class="vm.defaultClassForPanel"
              :exemplar-object="vm.editObject"
              :exemplar-objects="vm.exemplarObjects"
              :task-class-hint="vm.taskClassHintText"
              :task-target-code="vm.annotatableTaskTargetCodes[0] || ''"
              :class-options="vm.classOptions"
              :class-pick-mode="vm.classPickMode"
              :current-class="vm.currentClass"
              :custom-class-code="vm.customClassCode"
              :exemplar-pick-active="vm.exemplarPickMode"
              :exemplar-candidates="vm.exemplarCandidatesForPanel"
              :sam-active="vm.samModeActive"
              :sam-prompt-count="vm.samPromptCount"
              :sam-auto-run="vm.samAutoRun"
              :sam-running="vm.samRunning"
              :sam-session-count="vm.samSessionCount"
              :sam-brush-size="vm.samBrushSize"
              :sam-brush-tool="vm.samBrushTool"
              :image-adjust="vm.imageAdjustParams"
              @update:class-pick-mode="vm.classPickMode = $event"
              @update:current-class="vm.currentClass = $event"
              @update:custom-class-code="vm.customClassCode = $event"
              @update:sam-auto-run="vm.samAutoRun = $event"
              @update:sam-brush-size="vm.samBrushSize = $event"
              @update:sam-brush-tool="vm.samBrushTool = $event"
              @toggle-exemplar-pick="vm.onToggleExemplarPick"
              @clear-exemplars="vm.clearExemplarSelection"
              @exemplar-ids-change="vm.onExemplarIdsChange"
              @remove-exemplar="vm.removeExemplarById"
              @applied="vm.onAiApplied"
              @cleared="vm.onAiCleared"
              @toggle-sam="vm.onToggleSam"
              @clear-prompts="() =>vm.resetSamPrompts(false)"
              @run-interactive="vm.onRunInteractive"
              @predict-busy-change="vm.onPredictBusyChange"
            />
          </div>
        </el-tab-pane>
      </el-tabs>
    </aside>
  </div>
</template>

<script>
/**
 * Annotation editor shell (top bar / canvas / sidebar / bottom)
 */
import ObjectPolygonEditor from '../../../components/analysis/ObjectPolygonEditor.vue'
import AiPredictBusyOverlay from '../../../components/annotation/AiPredictBusyOverlay.vue'
import XalPredictPanel from '../../../components/annotation/XalPredictPanel.vue'
import ScaleLabelPanel from '../../../components/image/ScaleLabelPanel.vue'
import ImageAdjustPanel from '../../../components/image/ImageAdjustPanel.vue'

export default {
  name: 'AnnotationEditorLayout',
  components: {
    ObjectPolygonEditor,
    AiPredictBusyOverlay,
    XalPredictPanel,
    ScaleLabelPanel,
    ImageAdjustPanel
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
