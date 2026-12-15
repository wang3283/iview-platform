export default {
  watch: {
    '$route.query.tab'() {
      this.applyRouteControlTab()
    },
    '$route.query.slice'() {
      this.applyRouteSliceQuery()
    },
    'displayParams.mode'() {
      this.scheduleDisplayRefresh()
    },
    'displayParams.maxWidth'() {
      this.scheduleDisplayRefresh()
    },
    'displayParams.low'() {
      this.scheduleDisplayRefresh()
    },
    'displayParams.high'() {
      this.scheduleDisplayRefresh()
    },
    'displayParams.gamma'() {
      this.scheduleDisplayRefresh()
    },
    'displayParams.sharpen'() {
      this.scheduleDisplayRefresh()
    },
    'segment.sam2Scope'(value) {
      if (value !== 'current' && this.segment.sam2AutoRun) {
        this.segment.sam2AutoRun = false
      }
    },
    sliceIndex() {
      this.segment.maskDirty = false
      this.segment.highlightObjectIds = []
      this.segment.maskObjectsSelection = []
      this.segment.maskObjectsQuery.page = 1
      this.viewerPreviewNaturalWidth = 0
      this.viewerPreviewNaturalHeight = 0
      if (this.segment.initialized && this.isSegmentTabActive) {
        this.scheduleSegmentSliceSync()
      }
      this.segment.loadedMaskSlice = null
      const painter = this.segmentPainterRef()
      if (painter && typeof painter.invalidateMaskSync === 'function') {
        painter.invalidateMaskSync()
      }
      this.clearPickedMaskRegions()
      this.scheduleSliceRefresh()
      this.$nextTick(() => {
        this.syncSliceTableCurrentRow()
        // Segmentation labels are loaded with debounce by scheduleSegmentSliceSync; avoid fetching the PNG again below
        if (
          !this.playing &&
          this.shouldSyncSegmentMask() &&
          !this.isSegmentTabActive
        ) {
          this.syncSegmentOverlayAfterLayout()
        }
        if (this.activeControlTab === 'alignment') {
          this.syncAlignmentManualShiftFromCurrent()
        }
      })
    },
    'segment.showOverlay'() {
      this.$nextTick(() => {
        if (this.shouldSyncSegmentMask()) {
          this.syncSegmentOverlayAfterLayout()
        }
      })
    },
    'segment.browseShowOverlay'() {
      if (!this.segment.browseShowOverlay) {
        this.segment.loadedMaskSlice = null
        const painter = this.segmentPainterRef()
        if (painter && typeof painter.invalidateMaskSync === 'function') {
          painter.invalidateMaskSync()
        }
      }
      this.$nextTick(() => {
        if (this.shouldSyncSegmentMask()) {
          this.syncSegmentOverlayAfterLayout()
        } else {
          this.bumpViewerImageLayout()
        }
      })
    },
    'segment.tool'(value) {
      if (value === 'select' && this.isSegmentTabActive && this.segment.initialized) {
        this.$nextTick(() => {
          this.ensureSegmentMaskLoadedForPick()
        })
      }
    },
    segmentPainterMounted(value) {
      if (value && this.shouldSyncSegmentMask()) {
        this.$nextTick(() => {
          this.syncSegmentOverlayAfterLayout()
        })
      }
    },
    segmentSam2RoughLayerActive(value) {
      if (value) {
        this.$nextTick(() => {
          this.syncSam2RoughLayerPixelState()
        })
      } else {
        this.segment.sam2RoughLayerHasPixels = false
      }
    },
    activeControlTab(value) {
      if (value !== 'browse' && this.reconstructionRoiDrawMode) {
        this.finalizeReconstructionRoiDrawBeforeLeavingBrowse()
        return
      }
      if (value === 'browse') {
        // Close the mask overlay when entering the Browse tab, to avoid auto-fetching the mask PNG while switching slices
        this.segment.browseShowOverlay = false
        this.segment.loadedMaskSlice = null
        const painter = this.segmentPainterRef()
        if (painter && typeof painter.invalidateMaskSync === 'function') {
          painter.invalidateMaskSync()
        }
      }
      if (value === 'alignment') {
        this.syncAlignmentManualShiftFromCurrent()
      }
      if (value === 'files') {
        this.$nextTick(() => {
          this.syncSliceTableCurrentRow()
        })
      }
      if (value === 'segment') {
        this.syncSegmentAlignmentFromBrowse()
        this.segment.sam2RangeEnd = this.maxSliceIndex
        this.segment.sam3RangeEnd = this.maxSliceIndex
        this.segment.clearRangeEnd = this.maxSliceIndex
        this.segmentEnterToken = (this.segmentEnterToken || 0) + 1
        const enterToken = this.segmentEnterToken
        this.segmentEnterBusy = true
        const statusTasks = []
        if (!this.segment.sam2StatusLoadedAt) {
          statusTasks.push(this.loadSam2Status())
        }
        if (!this.segment.sam3StatusLoadedAt) {
          statusTasks.push(this.loadSam3Status())
        }
        Promise.all(statusTasks)
          .then(() => {
            if (enterToken !== this.segmentEnterToken) {
              return null
            }
            return this.ensureSegmentationInitialized()
          })
          .then((result) => {
            if (result === null || enterToken !== this.segmentEnterToken) {
              return
            }
            return Promise.all([
              this.syncSegmentMaskedSlicesFromServer(),
              this.loadMaskStats(),
              this.loadSegmentMaskForCurrentSlice(),
              this.loadSegmentMaskObjects()
            ])
          })
          .then(() => {
            if (enterToken !== this.segmentEnterToken) {
              return
            }
            this.scheduleSliceRefresh()
            this.$nextTick(() => {
              if (this.shouldSyncSegmentMask()) {
                this.syncSegmentOverlayAfterLayout()
              }
            })
          })
          .catch(() => {})
          .finally(() => {
            if (enterToken === this.segmentEnterToken) {
              this.segmentEnterBusy = false
            }
          })
      }
      if (value === 'reconstruction') {
        this.reconstructionViewerMounted = true
        this.enterReconstructionTab()
      }
      if (value !== 'segment') {
        this.clearSam2Points()
        this.clearPickedMaskRegions()
        this.segment.sam2Interactive = false
        this.segment.sam3ExemplarPick = false
        this.clearSam3Exemplars()
      }
      if ((value === 'browse' || value === 'alignment' || value === 'files') && !this.previewUrl) {
        this.refreshPreview()
      }
    }
  },
}
