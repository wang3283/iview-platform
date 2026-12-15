
export default {
  methods: {
    /**
     * Export the current SAM2 prompt point state (for the undo stack).
     *
     * Parameters:
     *   None
     */
    exportSam2PointsState() {
      return {
        points: this.segment.sam2Points.map((point) => ({
          x: point.x,
          y: point.y,
          label: point.label
        })),
        captureSlice: this.segment.sam2PointsCaptureSlice,
        capturedAligned: Boolean(this.segment.sam2PointsCapturedAligned)
      }
    },

    /**
     * Restore the SAM2 prompt point state from the undo stack.
     *
     * Parameters:
     *   state: prompt point snapshot; null keeps the current state (compatible with old undo records)
     */
    importSam2PointsState(state) {
      if (state === null || state === undefined) {
        return
      }
      this.segment.sam2Points = (state.points || []).map((point) => ({
        x: point.x,
        y: point.y,
        label: point.label
      }))
      this.segment.sam2PointsCaptureSlice = state.captureSlice ?? null
      this.segment.sam2PointsCapturedAligned = Boolean(state.capturedAligned)
    },

    /**
     * Load the SAM2 availability state.
     *
     * Parameters:
     *   None
     */
    loadSam2Status() {
      return this.sbfsem.segmentation.getSam2Status()
        .then((response) => {
          this.segment.sam2 = {
            available: Boolean(response.data.available),
            backend: response.data.backend || '',
            reason: response.data.reason || '',
            device: response.data.device || '',
            modelId: response.data.modelId || ''
          }
          if (!this.segment.sam2.available && this.segment.sam2Interactive) {
            this.segment.sam2Interactive = false
          }
          this.segment.sam2StatusLoadedAt = Date.now()
        })
        .catch(() => {
          this.segment.sam2 = {
            available: false,
            backend: '',
            reason: this.$t('sbfsem.messages.sam2StatusCheckFailed'),
            device: '',
            modelId: ''
          }
          this.segment.sam2Interactive = false
          this.segment.sam2StatusLoadedAt = 0
        })
    },

    /**
     * Enter SAM2 point-click interaction mode.
     *
     * Parameters:
     *   None
     */
    enterSam2Interaction() {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
      if (!this.segment.sam2.available) {
        this.$message.warning(this.$t('sbfsem.messages.sam2Unavailable'))
        return
      }
      this.segment.sam2Interactive = true
      this.segment.sam3ExemplarPick = false
      this.clearSam3Exemplars()
      this.clearPickedMaskRegions()
      this.segment.showOverlay = true
      this.ensureSegmentationInitialized({ preserveSam2Interactive: true })
        .then(() => {
          this.refreshPreview()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
      const modeHint = this.segment.sam2PromptMode === 'rough'
        ? this.$t('sbfsem.messages.sam2ModeRough')
        : this.$t('sbfsem.messages.sam2ModeClickPoints')
      this.$message.info(this.$t('sbfsem.messages.sam2InteractiveEntered', { modeHint }))
    },

    /**
     * Exit SAM2 point-click interaction and return to select/brush mode.
     *
     * Parameters:
     *   None
     */
    exitSam2Interaction() {
      this.segment.sam2InstantQueue = []
      this.segment.sam2Interactive = false
      this.clearSam2Points()
      this.clearSam2RoughPrompt()
      if (this.segment.tool !== 'select' &&
        this.segment.tool !== 'brush' &&
        this.segment.tool !== 'contour') {
        this.segment.tool = 'select'
      }
      this.$nextTick(() => {
        this.loadSegmentMaskForCurrentSlice()
      })
      this.refreshPreview()
    },

    /**
     * Instant segmentation switch changed: instant segmentation is turned off automatically when switching to multi-slice propagation mode.
     *
     * Parameters:
     *   enabled: whether instant segmentation is enabled
     */
    handleSam2AutoRunChange(enabled) {
      if (enabled && this.segment.sam2Scope !== 'current') {
        this.segment.sam2Scope = 'current'
        this.$message.info(this.$t('sbfsem.messages.instantSegmentCurrentLayerOnly'))
      }
    },

    /**
     * Make sure aligned images are enabled before batch propagation.
     *
     * Parameters:
     *   None
     */
    prepareSam2BatchPropagation() {
      if (!this.hasAlignmentTransforms) {
        this.$message.warning(this.$t('sbfsem.messages.alignmentRequiredFirst'))
        return false
      }
      const promptSource = this.getSam2PromptSource()
      if (!promptSource.points.length && !promptSource.roughPrompt) {
        this.$message.warning(this.$t('sbfsem.messages.addSam2PromptFirst'))
        return false
      }
      if (!this.getPreviewAlignedState()) {
        this.displayParams.aligned = true
        this.segment.useAligned = true
        this.sbfsem.stack.setAlignmentEnabled(true)
          .then((response) => {
            this.alignmentInfo = response.data
          })
          .catch((error) => {
            this.$message.error(this.getErrorMessage(error))
          })
        if (this.segment.sam2Points.length || this.segment.sam2RoughPrompt) {
          this.clearSam2Points()
          this.clearSam2RoughPrompt()
        }
        this.refreshPreview()
        this.$message.info(this.$t('sbfsem.messages.alignmentDisplayEnabledReseedSam2'))
        return false
      }
      if (!promptSource.capturedAligned) {
        if (this.segment.sam2Points.length || this.segment.sam2RoughPrompt) {
          this.clearSam2Points()
          this.clearSam2RoughPrompt()
        } else {
          this.segment.sam2PropagationSeed = null
        }
        this.$message.warning(this.$t('sbfsem.messages.sam2PromptOnAlignmentPreviewRequired'))
        return false
      }
      return true
    },

    /**
     * Sync the alignment switch when entering the segmentation page (on by default if alignment is enabled in browsing).
     *
     * Parameters:
     *   None
     */
    syncSegmentAlignmentFromBrowse() {
      if (!this.hasAlignmentTransforms) {
        this.segment.useAligned = false
        return
      }
      const browseAligned = Boolean(
        this.displayParams.aligned || (this.alignmentInfo && this.alignmentInfo.enabled)
      )
      this.displayParams.aligned = browseAligned
      this.segment.useAligned = browseAligned
    },

    /**
     * Build the slice index list for SAM2 batch segmentation.
     *
     * Parameters:
     *   None
     */
    buildSam2BatchSliceIndices() {
      if (this.segment.sam2Scope === 'current') {
        return [this.sliceIndex]
      }
      const total = this.stackInfo ? this.stackInfo.sliceCount : 0
      if (this.segment.sam2Scope === 'all') {
        const indices = []
        for (let index = 0; index < total; index += 1) {
          indices.push(index)
        }
        return indices
      }
      const start = Math.min(this.segment.sam2RangeStart, this.segment.sam2RangeEnd)
      const end = Math.max(this.segment.sam2RangeStart, this.segment.sam2RangeEnd)
      const indices = []
      for (let index = start; index <= end; index += 1) {
        indices.push(index)
      }
      return indices
    },

    /**
     * Filter the batch propagation list (optionally skipping already annotated slices).
     *
     * Parameters:
     *   sliceIndices: original slice index list
     */
    filterSam2BatchSliceIndices(sliceIndices) {
      if (!this.segment.sam2SkipMasked) {
        return sliceIndices
      }
      const maskedSet = new Set(this.segment.maskedSlices || [])
      return sliceIndices.filter((index) => !maskedSet.has(index))
    },

    /**
     * Set the range to "from the slice after the last annotated one to the bottom of the stack" to resume propagation.
     *
     * Parameters:
     *   None
     */
    prepareContinueSam2BatchRange() {
      let startIndex = null
      if (this.segment.sam2LastBatchRange) {
        startIndex = this.segment.sam2LastBatchRange.end + 1
      } else {
        const masked = this.segment.maskedSlices || []
        if (!masked.length) {
          this.$message.info(this.$t('sbfsem.messages.noMaskedLayersForContinueBatch'))
          return
        }
        startIndex = Math.max(...masked) + 1
      }
      if (startIndex > this.maxSliceIndex) {
        this.$message.info(this.$t('sbfsem.messages.propagatedToLastLayer'))
        return
      }
      this.segment.sam2Scope = 'range'
      this.segment.sam2RangeStart = startIndex
      this.segment.sam2RangeEnd = this.maxSliceIndex
      this.segment.sam2SkipMasked = true
      this.$message.info(
        this.$t('sbfsem.messages.continueBatchRangeSet', { start: startIndex + 1, end: this.maxSliceIndex + 1 })
      )
    },

    /**
     * Run SAM2 segmentation on multiple slices in order (same-point propagation).
     *
     * Parameters:
     *   sliceIndices: slice index list
     *   points: SAM2 prompt points
     */
    runSam2Batch(sliceIndices) {
      if (this.sam2InstantBusy) {
        this.$message.warning(this.$t('sbfsem.messages.instantSegmentBusyForBatch'))
        return Promise.resolve()
      }
      if (!this.prepareSam2BatchPropagation()) {
        return Promise.resolve()
      }
      this.segment.sam2BatchRunning = true
      this.segment.sam2BatchProgress = {
        current: 0,
        total: sliceIndices.length
      }
      this.segment.showOverlay = true
      if (sliceIndices.includes(this.sliceIndex)) {
        return this.captureMaskUndoSnapshot().then(() => {
          return this.runSam2BatchInternal(sliceIndices)
        })
      }
      return this.runSam2BatchInternal(sliceIndices)
    },

    /**
     * Internal logic of batch SAM2 propagation.
     *
     * Parameters:
     *   sliceIndices: slice list
     */
    runSam2BatchInternal(sliceIndices) {
      const promptSource = this.getSam2PromptSource()
      let chain = Promise.resolve()
      let lastStats = null
      let successCount = 0
      sliceIndices.forEach((sliceIndex) => {
        chain = chain.then(() => {
          this.segment.sam2BatchProgress.current = successCount
          const payload = this.buildSam2ApiPayload(
            sliceIndex,
            true,
            this.segment.activeLabelId,
            promptSource,
            { batchPropagate: true }
          )
          return this.sbfsem.segmentation.runSam2(sliceIndex, payload)
            .then((response) => {
              successCount += 1
              this.segment.sam2BatchProgress.current = successCount
              lastStats = response.data.maskStats || null
              this.applySegmentMeta(response.data)
              if (sliceIndex === this.sliceIndex) {
                this.loadMaskStats()
                this.loadSegmentMaskForCurrentSlice()
                this.refreshPreview()
              }
            })
        })
      })
      return chain
        .then(() => {
          const sorted = sliceIndices.slice().sort((a, b) => a - b)
          this.segment.sam2LastBatchRange = {
            start: sorted[0],
            end: sorted[sorted.length - 1],
            count: sliceIndices.length
          }
          this.saveSam2PropagationSeed()
          this.segment.sam2LastResult = {
            sliceIndex: this.sliceIndex,
            coveragePercent: lastStats ? lastStats.coveragePercent : 0,
            batchCount: sliceIndices.length
          }
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          this.refreshPreview()
          this.$message.success(this.$t('sbfsem.messages.sam2BatchPropagationDone', { count: sliceIndices.length }))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.sam2BatchRunning = false
        })
    },

    /**
     * Add a SAM2 prompt point.
     *
     * Parameters:
     *   event: mouse event
     *   label: 1 foreground, 0 background
     */
    handleSam2PointAdd(event, label) {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
      if (this.segment.sam2BatchRunning) {
        return
      }
      if (!this.segment.sam2AutoRun && this.segment.sam2Loading) {
        return
      }
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      this.ensureSegmentationInitialized()
        .then(() => {
          const clickPoint = {
            x: Math.round(point.x),
            y: Math.round(point.y),
            label
          }
          if (this.segment.sam2AutoRun) {
            this.enqueueInstantSam2([clickPoint])
            return
          }
          return this.captureMaskUndoSnapshot().then(() => {
            this.segment.sam2Points.push(clickPoint)
            this.segment.sam2PointsCaptureSlice = this.sliceIndex
            this.segment.sam2PointsCapturedAligned = Boolean(this.getPreviewAlignedState())
          })
        })
        .catch(() => {})
    },

    /**
     * Compute the display position of a SAM2 prompt point.
     *
     * Parameters:
     *   point: prompt point
     */
    sam2PointStyle(point) {
      return this.buildImagePointOverlayStyle(point.x, point.y)
    },

    /**
     * Clear the SAM2 prompt points shown on the main image (batch propagation seed points are kept).
     *
     * Parameters:
     *   None
     */
    clearSam2DisplayPoints() {
      this.segment.sam2Points = []
      this.segment.sam2PointsCaptureSlice = null
      this.segment.sam2PointsCapturedAligned = false
    },

    /**
     * Clear the SAM2 prompt points of the current slice.
     *
     * Parameters:
     *   None
     */
    clearSam2Points() {
      this.clearSam2DisplayPoints()
      this.segment.sam2PropagationSeed = null
    },

    /**
     * Clear the SAM2 rough-range prompt and canvas preview.
     *
     * Parameters:
     *   None
     */
    clearSam2RoughPrompt() {
      this.segment.sam2RoughPrompt = null
      this.segment.sam2RoughLayerHasPixels = false
      this.segment.sam2RoughCaptureSlice = null
      this.segment.sam2RoughCapturedAligned = false
      if (this.segment.sam2RoughTool === 'contour') {
        this.clearContourDrawing()
      }
      const roughLayer = this.sam2RoughPromptRef()
      if (roughLayer && roughLayer.clearPrompt) {
        roughLayer.clearPrompt()
      }
    },

    /**
     * Commit the strokes on the rough-range canvas to segment.sam2RoughPrompt (call before running SAM2 manually).
     *
     * Parameters:
     *   None
     */
    commitSam2RoughPromptFromLayer() {
      const roughLayer = this.sam2RoughPromptRef()
      if (!roughLayer || !roughLayer.buildPromptPayload) {
        return false
      }
      const payload = roughLayer.buildPromptPayload()
      if (!payload) {
        return false
      }
      this.segment.sam2RoughPrompt = {
        promptType: payload.promptType,
        box: payload.box ? this.scaleMaskBoxToImageBox(payload.box) : null,
        roughMaskPng: payload.roughMaskPng || null
      }
      this.segment.sam2RoughCaptureSlice = this.sliceIndex
      this.segment.sam2RoughCapturedAligned = Boolean(this.getPreviewAlignedState())
      return true
    },

    /**
     * Clear the other kind of prompt when switching the SAM2 prompt mode.
     *
     * Parameters:
     *   None
     */
    handleSam2PromptModeChange() {
      if (this.segment.sam2PromptMode === 'point') {
        this.clearSam2RoughPrompt()
      } else {
        this.clearSam2DisplayPoints()
      }
    },

    /**
     * Reset the canvas when switching the rough-range tool.
     *
     * Parameters:
     *   None
     */
    handleSam2RoughToolChange() {
      this.clearSam2RoughPrompt()
      if (this.segment.sam2RoughTool === 'contour') {
        this.segment.contourEditorKey = (this.segment.contourEditorKey || 0) + 1
      }
    },

    /**
     * Sync the pixel flag when the rough-range canvas drawing state changes (used to enable the "segment current slice" button).
     *
     * Parameters:
     *   None
     */
    handleSam2RoughDrawingChange() {
      this.$nextTick(() => {
        this.syncSam2RoughLayerPixelState()
      })
    },

    /**
     * Read whether the rough-range canvas contains foreground pixels and write it to reactive state.
     *
     * Parameters:
     *   None
     */
    syncSam2RoughLayerPixelState() {
      const roughLayer = this.sam2RoughPromptRef()
      if (!roughLayer || typeof roughLayer.hasForegroundPixels !== 'function') {
        this.segment.sam2RoughLayerHasPixels = false
        return
      }
      this.segment.sam2RoughLayerHasPixels = roughLayer.hasForegroundPixels()
    },

    /**
     * Save the prompt after rough-range drawing finishes and optionally segment instantly.
     *
     * Parameters:
     *   payload: rough-range prompt data
     */
    handleSam2RoughPromptReady(payload) {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
      if (this.segment.sam2BatchRunning) {
        this.$message.warning(this.$t('sbfsem.messages.batchPropagationRunning'))
        return
      }
      this.ensureSegmentationInitialized({ preserveSam2Interactive: true })
        .then(() => {
          this.segment.sam2RoughPrompt = {
            promptType: payload.promptType,
            box: payload.box ? this.scaleMaskBoxToImageBox(payload.box) : null,
            roughMaskPng: payload.roughMaskPng || null
          }
          this.segment.sam2RoughCaptureSlice = this.sliceIndex
          this.segment.sam2RoughCapturedAligned = Boolean(this.getPreviewAlignedState())
          if (this.segment.sam2AutoRun) {
            this.enqueueInstantSam2Rough(this.segment.sam2RoughPrompt)
            this.clearSam2RoughPrompt()
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * SAM2 rough-range outline selection finished: rasterize the preview-coordinate polygon into a rough-range mask.
     *
     * Parameters:
     *   payload: { polygon, bbox }
     */
    handleSam2ContourPolygonComplete(payload) {
      const polygon = payload && payload.polygon
      if (!polygon || polygon.length < 3) {
        this.$message.warning(this.$t('sbfsem.messages.drawValidContourFirst'))
        return Promise.resolve()
      }
      if (!this.ensureSegmentLabelReady()) {
        return Promise.resolve()
      }
      if (this.segment.sam2BatchRunning) {
        this.$message.warning(this.$t('sbfsem.messages.batchPropagationRunning'))
        return Promise.resolve()
      }
      const roughPayload = this.buildSam2RoughPromptFromPreviewPolygon(polygon)
      if (!roughPayload) {
        this.$message.warning(this.$t('sbfsem.messages.invalidContourRegion'))
        return Promise.resolve()
      }
      return this.ensureSegmentationInitialized({ preserveSam2Interactive: true })
        .then(() => {
          const prompt = {
            promptType: roughPayload.promptType,
            box: roughPayload.box ? this.scaleMaskBoxToImageBox(roughPayload.box) : null,
            roughMaskPng: roughPayload.roughMaskPng || null
          }
          this.segment.sam2RoughCaptureSlice = this.sliceIndex
          this.segment.sam2RoughCapturedAligned = Boolean(this.getPreviewAlignedState())
          // "Finish and segment": run SAM2 immediately regardless of the "segment after drawing" switch
          this.enqueueInstantSam2Rough(prompt)
          this.segment.contourEditorKey = (this.segment.contourEditorKey || 0) + 1
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Convert the preview-coordinate polygon into a SAM2 rough-range mask prompt.
     *
     * Parameters:
     *   polygon: preview-coordinate vertices [[x,y], ...]
     */
    buildSam2RoughPromptFromPreviewPolygon(polygon) {
      const coord = this.getSegmentMaskObjectCoordSize()
      const maskW = this.segment.maskWidth
      const maskH = this.segment.maskHeight
      if (!polygon || polygon.length < 3 || !maskW || !maskH || !coord.width || !coord.height) {
        return null
      }
      const scaleX = maskW / coord.width
      const scaleY = maskH / coord.height
      const maskPolygon = polygon.map((point) => {
        const x = Array.isArray(point) ? point[0] : point.x
        const y = Array.isArray(point) ? point[1] : point.y
        return [
          Math.max(0, Math.min(maskW - 1, Number(x) * scaleX)),
          Math.max(0, Math.min(maskH - 1, Number(y) * scaleY))
        ]
      })
      let minX = maskW
      let minY = maskH
      let maxX = -1
      let maxY = -1
      maskPolygon.forEach(([x, y]) => {
        minX = Math.min(minX, Math.floor(x))
        minY = Math.min(minY, Math.floor(y))
        maxX = Math.max(maxX, Math.ceil(x))
        maxY = Math.max(maxY, Math.ceil(y))
      })
      if (maxX < 0 || maxY < 0) {
        return null
      }
      const box = [minX, minY, maxX + 1, maxY + 1]
      const cropW = Math.max(1, box[2] - box[0])
      const cropH = Math.max(1, box[3] - box[1])
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      const context = canvas.getContext('2d')
      if (!context) {
        return null
      }
      context.beginPath()
      context.moveTo(maskPolygon[0][0] - box[0], maskPolygon[0][1] - box[1])
      for (let index = 1; index < maskPolygon.length; index += 1) {
        context.lineTo(maskPolygon[index][0] - box[0], maskPolygon[index][1] - box[1])
      }
      context.closePath()
      context.fill()
      const imageData = context.getImageData(0, 0, cropW, cropH)
      const maskBuffer = new Uint8Array(cropW * cropH)
      for (let y = 0; y < cropH; y += 1) {
        for (let x = 0; x < cropW; x += 1) {
          const offset = (y * cropW + x) * 4
          if (imageData.data[offset + 3]) {
            maskBuffer[y * cropW + x] = 1
          }
        }
      }
      if (!maskBuffer.some((value) => value)) {
        return null
      }
      return {
        promptType: 'mask',
        box,
        roughMaskPng: this.exportSam2CroppedMaskPng(maskBuffer, cropW, cropH)
      }
    },

    /**
     * Export the crop-region mask buffer as PNG Base64.
     *
     * Parameters:
     *   maskBuffer: Uint8Array
     *   cropWidth: crop width
     *   cropHeight: crop height
     */
    exportSam2CroppedMaskPng(maskBuffer, cropWidth, cropHeight) {
      const canvas = document.createElement('canvas')
      canvas.width = cropWidth
      canvas.height = cropHeight
      const context = canvas.getContext('2d')
      if (!context || !maskBuffer) {
        return ''
      }
      const imageData = context.createImageData(cropWidth, cropHeight)
      for (let index = 0; index < maskBuffer.length; index += 1) {
        const value = maskBuffer[index] ? 255 : 0
        const offset = index * 4
        imageData.data[offset] = value
        imageData.data[offset + 1] = value
        imageData.data[offset + 2] = value
        imageData.data[offset + 3] = 255
      }
      context.putImageData(imageData, 0, 0)
      const dataUrl = canvas.toDataURL('image/png')
      return dataUrl.split(',')[1] || ''
    },

    /**
     * Convert the rectangle to the target slice and alignment mode.
     *
     * Parameters:
     *   box: [x1, y1, x2, y2]
     *   captureSlice: slice at drawing time
     *   capturedAligned: whether the aligned preview was used at drawing time
     *   targetSliceIndex: target slice index
     *   targetAligned: whether the target uses the aligned image
     */
    normalizeSam2BoxForSlice(box, captureSlice, capturedAligned, targetSliceIndex, targetAligned) {
      if (!box || box.length < 4) {
        return null
      }
      const corners = [
        { x: box[0], y: box[1], label: 1 },
        { x: box[2], y: box[3], label: 1 }
      ]
      const normalized = this.normalizeSam2PointList(
        corners,
        captureSlice,
        capturedAligned,
        targetSliceIndex,
        targetAligned
      )
      const xs = normalized.map((point) => point.x)
      const ys = normalized.map((point) => point.y)
      return [
        Math.min(xs[0], xs[1]),
        Math.min(ys[0], ys[1]),
        Math.max(xs[0], xs[1]),
        Math.max(ys[0], ys[1])
      ]
    },

    /**
     * Build the SAM2 API request body from the prompt source.
     *
     * Parameters:
     *   sliceIndex: target slice index
     *   aligned: whether to use the aligned preview
     *   labelId: annotation type ID
     *   promptSource: prompt source
     *   options: additional options
     */
    buildSam2ApiPayload(sliceIndex, aligned, labelId, promptSource, options = {}) {
      const batchPropagate = Boolean(options.batchPropagate)
      // Instant point-click (sam2AutoRun) may modify existing regions of the same type; manual point-click does not overwrite any existing annotation
      const allowExistingReplace = options.allowExistingReplace != null
        ? Boolean(options.allowExistingReplace)
        : Boolean(this.segment.sam2AutoRun)
      const basePayload = {
        aligned,
        merge: 'union',
        label_id: labelId,
        allow_existing_replace: allowExistingReplace
      }
      if (promptSource.roughPrompt) {
        const rough = promptSource.roughPrompt
        const normalizedBox = rough.box
          ? this.normalizeSam2BoxForSlice(
            rough.box,
            promptSource.captureSlice,
            promptSource.capturedAligned,
            sliceIndex,
            aligned
          )
          : null
        if (batchPropagate || rough.promptType === 'box' || !rough.roughMaskPng) {
          return {
            ...basePayload,
            prompt_type: 'box',
            box: normalizedBox,
            points: []
          }
        }
        return {
          ...basePayload,
          prompt_type: 'mask',
          rough_mask_png: rough.roughMaskPng,
          box: normalizedBox,
          points: []
        }
      }
      const points = this.normalizeSam2PointList(
        promptSource.points,
        promptSource.captureSlice,
        promptSource.capturedAligned,
        sliceIndex,
        aligned
      )
      return {
        ...basePayload,
        prompt_type: 'point',
        points
      }
    },

    /**
     * Get the current SAM2 prompt point source (points on the UI or seed points saved by the last propagation).
     *
     * Parameters:
     *   None
     */
    getSam2PromptSource() {
      if (this.segment.sam2RoughPrompt) {
        return {
          roughPrompt: {
            promptType: this.segment.sam2RoughPrompt.promptType,
            box: this.segment.sam2RoughPrompt.box
              ? this.segment.sam2RoughPrompt.box.slice()
              : null,
            roughMaskPng: this.segment.sam2RoughPrompt.roughMaskPng || null
          },
          points: [],
          captureSlice: this.segment.sam2RoughCaptureSlice,
          capturedAligned: Boolean(this.segment.sam2RoughCapturedAligned)
        }
      }
      if (this.segment.sam2Points.length) {
        return {
          points: this.segment.sam2Points,
          captureSlice: this.segment.sam2PointsCaptureSlice,
          capturedAligned: Boolean(this.segment.sam2PointsCapturedAligned),
          roughPrompt: null
        }
      }
      const seed = this.segment.sam2PropagationSeed
      if (seed) {
        return {
          points: seed.points || [],
          roughPrompt: seed.roughPrompt || null,
          captureSlice: seed.captureSlice,
          capturedAligned: Boolean(seed.capturedAligned)
        }
      }
      return {
        points: [],
        roughPrompt: null,
        captureSlice: null,
        capturedAligned: false
      }
    },

    /**
     * Save the prompt point seeds after successful batch propagation so propagation can continue after switching slices.
     *
     * Parameters:
     *   None
     */
    saveSam2PropagationSeed() {
      const source = this.getSam2PromptSource()
      if (source.roughPrompt) {
        this.segment.sam2PropagationSeed = {
          roughPrompt: {
            promptType: source.roughPrompt.promptType,
            box: source.roughPrompt.box ? source.roughPrompt.box.slice() : null,
            roughMaskPng: null
          },
          points: [],
          captureSlice: source.captureSlice,
          capturedAligned: source.capturedAligned
        }
        return
      }
      if (!source.points.length) {
        return
      }
      this.segment.sam2PropagationSeed = {
        points: source.points.map((point) => ({
          x: point.x,
          y: point.y,
          label: point.label
        })),
        roughPrompt: null,
        captureSlice: source.captureSlice,
        capturedAligned: source.capturedAligned
      }
    },

    /**
     * Convert the prompt point list to the target slice and alignment mode.
     *
     * Parameters:
     *   points: prompt point list
     *   captureSlice: slice at click time
     *   capturedAligned: whether the aligned preview was used at click time
     *   targetSliceIndex: target slice index
     *   targetAligned: whether the target uses the aligned image
     */
    normalizeSam2PointList(points, captureSlice, capturedAligned, targetSliceIndex, targetAligned) {
      return (points || []).map((point) => {
        let alignedX = point.x
        let alignedY = point.y
        if (!capturedAligned && captureSlice !== null && captureSlice !== undefined) {
          const captureShift = this.getAlignmentShift(captureSlice)
          alignedX = point.x + captureShift.x
          alignedY = point.y + captureShift.y
        }
        if (targetAligned) {
          return {
            x: Math.round(alignedX),
            y: Math.round(alignedY),
            label: point.label
          }
        }
        const targetShift = this.getAlignmentShift(targetSliceIndex)
        return {
          x: Math.round(alignedX - targetShift.x),
          y: Math.round(alignedY - targetShift.y),
          label: point.label
        }
      })
    },

    /**
     * Convert the prompt point coordinates to the target slice and alignment mode.
     *
     * Parameters:
     *   targetSliceIndex: target slice index
     *   targetAligned: whether the target uses the aligned image
     */
    normalizeSam2PointsForSlice(targetSliceIndex, targetAligned) {
      const promptSource = this.getSam2PromptSource()
      return this.normalizeSam2PointList(
        promptSource.points,
        promptSource.captureSlice,
        promptSource.capturedAligned,
        targetSliceIndex,
        targetAligned
      )
    },

    /**
     * Add the instant segmentation task to the background queue (annotation can continue without waiting).
     *
     * Parameters:
     *   points: prompt points produced by the current click
     */
    enqueueInstantSam2(points) {
      if (!points || !points.length) {
        return
      }
      this.segment.showOverlay = true
      const useAligned = Boolean(this.getPreviewAlignedState())
      this.segment.sam2InstantQueue.push({
        sliceIndex: this.sliceIndex,
        points: points.map((point) => ({
          x: point.x,
          y: point.y,
          label: point.label
        })),
        roughPrompt: null,
        captureSlice: this.sliceIndex,
        capturedAligned: useAligned,
        aligned: useAligned,
        labelId: this.segment.activeLabelId
      })
      this.drainInstantSam2Queue()
    },

    /**
     * Add the rough-range instant segmentation task to the background queue.
     *
     * Parameters:
     *   roughPrompt: rough-range prompt
     */
    enqueueInstantSam2Rough(roughPrompt) {
      if (!roughPrompt) {
        return
      }
      this.segment.showOverlay = true
      const useAligned = Boolean(this.getPreviewAlignedState())
      this.segment.sam2InstantQueue.push({
        sliceIndex: this.sliceIndex,
        points: [],
        roughPrompt: {
          promptType: roughPrompt.promptType,
          box: roughPrompt.box ? roughPrompt.box.slice() : null,
          roughMaskPng: roughPrompt.roughMaskPng || null
        },
        captureSlice: this.sliceIndex,
        capturedAligned: useAligned,
        aligned: useAligned,
        labelId: this.segment.activeLabelId
      })
      this.drainInstantSam2Queue()
    },

    /**
     * Process the instant segmentation queue sequentially to avoid concurrent mask write conflicts on the same slice.
     *
     * Parameters:
     *   None
     */
    drainInstantSam2Queue() {
      if (this.segment.sam2InstantRunning) {
        return
      }
      const job = this.segment.sam2InstantQueue.shift()
      if (!job) {
        return
      }
      this.segment.sam2InstantRunning = true
      const promptSource = {
        points: job.points || [],
        roughPrompt: job.roughPrompt || null,
        captureSlice: job.captureSlice,
        capturedAligned: job.capturedAligned
      }
      const payload = this.buildSam2ApiPayload(
        job.sliceIndex,
        job.aligned,
        job.labelId,
        promptSource
      )
      this.captureMaskUndoSnapshot()
        .then(() => this.sbfsem.segmentation.runSam2(job.sliceIndex, payload))
        .then((response) => {
          if (!response) {
            return
          }
          this.applySegmentMeta(response.data)
          if (job.sliceIndex === this.sliceIndex) {
            this.segment.maskStats = response.data.maskStats || null
          }
          this.segment.sam2LastResult = {
            sliceIndex: job.sliceIndex,
            coveragePercent: response.data.maskStats
              ? response.data.maskStats.coveragePercent
              : 0,
            batchCount: 0
          }
          if (job.sliceIndex === this.sliceIndex) {
            this.loadSegmentMaskForCurrentSlice()
              .then(() => {
                this.refreshPreview()
              })
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.sam2InstantRunning = false
          this.drainInstantSam2Queue()
        })
    },

    /**
     * Call SAM2 to generate the segmentation mask (manually triggered, not the instant click queue).
     *
     * Parameters:
     *   None
     */
    runSam2Segmentation() {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
      if (this.segment.sam2Scope !== 'current' && this.segment.sam2AutoRun) {
        this.segment.sam2AutoRun = false
      }
      if (this.segment.sam2Loading || this.segment.sam2BatchRunning) {
        return
      }
      if (this.sam2InstantBusy) {
        this.$message.warning(this.$t('sbfsem.messages.instantSegmentBusyForManual'))
        return
      }
      if (this.segment.sam2PromptMode === 'rough') {
        this.commitSam2RoughPromptFromLayer()
        this.syncSam2RoughLayerPixelState()
      }
      if (!this.hasSam2Prompt) {
        this.$message.warning(this.$t('sbfsem.messages.addSam2PromptFirst'))
        return
      }
      const promptSource = this.getSam2PromptSource()
      const sliceIndices = this.buildSam2BatchSliceIndices()
      if (sliceIndices.length > 1) {
        const filteredIndices = this.filterSam2BatchSliceIndices(sliceIndices)
        if (!filteredIndices.length) {
          this.$message.info(this.$t('sbfsem.messages.noLayersToPropagate'))
          return
        }
        if (filteredIndices.length < sliceIndices.length) {
          this.$message.info(this.$t('sbfsem.messages.skipMaskedLayers', { count: sliceIndices.length - filteredIndices.length }))
        }
        this.runSam2Batch(filteredIndices)
        return
      }
      const runCurrentSliceSam2 = () => {
        this.segment.sam2Loading = true
        this.segment.showOverlay = true
        const useAligned = this.getPreviewAlignedState()
        const payload = this.buildSam2ApiPayload(
          this.sliceIndex,
          useAligned,
          this.segment.activeLabelId,
          promptSource
        )
        return this.sbfsem.segmentation.runSam2(this.sliceIndex, payload)
      }
      const runPromise = this.captureMaskUndoSnapshot().then(() => runCurrentSliceSam2())
      runPromise
        .then((response) => {
          if (!response) {
            return
          }
          this.applySegmentMeta(response.data)
          this.segment.maskStats = response.data.maskStats || null
          this.segment.sam2LastResult = {
            sliceIndex: this.sliceIndex,
            coveragePercent: response.data.maskStats
              ? response.data.maskStats.coveragePercent
              : 0,
            batchCount: 0
          }
          this.clearSam2Points()
          this.clearSam2RoughPrompt()
          this.loadSegmentMaskForCurrentSlice()
            .then(() => {
              this.refreshPreview()
            })
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.sam2Loading = false
        })
    },
  }
}

