<template>
  <div class="polygon-editor" :class="{ 'polygon-editor--fill': fillParent }">
    <div v-if="toolbarVariant !== 'hidden'" class="editor-toolbar" :class="`editor-toolbar--${toolbarVariant}`">
      <div class="toolbar-left">
        <span class="mode-tag">{{ mode === 'create' ? $t('polygonEditor.modeCreate') : $t('polygonEditor.modeDraw') }}</span>
        <span v-if="mode === 'create' && className" class="class-pill">{{ classLabel(className) }}</span>
        <span class="hint">{{ modeHint }}</span>
      </div>
      <div class="toolbar-right">
        <template v-if="interactionMode === 'draw'">
          <template v-if="toolbarVariant === 'full'">
            <span class="zoom-label">{{ zoomPercent }}%</span>
            <el-button size="small" @click="zoomOut">{{ $t('polygonEditor.zoomOut') }}</el-button>
            <el-button size="small" @click="zoomIn">{{ $t('polygonEditor.zoomIn') }}</el-button>
            <el-button size="small" @click="resetView">{{ $t('polygonEditor.resetView') }}</el-button>
          </template>
          <span class="brush-label">{{ $t('polygonEditor.brushSpacing') }}</span>
          <el-slider
            v-model="brushSampleSpacing"
            :min="1"
            :max="10"
            :step="1"
            style="width: 120px"
            @change="onBrushSpacingChange"
          />
          <el-button size="small" @click="clearDrawing">{{ $t('polygonEditor.clear') }}</el-button>
          <el-button v-if="mode !== 'create' && toolbarVariant === 'full'" size="small" @click="resetPolygon">{{ $t('polygonEditor.resetAiContour') }}</el-button>
          <el-button
            v-if="mode !== 'create' && toolbarVariant === 'full' && objectItem && objectItem.holes && objectItem.holes.length"
            size="small"
            :disabled="fillHolesRequested"
            @click="fillHoles"
          >{{ $t('polygonEditor.fillHoles') }}</el-button>
          <el-button size="small" type="primary" :loading="saving" @click="onSave">
            {{ mode === 'create' ? $t('polygonEditor.addContinue') : $t('polygonEditor.saveContour') }}
          </el-button>
        </template>
        <template v-else>
          <span class="zoom-label">{{ zoomPercent }}%</span>
          <el-button size="small" @click="zoomOut">{{ $t('polygonEditor.zoomOut') }}</el-button>
          <el-button size="small" @click="zoomIn">{{ $t('polygonEditor.zoomIn') }}</el-button>
          <el-button size="small" @click="resetView">{{ $t('polygonEditor.resetView') }}</el-button>
          <span class="sam-mode-tag">{{ $t('polygonEditor.samPromptMode') }}</span>
          <el-radio-group
            v-if="interactionMode === 'sam-brush'"
            :model-value="samBrushTool"
            size="small"
            class="sam-brush-tool-group"
            @change="onSamBrushToolChange"
          >
            <el-radio-button value="paint">{{ $t('polygonEditor.brushPaint') }}</el-radio-button>
            <el-radio-button value="erase">{{ $t('polygonEditor.brushErase') }}</el-radio-button>
          </el-radio-group>
          <el-button
            v-if="interactionMode === 'sam-brush' && samBrushPixelCount > 0"
            size="small"
            @click="clearSamBrush(true)"
          >
            {{ $t('polygonEditor.clearBrush') }}
          </el-button>
          <el-button
            v-if="interactionMode === 'sam-polygon' && samPolygonPoints.length >= 3"
            size="small"
            type="primary"
            @click="finishSamPolygon"
          >
            {{ $t('polygonEditor.closePolygon') }}
          </el-button>
          <el-button
            v-if="interactionMode === 'sam-polygon' && samPolygonPoints.length > 0"
            size="small"
            @click="clearSamPolygon(true)"
          >
            {{ $t('polygonEditor.clearPolygon') }}
          </el-button>
          <el-button
            v-if="interactionMode === 'sam-line' && samLineStart"
            size="small"
            @click="clearSamLine(true)"
          >
            {{ $t('polygonEditor.clearLine') }}
          </el-button>
        </template>
      </div>
    </div>
    <div
      ref="viewportRef"
      class="editor-viewport"
      :class="{
        'is-panning': isPanning,
        'can-scroll': canScroll,
        'is-sam-mode': interactionMode !== 'draw',
        'is-sam-locked': interactionLocked,
        'is-external-base': useExternalBaseImage
      }"
    >
      <div
        ref="containerRef"
        class="editor-canvas-inner"
        :class="{ 'is-drawing': isDrawing }"
      ></div>
    </div>
  </div>
</template>

<script>
// methods/computed are split into ope* mixins; this file keeps template/style/data/watch/lifecycle
import Konva from 'konva'
import { classLabel } from '../../utils/classLabel.js'
import opeComputedMixin from './mixins/opeComputedMixin.js'
import opeMethodsMixin from './mixins/opeMethodsMixin.js'

export default {
  name: 'ObjectPolygonEditor',
  mixins: [opeComputedMixin, opeMethodsMixin],
  props: {
    imageUrl: {
      type: String,
      required: true
    },
    objectItem: {
      type: Object,
      default: null
    },
    peerObjects: {
      type: Array,
      default: () => []
    },
    displayIndex: {
      type: Number,
      default: 0
    },
    mode: {
      type: String,
      default: 'edit'
    },
    className: {
      type: String,
      default: ''
    },
    taskId: {
      type: String,
      default: ''
    },
    imageId: {
      type: String,
      default: ''
    },
    /** analysis=AI task supplementary labeling; annotation=web annotation task; external=only returns polygons, saved by the parent */
    saveContext: {
      type: String,
      default: 'analysis'
    },
    annotationTaskId: {
      type: String,
      default: ''
    },
    /** draw=brush lasso; sam-point / sam-rect / sam-brush / sam-polygon / sam-line=interactive segmentation prompts */
    interactionMode: {
      type: String,
      default: 'draw'
    },
    interactionMarkers: {
      type: Array,
      default: () => []
    },
    /** Interactive brush diameter (image pixels) */
    samBrushSize: {
      type: Number,
      default: 24
    },
    /** Brush tool: paint=paint / erase=eraser */
    samBrushTool: {
      type: String,
      default: 'paint'
    },
    /** Annotation page: show all peer outlines in bold to review AI results at a glance */
    peerOverlayStrong: {
      type: Boolean,
      default: false
    },
    /** SAM segmentation in progress: new point/box prompts are disabled */
    interactionLocked: {
      type: Boolean,
      default: false
    },
    /** Point-select mode: clicking a peer outline selects it; freehand drawing is disabled */
    objectPickMode: {
      type: Boolean,
      default: false
    },
    /** List of highlighted peer object_ids (multi-select) */
    highlightObjectIds: {
      type: Array,
      default: () => []
    },
    /** Annotation page canvas fills the parent height to reduce black borders on wide screens */
    fillParent: {
      type: Boolean,
      default: false
    },
    /** full=full toolbar; compact=hides zoom buttons; hidden=no toolbar */
    toolbarVariant: {
      type: String,
      default: 'full'
    },
    /** The base image is shown by the parent img; Konva only draws the polygon overlay */
    useExternalBaseImage: {
      type: Boolean,
      default: false
    },
    externalImageWidth: {
      type: Number,
      default: 0
    },
    externalImageHeight: {
      type: Number,
      default: 0
    },
    /** Externally controlled brush sampling spacing (sidebar slider) */
    brushSpacing: {
      type: Number,
      default: null
    },
    /** Do not auto-close on mouse release; closeCurrentStroke must be called */
    manualStrokeClose: {
      type: Boolean,
      default: false
    },
    /** Restore zoom and scroll (cached per imageId) */
    initialViewState: {
      type: Object,
      default: null
    },
    /** Task-level class colors {code:#RRGGBB}; when set, outlines are colored by class */
    classColorMap: {
      type: Object,
      default: () => ({})
    },
    /** Base image display adjustment (black/white point, brightness, contrast, gamma, invert); null means original image; affects only the base image, not outlines */
    imageAdjust: {
      type: Object,
      default: null
    }
  },
  emits: [
    'saved',
    'created',
    'polygon-complete',
    'interaction-point',
    'interaction-rect',
    'interaction-brush',
    'update:samBrushTool',
    'interaction-polygon',
    'interaction-line',
    'peer-pick',
    'view-state-change'
  ],
  data () {
    return {
      stage: null,
      layer: null,
      contentGroup: null,
      imageNode: null,
      activePolyLine: null,
      previewLine: null,
      cursorNode: null,
      workingPolygon: [],
      imageSize: { w: 1, h: 1 },
      fitScale: 1,
      viewZoom: 1,
      viewportSize: { w: 800, h: 520 },
      saving: false,
      themeBound: false,
      brushSampleSpacing: 2,
      isDrawing: false,
      isPanning: false,
      spaceHeld: false,
      /** Temporary erase while Mac Option / Ctrl is held (does not rely on altKey of pointer events; Konva occasionally drops modifier keys) */
      samBrushModEraseHeld: false,
      panStart: null,
      strokeStagePoints: [],
      boundHandlers: null,
      keyHandlers: null,
      wheelHandler: null,
      resizeHandler: null,
      originalPolygon: [],
      // Fill Holes was clicked: submit holes=[] on save to clear holes
      fillHolesRequested: false,
      samRectStart: null,
      samRectImage: null,
      markerNodes: [],
      pendingPeerRedraw: false,
      resizeObserver: null,
      scrollHandler: null,
      viewStateEmitTimer: null,
      userAdjustedZoom: false,
      // Interactive brush rough-range buffer (image resolution)
      samBrushMask: null,
      samBrushPixelCount: 0,
      samBrushDrawing: false,
      samBrushStrokeErase: false,
      samBrushLastPt: null,
      samBrushOverlayNode: null,
      samBrushPreviewCanvas: null,
      samBrushDirtyBox: null,
      samBrushOverlayRaf: 0,
      // SAM polygon selection: image-coordinate vertices [[x,y],...]
      samPolygonPoints: [],
      samPolygonPreviewNodes: [],
      // SAM line: start point + hover preview end point (image coordinates)
      samLineStart: null,
      samLineHover: null,
      samLinePreviewNodes: []
    }
  },
  watch: {
    imageUrl () {
      this.destroyStage()
      this.$nextTick(() => this.initEditor())
    },
    imageAdjust: {
      deep: true,
      handler () {
        this.scheduleBaseImageAdjust()
      }
    },
    externalImageWidth () {
      if (!this.useExternalBaseImage) {
        return
      }
      this.handleExternalImageSizeChange()
    },
    externalImageHeight () {
      if (!this.useExternalBaseImage) {
        return
      }
      this.handleExternalImageSizeChange()
    },
    brushSpacing (value) {
      if (value == null || Number.isNaN(Number(value))) {
        return
      }
      this.brushSampleSpacing = Number(value)
    },
    objectItem: {
      deep: true,
      handler (next, prev) {
        const sameId = (next && next.object_id) === (prev && prev.object_id)
        if (sameId && this.stage) {
          this.snapshotOriginalPolygon()
          this.loadInitialPolygon()
          this.schedulePeerRedraw()
          return
        }
        if (this.stage) {
          this.snapshotOriginalPolygon()
          this.loadInitialPolygon()
          this.schedulePeerRedraw()
          return
        }
        this.destroyStage()
        this.$nextTick(() => this.initEditor())
      }
    },
    mode () {
      this.loadInitialPolygon()
      this.schedulePeerRedraw()
      if (this.stage && this.stage.container()) {
        const cursor = this.objectPickMode ? 'default' : 'crosshair'
        this.stage.container().style.cursor = cursor
      }
    },
    peerObjects: {
      deep: true,
      handler () {
        this.schedulePeerRedraw()
      }
    },
    peerOverlayStrong () {
      this.schedulePeerRedraw()
    },
    highlightObjectIds () {
      this.schedulePeerRedraw()
    },
    classColorMap: {
      deep: true,
      handler () {
        this.applyClassThemeColors()
        this.schedulePeerRedraw()
      }
    },
    className () {
      this.applyClassThemeColors()
      this.schedulePeerRedraw()
    },
    objectPickMode () {
      this.schedulePeerRedraw()
      if (this.stage && this.stage.container()) {
        this.stage.container().style.cursor = this.objectPickMode ? 'default' : 'crosshair'
      }
    },
    interactionMarkers: {
      deep: true,
      handler () {
        this.redrawInteractionMarkers()
      }
    },
    interactionMode () {
      this.isDrawing = false
      this.strokeStagePoints = []
      if (this.previewLine) {
        this.previewLine.points([])
        this.previewLine.visible(false)
      }
      this.samRectStart = null
      this.samRectImage = null
      if (this.interactionMode !== 'sam-brush') {
        this.clearSamBrush(false)
      } else {
        this.ensureSamBrushMask()
        this.updateCursorRadius()
        this.applySamBrushCursorStyle(this.samBrushTool === 'erase')
      }
      if (this.interactionMode !== 'sam-polygon') {
        this.clearSamPolygon(false)
      }
      if (this.interactionMode !== 'sam-line') {
        this.clearSamLine(false)
      }
      if (this.layer) this.layer.batchDraw()
    },
    samBrushSize () {
      this.updateCursorRadius()
      if (this.interactionMode === 'sam-line' && this.samLineStart) {
        this.refreshSamLinePreview()
      }
    },
    samBrushTool (val) {
      this.applySamBrushCursorStyle(val === 'erase')
      if (this.layer) this.layer.batchDraw()
    }
  },
  mounted () {
    this.initEditor()
    this.bindGlobalKeys()
    window.addEventListener('emview-theme-change', this.onThemeChange)
    this.themeBound = true
  },
  beforeUnmount () {
    if (this.themeBound) {
      window.removeEventListener('emview-theme-change', this.onThemeChange)
      this.themeBound = false
    }
    this.unbindGlobalKeys()
    this.destroyStage()
  },
  methods: {
    classLabel,
    /**
     * Toolbar switch between paint and eraser
     * @param {string} val
     */
    onSamBrushToolChange (val) {
      const next = val === 'erase' ? 'erase' : 'paint'
      this.$emit('update:samBrushTool', next)
    }
  }
}
</script>

<style scoped>
.polygon-editor {
  width: 100%;
}

.polygon-editor--fill {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.polygon-editor--fill .editor-viewport {
  flex: 1;
  height: auto;
  min-height: 360px;
  max-height: none;
}

.editor-viewport.is-external-base {
  background: transparent;
  border: none;
  overflow: hidden;
}

.polygon-editor--fill .editor-viewport.is-external-base {
  min-height: 0;
}

.editor-viewport {
  width: 100%;
  height: min(72vh, 640px);
  min-height: 520px;
  overflow: auto;
  background: var(--em-viewer-stage-bg);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
  cursor: crosshair;
}

.editor-viewport.is-sam-mode {
  cursor: crosshair;
}

.editor-viewport.is-sam-locked {
  cursor: wait;
}

.editor-viewport.is-sam-locked.is-sam-mode {
  cursor: wait;
}

.sam-mode-tag {
  font-size: 12px;
  color: var(--em-color-primary);
  font-weight: 600;
}

.editor-viewport.can-scroll {
  cursor: grab;
}

.editor-canvas-inner {
  position: relative;
  line-height: 0;
  flex-shrink: 0;
}

.editor-canvas-inner.is-drawing {
  cursor: none;
}

.editor-viewport::-webkit-scrollbar {
  width: 10px;
  height: 10px;
}

.editor-viewport::-webkit-scrollbar-thumb {
  background: var(--em-viewer-scrollbar-thumb);
  border-radius: 6px;
  border: 2px solid var(--em-viewer-scrollbar-thumb-border);
}

.editor-viewport::-webkit-scrollbar-track {
  background: var(--em-viewer-scrollbar-track);
}

.editor-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 10px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  flex: 1;
  min-width: 220px;
}

.toolbar-right {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.sam-brush-tool-group {
  flex: 0 0 auto;
}

.mode-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  color: var(--em-text-on-accent);
  background: var(--em-color-primary);
  font-weight: 600;
}

.class-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  color: var(--em-class-pill-text);
  background: var(--em-class-pill-bg);
  border: 1px solid var(--em-class-pill-border);
}

.hint {
  font-size: 12px;
  color: var(--em-text-secondary);
  line-height: 1.5;
}

.brush-label,
.zoom-label {
  font-size: 12px;
  color: var(--em-text-secondary);
  white-space: nowrap;
}

.zoom-label {
  min-width: 42px;
  text-align: right;
  font-family: var(--em-font-mono);
}
</style>
