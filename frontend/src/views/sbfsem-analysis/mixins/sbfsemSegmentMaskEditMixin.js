
export default {
  methods: {
    /**
     * Get the preview coordinate system size used by the mask object API.
     *
     * Parameters:
     *   none
     */
    getSegmentMaskObjectCoordSize() {
      if (typeof this.getViewerPreviewCoordSize === 'function') {
        return this.getViewerPreviewCoordSize()
      }
      return {
        width: this.segment.maskWidth,
        height: this.segment.maskHeight
      }
    },

    /**
     * Convert a polygon in mask coordinates to the preview coordinate system used by the object API.
     *
     * Parameters:
     *   polygon: mask pixel vertices [[x,y], ...]
     */
    scaleSegmentPolygonToObjectCoords(polygon) {
      if (!polygon || !polygon.length) {
        return polygon
      }
      const coord = this.getSegmentMaskObjectCoordSize()
      const maskW = this.segment.maskWidth || 1
      const maskH = this.segment.maskHeight || 1
      const scaleX = coord.width / maskW
      const scaleY = coord.height / maskH
      return polygon.map((point) => {
        const x = Array.isArray(point) ? point[0] : point.x
        const y = Array.isArray(point) ? point[1] : point.y
        return [
          Math.round(Number(x) * scaleX),
          Math.round(Number(y) * scaleY)
        ]
      })
    },

    /**
     * Write a polygon outline into the current layer mask (shared by ObjectPolygonEditor and the legacy outline canvas).
     *
     * Parameters:
     *   polygon: vertex array (mask or preview coordinates, controlled by fromMaskCoords)
     *   options: { fromMaskCoords: boolean }
     */
    saveContourPolygonToMask(polygon, options = {}) {
      const labelId = this.segment.activeLabelId
      if (!polygon || polygon.length < 3 || !labelId) {
        return Promise.resolve()
      }
      const apiPolygon = options.fromMaskCoords !== false
        ? this.scaleSegmentPolygonToObjectCoords(polygon)
        : polygon
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        this.$message.error(this.$t('sbfsem.messages.segmentServiceNotReady'))
        return Promise.reject(new Error(this.$t('sbfsem.messages.errors.segmentServiceNotReady')))
      }
      const sliceIndex = this.sliceIndex
      const coord = this.getSegmentMaskObjectCoordSize()
      this.segment.maskSaving = true
      return this.sbfsem.segmentation.addMaskObjectPolygon(sliceIndex, {
        label_id: labelId,
        polygon: apiPolygon,
        coord_width: coord.width,
        coord_height: coord.height
      })
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationChanged'))
          this.rememberLoadedMaskSnapshot(sliceIndex)
          return this.loadSegmentMaskForCurrentSlice()
        })
        .then(() => {
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          this.segment.contourEditorKey = (this.segment.contourEditorKey || 0) + 1
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
          return this.loadSegmentMaskForCurrentSlice()
        })
        .finally(() => {
          this.segment.maskSaving = false
        })
    },

    /**
     * Outline save callback of ObjectPolygonEditor.
     *
     * Parameters:
     *   payload: { polygon }
     */
    handleContourPolygonComplete(payload) {
      const polygon = payload && payload.polygon
      if (!polygon || polygon.length < 3) {
        return Promise.resolve()
      }
      this.pushMaskUndoSnapshot()
      return this.saveContourPolygonToMask(polygon, { fromMaskCoords: false })
        .then(() => {
          this.$message.success(this.$t('sbfsem.messages.contourAdded'))
        })
    },

    /**
     * Clear the current hand-drawn outline selection.
     *
     * Parameters:
     *   none
     */
    clearContourDrawing() {
      const editor = this.segmentContourEditorRef()
      if (editor && typeof editor.clearDrawing === 'function') {
        editor.clearDrawing()
      }
    },

    /**
     * Save the outline selection and continue with the next.
     *
     * Parameters:
     *   none
     */
    saveContourDrawing() {
      const editor = this.segmentContourEditorRef()
      if (!editor) {
        const hint = this.segmentSam2ContourEditorActive
          ? this.$t('sbfsem.messages.contourEditorNotReadySam2')
          : this.$t('sbfsem.messages.contourEditorNotReadyContour')
        this.$message.warning(hint)
        return
      }
      if (this.segment.contourManualClose && typeof editor.closeCurrentStroke === 'function') {
        editor.closeCurrentStroke()
      }
      if (typeof editor.triggerSave === 'function') {
        editor.triggerSave()
      }
    },

    /**
     * Manually end the current lasso stroke and close the region.
     *
     * Parameters:
     *   none
     */
    closeContourStroke() {
      const editor = this.segmentContourEditorRef()
      if (editor && typeof editor.closeCurrentStroke === 'function') {
        editor.closeCurrentStroke()
      }
    },

    /**
     * Load the mask object list of the current slice (connected components, shown in the sidebar).
     *
     * Parameters:
     *   none
     */
    loadSegmentMaskObjects() {
      if (!this.segment.initialized || !this.sbfsem || !this.sbfsem.segmentation) {
        this.segment.maskObjects = []
        this.segment.maskObjectsTotal = 0
        return Promise.resolve()
      }
      if (!this.currentSliceLikelyHasMask) {
        this.segment.maskObjects = []
        this.segment.maskObjectsTotal = 0
        this.segment.maskObjectsLoading = false
        return Promise.resolve()
      }
      const sliceIndex = this.sliceIndex
      const coord = this.getSegmentMaskObjectCoordSize()
      this.segment.maskObjectsLoading = true
      return this.sbfsem.segmentation.listMaskObjects(sliceIndex, {
        coordWidth: coord.width,
        coordHeight: coord.height,
        maxObjectsPerLabel: 50
      })
        .then((response) => {
          if (sliceIndex !== this.sliceIndex) {
            return
          }
          const data = (response && response.data) || response || {}
          this.segment.maskObjects = data.items || []
          this.segment.maskObjectsTotal = Number(data.total) || 0
        })
        .catch(() => {
          this.segment.maskObjects = []
          this.segment.maskObjectsTotal = 0
        })
        .finally(() => {
          if (sliceIndex === this.sliceIndex) {
            this.segment.maskObjectsLoading = false
          }
        })
    },

    /**
     * Delete a single mask connected-component object.
     *
     * Parameters:
     *   item: object row { label_id, component_id }
     */
    deleteSegmentMaskObject(item) {
      if (!item || !this.sbfsem || !this.sbfsem.segmentation) {
        return
      }
      return this.deleteSegmentMaskObjectsBatch([item])
    },

    /**
     * Batch-delete mask connected-component objects.
     *
     * Parameters:
     *   items: array of object rows
     */
    deleteSegmentMaskObjectsBatch(items) {
      if (!items || !items.length || !this.sbfsem || !this.sbfsem.segmentation) {
        return Promise.resolve()
      }
      const sliceIndex = this.sliceIndex
      const payload = items.map((item) => ({
        label_id: item.label_id,
        component_id: item.component_id
      }))
      return this.captureMaskUndoSnapshot()
        .catch(() => null)
        .then(() => this.sbfsem.segmentation.batchDeleteMaskObjects(sliceIndex, payload, this.getMaskAlignedOptions()))
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationChanged'))
          return this.loadSegmentMaskForCurrentSlice()
        })
        .then(() => {
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          this.segment.maskObjectsSelection = []
          this.segment.highlightObjectIds = []
          this.$message.success(this.$t('sbfsem.messages.objectsDeleted', { count: items.length }))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Multi-selection change in this layer's object table.
     *
     * Parameters:
     *   rows: selected rows
     */
    handleSegmentMaskObjectSelectionChange(rows) {
      this.segment.maskObjectsSelection = (rows || []).map((row) => row.object_id)
    },

    /**
     * Clicking an object row in the sidebar highlights its outline in the main view.
     *
     * Parameters:
     *   item: object row
     */
    selectSegmentMaskObject(item) {
      if (!item || !item.object_id) {
        this.segment.highlightObjectIds = []
        return
      }
      const current = this.segment.highlightObjectIds || []
      if (current.length === 1 && current[0] === item.object_id) {
        this.segment.highlightObjectIds = []
        return
      }
      this.segment.highlightObjectIds = [item.object_id]
    },

    /**
     * Sync sidebar highlight when a peer object is picked in the outline editor.
     *
     * Parameters:
     *   payload: peer object or null
     */
    handleSegmentObjectPeerPick(payload) {
      const item = payload && (payload.object || payload)
      if (!item || !item.object_id) {
        this.segment.highlightObjectIds = []
        return
      }
      this.segment.highlightObjectIds = [item.object_id]
    },

    /**
     * Reset to the first page when object list filters change.
     *
     * Parameters:
     *   none
     */
    handleSegmentMaskObjectFilterChange() {
      this.segment.maskObjectsQuery.page = 1
    },

    /**
     * Object list table row style (highlights selected objects).
     *
     * Parameters:
     *   payload: Element Plus row object
     */
    segmentMaskObjectRowClassName({ row }) {
      if (this.segment.highlightObjectIds.includes(row.object_id)) {
        return 'segment-object-row-active'
      }
      return ''
    },

    /**
     * Delete the objects multi-selected in the table.
     *
     * Parameters:
     *   none
     */
    deleteSelectedSegmentMaskObjects() {
      const selected = new Set(this.segment.maskObjectsSelection || [])
      const items = (this.segment.maskObjects || []).filter((row) => selected.has(row.object_id))
      if (!items.length) {
        this.$message.info(this.$t('sbfsem.messages.selectObjectsToDelete'))
        return
      }
      this.deleteSegmentMaskObjectsBatch(items)
    },

    /**
     * Change the annotation type of a mask object.
     *
     * Parameters:
     *   item: object row
     *   newLabelId: new annotation type ID
     */
    relabelSegmentMaskObject(item, newLabelId) {
      if (!item || !this.sbfsem || !this.sbfsem.segmentation) {
        return
      }
      const targetLabelId = Number(newLabelId)
      if (!targetLabelId || targetLabelId === item.label_id) {
        return
      }
      const sliceIndex = this.sliceIndex
      this.captureMaskUndoSnapshot()
        .catch(() => null)
        .then(() => this.sbfsem.segmentation.relabelMaskObject(sliceIndex, {
          label_id: item.label_id,
          component_id: item.component_id,
          new_label_id: targetLabelId
        }))
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationTypeChanged'))
          return this.loadSegmentMaskForCurrentSlice()
        })
        .then(() => {
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          this.segment.contourEditorKey = (this.segment.contourEditorKey || 0) + 1
          this.$message.success(this.$t('sbfsem.messages.labelTypeUpdated'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Click in the main view to pick an annotated connected region.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMaskRegionPick(event) {
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      const imageSize = this.getSegmentImageSize()
      if (!imageSize.width || !imageSize.height || !this.segment.maskWidth || !this.segment.maskHeight) {
        return
      }
      const maskX = point.x / imageSize.width * this.segment.maskWidth
      const maskY = point.y / imageSize.height * this.segment.maskHeight
      const additive = event.shiftKey || event.metaKey || event.ctrlKey
      this.handleSegmentSelectPick({ maskX, maskY, additive })
    },

    /**
     * Click on the mask region in pick mode (single entry for canvas and main stage; ensures the mask is loaded first).
     *
     * Parameters:
     *   payload: { maskX, maskY, additive }
     */
    handleSegmentSelectPick(payload) {
      if (!payload || this.segment.tool !== 'select' || this.segment.sam2Interactive) {
        return
      }
      if (!this.segment.initialized) {
        this.$message.warning(this.$t('sbfsem.messages.initSegmentFirst'))
        return
      }
      this.ensureSegmentMaskLoadedForPick()
        .then(() => {
          const painter = this.segmentPainterRef()
          if (!painter) {
            return
          }
          const picked = painter.pickAtMaskCoords(
            payload.maskX,
            payload.maskY,
            Boolean(payload.additive)
          )
          if (!picked) {
            this.$message.info(this.$t('sbfsem.messages.noAnnotationAtClickMask'))
            return
          }
          if (typeof painter.markMaskSynced === 'function') {
            painter.markMaskSynced(this.buildSegmentMaskSyncKey(this.sliceIndex))
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Whether the canvas buffer matches the current slice/alignment state.
     *
     * Parameters:
     *   none
     */
    isSegmentMaskBufferReady() {
      const painter = this.segmentPainterRef()
      if (!painter) {
        return false
      }
      const syncKey = this.buildSegmentMaskSyncKey(this.sliceIndex)
      if (this.segment.loadedMaskSlice !== this.sliceIndex) {
        return false
      }
      if (this.getPreviewAlignedState() !== this.segment.loadedMaskAligned) {
        return false
      }
      return painter.isMaskReadyForSave(syncKey)
    },

    /**
     * Ensure the current slice mask is loaded into the pick canvas.
     *
     * Parameters:
     *   options: { preservePicks: boolean }
     */
    ensureSegmentMaskLoadedForPick(options = {}) {
      if (!this.shouldSyncSegmentMask() || !this.segment.initialized) {
        return Promise.resolve(false)
      }
      const preservePicks = options.preservePicks === true
      return this.$nextTick()
        .then(() => {
          const painter = this.segmentPainterRef()
          if (!painter) {
            return false
          }
          if (this.isSegmentMaskBufferReady()) {
            return true
          }
          const syncKey = this.buildSegmentMaskSyncKey(this.sliceIndex)
          const maskUrl = this.buildSegmentMaskUrl(this.sliceIndex)
          return painter.loadMaskFromUrl(maskUrl, syncKey, { preservePicks })
            .then((loaded) => {
              if (loaded) {
                this.rememberLoadedMaskSnapshot(this.sliceIndex)
              }
              return loaded
            })
        })
    },

    /**
     * Mask pick count changed.
     *
     * Parameters:
     *   count: number of selected connected components
     */
    handleMaskPickChange(count) {
      this.segment.pickedMaskCount = count || 0
    },

    /**
     * Cancel the currently selected mask regions.
     *
     * Parameters:
     *   none
     */
    clearPickedMaskRegions() {
      const painter = this.segmentPainterRef()
      if (painter) {
        painter.clearPickedRegions(true)
      }
      this.segment.pickedMaskCount = 0
    },

    /**
     * Delete the selected mask connected components in the image.
     *
     * Parameters:
     *   none
     */
    deletePickedMaskRegions() {
      const painter = this.segmentPainterRef()
      if (!painter || !this.segment.pickedMaskCount) {
        this.$message.warning(this.$t('sbfsem.messages.selectRegionToDeleteFirst'))
        return
      }
      if (!painter.getPickedCount()) {
        this.segment.pickedMaskCount = 0
        this.$message.warning(this.$t('sbfsem.messages.selectedRegionStale'))
        return
      }
      const sliceIndex = this.sliceIndex

      this.ensureSegmentMaskLoadedForPick({ preservePicks: true })
        .then((ready) => {
          if (!ready) {
            this.$message.error(this.$t('sbfsem.messages.maskLoadFailedRetry'))
            return
          }
          const items = typeof painter.exportPickedRegionsDeletePayload === 'function'
            ? painter.exportPickedRegionsDeletePayload()
            : []
          if (!items.length) {
            this.$message.warning(this.$t('sbfsem.messages.noDeletableRegion'))
            return
          }
          return this.captureMaskUndoSnapshot()
            .catch(() => null)
            .then(() => this.sbfsem.segmentation.batchDeleteMaskObjects(
              sliceIndex,
              items,
              this.getMaskAlignedOptions()
            ))
            .then((response) => {
              painter.clearPickedRegions(true)
              this.segment.pickedMaskCount = 0
              this.applySegmentMeta(response.data)
              this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationChanged'))
              return this.loadSegmentMaskForCurrentSlice()
            })
            .then(() => {
              this.loadMaskStats()
              this.loadSegmentMaskObjects()
              this.segment.contourEditorKey = (this.segment.contourEditorKey || 0) + 1
              if (this.segment.showOverlay) {
                this.refreshPreview()
              }
              this.$message.success(this.$t('sbfsem.messages.selectedRegionDeleted'))
            })
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },
  }
}

