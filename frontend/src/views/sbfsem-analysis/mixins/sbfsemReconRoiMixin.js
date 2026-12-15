

export default {
  methods: {
    /**
     * Get the current image width and height, to limit the range in the reconstruction ROI form.
     */
    getReconstructionRoiImageSize() {
      const meta = this.stackMetadata || (this.stackInfo && this.stackInfo.metadata) || {}
      const first = this.stackInfo && this.stackInfo.firstSlice
      const width = Number(
        meta.imageWidth ||
        meta.scaleImageWidth ||
        (first && first.width) ||
        meta.maskWidth ||
        this.segment.imageWidth ||
        this.segment.maskWidth ||
        0
      )
      const height = Number(
        meta.imageHeight ||
        meta.scaleImageHeight ||
        (first && first.height) ||
        meta.maskHeight ||
        this.segment.imageHeight ||
        this.segment.maskHeight ||
        0
      )
      return {
        width: width > 0 ? width : 1,
        height: height > 0 ? height : 1
      }
    },

    /**
     * Create the default reconstruction ROI draft (whole image + all annotated layers).
     */
    createDefaultReconstructionRoiDraft() {
      const size = this.getReconstructionRoiImageSize()
      const masked = (this.segment.maskedSlices || []).slice().sort((a, b) => a - b)
      const zMin = masked.length ? masked[0] : 0
      const zMax = masked.length ? masked[masked.length - 1] : this.maxSliceIndex
      return {
        shapeType: 'rectangle',
        x: 0,
        y: 0,
        width: size.width,
        height: size.height,
        zMin,
        zMax
      }
    },

    /**
     * Normalize the values of the reconstruction ROI draft.
     */
    normalizeReconstructionRoiDraft(draft) {
      const size = this.getReconstructionRoiImageSize()
      const source = draft || this.createDefaultReconstructionRoiDraft()
      const shapeType = this.reconstructionRoiShapeType(source)
      let x = Math.min(Math.max(0, Number(source.x) || 0), size.width - 1)
      let y = Math.min(Math.max(0, Number(source.y) || 0), size.height - 1)
      let width = Math.min(Math.max(1, Number(source.width) || 1), size.width - x)
      let height = Math.min(Math.max(1, Number(source.height) || 1), size.height - y)
      let points = null
      if (shapeType === 'polygon' && source.points && source.points.length >= 3) {
        points = source.points.map((point) => {
          const px = Array.isArray(point) ? point[0] : point.x
          const py = Array.isArray(point) ? point[1] : point.y
          return [
            Math.min(Math.max(0, Number(px) || 0), size.width - 1),
            Math.min(Math.max(0, Number(py) || 0), size.height - 1)
          ]
        })
        const xs = points.map((point) => point[0])
        const ys = points.map((point) => point[1])
        x = Math.min(...xs)
        y = Math.min(...ys)
        width = Math.max(1, Math.max(...xs) - x)
        height = Math.max(1, Math.max(...ys) - y)
      }
      let zMin = source.zMin
      let zMax = source.zMax
      if (zMin != null && zMin !== '') {
        zMin = Math.min(this.maxSliceIndex, Math.max(0, Number(zMin) || 0))
      } else {
        zMin = null
      }
      if (zMax != null && zMax !== '') {
        zMax = Math.min(this.maxSliceIndex, Math.max(0, Number(zMax) || 0))
      } else {
        zMax = null
      }
      if (zMin != null && zMax != null && zMax < zMin) {
        const swap = zMin
        zMin = zMax
        zMax = swap
      }
      const normalized = { shapeType, x, y, width, height, zMin, zMax }
      if (points) {
        normalized.points = points
      }
      return normalized
    },

    /**
     * Sync the draft into a submittable ROI; returns null when it equals the whole image.
     * When the draft is unsaved (dirty) it must take priority, otherwise the old saved ROI would still be submitted.
     */
    buildReconstructionRoiPayload() {
      const saved = this.reconstruction3d.reconstructionRoi
      const draft = this.reconstruction3d.reconstructionRoiDraft
      const source = (this.reconstruction3d.reconstructionRoiDraftDirty && draft)
        ? draft
        : (saved || draft)
      if (!source) {
        return null
      }
      const normalized = this.normalizeReconstructionRoiDraft(source)
      const full = this.createDefaultReconstructionRoiDraft()
      const sameAsFull = normalized.x === 0 &&
        normalized.y === 0 &&
        normalized.width === full.width &&
        normalized.height === full.height &&
        normalized.shapeType === 'rectangle' &&
        normalized.zMin === full.zMin &&
        normalized.zMax === full.zMax
      // With no saved ROI or dirty draft, a whole-image-equivalent ROI is not submitted; if the draft was just changed to whole-image, still submit to override the old ROI
      if (!saved && !this.reconstruction3d.reconstructionRoiDraftDirty && sameAsFull) {
        return null
      }
      return this.buildReconstructionRoiApiPayload(normalized)
    },

    /**
     * Auto-save to stack meta after drawing/modifying the ROI, so draft-only edits are not left unsaved.
     *
     * Parameters:
     *   none
     *
     * Returns:
     *   Promise
     */
    autoSaveReconstructionRoiAfterDraw() {
      if (!this.reconstruction3d.reconstructionRoiDraftDirty) {
        return Promise.resolve(true)
      }
      return this.saveReconstructionRoi({ silent: true })
        .then((ok) => Boolean(ok))
    },

    buildReconstructionRoiApiPayload(normalized) {
      if (!normalized) {
        return null
      }
      const payloadShapeType = normalized.shapeType === 'polygon' &&
        (!normalized.points || normalized.points.length < 3)
        ? 'rectangle'
        : normalized.shapeType
      const payload = {
        shape_type: payloadShapeType,
        x: normalized.x,
        y: normalized.y,
        width: normalized.width,
        height: normalized.height
      }
      if (payloadShapeType === 'polygon' && normalized.points && normalized.points.length >= 3) {
        payload.points = normalized.points.map((point) => [Math.round(point[0]), Math.round(point[1])])
      }
      if (normalized.zMin != null) {
        payload.zMin = normalized.zMin
      }
      if (normalized.zMax != null) {
        payload.zMax = normalized.zMax
      }
      return payload
    },

    loadReconstructionRoi() {
      if (!this.sbfsem || !this.sbfsem.reconstruction) {
        return Promise.resolve(null)
      }
      this.reconstruction3d.reconstructionRoiLoading = true
      return this.sbfsem.reconstruction.getRoi()
        .then((response) => {
          const roi = response.data && response.data.roi ? response.data.roi : null
          this.reconstruction3d.reconstructionRoi = roi
          if (this.reconstruction3d.reconstructionRoiDraftDirty) {
            return roi
          }
          const draft = roi
            ? this.normalizeReconstructionRoiDraft(this.reconstructionRoiFromApi(roi))
            : this.createDefaultReconstructionRoiDraft()
          this.reconstruction3d.reconstructionRoiDraft = draft
          this.reconstructionRoiTool = draft.shapeType || 'rectangle'
          this.applyReconstructionRoiShapeRouteHint()
          this.reconstruction3d.reconstructionRoiDraftDirty = false
          return roi
        })
        .catch(() => {
          this.reconstruction3d.reconstructionRoi = null
          if (!this.reconstruction3d.reconstructionRoiDraftDirty) {
            this.reconstruction3d.reconstructionRoiDraft = this.createDefaultReconstructionRoiDraft()
            this.reconstruction3d.reconstructionRoiDraftDirty = false
          }
          return null
        })
        .finally(() => {
          this.reconstruction3d.reconstructionRoiLoading = false
        })
    },

    /**
     * Save the current draft as the stack-level reconstruction ROI.
     *
     * Parameters:
     *   options: { silent?: boolean } no success message when silent
     */
    saveReconstructionRoi(options = {}) {
      const silent = Boolean(options && options.silent)
      const draft = this.normalizeReconstructionRoiDraft(this.reconstruction3d.reconstructionRoiDraft)
      this.reconstruction3d.reconstructionRoiDraft = draft
      const payload = this.buildReconstructionRoiApiPayload(draft)
      this.reconstruction3d.reconstructionRoiLoading = true
      return this.sbfsem.reconstruction.setRoi(payload)
        .then((response) => {
          const roi = response.data && response.data.roi ? response.data.roi : payload
          this.reconstruction3d.reconstructionRoi = this.reconstructionRoiFromApi(roi)
          if (roi) {
            this.reconstruction3d.reconstructionRoiDraft = this.normalizeReconstructionRoiDraft(
              this.reconstructionRoiFromApi(roi)
            )
          }
          this.reconstruction3d.reconstructionRoiDraftDirty = false
          this.reconstruction3d.componentAnalysis = null
          this.reconstruction3d.layerStack = null
          if (this.reconstruction3d.lastResult) {
            this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.roiChanged'))
          }
          return this.refreshSbfsemBlockPreviewAfterRoiChange()
            .then(() => {
              if (!silent) {
                this.$message.success(this.$t('sbfsem.reconstructionRoi.saveSuccess'))
              }
              return true
            })
        })
        .catch(() => false)
        .finally(() => {
          this.reconstruction3d.reconstructionRoiLoading = false
        })
    },

    /**
     * Before generating a preview or the final reconstruction, make sure the ROI draft drawn on the main view is saved as this stack ROI.
     */
    ensureReconstructionRoiSavedForBuild() {
      if (!this.reconstruction3d.reconstructionRoiDraftDirty) {
        return Promise.resolve(true)
      }
      return this.saveReconstructionRoi({ silent: true })
        .then((ok) => Boolean(ok) && !this.reconstruction3d.reconstructionRoiDraftDirty)
    },

    /**
     * Clear the saved reconstruction ROI.
     */
    clearReconstructionRoi() {
      this.reconstruction3d.reconstructionRoiLoading = true
      return this.sbfsem.reconstruction.setRoi(null)
        .then(() => {
          this.reconstruction3d.reconstructionRoi = null
          this.reconstruction3d.reconstructionRoiDraft = this.createDefaultReconstructionRoiDraft()
          this.reconstructionRoiTool = 'rectangle'
          this.reconstruction3d.reconstructionRoiDraftDirty = false
          this.reconstruction3d.componentAnalysis = null
          this.reconstruction3d.layerStack = null
          if (this.reconstruction3d.lastResult) {
            this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.roiCleared'))
          }
          return this.refreshSbfsemBlockPreviewAfterRoiChange()
            .then(() => {
              this.$message.success(this.$t('sbfsem.reconstructionRoi.clearSuccess'))
            })
        })
        .catch(() => {})
        .finally(() => {
          this.reconstruction3d.reconstructionRoiLoading = false
        })
    },

    /**
     * Use the whole image and all annotated layers as the ROI range.
     */
    useFullStackReconstructionRoi() {
      this.reconstruction3d.reconstructionRoiDraft = this.createDefaultReconstructionRoiDraft()
      this.reconstructionRoiTool = 'rectangle'
      this.handleReconstructionRoiDraftChange()
      return this.saveReconstructionRoi({ silent: false })
        .then(() => this.refreshSbfsemBlockPreviewAfterRoiChange())
    },

    /**
     * Fill the Z range with the current browsing slice index (single layer).
     */
    applyCurrentSliceToReconstructionRoiZ() {
      const index = Number(this.sliceIndex) || 0
      const draft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()
      )
      draft.zMin = index
      draft.zMax = index
      this.reconstruction3d.reconstructionRoiDraft = draft
      this.handleReconstructionRoiDraftChange()
      this.$message.success(
        this.$t('sbfsem.reconstructionRoi.zFromSliceDone', { slice: index + 1 })
      )
    },

    /**
     * Mark the preview stale when the draft changes.
     */
    handleReconstructionRoiDraftChange() {
      this.reconstruction3d.reconstructionRoiDraft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft
      )
      this.reconstructionRoiTool = this.reconstruction3d.reconstructionRoiDraft.shapeType || 'rectangle'
      this.reconstruction3d.reconstructionRoiDraftDirty = true
      if (this.reconstruction3d.lastResult) {
        this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.roiChanged'))
      }
    },

    reconstructionRoiShapeType(roi) {
      if (!roi) {
        return 'rectangle'
      }
      const value = String(roi.shapeType || roi.shape_type || 'rectangle').toLowerCase()
      return ['rectangle', 'ellipse', 'polygon'].includes(value) ? value : 'rectangle'
    },

    reconstructionRoiFromApi(roi) {
      if (!roi) {
        return null
      }
      const shapeType = this.reconstructionRoiShapeType(roi)
      const output = {
        shapeType,
        x: roi.x,
        y: roi.y,
        width: roi.width,
        height: roi.height,
        zMin: roi.zMin,
        zMax: roi.zMax
      }
      if (shapeType === 'polygon' && roi.points && roi.points.length >= 3) {
        output.points = roi.points
      }
      return output
    },

    handleReconstructionRoiToolChange() {
      const draft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()
      )
      if (this.reconstructionRoiTool === 'polygon') {
        if (draft.shapeType === 'polygon' && draft.points && draft.points.length >= 3) {
          this.reconstruction3d.reconstructionRoiDraft = draft
          this.handleReconstructionRoiDraftChange()
        } else {
          this.reconstruction3d.reconstructionRoiDraft = draft
        }
        this.resetReconstructionRoiPolygonDraft()
        return
      }
      draft.shapeType = this.reconstructionRoiTool
      delete draft.points
      this.reconstruction3d.reconstructionRoiDraft = draft
      this.resetReconstructionRoiPolygonDraft()
      this.handleReconstructionRoiDraftChange()
    },

    applyReconstructionRoiShapeRouteHint() {
      const routeShape = String(this.$route && this.$route.query && this.$route.query.reconRoiShape || '').toLowerCase()
      if (!['rectangle', 'ellipse', 'polygon'].includes(routeShape)) {
        return
      }
      this.reconstructionRoiTool = routeShape
      if (routeShape === 'polygon') {
        return
      }
      const draft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()
      )
      draft.shapeType = routeShape
      if (routeShape !== 'polygon') {
        delete draft.points
      }
      this.reconstruction3d.reconstructionRoiDraft = draft
      this.reconstruction3d.reconstructionRoiDraftDirty = true
    },

    resetReconstructionRoiPolygonDraft() {
      this.reconstructionRoiPolygonDraft = []
      this.reconstructionRoiPolygonCursor = null
    },

    /**
     * Switch to the browse tab and drag a box on the main view to set the XY ROI.
     */
    goDrawReconstructionRoiOnMainView() {
      const draft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()
      )
      this.reconstruction3d.reconstructionRoiDraft = draft
      this.reconstructionRoiTool = this.reconstructionRoiTool || draft.shapeType || 'rectangle'
      this.roi.x = draft.x
      this.roi.y = draft.y
      this.roi.width = draft.width
      this.roi.height = draft.height
      this.roi.showOverlay = true
      this.reconstructionRoiDrawMode = true
      this.reconRoiDragState.active = false
      this.resetReconstructionRoiPolygonDraft()
      this.activeControlTab = 'browse'
      this.$router.replace({
        path: this.$route.path,
        query: { ...this.$route.query, tab: 'browse', reconRoiDraw: '1', reconRoiShape: this.reconstructionRoiTool }
      }).catch(() => {})
      this.$message.info(this.$t('sbfsem.reconstructionRoi.drawHint'))
    },

    handleReconstructionRoiPolygonClick(point) {
      const draft = this.reconstructionRoiPolygonDraft || []
      if (draft.length >= 3) {
        const first = draft[0]
        const dx = point.x - first.x
        const dy = point.y - first.y
        if (dx * dx + dy * dy <= 144) {
          this.finishReconstructionRoiPolygon()
          return
        }
      }
      this.reconstructionRoiPolygonDraft = draft.concat([{
        x: Math.round(point.x),
        y: Math.round(point.y)
      }])
    },

    getVisibleReconstructionRoiPolygonPoints() {
      const draft = this.reconstructionRoiPolygonDraft || []
      if (draft.length >= 3) {
        return draft
      }
      const root = this.$el
      if (!root) {
        return draft
      }
      const circles = Array.from(root.querySelectorAll('.reconstruction-roi-svg circle'))
      const circlePoints = circles
        .map((item) => ({
          x: Math.round(Number(item.getAttribute('cx')) || 0),
          y: Math.round(Number(item.getAttribute('cy')) || 0)
        }))
        .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y))
      if (circlePoints.length >= 3) {
        return circlePoints
      }
      const polyline = root.querySelector('.reconstruction-roi-svg polyline')
      const pointsText = polyline ? String(polyline.getAttribute('points') || '') : ''
      const polylinePoints = pointsText
        .trim()
        .split(/\s+/)
        .map((item) => {
          const pair = item.split(',')
          return {
            x: Math.round(Number(pair[0]) || 0),
            y: Math.round(Number(pair[1]) || 0)
          }
        })
        .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y))
      return polylinePoints.length >= 3 ? polylinePoints : draft
    },

    finishReconstructionRoiPolygon() {
      const draft = this.getVisibleReconstructionRoiPolygonPoints()
      if (draft.length < 3) {
        this.$message.warning(this.$t('sbfsem.reconstructionRoi.polygonMinPoints'))
        return
      }
      const points = draft.map((point) => [point.x, point.y])
      const xs = points.map((point) => point[0])
      const ys = points.map((point) => point[1])
      const roi = this.normalizeReconstructionRoiDraft({
        ...(this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()),
        shapeType: 'polygon',
        x: Math.min(...xs),
        y: Math.min(...ys),
        width: Math.max(...xs) - Math.min(...xs),
        height: Math.max(...ys) - Math.min(...ys),
        points,
        zMin: 0,
        zMax: this.maxSliceIndex
      })
      this.reconstruction3d.reconstructionRoiDraft = roi
      this.reconstruction3d.reconstructionRoiDraftDirty = true
      this.reconstructionRoiDrawMode = false
      this.roi.showOverlay = false
      this.resetReconstructionRoiPolygonDraft()
      const query = { ...this.$route.query }
      delete query.reconRoiDraw
      query.tab = 'browse'
      query.reconRoiShape = 'polygon'
      this.activeControlTab = 'browse'
      this.$router.replace({ path: this.$route.path, query }).catch(() => {})
      this.handleReconstructionRoiDraftChange()
      // Save immediately once the polygon is drawn
      this.autoSaveReconstructionRoiAfterDraw()
        .then((ok) => {
          if (ok) {
            this.$message.success(this.$t('sbfsem.reconstructionRoi.drawDone'))
          }
        })
    },

    cancelReconstructionRoiDraw() {
      this.reconstructionRoiDrawMode = false
      this.reconRoiDragState.active = false
      this.roi.showOverlay = false
      this.resetReconstructionRoiPolygonDraft()
      const query = { ...this.$route.query }
      delete query.reconRoiDraw
      query.tab = 'reconstruction'
      this.activeControlTab = 'reconstruction'
      this.$router.replace({ path: this.$route.path, query }).catch(() => {})
    },

    finalizeReconstructionRoiDrawBeforeLeavingBrowse() {
      if (!this.reconstructionRoiDrawMode) {
        return
      }
      if (this.reconstructionRoiTool === 'polygon') {
        if (this.getVisibleReconstructionRoiPolygonPoints().length >= 3) {
          this.finishReconstructionRoiPolygon()
          return
        }
        this.cancelReconstructionRoiDraw()
        return
      }
      if (this.reconRoiDragState && this.reconRoiDragState.active) {
        this.reconRoiDragState.active = false
        this.finishReconstructionRoiDrawFromMainView()
        return
      }
      this.cancelReconstructionRoiDraw()
    },

    undoReconstructionRoiPolygonPoint() {
      const draft = this.reconstructionRoiPolygonDraft || []
      if (!draft.length) {
        return
      }
      this.reconstructionRoiPolygonDraft = draft.slice(0, -1)
    },

    /**
     * Write the ROI dragged on the main view back to the reconstruction draft and exit drawing mode.
     */
    finishReconstructionRoiDrawFromMainView() {
      if (!this.reconstructionRoiDrawMode) {
        return
      }
      const draft = this.normalizeReconstructionRoiDraft({
        ...(this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()),
        shapeType: this.reconstructionRoiTool === 'ellipse' ? 'ellipse' : 'rectangle',
        x: this.roi.x,
        y: this.roi.y,
        width: this.roi.width,
        height: this.roi.height,
        // Newly drawn XY ROI: Z defaults to the whole stack, to avoid inheriting a single-layer Z
        zMin: 0,
        zMax: this.maxSliceIndex
      })
      this.reconstruction3d.reconstructionRoiDraft = draft
      this.reconstruction3d.reconstructionRoiDraftDirty = true
      this.reconstructionRoiDrawMode = false
      this.roi.showOverlay = false
      const query = { ...this.$route.query }
      delete query.reconRoiDraw
      query.tab = 'browse'
      query.reconRoiShape = draft.shapeType
      this.activeControlTab = 'browse'
      this.$router.replace({ path: this.$route.path, query }).catch(() => {})
      this.handleReconstructionRoiDraftChange()
      // Save immediately after drawing, so the reconstruction does not silently use the old ROI
      this.autoSaveReconstructionRoiAfterDraw()
        .then((ok) => {
          if (ok) {
            this.$message.success(this.$t('sbfsem.reconstructionRoi.drawDone'))
          }
        })
    },

    openReconstructionRoiConfirmTab() {
      const query = { ...this.$route.query }
      delete query.reconRoiDraw
      query.tab = 'reconstruction'
      this.activeControlTab = 'reconstruction'
      this.$router.replace({ path: this.$route.path, query }).catch(() => {})
    },
  }
}

