export default {
  methods: {

    /**
     * Cache the current preview before painting, for the brush follow display.
     *
     * Parameters:
     *   none
     */
    beginBrushStrokePreview() {
      if (!this.showPreviewOverlay || this.tool !== 'brush' || !this.context) {
        return
      }
      this.renderPreview()
      try {
        this.previewBaseSnapshot = this.context.getImageData(0, 0, this.maskWidth, this.maskHeight)
      } catch (error) {
        this.previewBaseSnapshot = null
      }
      this.strokePreviewPoints = []
    },
    /**
     * Record the stroke point and redraw the lightweight follow preview.
     *
     * Parameters:
     *   point: canvas coordinates
     */
    appendBrushStrokePreview(point) {
      if (!this.previewBaseSnapshot || this.tool !== 'brush') {
        return
      }
      this.strokePreviewPoints.push({ x: point.x, y: point.y })
      this.redrawBrushStrokePreview()
    },
    /**
     * Overlay the current brush disc on the cached preview.
     *
     * Parameters:
     *   none
     */
    redrawBrushStrokePreview() {
      if (!this.context || !this.previewBaseSnapshot) {
        return
      }
      this.context.putImageData(this.previewBaseSnapshot, 0, 0)
      const color = this.hexToRgb(
        (this.labelColors && this.labelColors[this.labelId]) || '#22c55e'
      )
      const radius = Math.max(1, this.brushSize / 2)
      this.context.save()
      this.context.fillStyle = `rgba(${color.r}, ${color.g}, ${color.b}, 0.58)`
      this.strokePreviewPoints.forEach((strokePoint) => {
        this.context.beginPath()
        this.context.arc(strokePoint.x, strokePoint.y, radius, 0, Math.PI * 2)
        this.context.fill()
      })
      this.context.restore()
    },
    /**
     * End the stroke follow preview.
     *
     * Parameters:
     *   none
     */
    endBrushStrokePreview() {
      this.previewBaseSnapshot = null
      this.strokePreviewPoints = []
    },
    /**
     * Convert mouse event coordinates to canvas coordinates.
     *
     * Parameters:
     *   event: mouse event
     */
    getCanvasPoint(event) {
      const canvas = this.$refs.canvasRef
      const rect = canvas.getBoundingClientRect()
      const x = (event.clientX - rect.left) / rect.width * this.maskWidth
      const y = (event.clientY - rect.top) / rect.height * this.maskHeight
      return { x, y }
    },
    /**
     * Write the label value of a single pixel: painting skips existing annotations; erasing clears only the current type.
     *
     * Parameters:
     *   index: buffer index
     *   paintValue: label ID, 0 means erase
     */
    paintLabelPixel(index, paintValue) {
      if (paintValue === 0) {
        if (this.labelBuffer[index] === this.labelId) {
          this.labelBuffer[index] = 0
        }
        return
      }
      if (this.labelBuffer[index] === 0) {
        this.labelBuffer[index] = paintValue
      }
    },
    /**
     * Draw a circular brush stroke on the label buffer.
     *
     * Parameters:
     *   point: canvas coordinates
     *   paintValue: label ID to write, 0 erases the current type
     */
    paintDisk(point, paintValue) {
      const radius = Math.max(1, this.brushSize / 2)
      const minX = Math.max(0, Math.floor(point.x - radius))
      const maxX = Math.min(this.maskWidth - 1, Math.ceil(point.x + radius))
      const minY = Math.max(0, Math.floor(point.y - radius))
      const maxY = Math.min(this.maskHeight - 1, Math.ceil(point.y + radius))
      const radiusSq = radius * radius
      for (let y = minY; y <= maxY; y += 1) {
        for (let x = minX; x <= maxX; x += 1) {
          const dx = x + 0.5 - point.x
          const dy = y + 0.5 - point.y
          if (dx * dx + dy * dy > radiusSq) {
            continue
          }
          const index = y * this.maskWidth + x
          this.paintLabelPixel(index, paintValue)
        }
      }
    },
    /**
     * Cancel the unfinished contour drawing.
     *
     * Parameters:
     *   none
     */
    cancelContour() {
      this.contourPoints = []
      this.contourSnapshot = null
      this.drawing = false
      this.renderPreview()
    },
    /**
     * Save a snapshot of the label buffer so the contour preview can restore it.
     *
     * Parameters:
     *   none
     */
    captureSnapshot() {
      if (!this.labelBuffer) {
        return
      }
      this.contourSnapshot = new Uint8Array(this.labelBuffer)
    },
    /**
     * Draw the contour preview polyline.
     *
     * Parameters:
     *   none
     */
    redrawContourPreview() {
      if (!this.context || !this.contourSnapshot || this.contourPoints.length === 0) {
        return
      }
      this.labelBuffer.set(this.contourSnapshot)
      this.renderPreview()
      this.context.beginPath()
      this.context.moveTo(this.contourPoints[0].x, this.contourPoints[0].y)
      for (let index = 1; index < this.contourPoints.length; index += 1) {
        const point = this.contourPoints[index]
        this.context.lineTo(point.x, point.y)
      }
      this.context.strokeStyle = 'rgba(255, 255, 255, 0.95)'
      this.context.lineWidth = 2
      this.context.setLineDash([6, 4])
      this.context.stroke()
      this.context.setLineDash([])
    },
    /**
     * Fill the current annotation type with the polygon (only blank pixels inside the contour; existing annotations are kept).
     *
     * Parameters:
     *   none
     */
    finishContour() {
      if (this.contourPoints.length < 3) {
        this.cancelContour()
        return
      }
      if (this.contourSnapshot) {
        this.labelBuffer.set(this.contourSnapshot)
      }
      const tempCanvas = document.createElement('canvas')
      tempCanvas.width = this.maskWidth
      tempCanvas.height = this.maskHeight
      const tempContext = tempCanvas.getContext('2d')
      tempContext.beginPath()
      tempContext.moveTo(this.contourPoints[0].x, this.contourPoints[0].y)
      for (let index = 1; index < this.contourPoints.length; index += 1) {
        const point = this.contourPoints[index]
        tempContext.lineTo(point.x, point.y)
      }
      tempContext.closePath()
      tempContext.fillStyle = '#ffffff'
      tempContext.fill()
      const imageData = tempContext.getImageData(0, 0, this.maskWidth, this.maskHeight)
      for (let index = 0; index < this.labelBuffer.length; index += 1) {
        if (imageData.data[index * 4 + 3] > 0 && this.labelBuffer[index] === 0) {
          this.labelBuffer[index] = this.labelId
        }
      }
      const polygon = this.contourPoints.map((point) => [point.x, point.y])
      this.contourSnapshot = null
      this.contourPoints = []
      this.drawing = false
      this.renderPreview()
      if (polygon.length >= 3) {
        this.$emit('contour-saved', { polygon })
        return
      }
      this.$emit('saved')
    },
    /**
     * Start drawing.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseDown(event) {
      if (!this.interactive) {
        return
      }
      if (!this.active || this.tool === 'none') {
        return
      }
      if (this.passThroughClicks) {
        return
      }
      if (this.tool === 'select') {
        this.handleSelectPick(event)
        event.stopPropagation()
        return
      }
      if (!this.labelId) {
        return
      }
      const isBrush = this.tool === 'brush'
      if (isBrush) {
        this.beginBrushStrokePreview()
      }
      this.drawing = true
      this.$emit('edit-start')
      const point = this.getCanvasPoint(event)
      const paintValue = this.tool === 'eraser' ? 0 : this.labelId
      this.paintDisk(point, paintValue)
      if (isBrush) {
        this.appendBrushStrokePreview(point)
      }
    },
    /**
     * Update the brush while drawing (buffer written immediately; the brush only follows as a lightweight preview).
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseMove(event) {
      if (!this.drawing || !this.active) {
        return
      }
      const point = this.getCanvasPoint(event)
      const paintValue = this.tool === 'eraser' ? 0 : this.labelId
      this.paintDisk(point, paintValue)
      if (this.tool === 'brush') {
        this.appendBrushStrokePreview(point)
      }
    },
    /**
     * Finish drawing: compose the full preview and notify the parent.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseUp(event) {
      if (!this.drawing) {
        return
      }
      this.drawing = false
      if (event) {
        const point = this.getCanvasPoint(event)
        const paintValue = this.tool === 'eraser' ? 0 : this.labelId
        this.paintDisk(point, paintValue)
        if (this.tool === 'brush') {
          this.appendBrushStrokePreview(point)
        }
      }
      this.endBrushStrokePreview()
      this.renderPreview()
      this.$emit('edited')
    }
  }
}
