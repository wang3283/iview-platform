import Konva from 'konva'

export default {
  methods: {
    /**
     * Polygon closing snap threshold (image pixels).
     */
    samPolygonCloseThreshold () {
      const scale = this.currentScale() || 1
      return Math.max(6, 12 / scale)
    },
    /**
     * Append a polygon vertex; close the loop when near the start point.
     *
     * Parameters:
     *   imgPt: [x, y] image coordinates
     */
    appendSamPolygonVertex (imgPt) {
      if (!imgPt || imgPt.length < 2) return
      const x = Number(imgPt[0])
      const y = Number(imgPt[1])
      if (!Number.isFinite(x) || !Number.isFinite(y)) return
      if (this.samPolygonPoints.length >= 3) {
        const first = this.samPolygonPoints[0]
        const thresh = this.samPolygonCloseThreshold()
        if (Math.hypot(x - first[0], y - first[1]) <= thresh) {
          this.finishSamPolygon()
          return
        }
      }
      // Avoid duplicate vertices from clicks too close together
      if (this.samPolygonPoints.length) {
        const last = this.samPolygonPoints[this.samPolygonPoints.length - 1]
        if (Math.hypot(x - last[0], y - last[1]) < 2) return
      }
      this.samPolygonPoints.push([x, y])
      this.refreshSamPolygonPreview()
      this.$emit('interaction-polygon', {
        phase: 'vertex',
        polygon: this.samPolygonPoints.map((p) => [p[0], p[1]]),
        vertexCount: this.samPolygonPoints.length
      })
    },
    /**
     * Rasterize the closed polygon into the same mask PNG payload as brush strokes.
     */
    buildSamPolygonPayload () {
      const polygon = this.samPolygonPoints
      if (!polygon || polygon.length < 3) {
        return {
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0,
          polygon: []
        }
      }
      const imgW = Math.max(1, Math.round(this.imageSize.w || 1))
      const imgH = Math.max(1, Math.round(this.imageSize.h || 1))
      let minX = imgW
      let minY = imgH
      let maxX = -1
      let maxY = -1
      const clipped = polygon.map(([px, py]) => {
        const x = Math.max(0, Math.min(imgW - 1, px))
        const y = Math.max(0, Math.min(imgH - 1, py))
        minX = Math.min(minX, Math.floor(x))
        minY = Math.min(minY, Math.floor(y))
        maxX = Math.max(maxX, Math.ceil(x))
        maxY = Math.max(maxY, Math.ceil(y))
        return [x, y]
      })
      if (maxX < 0 || maxY < 0) {
        return {
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0,
          polygon: clipped
        }
      }
      const pad = 1
      minX = Math.max(0, minX - pad)
      minY = Math.max(0, minY - pad)
      maxX = Math.min(imgW, maxX + pad)
      maxY = Math.min(imgH, maxY + pad)
      const box = [minX, minY, maxX, maxY]
      const cropW = Math.max(1, maxX - minX)
      const cropH = Math.max(1, maxY - minY)
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        return {
          roughMaskPng: '',
          box,
          placementBox: box,
          pixelCount: 0,
          polygon: clipped
        }
      }
      ctx.beginPath()
      ctx.moveTo(clipped[0][0] - minX, clipped[0][1] - minY)
      for (let i = 1; i < clipped.length; i += 1) {
        ctx.lineTo(clipped[i][0] - minX, clipped[i][1] - minY)
      }
      ctx.closePath()
      ctx.fillStyle = '#ffffff'
      ctx.fill()
      const imageData = ctx.getImageData(0, 0, cropW, cropH)
      let pixelCount = 0
      for (let i = 0; i < imageData.data.length; i += 4) {
        if (imageData.data[i + 3] > 0) pixelCount += 1
      }
      const dataUrl = canvas.toDataURL('image/png')
      const roughMaskPng = dataUrl.split(',')[1] || ''
      return {
        roughMaskPng,
        box,
        placementBox: box,
        pixelCount,
        polygon: clipped
      }
    },
    /**
     * Close the polygon and notify the parent (automatic/manual segmentation).
     */
    finishSamPolygon () {
      if (this.samPolygonPoints.length < 3) {
        this.$message.warning(this.$t('polygonEditor.polygonNeedVertices'))
        return
      }
      const payload = this.buildSamPolygonPayload()
      if (!payload.pixelCount || !payload.roughMaskPng) {
        this.$message.warning(this.$t('polygonEditor.polygonEmpty'))
        return
      }
      this.$emit('interaction-polygon', {
        phase: 'end',
        ...payload
      })
      this.clearSamPolygon(false)
    },
    /**
     * Refresh the polygon selection preview polyline and vertices.
     */
    refreshSamPolygonPreview () {
      if (!this.contentGroup || !this.layer) return
      this.samPolygonPreviewNodes.forEach((n) => n.destroy())
      this.samPolygonPreviewNodes = []
      const pts = this.samPolygonPoints
      if (!pts.length) {
        this.layer.batchDraw()
        return
      }
      const flat = []
      pts.forEach((p) => {
        flat.push(p[0], p[1])
      })
      const line = new Konva.Line({
        points: flat,
        stroke: '#f59e0b',
        strokeWidth: 2 / this.currentScale(),
        lineJoin: 'round',
        lineCap: 'round',
        closed: false,
        listening: false
      })
      this.contentGroup.add(line)
      this.samPolygonPreviewNodes.push(line)
      pts.forEach((p, idx) => {
        const circle = new Konva.Circle({
          x: p[0],
          y: p[1],
          radius: (idx === 0 ? 6 : 4) / this.currentScale(),
          fill: idx === 0 ? '#f59e0b' : '#38bdf8',
          stroke: '#fff',
          strokeWidth: 1 / this.currentScale(),
          listening: false
        })
        this.contentGroup.add(circle)
        this.samPolygonPreviewNodes.push(circle)
      })
      this.layer.batchDraw()
    },
    /**
     * Clear the polygon selection draft.
     *
     * Parameters:
     *   emitEvent: whether to notify the parent
     */
    clearSamPolygon (emitEvent) {
      this.samPolygonPoints = []
      if (this.samPolygonPreviewNodes && this.samPolygonPreviewNodes.length) {
        this.samPolygonPreviewNodes.forEach((n) => n.destroy())
        this.samPolygonPreviewNodes = []
      }
      if (this.layer) this.layer.batchDraw()
      if (emitEvent) {
        this.$emit('interaction-polygon', {
          phase: 'clear',
          polygon: [],
          vertexCount: 0,
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0
        })
      }
    },
    /**
     * Line stroke width (image pixels), reusing the brush size; suited to thin elongated targets such as arrow shafts.
     */
    samLineStrokeWidth () {
      return Math.max(4, Number(this.samBrushSize) || 24)
    },
    /**
     * Append a line endpoint: the first point is the start; the second closes the line and triggers recognition.
     *
     * Parameters:
     *   imgPt: [x, y] image coordinates
     */
    appendSamLinePoint (imgPt) {
      if (!imgPt || imgPt.length < 2) return
      const x = Number(imgPt[0])
      const y = Number(imgPt[1])
      if (!Number.isFinite(x) || !Number.isFinite(y)) return
      if (!this.samLineStart) {
        this.samLineStart = [x, y]
        this.samLineHover = [x, y]
        this.refreshSamLinePreview()
        this.$emit('interaction-line', {
          phase: 'start',
          start: [x, y],
          end: null
        })
        return
      }
      const start = this.samLineStart
      if (Math.hypot(x - start[0], y - start[1]) < 4) {
        this.$message.warning(this.$t('polygonEditor.lineTooShort'))
        return
      }
      this.finishSamLine([x, y])
    },
    /**
     * Rasterize the two-point line into a thick-line mask (same path as brush strokes).
     *
     * Parameters:
     *   endPt: [x, y] end point in image coordinates
     */
    buildSamLinePayload (endPt) {
      const start = this.samLineStart
      if (!start || !endPt || endPt.length < 2) {
        return {
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0,
          start: null,
          end: null
        }
      }
      const imgW = Math.max(1, Math.round(this.imageSize.w || 1))
      const imgH = Math.max(1, Math.round(this.imageSize.h || 1))
      const x1 = Math.max(0, Math.min(imgW - 1, start[0]))
      const y1 = Math.max(0, Math.min(imgH - 1, start[1]))
      const x2 = Math.max(0, Math.min(imgW - 1, endPt[0]))
      const y2 = Math.max(0, Math.min(imgH - 1, endPt[1]))
      const stroke = this.samLineStrokeWidth()
      const pad = Math.ceil(stroke / 2) + 2
      let minX = Math.max(0, Math.floor(Math.min(x1, x2) - pad))
      let minY = Math.max(0, Math.floor(Math.min(y1, y2) - pad))
      let maxX = Math.min(imgW, Math.ceil(Math.max(x1, x2) + pad))
      let maxY = Math.min(imgH, Math.ceil(Math.max(y1, y2) + pad))
      const box = [minX, minY, maxX, maxY]
      const cropW = Math.max(1, maxX - minX)
      const cropH = Math.max(1, maxY - minY)
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      const ctx = canvas.getContext('2d')
      if (!ctx) {
        return {
          roughMaskPng: '',
          box,
          placementBox: box,
          pixelCount: 0,
          start: [x1, y1],
          end: [x2, y2]
        }
      }
      ctx.strokeStyle = '#ffffff'
      ctx.fillStyle = '#ffffff'
      ctx.lineWidth = stroke
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'
      ctx.beginPath()
      ctx.moveTo(x1 - minX, y1 - minY)
      ctx.lineTo(x2 - minX, y2 - minY)
      ctx.stroke()
      const imageData = ctx.getImageData(0, 0, cropW, cropH)
      let pixelCount = 0
      for (let i = 0; i < imageData.data.length; i += 4) {
        if (imageData.data[i + 3] > 0) pixelCount += 1
      }
      const dataUrl = canvas.toDataURL('image/png')
      return {
        roughMaskPng: dataUrl.split(',')[1] || '',
        box,
        placementBox: box,
        pixelCount,
        start: [x1, y1],
        end: [x2, y2]
      }
    },
    /**
     * Finish the line and notify the parent to run recognition.
     *
     * Parameters:
     *   endPt: [x, y]
     */
    finishSamLine (endPt) {
      const payload = this.buildSamLinePayload(endPt)
      if (!payload.pixelCount || !payload.roughMaskPng) {
        this.$message.warning(this.$t('polygonEditor.lineEmpty'))
        return
      }
      this.$emit('interaction-line', {
        phase: 'end',
        ...payload
      })
      this.clearSamLine(false)
    },
    /**
     * Refresh the line preview (start point plus a thick line to the hover point).
     */
    refreshSamLinePreview () {
      if (!this.contentGroup || !this.layer) return
      this.samLinePreviewNodes.forEach((n) => n.destroy())
      this.samLinePreviewNodes = []
      if (!this.samLineStart) {
        this.layer.batchDraw()
        return
      }
      const start = this.samLineStart
      const end = this.samLineHover || start
      const stroke = this.samLineStrokeWidth()
      const line = new Konva.Line({
        points: [start[0], start[1], end[0], end[1]],
        stroke: '#a855f7',
        strokeWidth: stroke,
        lineCap: 'round',
        opacity: 0.55,
        listening: false
      })
      this.contentGroup.add(line)
      this.samLinePreviewNodes.push(line)
      ;[start, end].forEach((p, idx) => {
        const circle = new Konva.Circle({
          x: p[0],
          y: p[1],
          radius: (idx === 0 ? 6 : 5) / this.currentScale(),
          fill: idx === 0 ? '#a855f7' : '#e9d5ff',
          stroke: '#fff',
          strokeWidth: 1 / this.currentScale(),
          listening: false
        })
        this.contentGroup.add(circle)
        this.samLinePreviewNodes.push(circle)
      })
      this.layer.batchDraw()
    },
    /**
     * Clear the line draft.
     *
     * Parameters:
     *   emitEvent: whether to notify the parent
     */
    clearSamLine (emitEvent) {
      this.samLineStart = null
      this.samLineHover = null
      if (this.samLinePreviewNodes && this.samLinePreviewNodes.length) {
        this.samLinePreviewNodes.forEach((n) => n.destroy())
        this.samLinePreviewNodes = []
      }
      if (this.layer) this.layer.batchDraw()
      if (emitEvent) {
        this.$emit('interaction-line', {
          phase: 'clear',
          start: null,
          end: null,
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0
        })
      }
    },
  }
}
