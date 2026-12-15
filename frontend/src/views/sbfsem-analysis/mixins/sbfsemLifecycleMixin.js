export default {
  mounted() {
    this.applyRouteControlTab()
    this.sbfsem = this.$api.sbfsem.forStack(this.stackId)
    this.loadStack()
    this.viewerResizeHandler = () => {
      if (this.viewerResizeTimer) {
        window.clearTimeout(this.viewerResizeTimer)
      }
      this.viewerResizeTimer = window.setTimeout(() => {
        if (this.shouldSyncSegmentMask()) {
          this.syncSegmentOverlayAfterLayout()
        } else {
          this.bumpViewerImageLayout()
        }
      }, 120)
    }
    window.addEventListener('resize', this.viewerResizeHandler)
    this.sliceNavKeyHandler = (event) => {
      if (!this.stackInfo) {
        return
      }
      const target = event.target
      const tagName = target && target.tagName ? target.tagName.toLowerCase() : ''
      if (tagName === 'input' || tagName === 'textarea' || target.isContentEditable) {
        return
      }
      if (target && typeof target.closest === 'function' && target.closest('.el-slider')) {
        return
      }
      const key = event.key
      if (key === 'ArrowLeft') {
        event.preventDefault()
        this.stepSlice(-1)
        return
      }
      if (key === 'ArrowRight') {
        event.preventDefault()
        this.stepSlice(1)
      }
    }
    window.addEventListener('keydown', this.sliceNavKeyHandler)
    this.segmentKeyHandler = (event) => {
      if (!this.isSegmentTabActive) {
        return
      }
      const target = event.target
      const tagName = target && target.tagName ? target.tagName.toLowerCase() : ''
      if (tagName === 'input' || tagName === 'textarea' || target.isContentEditable) {
        return
      }
      const key = event.key.toLowerCase()
      const meta = event.metaKey || event.ctrlKey
      if (key === 'delete' || key === 'backspace') {
        if (this.segmentSelectActive && this.segment.pickedMaskCount > 0) {
          event.preventDefault()
          this.deletePickedMaskRegions()
        }
        return
      }
      if (!meta || key !== 'z') {
        return
      }
      event.preventDefault()
      if (event.shiftKey) {
        this.redoMaskEdit()
      } else {
        this.undoMaskEdit()
      }
    }
    window.addEventListener('keydown', this.segmentKeyHandler)
  },
  beforeUnmount() {
    this.stopPlayback()
    if (typeof this.stopSbfsemBlockTour === 'function') {
      this.stopSbfsemBlockTour()
    }
    this.stopAlignmentPolling()
    this.stopAlignedPreviewCachePolling()
    this.stopReconstructionPolling()
    this.stopReconstructionPreviewTimer()
    this.stopReconstructionPreviewProgress()
    if (this.displayRefreshTimer) {
      window.clearTimeout(this.displayRefreshTimer)
    }
    if (this.sliceRefreshTimer) {
      window.clearTimeout(this.sliceRefreshTimer)
      this.sliceRefreshTimer = null
    }
    if (this.viewerResizeTimer) {
      window.clearTimeout(this.viewerResizeTimer)
      this.viewerResizeTimer = null
    }
    if (this.viewerResizeHandler) {
      window.removeEventListener('resize', this.viewerResizeHandler)
      this.viewerResizeHandler = null
    }
    if (this.sliceNavKeyHandler) {
      window.removeEventListener('keydown', this.sliceNavKeyHandler)
      this.sliceNavKeyHandler = null
    }
    if (this.segmentKeyHandler) {
      window.removeEventListener('keydown', this.segmentKeyHandler)
      this.segmentKeyHandler = null
    }
  },
}
