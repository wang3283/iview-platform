<template>
  <div
    class="annotation-editor-container"
    :class="{ 'is-focus-mode': focusMode }"
  >
    <div class="editor-page-head">
      <div>
        <div class="em-page-title">{{ $t('annotation.editorTitle') }}</div>
        <div class="editor-subtitle em-muted">
          {{ taskName || $t('annotation.editorUi.defaultTaskName') }}
          <code class="task-id-code">{{ taskId }}</code>
          <span v-if="taskImageIds.length"> · {{ taskImageIds.length }} {{ $t('annotation.editorUi.imagesUnit') }}</span>
        </div>
      </div>
      <div class="editor-head-actions">
        <div v-if="imageNavVisible" class="image-nav-group">
          <el-button-group>
            <el-button
              size="small"
              :disabled="!canGoPrevImage"
              :loading="imageNavLoading"
              :title="$t('annotation.editorUi.prevImageHint')"
              @click="goPrevImage"
            >
              {{ $t('annotation.editorUi.prevImage') }}
            </el-button>
            <el-button
              size="small"
              :disabled="!canGoNextImage"
              :loading="imageNavLoading"
              :title="$t('annotation.editorUi.nextImageHint')"
              @click="goNextImage"
            >
              {{ $t('annotation.editorUi.nextImage') }}
            </el-button>
          </el-button-group>
          <span class="image-nav-pos em-muted">{{ imageNavPositionText }}</span>
        </div>
        <el-button size="small" type="primary" plain @click="toggleFocusMode">
          {{ focusMode ? $t('annotation.editorUi.exitFocusMode') : $t('annotation.editorUi.enterFocusMode') }}
        </el-button>
        <el-button size="small" link type="primary" @click="goAnnotationList">{{ $t('annotation.editorUi.backList') }}</el-button>
      </div>
    </div>

    <!-- Fullscreen mode: vertical tool rail on the left -->
    <AnnotationEditorFocusChrome ref="annotationEditorFocusChrome" :vm="annotationEditorVm" />

    <AnnotationEditorLayout ref="annotationEditorLayout" :vm="annotationEditorVm" />

    <el-button
      v-if="isMobileViewport"
      class="annotation-mobile-tool-fab"
      type="primary"
      round
      @click="mobileToolPanelOpen = !mobileToolPanelOpen"
    >
      {{ mobileToolPanelOpen ? $t('annotation.editorUi.mobileCloseTools') : $t('annotation.editorUi.mobileOpenTools') }}
    </el-button>
  </div>
</template>

<script>
import { isExemplarObject } from '../../utils/polygonNormalize.js'
import { classLabel } from '../../utils/classLabel.js'
import { dictLabel } from '../../utils/dictLabel.js'
import { sanitizeTargetCode, filterAnnotatableTargetCodes, isAnnotatableTargetCode } from '../../utils/targetCode.js'
import {
  navCanPrev,
  navCanNext,
  navGlobalPosition
} from '../../utils/imageDbNav.js'
import { viewportMixin } from '../../utils/viewport.js'
import { TOOL_PANEL_W_DEFAULT } from './mixins/annotationEditorConstants.js'
import annotationEditorMethodsMixin from './mixins/annotationEditorMethodsMixin.js'
import annotationEditorRefsMixin from './mixins/annotationEditorRefsMixin.js'
import AnnotationEditorFocusChrome from './components/AnnotationEditorFocusChrome.vue'
import AnnotationEditorLayout from './components/AnnotationEditorLayout.vue'
import './AnnotationEditor.css'
import { applyClientTable } from '../../utils/clientTable.js'


export default {
  name: 'AnnotationEditor',
  components: {
    AnnotationEditorFocusChrome,
    AnnotationEditorLayout
  },
  mixins: [viewportMixin, annotationEditorRefsMixin, annotationEditorMethodsMixin],
  data () {
    return {
      aiPredictBusy: null,
      previewImageUrl: '',
      previewLoading: false,
      /** Base image URL received but browser decoding not finished (large PNGs may stay black for seconds) */
      canvasImageLoading: false,
      imageScaleInfo: null,
      taskName: '',
      taskImageIds: [],
      /** Image library list browsing context (used for previous/next in single-image tasks) */
      libraryNavContext: null,
      imageNavLoading: false,
      taskObjects: [],
      taskObjectsTotal: 0,
      objectsLoadTruncated: false,
      /** Temporary annotations of the demo account on this page: bucketed by image_id, cleared on refresh */
      localObjectsByImage: {},
      currentImageId: '',
      pendingRouteObjectId: '',
      currentClass: '',
      classPickMode: 'dict',
      customClassCode: '',
      dictTarget: [],
      /** Task resolved class color map {code:#RRGGBB} */
      classColorMap: {},
      classColorSaving: false,
      taskTargetCodes: [],
      imageTargetCodes: [],
      editMode: 'pick',
      editObject: null,
      exemplarObjects: [],
      exemplarPickMode: false,
      editorKey: 0,
      samModeActive: false,
      samPromptMode: 'point',
      samPoints: [],
      samPointLabels: [],
      samRect: null,
      samRoughMaskPng: '',
      samRoughBox: null,
      samRoughPlacementBox: null,
      /** Vertices of the polygon selection in progress (preview before closing) */
      samPolygon: [],
      /** Line prompt: start point clicked (before the end point) */
      samLineStart: null,
      samBrushSize: 48,
      samBrushTool: 'paint',
      samAutoRun: true,
      samRunning: false,
      samSessionCount: 0,
      objectFilterClass: '',
      objectFilterSource: '',
      objectKeyword: '',
      objectPage: 1,
      objectPageSize: 20,
      objectSortProp: 'class_name',
      objectSortOrder: 'ascending',
      /** Prevent an endless loop between table selection and canvas selection */
      objectSelectionSyncing: false,
      deleteKeyHandler: null,
      undoKeyHandler: null,
      pickedObjectIds: [],
      pickAnchorId: '',
      viewStateByImage: {},
      editHistoryByImage: {},
      historyIndexByImage: {},
      historyBusy: false,
      sideTab: 'objects',
      toolPanelWidth: TOOL_PANEL_W_DEFAULT,
      canvasWidth: null,
      canvasHeight: null,
      layoutDrag: null,
      mobileToolPanelOpen: false,
      focusMode: false,
      focusFloatOpen: false,
      focusSavedCanvasWidth: null,
      focusSavedCanvasHeight: null,
      focusKeyHandler: null,
      // Base image brightness/contrast display adjustment (popover toggle + parameters from the panel)
      imageAdjustOpen: false,
      imageAdjustParams: null
    }
  },
  computed: {
    annotationEditorVm () {
      return this
    },
    toolPanelInlineStyle () {
      if (this.isMobileViewport) {
        return {}
      }
      if (this.focusMode) {
        return { width: `${Math.max(this.toolPanelWidth, 320)}px` }
      }
      return { width: `${this.toolPanelWidth}px` }
    },
    canvasWrapStyle () {
      const style = {}
      if (this.canvasWidth) {
        style.width = `${this.canvasWidth}px`
        style.maxWidth = '100%'
      } else {
        style.width = '100%'
      }
      if (this.canvasHeight) {
        style.height = `${this.canvasHeight}px`
        style.flex = '0 0 auto'
      } else {
        style.flex = '1 1 auto'
        style.minHeight = '280px'
      }
      return style
    },
    taskId () { return this.$route.params.taskId },
    currentScaleInfo () {
      return this.imageScaleInfo || null
    },
    scaleCalibrated () {
      const s = this.currentScaleInfo || {}
      return !!(s.is_calibrated || (s.pixel_size_um && s.pixel_size_um > 0))
    },
    objectsTabLabel () {
      const base = this.$t('annotation.editorUi.objectsTitle')
      if (this.taskObjectsTotal) {
        return `${base} (${this.taskObjectsTotal})`
      }
      return base
    },
    /**
     * Annotatable target dropdown: task/image-specified and existing classes first, followed by the full dictionary.
     * The old logic kept only used classes once any annotation existed, so other dictionary items could not be selected.
     */
    classOptions () {
      const dictByCode = new Map()
      ;(this.dictTarget || []).forEach((row) => {
        if (!row || !isAnnotatableTargetCode(row.code)) return
        dictByCode.set(row.code, row)
      })

      const taskCodes = filterAnnotatableTargetCodes(this.taskTargetCodes)
      const imageCodes = filterAnnotatableTargetCodes(this.imageTargetCodes)
      const objectCodes = filterAnnotatableTargetCodes(
        (this.taskObjects || []).map((o) => o.class_name)
      )

      const opts = []
      const seen = new Set()

      const pushOption = (code) => {
        if (!code || seen.has(code)) return
        seen.add(code)
        const dict = dictByCode.get(code)
        let label
        if (dict) {
          label = dictLabel(dict, this.$i18n && this.$i18n.locale) || classLabel(code)
        } else {
          label = this.$t('annotation.editorUi.customClassLabel', { code: classLabel(code) })
        }
        opts.push({ code, label })
      }

      // 1) Targets preset by the task / image first
      taskCodes.forEach(pushOption)
      imageCodes.forEach(pushOption)
      // 2) Classes already annotated on this image (including custom ones not in the dictionary)
      objectCodes.forEach(pushOption)
      // 3) The remaining dictionary items are always selectable
      dictByCode.forEach((_row, code) => pushOption(code))
      return opts
    },
    annotatableTaskTargetCodes () {
      return filterAnnotatableTargetCodes(this.taskTargetCodes)
    },
    annotatableImageTargetCodes () {
      return filterAnnotatableTargetCodes(this.imageTargetCodes)
    },
    exemplarCandidateObjects () {
      const cls = this.effectiveClass
      return (this.taskObjects || []).filter((o) => {
        if (!isExemplarObject(o)) return false
        if (cls && o.class_name && o.class_name !== cls) return false
        return true
      })
    },
    exemplarCandidatesForPanel () {
      return this.exemplarCandidateObjects.map((o, index) => ({
        object_id: o.object_id,
        class_name: o.class_name,
        label: `${this.classLabelText(o.class_name)} · ${index + 1}`
      }))
    },
    effectiveClass () {
      if (this.classPickMode === 'custom') {
        return sanitizeTargetCode(this.customClassCode)
      }
      return this.currentClass
    },
    /** Display color of the current class in the task */
    effectiveClassColor () {
      return this.classColorOf(this.effectiveClass)
    },
    editDisplayIndex () {
      if (!this.editObject) return 0
      const idx = this.taskObjects.findIndex((o) => o.object_id === this.editObject.object_id)
      return idx >= 0 ? idx + 1 : 0
    },
    samPromptCount () {
      if (
        this.samPromptMode === 'brush'
        || this.samPromptMode === 'polygon'
        || this.samPromptMode === 'line'
      ) {
        if (this.samRoughMaskPng) return 1
        if (this.samPromptMode === 'polygon') return this.samPolygon.length
        if (this.samPromptMode === 'line') return this.samLineStart ? 1 : 0
        return 0
      }
      if (this.samPromptMode === 'rectangle') {
        return this.samRect && this.samRect.w > 2 && this.samRect.h > 2 ? 1 : 0
      }
      return this.samPoints.length
    },
    interactionMode () {
      if (!this.samModeActive) return 'draw'
      if (this.samPromptMode === 'brush') return 'sam-brush'
      if (this.samPromptMode === 'polygon') return 'sam-polygon'
      if (this.samPromptMode === 'line') return 'sam-line'
      return this.samPromptMode === 'rectangle' ? 'sam-rect' : 'sam-point'
    },
    interactionMarkers () {
      const markers = []
      this.samPoints.forEach((pt, i) => {
        markers.push({
          type: 'point',
          x: pt[0],
          y: pt[1],
          label: this.samPointLabels[i] != null ? this.samPointLabels[i] : 1
        })
      })
      if (this.samRect && this.samRect.w > 0 && this.samRect.h > 0) {
        markers.push({ type: 'rect', ...this.samRect })
      }
      // The polygon draft is drawn as a local preview by ObjectPolygonEditor (with vertices) to avoid overlapping with markers
      return markers
    },
    defaultClassForPanel () {
      return this.effectiveClass
        || this.annotatableTaskTargetCodes[0]
        || this.inferredClassFromObjects
    },
    overlayObjectCount () {
      return (this.displayPeerObjects || []).filter((o) => o.polygon && o.polygon.length >= 3).length
    },
    editorPolygonMode () {
      return this.editMode === 'edit' ? 'edit' : 'create'
    },
    objectPickModeEnabled () {
      if (this.exemplarPickMode) {
        return true
      }
      return this.editMode === 'pick' && !this.samModeActive
    },
    canvasHighlightObjectIds () {
      if (this.exemplarPickMode) {
        return this.exemplarObjects.map((o) => o.object_id)
      }
      return this.pickedObjectIds
    },
    objectClassOptions () {
      const names = new Set()
      ;(this.taskObjects || []).forEach((o) => {
        if (o.class_name) names.add(o.class_name)
      })
      return Array.from(names).sort()
    },
    /**
     * Object table: rows after class/source pre-filtering (with sorting helper fields)
     */
    objectTableSourceRows () {
      let rows = (this.taskObjects || []).slice()
      if (this.objectFilterClass) {
        rows = rows.filter((o) => o.class_name === this.objectFilterClass)
      }
      if (this.objectFilterSource) {
        rows = rows.filter((o) => this.matchObjectSource(o, this.objectFilterSource))
      }
      return rows.map((o) => ({
        ...o,
        annotator_sort: this.formatAnnotator(o)
      }))
    },
    /**
     * Client-side filter / sort / pagination result (aligned with code5-1 table features)
     */
    objectTableResult () {
      return applyClientTable(this.objectTableSourceRows, {
        keyword: this.objectKeyword,
        getFilterText: (row) => this.buildObjectSearchText(row),
        sortProp: this.objectSortProp,
        sortOrder: this.objectSortOrder,
        page: this.objectPage,
        pageSize: this.objectPageSize
      })
    },
    /** Full set after filtering and sorting (for canvas Shift range select and contour overlay) */
    filteredTaskObjects () {
      return this.objectTableResult.filtered || []
    },
    /** Rows of the current page */
    pagedTaskObjects () {
      return this.objectTableResult.rows || []
    },
    filteredObjectTotal () {
      return this.objectTableResult.total || 0
    },
    displayPeerObjects () {
      if (this.objectFilterClass || this.objectFilterSource || String(this.objectKeyword || '').trim()) {
        return this.filteredTaskObjects
      }
      return this.taskObjects
    },
    inferredClassFromObjects () {
      const names = filterAnnotatableTargetCodes(
        (this.taskObjects || []).map((o) => o.class_name)
      )
      return names.length === 1 ? names[0] : ''
    },
    taskClassHintText () {
      const sep = this.$i18n.locale === 'en-US' ? ', ' : ', '
      if (this.annotatableTaskTargetCodes.length) {
        return this.$t('annotation.editorUi.taskDefaultHint', {
          codes: this.annotatableTaskTargetCodes.join(sep)
        })
      }
      if (this.inferredClassFromObjects) {
        return this.$t('annotation.editorUi.imageHasHint', {
          code: this.inferredClassFromObjects
        })
      }
      if (this.annotatableImageTargetCodes.length) {
        const sep = this.$i18n.locale === 'en-US' ? ', ' : ', '
        return this.$t('annotation.editorUi.taskDefaultHint', {
          codes: this.annotatableImageTargetCodes.join(sep)
        })
      }
      return ''
    },
    currentViewState () {
      if (!this.currentImageId) return null
      return this.viewStateByImage[this.currentImageId] || null
    },
    currentEditHistory () {
      const key = this.currentImageId || '_'
      return this.editHistoryByImage[key] || []
    },
    currentHistoryIndex () {
      const key = this.currentImageId || '_'
      return this.historyIndexByImage[key] != null ? this.historyIndexByImage[key] : -1
    },
    canUndoEdit () {
      return !this.historyBusy && this.currentHistoryIndex >= 0
    },
    canRedoEdit () {
      return !this.historyBusy && this.currentHistoryIndex < this.currentEditHistory.length - 1
    },
    canvasStatusText () {
      const parts = []
      if (this.exemplarPickMode) {
        parts.push(this.$t('annotation.editorUi.exemplarPickStatus', { count: this.exemplarObjects.length }))
      }
      if (this.samModeActive) {
        const modeMap = {
          rectangle: 'annotation.editorUi.samBox',
          brush: 'annotation.editorUi.samBrush',
          polygon: 'annotation.editorUi.samPolygon',
          line: 'annotation.editorUi.samLine',
          point: 'annotation.editorUi.samPoint'
        }
        const mode = this.$t(modeMap[this.samPromptMode] || modeMap.point)
        parts.push(this.$t('annotation.editorUi.interactiveModeStatus', {
          mode,
          auto: this.samAutoRun ? this.$t('annotation.editorUi.samAuto') : ''
        }))
      }
      if (this.samRunning) parts.push(this.$t('annotation.editorUi.segmenting'))
      if (this.aiPredictBusy) {
        parts.push(`${this.aiPredictBusy.title || this.$t('annotation.editorUi.aiInfer')} ${this.aiPredictBusy.elapsedSec || 0}s`)
      }
      if (this.samSessionCount > 0) {
        parts.push(this.$t('annotation.editorUi.segmentedCount', { count: this.samSessionCount }))
      }
      if (this.pickedObjectIds.length) {
        parts.push(this.$t('annotation.editorUi.selectedCount', { count: this.pickedObjectIds.length }))
      }
      if (this.overlayObjectCount) {
        parts.push(this.$t('annotation.editorUi.overlayCount', { count: this.overlayObjectCount }))
      }
      return parts.join(' · ')
    },
    /** Index of the current image in the task list (0-based, -1 if not found) */
    currentImageIndex () {
      if (!this.currentImageId || !this.taskImageIds.length) return -1
      return this.taskImageIds.indexOf(this.currentImageId)
    },
    /**
     * Image switching mode: multiple images within the task first; otherwise the image library list context.
     */
    imageNavMode () {
      if (this.taskImageIds.length > 1) return 'task'
      if (this.libraryNavContext && this.currentImageId) {
        const synced = (this.libraryNavContext.ids || []).indexOf(this.currentImageId)
        if (synced >= 0) return 'library'
      }
      return null
    },
    imageNavVisible () {
      return !!this.imageNavMode
    },
    canGoPrevImage () {
      if (this.imageNavLoading) return false
      if (this.imageNavMode === 'task') {
        return this.currentImageIndex > 0
      }
      if (this.imageNavMode === 'library') {
        return navCanPrev(this.libraryNavContext, this.currentImageId)
      }
      return false
    },
    canGoNextImage () {
      if (this.imageNavLoading) return false
      if (this.imageNavMode === 'task') {
        const idx = this.currentImageIndex
        return idx >= 0 && idx < this.taskImageIds.length - 1
      }
      if (this.imageNavMode === 'library') {
        return navCanNext(this.libraryNavContext, this.currentImageId)
      }
      return false
    },
    imageNavPositionText () {
      if (this.imageNavMode === 'task') {
        const total = this.taskImageIds.length
        if (!total) return ''
        const idx = this.currentImageIndex
        const current = idx >= 0 ? idx + 1 : 0
        return this.$t('annotation.editorUi.imageNavPosition', { current, total })
      }
      if (this.imageNavMode === 'library') {
        const pos = navGlobalPosition(this.libraryNavContext, this.currentImageId)
        if (!pos) return ''
        return this.$t('annotation.editorUi.imageNavPosition', pos)
      }
      return ''
    }
  },
  mounted () {
    this.loadLayoutPrefs()
    this.$api.system.listTargetType().then((r) => {
      this.dictTarget = r.data || []
      this.enrichClassColorMapFromDict()
    })
    this.loadTaskInit()
    this.deleteKeyHandler = (e) => {
      if (e.code !== 'Delete' && e.code !== 'Backspace') return
      const tag = (e.target && e.target.tagName) || ''
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if (this.samModeActive || this.samRunning) return
      if (this.exemplarPickMode) return
      if (this.editMode !== 'pick' && this.editMode !== 'edit') return
      e.preventDefault()
      if (this.editMode === 'pick' && this.pickedObjectIds.length) {
        this.onDeletePicked()
        return
      }
      if (!this.editObject) return
      this.onDeleteObject(this.editObject)
    }
    window.addEventListener('keydown', this.deleteKeyHandler)
    this.undoKeyHandler = (e) => {
      const tag = (e.target && e.target.tagName) || ''
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      const mod = e.ctrlKey || e.metaKey
      if (!mod) return
      if (e.code === 'KeyZ' && !e.shiftKey) {
        e.preventDefault()
        this.undoEdit()
        return
      }
      if (e.code === 'KeyY' || (e.code === 'KeyZ' && e.shiftKey)) {
        e.preventDefault()
        this.redoEdit()
      }
    }
    window.addEventListener('keydown', this.undoKeyHandler)
    window.addEventListener('mousemove', this.onLayoutDragMove)
    window.addEventListener('mouseup', this.onLayoutDragEnd)
    this.focusKeyHandler = (e) => {
      if (e.code !== 'Escape') return
      if (!this.focusMode) return
      const tag = (e.target && e.target.tagName) || ''
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      e.preventDefault()
      this.exitFocusMode()
    }
    window.addEventListener('keydown', this.focusKeyHandler)
    this.imageNavKeyHandler = (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const tag = (e.target && e.target.tagName) || ''
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if (e.target && e.target.isContentEditable) return
      if (!this.imageNavVisible || this.imageNavLoading) return
      if (this.samRunning || this.aiPredictBusy) return
      e.preventDefault()
      if (e.key === 'ArrowLeft') {
        this.goPrevImage()
        return
      }
      this.goNextImage()
    }
    window.addEventListener('keydown', this.imageNavKeyHandler)
  },
  beforeUnmount () {
    this.exitFocusMode(true)
    if (this.deleteKeyHandler) {
      window.removeEventListener('keydown', this.deleteKeyHandler)
      this.deleteKeyHandler = null
    }
    if (this.undoKeyHandler) {
      window.removeEventListener('keydown', this.undoKeyHandler)
      this.undoKeyHandler = null
    }
    if (this.focusKeyHandler) {
      window.removeEventListener('keydown', this.focusKeyHandler)
      this.focusKeyHandler = null
    }
    if (this.imageNavKeyHandler) {
      window.removeEventListener('keydown', this.imageNavKeyHandler)
      this.imageNavKeyHandler = null
    }
    window.removeEventListener('mousemove', this.onLayoutDragMove)
    window.removeEventListener('mouseup', this.onLayoutDragEnd)
    this.clearLayoutDragState()
  },
  watch: {
    currentImageId () {
      this.objectPage = 1
      this.objectKeyword = ''
      this.clearPicked()
    },
    objectKeyword () {
      this.objectPage = 1
    },
    'objectTableResult.page' (safePage) {
      if (safePage && safePage !== this.objectPage) {
        this.objectPage = safePage
      }
    },
    pagedTaskObjects () {
      this.$nextTick(() => {
        this.syncObjectTableSelection()
      })
    },
    pickedObjectIds () {
      this.$nextTick(() => {
        this.syncObjectTableSelection()
      })
    }
  },
}
</script>

