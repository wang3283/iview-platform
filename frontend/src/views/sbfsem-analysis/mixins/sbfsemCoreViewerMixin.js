
export default {
  methods: {
getOrthogonalRoi() {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return {
          x: 0,
          y: 0,
          width: 1,
          height: 1
        }
      }
      return {
        x: 0,
        y: 0,
        width: this.stackInfo.firstSlice.width,
        height: this.stackInfo.firstSlice.height
      }
    },
normalizeRoi() {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return
      }
      const imageWidth = this.stackInfo.firstSlice.width
      const imageHeight = this.stackInfo.firstSlice.height
      this.roi.x = Math.min(Math.max(0, this.roi.x), imageWidth - 1)
      this.roi.y = Math.min(Math.max(0, this.roi.y), imageHeight - 1)
      this.roi.width = Math.min(Math.max(1, this.roi.width), imageWidth - this.roi.x)
      this.roi.height = Math.min(Math.max(1, this.roi.height), imageHeight - this.roi.y)
    },
changeSliceIndex(nextIndex) {
      const target = this.clampSliceIndex(nextIndex)
      if (target === this.sliceIndex) {
        return Promise.resolve(target)
      }
      const run = () => {
        if (typeof this.flushSegmentMaskIfDirty === 'function') {
          return this.flushSegmentMaskIfDirty()
        }
        return Promise.resolve()
      }
      this.sliceChangeChain = (this.sliceChangeChain || Promise.resolve())
        .then(run)
        .then(() => {
          this.sliceIndex = target
          return target
        })
      return this.sliceChangeChain
    },
stepSlice(step) {
      if (!this.stackInfo || !this.stackInfo.sliceCount) {
        return
      }
      let nextIndex = this.sliceIndex + step
      if (nextIndex < 0) {
        nextIndex = this.maxSliceIndex
      } else if (nextIndex > this.maxSliceIndex) {
        nextIndex = 0
      }
      if (nextIndex === this.sliceIndex) {
        return
      }
      this.changeSliceIndex(nextIndex)
    },
clampSliceIndex(value) {
      return Math.min(this.maxSliceIndex, Math.max(0, value))
    },
handleDragStart(event) {
      if (!this.stackInfo) {
        return
      }
      this.stopPlayback()
      this.dragState.active = true
      this.dragState.startX = event.clientX
      this.dragState.startSliceIndex = this.sliceIndex
    },
handleStageMouseDown(event) {
      if (this.shouldStartViewerPan(event)) {
        this.startViewerPan(event)
        return
      }
      if (this.reconstructionRoiDrawMode && event.button === 0) {
        const point = this.getImagePoint(event)
        if (!point) {
          return
        }
        if (this.reconstructionRoiTool === 'polygon') {
          this.handleReconstructionRoiPolygonClick(point)
          return
        }
        this.stopPlayback()
        this.reconRoiDragState.active = true
        this.reconRoiDragState.startX = point.x
        this.reconRoiDragState.startY = point.y
        this.reconRoiDragState.currentX = point.x
        this.reconRoiDragState.currentY = point.y
        this.roi.x = point.x
        this.roi.y = point.y
        this.roi.width = 1
        this.roi.height = 1
        this.roi.showOverlay = true
        return
      }
      if (this.segmentSam3RoiPickActive) {
        if (event.button === 0) {
          this.handleSam3RoiMouseDown(event)
        }
        return
      }
      if (this.segmentSam3ExemplarPickActive) {
        if (event.button === 0) {
          this.handleSam3ExemplarPick(event)
        }
        return
      }
      if (this.segmentSam2RoughLayerActive) {
        return
      }
      if (this.segmentSam2PointActive) {
        if (event.button === 0) {
          const label = event.altKey ? 0 : this.segment.sam2PointMode
          this.handleSam2PointAdd(event, label)
        }
        return
      }
      if (this.segmentSelectActive) {
        if (event.button === 0 && !this.segmentPainterInteractionActive) {
          this.handleMaskRegionPick(event)
        }
        return
      }
      if (this.segmentPainterActive && this.segment.tool !== 'select') {
        return
      }
      if (this.isSegmentTabActive) {
        return
      }
      this.handleDragStart(event)
    },
handleStageMouseMove(event) {
      if (this.viewerPanState.active) {
        this.handleViewerPanMove(event)
        return
      }
      if (this.reconstructionRoiDrawMode && this.reconRoiDragState.active) {
        const point = this.getImagePoint(event)
        if (!point) {
          return
        }
        this.reconRoiDragState.currentX = point.x
        this.reconRoiDragState.currentY = point.y
        const minX = Math.min(this.reconRoiDragState.startX, point.x)
        const minY = Math.min(this.reconRoiDragState.startY, point.y)
        const maxX = Math.max(this.reconRoiDragState.startX, point.x)
        const maxY = Math.max(this.reconRoiDragState.startY, point.y)
        this.roi.x = minX
        this.roi.y = minY
        this.roi.width = Math.max(1, maxX - minX)
        this.roi.height = Math.max(1, maxY - minY)
        this.normalizeRoi()
        return
      }
      if (this.segmentSam3RoiPickActive) {
        if (this.segment.sam3RoiTool === 'polygon') {
          this.handleSam3RoiMouseMove(event)
          return
        }
        if (this.segment.sam3RoiDrag) {
          this.handleSam3RoiMouseMove(event)
          return
        }
      }
      if (this.segmentSam2RoughLayerActive) {
        return
      }
      if (this.segmentSam2Active || (this.segmentPainterActive && this.segment.tool !== 'select') || this.segmentSelectActive) {
        return
      }
      if (this.reconstructionRoiDrawMode) {
        if (this.reconstructionRoiTool === 'polygon') {
          const point = this.getImagePoint(event)
          if (point) {
            this.reconstructionRoiPolygonCursor = point
          }
        }
        return
      }
      if (this.isSegmentTabActive) {
        return
      }
      this.handleDragMove(event)
    },
handleStageMouseUp(event) {
      if (this.viewerPanState.active) {
        this.endViewerPan()
        return
      }
      if (this.reconstructionRoiDrawMode && this.reconRoiDragState.active) {
        this.handleStageMouseMove(event)
        this.reconRoiDragState.active = false
        this.finishReconstructionRoiDrawFromMainView()
        return
      }
      if (
        this.segmentSam3RoiPickActive &&
        this.segment.sam3RoiDrag &&
        this.segment.sam3RoiTool !== 'polygon'
      ) {
        this.handleSam3RoiMouseUp(event)
        return
      }
      if (this.segmentSam2Active || (this.segmentPainterActive && this.segment.tool !== 'select') || this.segmentSelectActive) {
        return
      }
      if (this.isSegmentTabActive) {
        return
      }
      this.handleDragEnd()
    },
handleStageDoubleClick(event) {
      if (this.reconstructionRoiDrawMode && this.reconstructionRoiTool === 'polygon') {
        event.preventDefault()
        this.finishReconstructionRoiPolygon()
        return
      }
      if (this.segmentSam3RoiPickActive && this.segment.sam3RoiTool === 'polygon') {
        event.preventDefault()
        this.finishSam3RoiPolygon()
      }
    },
getImageContentLayout(image) {
      if (!image || !this.stackInfo || !this.stackInfo.firstSlice) {
        return null
      }
      const imageSize = this.getSegmentImageSize()
      const naturalWidth = imageSize.width || this.stackInfo.firstSlice.width
      const naturalHeight = imageSize.height || this.stackInfo.firstSlice.height
      const boxWidth = image.offsetWidth
      const boxHeight = image.offsetHeight
      if (!boxWidth || !boxHeight) {
        return null
      }
      const elementRatio = boxWidth / boxHeight
      const imageRatio = naturalWidth / naturalHeight
      let renderedWidth
      let renderedHeight
      let contentOffsetX
      let contentOffsetY
      if (imageRatio > elementRatio) {
        renderedWidth = boxWidth
        renderedHeight = boxWidth / imageRatio
        contentOffsetX = 0
        contentOffsetY = (boxHeight - renderedHeight) / 2
      } else {
        renderedHeight = boxHeight
        renderedWidth = boxHeight * imageRatio
        contentOffsetX = (boxWidth - renderedWidth) / 2
        contentOffsetY = 0
      }
      return {
        naturalWidth,
        naturalHeight,
        imageLeft: image.offsetLeft + contentOffsetX,
        imageTop: image.offsetTop + contentOffsetY,
        renderedWidth,
        renderedHeight
      }
    },
buildRoiBoxStyle(roi) {
      if (!this.stackInfo || !this.stackInfo.firstSlice || !roi.width || !roi.height) {
        return { display: 'none' }
      }
      const imageSize = this.getSegmentImageSize()
      const naturalWidth = imageSize.width || this.stackInfo.firstSlice.width
      const naturalHeight = imageSize.height || this.stackInfo.firstSlice.height
      const image = this.$el
        ? this.$el.querySelector('.slice-image')
        : null
      if (!image) {
        return {
          left: `${roi.x / naturalWidth * 100}%`,
          top: `${roi.y / naturalHeight * 100}%`,
          width: `${roi.width / naturalWidth * 100}%`,
          height: `${roi.height / naturalHeight * 100}%`
        }
      }
      const layout = this.getImageContentLayout(image)
      if (!layout) {
        return { display: 'none' }
      }
      const left = layout.imageLeft + roi.x / layout.naturalWidth * layout.renderedWidth
      const top = layout.imageTop + roi.y / layout.naturalHeight * layout.renderedHeight
      const width = Math.max(2, roi.width / layout.naturalWidth * layout.renderedWidth)
      const height = Math.max(2, roi.height / layout.naturalHeight * layout.renderedHeight)
      return {
        left: `${left}px`,
        top: `${top}px`,
        width: `${width}px`,
        height: `${height}px`
      }
    },
bumpViewerImageLayout() {
      this.viewerImageLayoutKey += 1
    },
shouldSyncSegmentMask() {
      // Do not fetch mask PNGs during continuous playback, to keep slice switching fast
      if (this.playing) {
        return false
      }
      if (!this.segment.initialized || !this.stackInfo) {
        return false
      }
      // The browse tab syncs only when the user explicitly enables the annotation overlay
      if (this.activeControlTab === 'browse') {
        return Boolean(this.segment.browseShowOverlay)
      }
      if (this.isSegmentTabActive) {
        return Boolean(this.segment.showOverlay || this.segmentPainterEditActive)
      }
      return false
    },
syncSegmentOverlayAfterLayout() {
      this.bumpViewerImageLayout()
      if (!this.shouldSyncSegmentMask()) {
        return Promise.resolve(false)
      }
      return this.$nextTick(() => {
        return this.loadSegmentMaskForCurrentSlice()
      })
    },
buildImagePointOverlayStyle(imageX, imageY) {
      const boxStyle = this.buildRoiBoxStyle({
        x: imageX,
        y: imageY,
        width: 1,
        height: 1
      })
      if (boxStyle.display === 'none') {
        return { display: 'none' }
      }
      const left = parseFloat(boxStyle.left) + parseFloat(boxStyle.width) / 2
      const top = parseFloat(boxStyle.top) + parseFloat(boxStyle.height) / 2
      return {
        left: `${left}px`,
        top: `${top}px`
      }
    },
handleStageContextMenu(event) {
      if (!this.segmentSam2Active) {
        return
      }
      this.handleSam2PointAdd(event, 0)
    },
handleBrushStart(event) {
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      this.stopPlayback()
      this.brushDrawState.active = true
      this.brushPoints = [point]
      this.updateRoiFromBrush()
    },
handleBrushMove(event) {
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      const lastPoint = this.brushPoints[this.brushPoints.length - 1]
      if (lastPoint && Math.abs(point.x - lastPoint.x) < 20 && Math.abs(point.y - lastPoint.y) < 20) {
        return
      }
      this.brushPoints.push(point)
      this.updateRoiFromBrush()
    },
handleBrushEnd(event) {
      this.handleBrushMove(event)
      this.brushDrawState.active = false
      this.updateRoiFromBrush()
    },
updateRoiFromBrush() {
      if (!this.brushPoints.length) {
        return
      }
      const xs = this.brushPoints.map((point) => point.x)
      const ys = this.brushPoints.map((point) => point.y)
      const minX = Math.min(...xs)
      const maxX = Math.max(...xs)
      const minY = Math.min(...ys)
      const maxY = Math.max(...ys)
      this.roi.x = minX
      this.roi.y = minY
      this.roi.width = Math.max(1, maxX - minX)
      this.roi.height = Math.max(1, maxY - minY)
      this.normalizeRoi()
    },
getImagePoint(event) {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return null
      }
      const imageSize = this.getSegmentImageSize()
      const root = event.currentTarget && event.currentTarget.classList
        ? event.currentTarget
        : null
      const image = root
        ? root.querySelector('.slice-image')
        : document.querySelector('.slice-image')
      if (!image) {
        return null
      }
      const rect = image.getBoundingClientRect()
      const naturalWidth = imageSize.width
      const naturalHeight = imageSize.height
      const elementRatio = rect.width / rect.height
      const imageRatio = naturalWidth / naturalHeight
      let renderedWidth
      let renderedHeight
      let offsetX
      let offsetY
      if (imageRatio > elementRatio) {
        renderedWidth = rect.width
        renderedHeight = rect.width / imageRatio
        offsetX = 0
        offsetY = (rect.height - renderedHeight) / 2
      } else {
        renderedHeight = rect.height
        renderedWidth = rect.height * imageRatio
        offsetX = (rect.width - renderedWidth) / 2
        offsetY = 0
      }
      const localX = event.clientX - rect.left - offsetX
      const localY = event.clientY - rect.top - offsetY
      if (
        localX < 0 ||
        localY < 0 ||
        localX > renderedWidth ||
        localY > renderedHeight
      ) {
        return null
      }
      return {
        x: Math.min(
          naturalWidth - 1,
          Math.max(0, Math.round(localX / renderedWidth * naturalWidth))
        ),
        y: Math.min(
          naturalHeight - 1,
          Math.max(0, Math.round(localY / renderedHeight * naturalHeight))
        )
      }
    },
handleDragMove(event) {
      if (!this.dragState.active || !this.stackInfo) {
        return
      }
      const deltaX = event.clientX - this.dragState.startX
      const sliceDelta = Math.trunc(deltaX / 28)
      const nextIndex = this.clampSliceIndex(this.dragState.startSliceIndex + sliceDelta)
      if (nextIndex !== this.sliceIndex) {
        this.changeSliceIndex(nextIndex)
      }
    },
handleDragEnd() {
      this.dragState.active = false
    },
handleWheel(event) {
      if (!this.stackInfo) {
        return
      }
      if (this.segmentContourEditorActive) {
        return
      }
      this.stopPlayback()
      if (event.ctrlKey || event.metaKey || event.altKey) {
        const delta = event.deltaY > 0 ? -0.15 : 0.15
        const nextZoom = Math.min(8, Math.max(0.5, this.viewerZoom + delta * this.viewerZoom))
        this.viewerZoom = nextZoom
        this.bumpViewerImageLayout()
        return
      }
      const step = event.deltaY > 0 ? 1 : -1
      this.stepSlice(step)
    },
shouldStartViewerPan(event) {
      if (!this.stackInfo || this.viewerZoom <= 1.01) {
        return false
      }
      if (this.segmentSam2Active || this.segmentPainterActive || this.segmentContourEditorActive) {
        return false
      }
      if (event.button === 1) {
        return true
      }
      if (event.button === 0 && event.altKey) {
        return true
      }
      return false
    },
startViewerPan(event) {
      this.viewerPanState.active = true
      this.viewerPanState.startX = event.clientX
      this.viewerPanState.startY = event.clientY
      this.viewerPanState.originPanX = this.viewerPanX
      this.viewerPanState.originPanY = this.viewerPanY
    },
handleViewerPanMove(event) {
      if (!this.viewerPanState.active) {
        return
      }
      this.viewerPanX = this.viewerPanState.originPanX + (event.clientX - this.viewerPanState.startX)
      this.viewerPanY = this.viewerPanState.originPanY + (event.clientY - this.viewerPanState.startY)
    },
endViewerPan() {
      this.viewerPanState.active = false
    },
adjustViewerZoom(delta) {
      this.viewerZoom = Math.min(8, Math.max(0.5, this.viewerZoom + delta))
      this.bumpViewerImageLayout()
    },
resetViewerZoom() {
      this.viewerZoom = 1
      this.viewerPanX = 0
      this.viewerPanY = 0
      this.bumpViewerImageLayout()
    },
togglePlayback() {
      if (this.playing) {
        this.stopPlayback()
      } else {
        this.startPlayback()
      }
    },
startPlayback() {
      if (!this.stackInfo) {
        return
      }
      this.playing = true
      this.playbackPendingAdvance = true
      this.segment.loadedMaskSlice = null
      const painter = this.segmentPainterRef()
      if (painter && typeof painter.invalidateMaskSync === 'function') {
        painter.invalidateMaskSync()
      }
      this.clearPrefetchCache()
      this.refreshPreview()
      this.kickPlaybackAfterPreviewReady()
    },
kickPlaybackAfterPreviewReady() {
      if (!this.playing || !this.playbackPendingAdvance) {
        return
      }
      this.$nextTick(() => {
        if (!this.playing || !this.playbackPendingAdvance) {
          return
        }
        const root = this.$el
        const img = root ? root.querySelector('.slice-image') : null
        if (img && img.complete && img.naturalWidth > 0) {
          this.playbackPendingAdvance = false
          this.scheduleNextPlaybackFrame()
        }
      })
    },
scheduleNextPlaybackFrame() {
      if (!this.playing) {
        return
      }
      const interval = Math.max(120, Math.round(1000 / this.playbackFps))
      if (this.playbackTimer) {
        window.clearTimeout(this.playbackTimer)
      }
      this.playbackTimer = window.setTimeout(() => {
        if (!this.playing || this.playbackPendingAdvance) {
          return
        }
        const nextIndex = this.sliceIndex >= this.maxSliceIndex ? 0 : this.sliceIndex + 1
        this.changeSliceIndex(nextIndex)
        this.playbackPendingAdvance = true
      }, interval)
    },
stopPlayback() {
      if (this.playbackTimer) {
        window.clearTimeout(this.playbackTimer)
        this.playbackTimer = null
      }
      this.playing = false
      this.playbackPendingAdvance = false
      this.clearPrefetchCache()
      if (this.stackInfo) {
        this.refreshPreview()
      }
    },
handlePlaybackSpeedChange() {
      if (!this.playing) {
        return
      }
      this.scheduleNextPlaybackFrame()
    },
  }
}
