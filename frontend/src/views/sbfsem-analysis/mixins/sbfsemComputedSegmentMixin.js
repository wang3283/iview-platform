export default {
  computed: {
segmentLabelColorMap() {
      const map = {}
      this.segment.labels.forEach((label) => {
        map[label.id] = label.color
      })
      return map
    },
segmentLabelDisplayModeMap() {
      const map = {}
      this.segment.labels.forEach((label) => {
        map[label.id] = label.displayMode || 'contour'
      })
      return map
    },
activeSegmentLabelName() {
      const active = this.segment.labels.find((item) => item.id === this.segment.activeLabelId)
      return active ? active.name : ''
    },
activeSegmentLabelColor() {
      const active = this.segment.labels.find((item) => item.id === this.segment.activeLabelId)
      return active ? active.color : '#22c55e'
    },
canUndoMask() {
      const history = this.maskEditHistory[String(this.sliceIndex)]
      return Boolean(history && history.undo && history.undo.length)
    },
canRedoMask() {
      const history = this.maskEditHistory[String(this.sliceIndex)]
      return Boolean(history && history.redo && history.redo.length)
    },
currentSliceLikelyHasMask() {
      if (!this.segment.initialized) {
        return false
      }
      if (this.segment.maskStats && this.segment.maskStats.hasMask) {
        return true
      }
      if (this.segment.maskStats && this.segment.maskStats.maskFileExists) {
        return true
      }
      if ((this.segment.maskedSlices || []).includes(this.sliceIndex)) {
        return true
      }
      if (
        this.segment.loadedMaskSlice === this.sliceIndex &&
        (this.segment.loadedMaskForeground || 0) > 0
      ) {
        return true
      }
      return false
    },
canClearCurrentSliceMask() {
      if (!this.segment.initialized || this.segment.sam2BatchRunning || this.segment.sam2Loading) {
        return false
      }
      return this.currentSliceLikelyHasMask
    },
showSegmentEditToolbar() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.initialized &&
        this.segment.labels.length
      )
    },
segmentMaskSaveVisible() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.initialized &&
        this.segment.maskDirty
      )
    },
sam2InstantPendingCount() {
      return this.segment.sam2InstantQueue.length + (this.segment.sam2InstantRunning ? 1 : 0)
    },
sam2InstantBusy() {
      return this.sam2InstantPendingCount > 0
    },
sam2PropagationMode() {
      return this.segment.sam2Scope !== 'current' && !this.segment.sam2AutoRun
    },
sam2PrimaryButtonLabel() {
      if (this.segment.sam2BatchRunning) {
        return this.$t('sbfsem.ws.sam2BatchProgress', {
          current: this.segment.sam2BatchProgress.current,
          total: this.segment.sam2BatchProgress.total
        })
      }
      if (this.sam2PropagationMode) {
        if (this.segment.sam2Scope === 'all') {
          return this.$t('sbfsem.ws.sam2PropagateAll')
        }
        return this.$t('sbfsem.ws.sam2PropagateRange')
      }
      return this.$t('sbfsem.ws.sam2SegmentCurrent')
    },
sam2PrimaryButtonDisabled() {
      if (!this.hasSam2Prompt) {
        return true
      }
      if (this.segment.sam2Loading || this.segment.sam2BatchRunning || this.sam2InstantBusy) {
        return true
      }
      if (this.sam2PropagationMode && !this.hasAlignmentTransforms) {
        return true
      }
      return false
    },
hasSam2PromptPoints() {
      if (this.segment.sam2Points.length) {
        return true
      }
      const seed = this.segment.sam2PropagationSeed
      return Boolean(seed && seed.points && seed.points.length)
    },
hasSam2RoughPrompt() {
      return Boolean(this.segment.sam2RoughPrompt) || this.segment.sam2RoughLayerHasPixels
    },
hasSam2Prompt() {
      if (this.hasSam2PromptPoints) {
        return true
      }
      if (this.hasSam2RoughPrompt) {
        return true
      }
      const seed = this.segment.sam2PropagationSeed
      return Boolean(seed && seed.roughPrompt)
    },
segmentSam2RangeStartDisplay: {
      get() {
        return this.segment.sam2RangeStart + 1
      },
      set(value) {
        this.segment.sam2RangeStart = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentSam2RangeEndDisplay: {
      get() {
        return this.segment.sam2RangeEnd + 1
      },
      set(value) {
        this.segment.sam2RangeEnd = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentSam3RangeStartDisplay: {
      get() {
        return this.segment.sam3RangeStart + 1
      },
      set(value) {
        this.segment.sam3RangeStart = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentSam3RangeEndDisplay: {
      get() {
        return this.segment.sam3RangeEnd + 1
      },
      set(value) {
        this.segment.sam3RangeEnd = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentSam3ExemplarAnchors() {
      // exemplarIndex is used to draw a numbered badge for each exemplar on the canvas
      return this.segment.sam3Exemplars
        .filter((item) => item.sliceIndex === this.sliceIndex)
        .map((item, index) => ({
          labelId: item.labelId,
          anchorIndex: item.anchorIndex,
          exemplarIndex: index
        }))
    },
segmentSam3ExemplarPickActive() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.sam3ExemplarPick &&
        !this.segment.sam3RoiPick &&
        this.segment.sam3.available &&
        this.segment.labels.length &&
        this.stackInfo
      )
    },
segmentSam3RoiPickActive() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.sam3RoiPick &&
        this.segment.sam3.available &&
        this.segment.labels.length &&
        this.stackInfo
      )
    },
segmentSam3RoiDragPreview() {
      if (this.segment.sam3RoiTool === 'polygon') {
        return null
      }
      const drag = this.segment.sam3RoiDrag
      if (!drag || drag.startX == null || drag.currentX == null) {
        return null
      }
      const box = this.normalizeSam3ExemplarBox(
        drag.startX,
        drag.startY,
        drag.currentX,
        drag.currentY
      )
      if (!box || box.width < 8 || box.height < 8) {
        return null
      }
      return box
    },
sam3RoiSvgVisible() {
      return Boolean(
        this.segment.sam3Roi ||
        this.segmentSam3RoiDragPreview ||
        (this.segment.sam3RoiPolygonDraft && this.segment.sam3RoiPolygonDraft.length)
      )
    },
sam3RoiViewBox() {
      const size = this.getSegmentImageSize()
      const width = size.width || 1
      const height = size.height || 1
      return `0 0 ${width} ${height}`
    },
sam3RoiSvgStyle() {
      return this.fullImageOverlayStyle
    },
sam3RoiPolygonDraftPath() {
      const draft = this.segment.sam3RoiPolygonDraft || []
      if (!draft.length) {
        return ''
      }
      return draft.map((point) => `${point.x},${point.y}`).join(' ')
    },
sam3RoiPolygonRubberBand() {
      const draft = this.segment.sam3RoiPolygonDraft || []
      const cursor = this.segment.sam3RoiPolygonCursor
      if (!this.segmentSam3RoiPickActive || !draft.length || !cursor) {
        return null
      }
      const last = draft[draft.length - 1]
      return {
        x1: last.x,
        y1: last.y,
        x2: cursor.x,
        y2: cursor.y
      }
    },
sam3RoiPolygonCanClose() {
      const draft = this.segment.sam3RoiPolygonDraft || []
      const cursor = this.segment.sam3RoiPolygonCursor
      if (draft.length < 3 || !cursor) {
        return false
      }
      const first = draft[0]
      const dx = cursor.x - first.x
      const dy = cursor.y - first.y
      return dx * dx + dy * dy <= 144
    },
sam3RoiPickHintText() {
      if (this.segment.sam3RoiTool === 'ellipse') {
        return this.$t('sbfsem.ws.sam3RoiEllipseHint')
      }
      if (this.segment.sam3RoiTool === 'polygon') {
        return this.$t('sbfsem.ws.sam3RoiPolygonHint')
      }
      return this.$t('sbfsem.ws.sam3RoiRectHint')
    },
sam3RoiSummaryText() {
      const roi = this.segment.sam3Roi
      if (!roi) {
        return ''
      }
      const shapeNames = {
        rectangle: this.$t('sbfsem.ws.sam3RoiShapeRect'),
        ellipse: this.$t('sbfsem.ws.sam3RoiShapeEllipse'),
        polygon: this.$t('sbfsem.ws.sam3RoiShapePolygon')
      }
      const shapeType = this.sam3RoiShapeType(roi)
      const shapeLabel = shapeNames[shapeType] || shapeNames.rectangle
      return this.$t('sbfsem.ws.sam3RoiSummary', {
        shape: shapeLabel,
        x: Math.round(roi.x),
        y: Math.round(roi.y),
        width: Math.round(roi.width),
        height: Math.round(roi.height)
      })
    },
sam3ExemplarButtonDisabled() {
      if (!this.segment.sam3.available) {
        return true
      }
      if (!this.segment.initialized || !this.segment.labels.length) {
        return true
      }
      if (this.segment.sam3Loading || this.segment.sam3BatchRunning) {
        return true
      }
      if (this.segment.sam3Scope === 'range' && !this.hasAlignmentTransforms) {
        return true
      }
      return false
    },
canRunSam3Exemplar() {
      if (!this.segment.sam3.available || !this.segment.sam3Exemplars.length) {
        return false
      }
      if (
        !this.segment.initialized ||
        !this.segment.labels.length ||
        !this.segment.activeLabelId
      ) {
        return false
      }
      if (this.segment.sam3Loading || this.segment.sam3BatchRunning) {
        return false
      }
      if (this.segment.sam3Scope === 'range' && !this.hasAlignmentTransforms) {
        return false
      }
      return true
    },
sam3PrimaryButtonLabel() {
      if (this.segment.sam3BatchRunning) {
        return this.$t('sbfsem.ws.sam3BatchProgress', {
          current: this.segment.sam3BatchProgress.current,
          total: this.segment.sam3BatchProgress.total
        })
      }
      if (this.segment.sam3Scope === 'range') {
        return this.$t('sbfsem.ws.sam3BatchLabel')
      }
      return this.$t('sbfsem.ws.sam3CurrentLabel')
    },
segmentClearRangeStartDisplay: {
      get() {
        return this.segment.clearRangeStart + 1
      },
      set(value) {
        this.segment.clearRangeStart = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentClearRangeEndDisplay: {
      get() {
        return this.segment.clearRangeEnd + 1
      },
      set(value) {
        this.segment.clearRangeEnd = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
      }
    },
segmentClearRangeLabelName() {
      if (this.segment.clearRangeLabelId === 0 || this.segment.clearRangeLabelId == null) {
        return this.$t('sbfsem.ws.segmentClearAllTypes')
      }
      const label = (this.segment.labels || []).find((item) => item.id === this.segment.clearRangeLabelId)
      return label ? label.name : this.$t('sbfsem.ws.segmentClearTypeUnknown')
    },
segmentClearRangeButtonLabel() {
      if (this.segment.clearRangeLabelId === 0 || this.segment.clearRangeLabelId == null) {
        return this.$t('sbfsem.ws.segmentClearAll')
      }
      return this.$t('sbfsem.ws.segmentClearType')
    },
segmentClearRangeConfirmTitle() {
      const start = Math.min(this.segment.clearRangeStart, this.segment.clearRangeEnd) + 1
      const end = Math.max(this.segment.clearRangeStart, this.segment.clearRangeEnd) + 1
      if (this.segment.clearRangeLabelId === 0 || this.segment.clearRangeLabelId == null) {
        return this.$t('sbfsem.ws.segmentClearConfirmAll', { start, end })
      }
      return this.$t('sbfsem.ws.segmentClearConfirmType', {
        start,
        end,
        name: this.segmentClearRangeLabelName
      })
    },
isSegmentTabActive() {
      return this.activeControlTab === 'segment'
    },
segmentSam2BatchPercent() {
      if (!this.segment.sam2BatchProgress.total) {
        return 0
      }
      return Math.round(this.segment.sam2BatchProgress.current / this.segment.sam2BatchProgress.total * 100)
    },
sam2BatchProgressFormat(percent) {
      return `${percent}%`
    },
segmentSam3ProgressVisible() {
      return Boolean(this.segment.sam3Loading || this.segment.sam3BatchRunning)
    },
segmentSam3ProgressPercent() {
      const progress = this.segment.sam3BatchProgress
      const total = progress.total || 0
      if (this.segment.sam3BatchRunning && total > 0) {
        const completed = progress.current
        if (completed >= total) {
          return 100
        }
        const processing = progress.processingIndex
        // While a slice is being processed, count it as half done so the progress bar keeps advancing
        const effective = processing != null && processing >= 0
          ? completed + 0.5
          : completed
        return Math.max(1, Math.min(99, Math.round((effective / total) * 100)))
      }
      // Single-slice expansion: start at 8% to show "processing" feedback instead of staying at 0%
      if (this.segment.sam3Loading) {
        return 8
      }
      return 0
    },
sam3BatchProgressFormat(percent) {
      return `${percent}%`
    },
segmentSam3ProgressTitle() {
      if (this.segment.sam3BatchRunning) {
        return this.$t('sbfsem.ws.sam3ProgressBatchTitle')
      }
      return this.$t('sbfsem.ws.sam3ProgressTitle')
    },
segmentSam3ProgressText() {
      const progress = this.segment.sam3BatchProgress
      if (this.segment.sam3BatchRunning) {
        const current = progress.current
        const total = progress.total
        const processing = progress.processingIndex
        const activeSlice = progress.activeSlice
        if (activeSlice != null) {
          return this.$t('sbfsem.ws.sam3ProgressProcessingSlice', {
            slice: activeSlice + 1,
            current,
            total
          })
        }
        if (processing != null && processing >= 0) {
          return this.$t('sbfsem.ws.sam3ProgressProcessingIndex', {
            index: processing + 1,
            total
          })
        }
        let text = this.$t('sbfsem.ws.sam3ProgressCompleted', { current, total })
        if (current < total) {
          text += this.$t('sbfsem.ws.sam3ProgressWaiting')
        }
        return text
      }
      if (this.segment.sam3Loading) {
        return this.$t('sbfsem.ws.sam3ProgressAnalyzing')
      }
      return ''
    },
segmentStatusText() {
      if (this.segment.loading) {
        return this.$t('sbfsem.ws.segmentInitializing')
      }
      if (!this.segment.initialized) {
        return this.$t('sbfsem.ws.segmentNotReady')
      }
      if (!this.segment.labels.length) {
        return this.$t('sbfsem.ws.segmentNeedLabels')
      }
      const total = this.stackInfo ? this.stackInfo.sliceCount : 0
      const toolHint = this.segment.sam2Interactive
        ? (this.segment.sam2PromptMode === 'rough'
          ? this.$t('sbfsem.ws.segmentToolSam2Rough')
          : this.$t('sbfsem.ws.segmentToolSam2Point'))
        : (this.segment.tool === 'select' ? this.$t('sbfsem.ws.segmentToolSelect') : '')
      const labelHint = this.activeSegmentLabelName
        ? this.$t('sbfsem.ws.segmentActiveLabel', { name: this.activeSegmentLabelName })
        : ''
      return this.$t('sbfsem.ws.segmentStatusAnnotated', {
        masked: this.segment.maskedSlices.length,
        total,
        labelHint,
        toolHint
      })
    },
fullImageOverlayStyle() {
      const _layoutVersion = this.viewerImageLayoutKey
      void _layoutVersion
      const size = this.getSegmentImageSize()
      if (!size.width || !size.height) {
        return { display: 'none' }
      }
      return {
        position: 'absolute',
        pointerEvents: 'none',
        ...this.buildRoiBoxStyle({
          x: 0,
          y: 0,
          width: size.width,
          height: size.height
        })
      }
    },
brushViewBox() {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return '0 0 1 1'
      }
      return `0 0 ${this.stackInfo.firstSlice.width} ${this.stackInfo.firstSlice.height}`
    },
brushPath() {
      return this.brushPoints.map((point) => `${point.x},${point.y}`).join(' ')
    },
segmentPainterViewActive() {
      if (this.playing) {
        return false
      }
      if (this.activeControlTab === 'browse') {
        return Boolean(
          this.segment.browseShowOverlay &&
          this.segment.initialized &&
          this.stackInfo &&
          this.segment.maskWidth &&
          this.segment.maskHeight &&
          !this.isReconstructionTabActive &&
          !this.showReconstructionViewer
        )
      }
      const showMask = this.segment.showOverlay ||
        this.segmentContourEditorActive ||
        this.segmentSam2ContourEditorActive
      return Boolean(
        this.segment.initialized &&
        showMask &&
        this.stackInfo &&
        this.segment.maskWidth &&
        this.segment.maskHeight &&
        !this.isReconstructionTabActive &&
        !this.showReconstructionViewer
      )
    },
segmentViewerOverlayVisible() {
      if (this.activeControlTab === 'browse') {
        return Boolean(this.segment.browseShowOverlay)
      }
      return Boolean(
        this.segment.showOverlay ||
        this.segmentContourEditorActive ||
        this.segmentSam2ContourEditorActive
      )
    },
segmentPainterMounted() {
      if (this.playing) {
        return false
      }
      return Boolean(
        !this.isReconstructionTabActive &&
        !this.showReconstructionViewer &&
        this.segment.initialized &&
        this.stackInfo &&
        this.segment.maskWidth &&
        this.segment.maskHeight &&
        (
          this.segmentPainterEditActive ||
          this.segmentPainterViewActive ||
          this.segmentSam3ExemplarPickActive ||
          this.segmentSelectActive ||
          this.segmentContourEditorActive ||
          this.segmentSam2ContourEditorActive
        )
      )
    },
segmentPainterOverlayActive() {
      return this.segmentPainterViewActive
    },
segmentPainterEditActive() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.initialized &&
        this.segment.labels.length &&
        this.segment.activeLabelId &&
        this.stackInfo &&
        (
          this.segment.tool === 'brush' ||
          this.segment.tool === 'select'
        )
      )
    },
segmentContourEditorActive() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.initialized &&
        this.segment.labels.length &&
        this.segment.activeLabelId &&
        this.stackInfo &&
        !this.segment.sam2Interactive &&
        !this.segment.loading &&
        this.segment.tool === 'contour'
      )
    },
segmentContourImageSize() {
      const coord = this.getViewerPreviewCoordSize()
      return {
        width: coord.width || 0,
        height: coord.height || 0
      }
    },
segmentContourEditorStyle() {
      const layout = this.fullImageOverlayStyle
      if (layout.display === 'none') {
        return { display: 'none' }
      }
      return {
        ...layout,
        pointerEvents: 'auto',
        zIndex: 8
      }
    },
segmentContourPeerObjects() {
      return (this.segment.maskObjects || []).map((item) => ({
        object_id: item.object_id,
        class_name: item.class_name,
        polygon: item.polygon,
        bbox: item.bbox
      }))
    },
segmentContourClassName() {
      return String(this.segment.activeLabelId || '')
    },
segmentPainterActive() {
      return this.segmentPainterEditActive
    },
segmentSam2Active() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.sam2Interactive &&
        this.segment.labels.length &&
        this.segment.activeLabelId &&
        this.segment.sam2.available &&
        this.stackInfo &&
        !this.segment.loading
      )
    },
segmentSam2PointActive() {
      return Boolean(
        this.segmentSam2Active &&
        this.segment.sam2PromptMode === 'point'
      )
    },
segmentSam2RoughActive() {
      return Boolean(
        this.segmentSam2Active &&
        this.segment.sam2PromptMode === 'rough'
      )
    },
segmentSam2RoughLayerActive() {
      return Boolean(
        this.segmentSam2RoughActive &&
        this.segment.sam2RoughTool !== 'contour' &&
        this.segment.initialized &&
        this.segment.maskWidth &&
        this.segment.maskHeight
      )
    },
segmentSam2ContourEditorActive() {
      return Boolean(
        this.segmentSam2RoughActive &&
        this.segment.sam2RoughTool === 'contour' &&
        this.segment.initialized &&
        this.segment.maskWidth &&
        this.segment.maskHeight
      )
    },
segmentSelectActive() {
      return Boolean(
        this.isSegmentTabActive &&
        this.segment.initialized &&
        this.segment.labels.length &&
        !this.segment.sam2Interactive &&
        this.segment.tool === 'select' &&
        this.stackInfo
      )
    },
segmentPainterInteractionActive() {
      return Boolean(
        (this.segmentPainterEditActive || this.segmentSelectActive) &&
        !this.segment.sam2Interactive &&
        !this.segmentSam3ExemplarPickActive &&
        !this.segmentSam3RoiPickActive &&
        !this.segmentSam2RoughLayerActive
      )
    },
segmentCanvasStyle() {
      return this.fullImageOverlayStyle
    },
segmentPainterCanvasStyle() {
      const layout = this.fullImageOverlayStyle
      if (layout.display === 'none') {
        return layout
      }
      if (this.segmentContourEditorActive) {
        return {
          ...layout,
          pointerEvents: 'none',
          zIndex: 4
        }
      }
      const canInteract = Boolean(this.segmentPainterInteractionActive)
      if (!canInteract) {
        return layout
      }
      const isSelect = this.segment.tool === 'select'
      return {
        ...layout,
        pointerEvents: 'auto',
        zIndex: isSelect ? 5 : 4,
        cursor: isSelect ? 'pointer' : 'crosshair'
      }
    },
sam2RoughCanvasStyle() {
      const layout = this.fullImageOverlayStyle
      if (layout.display === 'none') {
        return layout
      }
      return {
        ...layout,
        pointerEvents: 'auto',
        zIndex: 6,
        cursor: 'crosshair'
      }
    },
isSam2StatusChecking() {
      return this.segment.sam2.reason === '__checking__'
    },
isSam3StatusChecking() {
      return this.segment.sam3.reason === '__checking__'
    },
segmentSam2ReasonDisplay() {
      if (this.isSam2StatusChecking) {
        return this.$t('sbfsem.ws.checking')
      }
      return this.segment.sam2.reason || ''
    },
segmentSam3ReasonDisplay() {
      if (this.isSam3StatusChecking) {
        return this.$t('sbfsem.ws.checking')
      }
      return this.segment.sam3.reason || ''
    },
  }
}
