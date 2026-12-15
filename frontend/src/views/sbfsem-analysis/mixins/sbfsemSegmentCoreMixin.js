
export default {
  methods: {
    loadSegmentationMeta() {
      return this.sbfsem.segmentation.getSegmentation()
        .then((response) => {
          this.applySegmentMeta(response.data)
          return response.data
        })
        .catch(() => null)
    },

    /**
     * Sync backend segmentation metadata to front-end state.
     *
     * Parameters:
     *   meta: segmentation metadata
     */
    applySegmentMeta(meta) {
      if (!meta) {
        return
      }
      const prevMaskedKey = this.buildMaskedSlicesKey(this.segment.maskedSlices)
      const hasFullImageMeta = Boolean(meta.imageWidth && meta.imageHeight)
      this.segment.initialized = Boolean(meta.initialized && hasFullImageMeta)
      this.segment.maskWidth = meta.maskWidth || 0
      this.segment.maskHeight = meta.maskHeight || 0
      this.segment.imageWidth = meta.imageWidth || 0
      this.segment.imageHeight = meta.imageHeight || 0
      this.segment.maskedSlices = meta.maskedSlices || []
      this.segment.labels = (meta.labels || []).map((item) => ({
        ...item,
        displayMode: item.displayMode || 'contour'
      }))
      this.segment.activeLabelId = meta.activeLabelId || (this.segment.labels[0] ? this.segment.labels[0].id : null)
      const clearAllLabelTypes = this.segment.clearRangeLabelId === 0
      if (
        !clearAllLabelTypes &&
        this.segment.activeLabelId &&
        (this.segment.clearRangeLabelId == null ||
          !this.segment.labels.some((item) => item.id === this.segment.clearRangeLabelId))
      ) {
        this.segment.clearRangeLabelId = this.segment.activeLabelId
      }
      this.syncReconstructionLabel()
      if (meta.sam3Roi && meta.sam3Roi.width > 0) {
        this.segment.sam3Roi = {
          shapeType: meta.sam3Roi.shape_type || 'rectangle',
          x: meta.sam3Roi.x,
          y: meta.sam3Roi.y,
          width: meta.sam3Roi.width,
          height: meta.sam3Roi.height,
          points: meta.sam3Roi.points || null
        }
      } else {
        this.segment.sam3Roi = null
      }
      const nextMaskedKey = this.buildMaskedSlicesKey(this.segment.maskedSlices)
      if (this.reconstruction3d.lastResult && prevMaskedKey !== nextMaskedKey) {
        this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationLayerCountChanged'))
      }
    },

    /**
     * Sync the current layer's mask statistics into the maskedSlices list.
     *
     * Parameters:
     *   sliceIndex: slice index
     *   stats: mask statistics
     */
    syncMaskedSliceFromStats(sliceIndex, stats) {
      if (!stats || !stats.hasMask) {
        return
      }
      const slices = new Set(this.segment.maskedSlices || [])
      if (!slices.has(sliceIndex)) {
        slices.add(sliceIndex)
        this.segment.maskedSlices = Array.from(slices).sort((left, right) => left - right)
      }
    },

    /**
     * Fall back to maskedSlices and the loaded canvas state when the mask statistics API fails.
     *
     * Parameters:
     *   none
     */
    applyMaskStatsFallback() {
      const loadedHere = this.segment.loadedMaskSlice === this.sliceIndex &&
        (this.segment.loadedMaskForeground || 0) > 0
      const foregroundPixels = loadedHere ? Math.max(0, this.segment.loadedMaskForeground || 0) : 0
      const totalPixels = Math.max(1, (this.segment.maskWidth || 0) * (this.segment.maskHeight || 0))
      const hasMask = foregroundPixels > 0
      this.segment.maskStats = {
        hasMask,
        maskFileExists: hasMask || (this.segment.maskedSlices || []).includes(this.sliceIndex),
        foregroundPixels,
        totalPixels,
        coveragePercent: hasMask
          ? Math.round(foregroundPixels / totalPixels * 10000) / 100
          : 0
      }
    },

    /**
     * Refresh maskedSlices and mask size from the server (in sync with disk).
     *
     * Parameters:
     *   none
     */
    syncSegmentMaskedSlicesFromServer() {
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        return Promise.resolve()
      }
      return this.sbfsem.segmentation.getSegmentation()
        .then((response) => {
          if (!response || !response.data) {
            return
          }
          this.applySegmentMeta(response.data)
        })
        .catch(() => {})
    },

    /**
     * Refresh segmentation sidebar data in parts on slice change, avoiding full segmentation metadata per layer.
     *
     * Parameters:
     *   none
     */
    scheduleSegmentSliceSync() {
      if (this.segmentSliceSyncTimer) {
        window.clearTimeout(this.segmentSliceSyncTimer)
      }
      this.segmentSliceSyncTimer = window.setTimeout(() => {
        this.segmentSliceSyncTimer = null
        if (!this.isSegmentTabActive || !this.segment.initialized || this.playing) {
          return
        }
        this.loadMaskStats()
        if (this.shouldSyncSegmentMask()) {
          this.loadSegmentMaskForCurrentSlice()
        }
        if (this.currentSliceLikelyHasMask) {
          this.loadSegmentMaskObjects()
        } else {
          this.segment.maskObjects = []
          this.segment.maskObjectsTotal = 0
          this.segment.maskObjectsLoading = false
        }
      }, 200)
    },

    /**
     * Load mask statistics and preview for the current slice.
     *
     * Parameters:
     *   none
     */
    loadMaskStats() {
      if (!this.segment.initialized) {
        this.segment.maskStats = null
        this.segmentMaskPreviewUrl = ''
        return Promise.resolve()
      }
      return this.sbfsem.segmentation.getMaskStats(this.sliceIndex)
        .then((response) => {
          this.segment.maskStats = response.data
          this.syncMaskedSliceFromStats(this.sliceIndex, response.data)
          if (response.data && response.data.hasMask) {
            this.refreshMaskPreview()
          } else {
            this.segmentMaskPreviewUrl = ''
          }
        })
        .catch(() => {
          this.applyMaskStatsFallback()
        })
    },

    /**
     * Refresh the ROI mask highlight preview URL.
     *
     * Parameters:
     *   none
     */
    refreshMaskPreview() {
      const aligned = this.getPreviewAlignedState()
      this.segmentMaskPreviewUrl = this.sbfsem.segmentation.buildMaskPreviewUrl(this.sliceIndex, {
        aligned,
        maxWidth: 900
      })
    },

    /**
     * Refresh annotation display style in the main view and sidebar.
     *
     * Parameters:
     *   none
     */
    refreshSegmentOverlayDisplay() {
      this.refreshMaskPreview()
      return this.syncSegmentOverlayAfterLayout().then(() => {
        const painter = this.segmentPainterRef()
        if (painter && typeof painter.renderPreview === 'function') {
          painter.renderPreview()
        }
      })
    },

    /**
     * Callback when the mask preview finishes loading.
     *
     * Parameters:
     *   none
     */
    handleMaskPreviewLoad() {
      return undefined
    },

    /**
     * Ensure the segmentation session is initialized (full-image mask).
     *
     * Parameters:
     *   none
     */
    /**
     * Ensure the segmentation module is initialized.
     *
     * Parameters:
     *   options.preserveSam2Interactive: when true, do not exit SAM2 interaction (coarse range/point picking in progress)
     */
    ensureSegmentationInitialized(options = {}) {
      const preserveSam2 = Boolean(options.preserveSam2Interactive)
      if (this.segment.initialized) {
        return Promise.resolve()
      }
      if (!this.stackInfo) {
        return Promise.reject(new Error(this.$t('sbfsem.messages.errors.stackNotLoaded')))
      }
      this.segment.loading = true
      return this.loadSegmentationMeta()
        .then((meta) => {
          if (meta && meta.initialized) {
            return meta
          }
          return this.sbfsem.segmentation.initSegmentation(this.sliceIndex)
            .then((response) => response.data)
        })
        .then((meta) => {
          if (meta) {
            this.applySegmentMeta(meta)
          }
          if (!preserveSam2) {
            this.segment.tool = 'select'
            this.segment.sam2Interactive = false
          }
          this.segment.showOverlay = true
          this.$nextTick(() => {
            this.loadSegmentMaskForCurrentSlice()
          })
        })
        .catch((error) => {
          const status = error && error.response && error.response.status
          if (status !== 502 && status !== 503) {
            this.$message.error(this.getErrorMessage(error))
          }
          throw error
        })
        .finally(() => {
          this.segment.loading = false
        })
    },

    /**
     * Load the current slice mask into the brush canvas.
     *
     * Parameters:
     *   none
     */
    loadSegmentMaskForCurrentSlice() {
      if (!this.shouldSyncSegmentMask()) {
        return Promise.resolve(false)
      }
      if (!this.segment.initialized || !this.segmentPainterRef()) {
        return Promise.resolve(false)
      }
      const requestSlice = this.sliceIndex
      const syncKey = this.buildSegmentMaskSyncKey(requestSlice)
      const maskUrl = this.buildSegmentMaskUrl(requestSlice)
      return this.segmentPainterRef().loadMaskFromUrl(maskUrl, syncKey)
        .then((loaded) => {
          if (requestSlice !== this.sliceIndex) {
            return false
          }
          if (loaded) {
            this.rememberLoadedMaskSnapshot(requestSlice)
            this.syncMaskedSliceFromStats(requestSlice, { hasMask: true })
            if (!this.segment.maskStats || !this.segment.maskStats.hasMask) {
              this.applyMaskStatsFallback()
            }
          }
          return loaded
        })
    },

    /**
     * Mark this layer unsaved after brush/eraser edits (deferred save, avoiding a full-layer PNG upload per stroke).
     *
     * Parameters:
     *   none
     */
    handleSegmentMaskEdited() {
      this.segment.maskDirty = true
    },

    /**
     * Manually save the current layer mask (deferred save for brush/eraser).
     *
     * Parameters:
     *   none
     */
    saveSegmentMaskNow() {
      if (!this.segment.maskDirty || this.segment.maskSaving) {
        return Promise.resolve()
      }
      this.segment.maskSaving = true
      return this.persistPainterMask({ skipUnsafeCheck: true })
        .then(() => {
          this.$message.success(this.$t('sbfsem.messages.layerAnnotationSaved'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.maskSaving = false
        })
    },

    /**
     * Auto-save uncommitted brush edits before switching slices or leaving segmentation.
     *
     * Parameters:
     *   none
     */
    flushSegmentMaskIfDirty() {
      if (!this.segment.maskDirty || !this.segment.initialized) {
        return Promise.resolve()
      }
      return this.persistPainterMask({ skipUnsafeCheck: true, skipSyncCheck: true })
        .catch(() => null)
    },

    /**
     * Save the mask after brush drawing ends (legacy event; brush edits now use deferred save).
     *
     * Parameters:
     *   none
     */
    handleSegmentMaskSaved() {
      this.handleSegmentMaskEdited()
    },

    /**
     * Clear all annotations on the current slice at once (all types).
     *
     * Parameters:
     *   none
     */
    /**
     * Resolve the annotation type ID for batch clearing (0 means all types).
     *
     * Parameters:
     *   none
     */
    resolveClearRangeLabelId() {
      const labelId = this.segment.clearRangeLabelId
      if (labelId === 0 || labelId == null) {
        return null
      }
      return labelId
    },

    clearCurrentSegmentMask() {
      if (!this.canClearCurrentSliceMask) {
        this.$message.info(this.$t('sbfsem.messages.noAnnotationsToClear'))
        return
      }
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        this.$message.error(this.$t('sbfsem.messages.segmentServiceNotReady'))
        return
      }
      const sliceIndex = this.sliceIndex
      this.captureMaskUndoSnapshot()
        .catch(() => null)
        .then(() => this.sbfsem.segmentation.clearMask(sliceIndex))
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationCleared'))
          this.clearSam2Points()
          this.clearPickedMaskRegions()
          const painter = this.segmentPainterRef()
          if (painter) {
            painter.clearLocal()
          }
          this.segment.sam2LastResult = null
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          this.refreshPreview()
          this.$message.success(this.$t('sbfsem.messages.clearLayerSuccess', { slice: sliceIndex + 1 }))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error) || this.$t('sbfsem.messages.clearMaskFailed'))
        })
    },

    /**
     * Batch-clear annotations in a layer range (optionally by type; only layers with annotations).
     *
     * Parameters:
     *   none
     */
    clearSegmentMasksInRange() {
      if (!this.segment.initialized) {
        return
      }
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        this.$message.error(this.$t('sbfsem.messages.segmentServiceNotReady'))
        return
      }
      const start = Math.min(this.segment.clearRangeStart, this.segment.clearRangeEnd)
      const end = Math.max(this.segment.clearRangeStart, this.segment.clearRangeEnd)
      const labelId = this.resolveClearRangeLabelId()
      const maskedSet = new Set(this.segment.maskedSlices || [])
      const targets = []
      for (let index = start; index <= end; index += 1) {
        if (maskedSet.has(index)) {
          targets.push(index)
        }
      }
      if (!targets.length) {
        this.$message.info(this.$t('sbfsem.messages.clearRangeNoMaskedLayers', { start: start + 1, end: end + 1 }))
        return
      }
      this.segmentClearMaskLoading = true
      let chain = Promise.resolve()
      let affectedCount = 0
      targets.forEach((sliceIndex) => {
        chain = chain.then(() => {
          return this.sbfsem.segmentation.clearMask(sliceIndex, { labelId })
            .then((response) => {
              this.applySegmentMeta(response.data)
              affectedCount += 1
            })
        })
      })
      chain
        .then(() => {
          if (this.segmentPainterRef()) {
            this.segmentPainterRef().clearLocal()
          }
          this.clearSam2Points()
          this.clearPickedMaskRegions()
          if (!labelId) {
            this.segment.sam2LastResult = null
          }
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          this.refreshPreview()
          const scopeText = labelId
            ? this.$t('sbfsem.messages.batchClearScopeQuoted', { name: this.segmentClearRangeLabelName })
            : this.$t('sbfsem.messages.batchClearAllTypes')
          this.$message.success(
            this.$t('sbfsem.messages.batchClearSuccess', { affectedCount, scopeText, start: start + 1, end: end + 1 })
          )
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error) || this.$t('sbfsem.messages.batchClearFailed'))
        })
        .finally(() => {
          this.segmentClearMaskLoading = false
        })
    },

    /**
     * Refresh preview display when the segmentation tool changes.
     *
     * Parameters:
     *   none
     */
    handleSegmentToolChange() {
      if (this.segment.sam2Interactive) {
        return
      }
      if (this.segment.tool === 'eraser') {
        this.segment.tool = 'brush'
      }
      this.clearSam2Points()
      this.clearPickedMaskRegions()
      this.segment.highlightObjectIds = []
      if (this.segment.tool === 'select') {
        this.segment.showOverlay = true
        this.$nextTick(() => {
          this.loadSegmentMaskForCurrentSlice()
        })
      }
      if (this.segment.tool === 'contour') {
        this.segment.showOverlay = true
        this.$nextTick(() => {
          this.loadSegmentMaskForCurrentSlice()
          this.loadSegmentMaskObjects()
        })
      }
      this.refreshPreview()
      if (
        this.segment.tool === 'brush' ||
        this.segment.tool === 'contour'
      ) {
        this.$nextTick(() => {
          this.loadSegmentMaskForCurrentSlice()
        })
      }
    },

    /**
     * Get the full-image size used by the segmentation session.
     *
     * Parameters:
     *   none
     */
    getSegmentImageSize() {
      if (this.segment.imageWidth && this.segment.imageHeight) {
        return {
          width: this.segment.imageWidth,
          height: this.segment.imageHeight
        }
      }
      if (this.stackInfo && this.stackInfo.firstSlice) {
        return {
          width: this.stackInfo.firstSlice.width,
          height: this.stackInfo.firstSlice.height
        }
      }
      return { width: 0, height: 0 }
    },

    /**
     * Convert a rectangle in mask coordinates to full-image coordinates.
     *
     * Parameters:
     *   box: mask coordinates [x1, y1, x2, y2]
     */
    scaleMaskBoxToImageBox(box) {
      if (!box || box.length < 4) {
        return null
      }
      const imageSize = this.getSegmentImageSize()
      const maskWidth = this.segment.maskWidth || imageSize.width
      const maskHeight = this.segment.maskHeight || imageSize.height
      if (!imageSize.width || !imageSize.height || !maskWidth || !maskHeight) {
        return box.slice()
      }
      const scaleX = imageSize.width / maskWidth
      const scaleY = imageSize.height / maskHeight
      return [
        Math.round(box[0] * scaleX),
        Math.round(box[1] * scaleY),
        Math.round(box[2] * scaleX),
        Math.round(box[3] * scaleY)
      ]
    },

    /**
     * Read the alignment shift of a given slice.
     *
     * Parameters:
     *   sliceIndex: slice index
     */
    getAlignmentShift(sliceIndex) {
      if (!this.alignmentInfo || !this.alignmentInfo.transforms) {
        return { x: 0, y: 0 }
      }
      const transform = this.alignmentInfo.transforms[sliceIndex]
      if (!transform) {
        return { x: 0, y: 0 }
      }
      return {
        x: Number(transform.shiftX) || 0,
        y: Number(transform.shiftY) || 0
      }
    },
  }
}

