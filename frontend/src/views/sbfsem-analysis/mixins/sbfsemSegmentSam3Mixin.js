export default {
  methods: {
    /**
     * Load the availability of SAM3 exemplar expansion (remote model service only).
     *
     * Parameters:
     *   None
     */
    loadSam3Status() {
      return this.sbfsem.segmentation.getSam3Status()
        .then((response) => {
          this.segment.sam3 = {
            available: Boolean(response.data.available),
            backend: response.data.backend || '',
            reason: response.data.reason || '',
            device: response.data.device || '',
            modelId: response.data.modelId || '',
            maxExemplarCount: Number(response.data.maxExemplarCount || 5)
          }
          if (!this.segment.sam3.available && this.segment.sam3ExemplarPick) {
            this.segment.sam3ExemplarPick = false
            this.clearSam3Exemplars()
          }
          this.segment.sam3StatusLoadedAt = Date.now()
        })
        .catch(() => {
          this.segment.sam3 = {
            available: false,
            backend: '',
            reason: this.$t('sbfsem.messages.sam3StatusCheckFailed'),
            device: '',
            modelId: '',
            maxExemplarCount: 5
          }
          this.segment.sam3ExemplarPick = false
          this.segment.sam3StatusLoadedAt = 0
        })
    },

    /**
     * Toggle the SAM3 exemplar box-selection mode.
     *
     * Parameters:
     *   None
     */
    toggleSam3ExemplarPick() {
      if (!this.segment.sam3.available) {
        this.$message.warning(this.segment.sam3.reason || this.$t('sbfsem.messages.sam3Unavailable'))
        return
      }
      const next = !this.segment.sam3ExemplarPick
      if (next) {
        if (this.segment.sam2Interactive) {
          this.exitSam2Interaction()
        }
        this.segment.sam3RoiPick = false
        this.segment.sam3RoiDrag = null
        this.resetSam3RoiPolygonDraft()
        this.segment.sam3ExemplarPick = true
        this.segment.showOverlay = true
        this.$message.info(this.$t('sbfsem.messages.sam3ClickExemplarHint'))
        return
      }
      this.segment.sam3ExemplarPick = false
    },

    /**
     * Toggle the SAM3 workspace ROI selection mode.
     *
     * Parameters:
     *   None
     */
    toggleSam3RoiPick() {
      if (!this.segment.sam3.available) {
        this.$message.warning(this.segment.sam3.reason || this.$t('sbfsem.messages.sam3Unavailable'))
        return
      }
      const next = !this.segment.sam3RoiPick
      if (next) {
        if (this.segment.sam2Interactive) {
          this.exitSam2Interaction()
        }
        this.segment.sam3ExemplarPick = false
        this.segment.sam3RoiPick = true
        this.resetSam3RoiPolygonDraft()
        this.bumpViewerImageLayout()
        const toolHints = {
          rectangle: this.$t('sbfsem.messages.sam3RoiToolRectangle'),
          ellipse: this.$t('sbfsem.messages.sam3RoiToolEllipse'),
          polygon: this.$t('sbfsem.messages.sam3RoiToolPolygon')
        }
        this.$message.info(toolHints[this.segment.sam3RoiTool] || toolHints.rectangle)
        return
      }
      this.segment.sam3RoiPick = false
      this.segment.sam3RoiDrag = null
      this.resetSam3RoiPolygonDraft()
    },

    /**
     * Reset temporary state when the SAM3 workspace drawing tool changes.
     *
     * Parameters:
     *   None
     */
    handleSam3RoiToolChange() {
      this.segment.sam3RoiDrag = null
      this.resetSam3RoiPolygonDraft()
    },

    /**
     * Clear the draft vertices of the SAM3 polygon ROI.
     *
     * Parameters:
     *   None
     */
    resetSam3RoiPolygonDraft() {
      this.segment.sam3RoiPolygonDraft = []
      this.segment.sam3RoiPolygonCursor = null
    },

    /**
     * Get the shape type of the SAM3 workspace.
     *
     * Parameters:
     *   roi: workspace object
     */
    sam3RoiShapeType(roi) {
      if (!roi) {
        return 'rectangle'
      }
      return (roi.shapeType || roi.shape_type || 'rectangle').toLowerCase()
    },

    /**
     * Format polygon vertices as an SVG points string.
     *
     * Parameters:
     *   points: [[x, y], ...] or [{ x, y }, ...]
     */
    formatSam3RoiPolygonPoints(points) {
      return (points || [])
        .map((point) => {
          const x = Array.isArray(point) ? point[0] : point.x
          const y = Array.isArray(point) ? point[1] : point.y
          return `${x},${y}`
        })
        .join(' ')
    },

    /**
     * Build the SAM3 ROI payload sent to the back end.
     *
     * Parameters:
     *   roi: front-end workspace object
     */
    buildSam3RoiApiPayload(roi) {
      if (!roi) {
        return null
      }
      const shapeType = this.sam3RoiShapeType(roi)
      const payload = {
        shape_type: shapeType,
        x: Math.round(roi.x),
        y: Math.round(roi.y),
        width: Math.round(roi.width),
        height: Math.round(roi.height)
      }
      if (shapeType === 'polygon' && roi.points && roi.points.length >= 3) {
        payload.points = roi.points.map((point) => {
          if (Array.isArray(point)) {
            return [Math.round(point[0]), Math.round(point[1])]
          }
          return [Math.round(point.x), Math.round(point.y)]
        })
      }
      return payload
    },

    /**
     * Check whether an image coordinate lies inside the SAM3 workspace.
     *
     * Parameters:
     *   x: full-image X
     *   y: full-image Y
     */
    isSam3PointInsideRoi(x, y) {
      const roi = this.segment.sam3Roi
      if (!roi) {
        return true
      }
      const shapeType = this.sam3RoiShapeType(roi)
      if (shapeType === 'rectangle') {
        return x >= roi.x
          && y >= roi.y
          && x <= roi.x + roi.width
          && y <= roi.y + roi.height
      }
      if (shapeType === 'ellipse') {
        const cx = roi.x + roi.width / 2
        const cy = roi.y + roi.height / 2
        const rx = roi.width / 2
        const ry = roi.height / 2
        if (rx <= 0 || ry <= 0) {
          return false
        }
        const dx = (x - cx) / rx
        const dy = (y - cy) / ry
        return dx * dx + dy * dy <= 1
      }
      if (shapeType === 'polygon' && roi.points && roi.points.length >= 3) {
        let inside = false
        const points = roi.points.map((point) => (
          Array.isArray(point)
            ? { x: point[0], y: point[1] }
            : { x: point.x, y: point.y }
        ))
        for (let index = 0, prev = points.length - 1; index < points.length; prev = index, index += 1) {
          const xi = points[index].x
          const yi = points[index].y
          const xj = points[prev].x
          const yj = points[prev].y
          const intersects = ((yi > y) !== (yj > y))
            && (x < (xj - xi) * (y - yi) / ((yj - yi) || 1e-6) + xi)
          if (intersects) {
            inside = !inside
          }
        }
        return inside
      }
      return x >= roi.x
        && y >= roi.y
        && x <= roi.x + roi.width
        && y <= roi.y + roi.height
    },

    /**
     * Build the SAM3 workspace overlay style.
     *
     * Parameters:
     *   roi: { x, y, width, height }
     */
    sam3RoiBoxStyle(roi) {
      if (!roi) {
        return { display: 'none' }
      }
      return this.buildRoiBoxStyle(roi)
    },

    /**
     * Check whether an exemplar polygon lies entirely inside the SAM3 workspace.
     *
     * Parameters:
     *   polygon: [[x, y], ...] full-image pixel coordinates
     */
    isSam3ExemplarPolygonInsideRoi(polygon) {
      if (!polygon || !polygon.length) {
        return false
      }
      return polygon.every((point) => this.isSam3PointInsideRoi(point[0], point[1]))
    },

    /**
     * Check whether an exemplar box lies entirely inside the SAM3 workspace.
     *
     * Parameters:
     *   box: { x, y, width, height }
     */
    isSam3ExemplarInsideRoi(box) {
      const roi = this.segment.sam3Roi
      if (!roi || !box) {
        return true
      }
      const corners = [
        [box.x, box.y],
        [box.x + box.width, box.y],
        [box.x, box.y + box.height],
        [box.x + box.width, box.y + box.height]
      ]
      return corners.every((point) => this.isSam3PointInsideRoi(point[0], point[1]))
    },

    /**
     * SAM3 workspace: mouse down.
     *
     * Parameters:
     *   event: mouse event
     */
    handleSam3RoiMouseDown(event) {
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      if (this.segment.sam3RoiTool === 'polygon') {
        if (event.button === 2) {
          this.undoSam3RoiPolygonPoint()
          return
        }
        if (event.button !== 0) {
          return
        }
        this.handleSam3RoiPolygonClick(point)
        return
      }
      if (event.button !== 0) {
        return
      }
      this.segment.sam3RoiDrag = {
        startX: point.x,
        startY: point.y,
        currentX: point.x,
        currentY: point.y
      }
    },

    /**
     * SAM3 workspace: drag preview.
     *
     * Parameters:
     *   event: mouse event
     */
    handleSam3RoiMouseMove(event) {
      const point = this.getImagePoint(event)
      if (!point) {
        return
      }
      if (this.segment.sam3RoiTool === 'polygon') {
        this.segment.sam3RoiPolygonCursor = point
        return
      }
      if (!this.segment.sam3RoiDrag) {
        return
      }
      this.segment.sam3RoiDrag = {
        ...this.segment.sam3RoiDrag,
        currentX: point.x,
        currentY: point.y
      }
    },

    /**
     * SAM3 polygon workspace: add a vertex or close the polygon.
     *
     * Parameters:
     *   point: { x, y } full-image pixel coordinates
     */
    handleSam3RoiPolygonClick(point) {
      const draft = this.segment.sam3RoiPolygonDraft || []
      if (draft.length >= 3) {
        const first = draft[0]
        const dx = point.x - first.x
        const dy = point.y - first.y
        if (dx * dx + dy * dy <= 144) {
          this.finishSam3RoiPolygon()
          return
        }
      }
      this.segment.sam3RoiPolygonDraft = draft.concat([{
        x: Math.round(point.x),
        y: Math.round(point.y)
      }])
    },

    /**
     * SAM3 polygon workspace: undo the last vertex.
     *
     * Parameters:
     *   None
     */
    undoSam3RoiPolygonPoint() {
      const draft = this.segment.sam3RoiPolygonDraft || []
      if (!draft.length) {
        return
      }
      this.segment.sam3RoiPolygonDraft = draft.slice(0, -1)
    },

    /**
     * SAM3 polygon workspace: submit the ROI from the draft vertices.
     *
     * Parameters:
     *   None
     */
    finishSam3RoiPolygon() {
      const draft = this.segment.sam3RoiPolygonDraft || []
      if (draft.length < 3) {
        this.$message.warning(this.$t('sbfsem.messages.sam3PolygonMinVertices'))
        return
      }
      const xs = draft.map((point) => point.x)
      const ys = draft.map((point) => point.y)
      const box = {
        x: Math.min(...xs),
        y: Math.min(...ys),
        width: Math.max(...xs) - Math.min(...xs),
        height: Math.max(...ys) - Math.min(...ys)
      }
      if (box.width < 64 || box.height < 64) {
        this.$message.warning(this.$t('sbfsem.messages.sam3RoiTooSmallDraw'))
        return
      }
      const roi = {
        shapeType: 'polygon',
        x: box.x,
        y: box.y,
        width: box.width,
        height: box.height,
        points: draft.map((point) => [point.x, point.y])
      }
      this.persistSam3Roi(roi)
    },

    /**
     * Validate and save the SAM3 workspace to the back end.
     *
     * Parameters:
     *   roi: workspace object
     */
    persistSam3Roi(roi) {
      const payload = this.buildSam3RoiApiPayload(roi)
      this.sbfsem.segmentation.setSam3Roi(payload)
        .then((response) => {
          this.segment.sam3Roi = {
            shapeType: payload.shape_type,
            x: payload.x,
            y: payload.y,
            width: payload.width,
            height: payload.height,
            points: payload.points || null
          }
          this.applySegmentMeta(response.data)
          this.segment.sam3RoiPick = false
          this.resetSam3RoiPolygonDraft()
          this.$message.success(this.$t('sbfsem.messages.sam3RoiSaved'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * SAM3 workspace: submit the ROI and save it to the back end.
     *
     * Parameters:
     *   event: mouse event
     */
    handleSam3RoiMouseUp(event) {
      const drag = this.segment.sam3RoiDrag
      this.segment.sam3RoiDrag = null
      if (!drag) {
        return
      }
      const point = this.getImagePoint(event)
      const endX = point ? point.x : drag.currentX
      const endY = point ? point.y : drag.currentY
      const box = this.normalizeSam3ExemplarBox(
        drag.startX,
        drag.startY,
        endX,
        endY
      )
      if (!box || box.width < 64 || box.height < 64) {
        this.$message.warning(this.$t('sbfsem.messages.sam3RoiTooSmallDrag'))
        return
      }
      const shapeType = this.segment.sam3RoiTool === 'ellipse' ? 'ellipse' : 'rectangle'
      const roi = {
        shapeType,
        x: Math.round(box.x),
        y: Math.round(box.y),
        width: Math.round(box.width),
        height: Math.round(box.height)
      }
      this.persistSam3Roi(roi)
    },

    /**
     * Clear the SAM3 workspace ROI.
     *
     * Parameters:
     *   None
     */
    clearSam3Roi() {
      this.sbfsem.segmentation.setSam3Roi(null)
        .then((response) => {
          this.segment.sam3Roi = null
          this.applySegmentMeta(response.data)
          this.$message.info(this.$t('sbfsem.messages.sam3RoiCleared'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Normalize drag coordinates to { x, y, width, height }.
     *
     * Parameters:
     *   x1, y1, x2, y2: diagonal corner points (full-image pixels)
     */
    normalizeSam3ExemplarBox(x1, y1, x2, y2) {
      const left = Math.min(x1, x2)
      const top = Math.min(y1, y2)
      const right = Math.max(x1, x2)
      const bottom = Math.max(y1, y2)
      return {
        x: left,
        y: top,
        width: Math.max(1, right - left),
        height: Math.max(1, bottom - top)
      }
    },

    /**
     * Click an annotated region in the main image to pick it as a SAM3 exemplar.
     *
     * Parameters:
     *   event: mouse event
     */
    handleSam3ExemplarPick(event) {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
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
      this.ensureSegmentMaskLoadedForPick()
        .then(() => {
          const painter = this.segmentPainterRef()
          if (!painter) {
            return null
          }
          const x = Math.floor(maskX)
          const y = Math.floor(maskY)
          if (x < 0 || y < 0 || x >= this.segment.maskWidth || y >= this.segment.maskHeight) {
            return null
          }
          const anchorIndex = y * this.segment.maskWidth + x
          const regionInfo = painter.getRegionPolygonImageCoords(
            anchorIndex,
            imageSize.width,
            imageSize.height
          )
          if (!regionInfo || !regionInfo.polygon || regionInfo.polygon.length < 3) {
            this.$message.info(this.$t('sbfsem.messages.noAnnotationAtClickPolygon'))
            return null
          }
          if (regionInfo.labelId !== this.segment.activeLabelId) {
            this.$message.warning(this.$t('sbfsem.messages.selectActiveLabelRegion', { labelName: this.getSegmentLabelName(this.segment.activeLabelId) }))
            return null
          }
          if (!this.isSam3ExemplarPolygonInsideRoi(regionInfo.polygon)) {
            this.$message.warning(this.$t('sbfsem.messages.exemplarMustInRoi'))
            return null
          }
          const maxCount = this.segment.sam3.maxExemplarCount || 5
          const existingIndex = this.segment.sam3Exemplars.findIndex(
            (item) => item.regionKey === regionInfo.regionKey && item.sliceIndex === this.sliceIndex
          )
          if (existingIndex >= 0) {
            this.segment.sam3Exemplars = this.segment.sam3Exemplars.filter(
              (_, index) => index !== existingIndex
            )
            return 'removed'
          }
          if (this.segment.sam3Exemplars.length >= maxCount) {
            this.$message.warning(this.$t('sbfsem.messages.exemplarMaxCount', { maxCount }))
            return null
          }
          this.segment.sam3Exemplars = this.segment.sam3Exemplars.concat([{
            regionKey: regionInfo.regionKey,
            labelId: regionInfo.labelId,
            anchorIndex: regionInfo.anchorIndex,
            polygon: regionInfo.polygon,
            labelName: this.getSegmentLabelName(regionInfo.labelId),
            sliceIndex: this.sliceIndex
          }])
          return 'added'
        })
        .then((result) => {
          if (result === 'added') {
            this.$message.success(this.$t('sbfsem.messages.exemplarAdded', { current: this.segment.sam3Exemplars.length, max: this.segment.sam3.maxExemplarCount || 5 }))
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Remove a single SAM3 exemplar.
     *
     * Parameters:
     *   index: exemplar index
     */
    removeSam3Exemplar(index) {
      this.segment.sam3Exemplars = this.segment.sam3Exemplars.filter(
        (_, itemIndex) => itemIndex !== index
      )
    },

    /**
     * Clear the SAM3 exemplars.
     *
     * Parameters:
     *   None
     */
    clearSam3Exemplars() {
      this.segment.sam3Exemplars = []
    },

    /**
     * Get the annotation type ID for SAM3 expansion (taken from the exemplars, to avoid mismatch with the selected type).
     *
     * Parameters:
     *   None
     */
    getSam3TargetLabelId() {
      const exemplars = this.segment.sam3Exemplars || []
      if (!exemplars.length) {
        return this.segment.activeLabelId || null
      }
      const labelIds = [...new Set(exemplars.map((item) => item.labelId).filter(Boolean))]
      if (labelIds.length !== 1) {
        return null
      }
      return labelIds[0]
    },

    /**
     * Build the exemplar_shapes required by the SAM3 API.
     *
     * Parameters:
     *   None
     */
    buildSam3ExemplarShapes() {
      return this.segment.sam3Exemplars.map((item) => ({
        shape_type: 'polygon',
        points: item.polygon
      }))
    },

    /**
     * Build the request body of the SAM3 expansion API.
     *
     * Parameters:
     *   sliceIndex: slice index
     */
    buildSam3ApiPayload(sliceIndex) {
      const labelId = this.getSam3TargetLabelId()
      const payload = {
        exemplar_shapes: this.buildSam3ExemplarShapes(),
        aligned: this.getPreviewAlignedState(),
        merge: 'replace',
        label_id: labelId,
        conf_threshold: this.segment.sam3Conf
      }
      if (this.segment.sam3Roi) {
        payload.roi = this.buildSam3RoiApiPayload(this.segment.sam3Roi)
      }
      return payload
    },

    /**
     * Build the slice index list for SAM3 batch expansion.
     *
     * Parameters:
     *   None
     */
    buildSam3BatchSliceIndices() {
      if (this.segment.sam3Scope === 'current') {
        return [this.sliceIndex]
      }
      const start = Math.min(this.segment.sam3RangeStart, this.segment.sam3RangeEnd)
      const end = Math.max(this.segment.sam3RangeStart, this.segment.sam3RangeEnd)
      const indices = []
      for (let index = start; index <= end; index += 1) {
        indices.push(index)
      }
      return indices
    },

    /**
     * Run SAM3 exemplar-based expansion (current slice or batch).
     *
     * Parameters:
     *   None
     */
    runSam3ExemplarSegmentation() {
      if (!this.ensureSegmentLabelReady()) {
        return
      }
      if (!this.segment.sam3Exemplars.length) {
        this.$message.warning(this.$t('sbfsem.messages.selectExemplarFirst'))
        return
      }
      const targetLabelId = this.getSam3TargetLabelId()
      if (!targetLabelId) {
        this.$message.warning(this.$t('sbfsem.messages.exemplarsSameLabelRequired'))
        return
      }
      const targetLabelName = this.getSegmentLabelName(targetLabelId)
      if (this.segment.sam3Roi) {
        const hasOutside = this.segment.sam3Exemplars.some(
          (item) => !this.isSam3ExemplarPolygonInsideRoi(item.polygon)
        )
        if (hasOutside) {
          this.$message.warning(this.$t('sbfsem.messages.exemplarsAllInRoiRequired'))
          return
        }
      }
      if (this.segment.sam3Loading || this.segment.sam3BatchRunning) {
        return
      }
      const sliceIndices = this.buildSam3BatchSliceIndices()
      if (sliceIndices.length > 1) {
        this.runSam3Batch(sliceIndices)
        return
      }
      this.segment.sam3Loading = true
      this.segment.showOverlay = true
      // A single slice also uses the progress object; processingIndex = 0 triggers a non-zero percentage
      this.segment.sam3BatchProgress = {
        current: 0,
        total: 1,
        activeSlice: this.sliceIndex,
        processingIndex: 0
      }
      this.captureMaskUndoSnapshot()
        .then(() => this.sbfsem.segmentation.runSam3Exemplar(
          this.sliceIndex,
          this.buildSam3ApiPayload(this.sliceIndex)
        ))
        .then((response) => {
          const data = response.data || {}
          const count = data.sam3ShapeCount || 0
          this.applySegmentMeta(data)
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          this.refreshPreview()
          if (count > 0) {
            let hint = this.$t('sbfsem.messages.sam3DetectedTargets', { count, labelName: targetLabelName })
            if (data.sam3DedupRemoved) {
              hint += this.$t('sbfsem.messages.sam3DetectedTargetsDedup', { n: data.sam3DedupRemoved })
            }
            this.$message.success(hint)
          } else {
            this.$message.warning(this.$t('sbfsem.messages.sam3NoSimilarTargets'))
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.sam3Loading = false
          this.segment.sam3BatchProgress = {
            current: 0,
            total: 0,
            activeSlice: null,
            processingIndex: -1
          }
        })
    },

    /**
     * SAM3 exemplar batch expansion.
     *
     * Parameters:
     *   sliceIndices: list of slice indices
     */
    runSam3Batch(sliceIndices) {
      const targetLabelName = this.getSegmentLabelName(this.getSam3TargetLabelId())
      this.segment.sam3BatchRunning = true
      this.segment.sam3BatchProgress = {
        current: 0,
        total: sliceIndices.length,
        activeSlice: sliceIndices[0] ?? null,
        processingIndex: sliceIndices.length ? 0 : -1
      }
      let chain = Promise.resolve()
      let successCount = 0
      let lastShapeCount = 0
      sliceIndices.forEach((sliceIndex, orderIndex) => {
        chain = chain.then(() => {
          this.segment.sam3BatchProgress.activeSlice = sliceIndex
          this.segment.sam3BatchProgress.processingIndex = orderIndex
          return this.captureMaskUndoSnapshot()
            .then(() => this.sbfsem.segmentation.runSam3Exemplar(
              sliceIndex,
              this.buildSam3ApiPayload(sliceIndex)
            ))
            .then((response) => {
              successCount += 1
              lastShapeCount = response.data.sam3ShapeCount || 0
              this.segment.sam3BatchProgress.current = successCount
              this.segment.sam3BatchProgress.activeSlice = null
              this.applySegmentMeta(response.data)
              if (sliceIndex === this.sliceIndex) {
                this.loadMaskStats()
                this.loadSegmentMaskForCurrentSlice()
                this.refreshPreview()
              }
            })
            .catch((error) => {
              this.segment.sam3BatchProgress.activeSlice = null
              return Promise.reject(error)
            })
        })
      })
      chain
        .then(() => {
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          this.refreshPreview()
          this.$message.success(
            this.$t('sbfsem.messages.sam3BatchDone', {
              layerCount: sliceIndices.length,
              labelName: targetLabelName,
              lastShapeCount
            })
          )
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.sam3BatchRunning = false
          this.segment.sam3BatchProgress = {
            current: 0,
            total: 0,
            activeSlice: null,
            processingIndex: -1
          }
        })
    },
  }
}

