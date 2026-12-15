<template>
  <canvas
    v-show="active"
    ref="canvasRef"
    class="sam2-rough-canvas"
    :width="maskWidth"
    :height="maskHeight"
    :style="canvasStyle"
    @mousedown.prevent="handleMouseDown"
    @mousemove.prevent="handleMouseMove"
    @mouseup.prevent="handleMouseUp"
    @mouseleave.prevent="handleMouseUp"
  />
</template>

<script>
export default {
  name: 'Sam2RoughPromptLayer',
  props: {
    active: {
      type: Boolean,
      default: false
    },
    maskWidth: {
      type: Number,
      default: 1
    },
    maskHeight: {
      type: Number,
      default: 1
    },
    canvasStyle: {
      type: Object,
      default() {
        return {}
      }
    },
    tool: {
      type: String,
      default: 'brush'
    },
    brushSize: {
      type: Number,
      default: 24
    },
    // When true, submit after every stroke (instant segmentation); when false, allow repeated strokes and the parent submits before running SAM2
    commitOnStroke: {
      type: Boolean,
      default: true
    }
  },
  emits: ['prompt-ready', 'drawing-change'],
  data() {
    return {
      drawing: false,
      context: null,
      maskBuffer: null,
      dragStart: null,
      dragCurrent: null,
      previewBaseSnapshot: null,
      strokePreviewPoints: []
    }
  },
  watch: {
    active(value) {
      if (value) {
        this.$nextTick(() => {
          this.resetBuffer()
          this.initContext()
        })
      }
    },
    maskWidth() {
      this.resetBuffer()
      this.$nextTick(() => {
        this.initContext()
      })
    },
    maskHeight() {
      this.resetBuffer()
      this.$nextTick(() => {
        this.initContext()
      })
    },
    tool() {
      this.cancelDrawing()
      this.resetBuffer()
      this.renderPreview()
    }
  },
  mounted() {
    if (this.active) {
      this.resetBuffer()
      this.initContext()
    }
  },
  methods: {
    /**
     * Initialize the canvas context.
     *
     * Parameters:
     *   none
     */
    initContext() {
      const canvas = this.$refs.canvasRef
      if (!canvas) {
        return
      }
      this.context = canvas.getContext('2d')
      this.renderPreview()
    },
    /**
     * Reset the rough-range buffer.
     *
     * Parameters:
     *   none
     */
    resetBuffer() {
      const size = Math.max(1, this.maskWidth * this.maskHeight)
      this.maskBuffer = new Uint8Array(size)
      this.dragStart = null
      this.dragCurrent = null
      this.drawing = false
    },
    /**
     * Clear the current rough-range prompt.
     *
     * Parameters:
     *   none
     */
    clearPrompt() {
      this.cancelDrawing()
      this.resetBuffer()
      this.renderPreview()
      this.$emit('drawing-change', false)
    },
    /**
     * Cancel the drawing in progress.
     *
     * Parameters:
     *   none
     */
    cancelDrawing() {
      this.drawing = false
      this.dragStart = null
      this.dragCurrent = null
      this.endBrushStrokePreview()
    },
    /**
     * Convert a mouse event to a mask coordinate point.
     *
     * Parameters:
     *   event: mouse event
     */
    getCanvasPoint(event) {
      const canvas = this.$refs.canvasRef
      if (!canvas) {
        return null
      }
      const rect = canvas.getBoundingClientRect()
      const x = (event.clientX - rect.left) / rect.width * this.maskWidth
      const y = (event.clientY - rect.top) / rect.height * this.maskHeight
      return {
        x: Math.max(0, Math.min(this.maskWidth - 1, x)),
        y: Math.max(0, Math.min(this.maskHeight - 1, y))
      }
    },
    /**
     * Draw a disc brush stroke on the buffer.
     *
     * Parameters:
     *   point: coordinate point
     */
    paintDisk(point) {
      const radius = Math.max(1, this.brushSize / 2)
      const minX = Math.max(0, Math.floor(point.x - radius))
      const maxX = Math.min(this.maskWidth - 1, Math.ceil(point.x + radius))
      const minY = Math.max(0, Math.floor(point.y - radius))
      const maxY = Math.min(this.maskHeight - 1, Math.ceil(point.y + radius))
      const radiusSq = radius * radius
      for (let y = minY; y <= maxY; y += 1) {
        for (let x = minX; x <= maxX; x += 1) {
          const dx = x - point.x
          const dy = y - point.y
          if (dx * dx + dy * dy <= radiusSq) {
            this.maskBuffer[y * this.maskWidth + x] = 1
          }
        }
      }
    },
    /**
     * Write a rectangular region into the buffer.
     *
     * Parameters:
     *   start: start point
     *   end: end point
     */
    fillRectangle(start, end) {
      const x1 = Math.max(0, Math.min(this.maskWidth - 1, Math.floor(Math.min(start.x, end.x))))
      const x2 = Math.max(0, Math.min(this.maskWidth - 1, Math.ceil(Math.max(start.x, end.x))))
      const y1 = Math.max(0, Math.min(this.maskHeight - 1, Math.floor(Math.min(start.y, end.y))))
      const y2 = Math.max(0, Math.min(this.maskHeight - 1, Math.ceil(Math.max(start.y, end.y))))
      for (let y = y1; y <= y2; y += 1) {
        for (let x = x1; x <= x2; x += 1) {
          this.maskBuffer[y * this.maskWidth + x] = 1
        }
      }
    },
    /**
     * Write an elliptical region into the buffer (circle selection).
     *
     * Parameters:
     *   start: start point
     *   end: end point
     */
    fillEllipse(start, end) {
      const cx = (start.x + end.x) / 2
      const cy = (start.y + end.y) / 2
      const rx = Math.max(1, Math.abs(end.x - start.x) / 2)
      const ry = Math.max(1, Math.abs(end.y - start.y) / 2)
      const minX = Math.max(0, Math.floor(cx - rx))
      const maxX = Math.min(this.maskWidth - 1, Math.ceil(cx + rx))
      const minY = Math.max(0, Math.floor(cy - ry))
      const maxY = Math.min(this.maskHeight - 1, Math.ceil(cy + ry))
      for (let y = minY; y <= maxY; y += 1) {
        for (let x = minX; x <= maxX; x += 1) {
          const dx = (x - cx) / rx
          const dy = (y - cy) / ry
          if (dx * dx + dy * dy <= 1) {
            this.maskBuffer[y * this.maskWidth + x] = 1
          }
        }
      }
    },
    /**
     * Cache the current preview before painting; while dragging, only overlay the brush disc.
     *
     * Parameters:
     *   none
     */
    beginBrushStrokePreview() {
      if (this.tool !== 'brush' || !this.context) {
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
     *   point: coordinate point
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
      const radius = Math.max(1, this.brushSize / 2)
      this.context.save()
      this.context.fillStyle = 'rgba(56, 189, 248, 0.72)'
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
     * Render the rough-range preview.
     *
     * Parameters:
     *   options.lite: skip the full buffer redraw while dragging a rectangle/circle
     */
    renderPreview(options = {}) {
      if (!this.context) {
        return
      }
      this.context.clearRect(0, 0, this.maskWidth, this.maskHeight)
      if (!this.maskBuffer) {
        return
      }
      const lite = Boolean(options && options.lite)
      const shouldPaintBuffer = !lite || this.countForegroundPixels() > 0
      if (shouldPaintBuffer) {
        const imageData = this.context.createImageData(this.maskWidth, this.maskHeight)
        for (let index = 0; index < this.maskBuffer.length; index += 1) {
          if (!this.maskBuffer[index]) {
            continue
          }
          const offset = index * 4
          imageData.data[offset] = 56
          imageData.data[offset + 1] = 189
          imageData.data[offset + 2] = 248
          imageData.data[offset + 3] = 170
        }
        this.context.putImageData(imageData, 0, 0)
      }

      if (this.drawing && this.dragStart && this.dragCurrent && this.tool !== 'brush') {
        const x1 = Math.min(this.dragStart.x, this.dragCurrent.x)
        const y1 = Math.min(this.dragStart.y, this.dragCurrent.y)
        const x2 = Math.max(this.dragStart.x, this.dragCurrent.x)
        const y2 = Math.max(this.dragStart.y, this.dragCurrent.y)
        this.context.save()
        this.context.strokeStyle = 'rgba(56, 189, 248, 0.95)'
        this.context.lineWidth = 2
        if (this.tool === 'rectangle') {
          this.context.strokeRect(x1 + 0.5, y1 + 0.5, x2 - x1, y2 - y1)
        } else if (this.tool === 'circle') {
          const cx = (x1 + x2) / 2
          const cy = (y1 + y2) / 2
          const rx = Math.max(1, (x2 - x1) / 2)
          const ry = Math.max(1, (y2 - y1) / 2)
          this.context.beginPath()
          this.context.ellipse(cx, cy, rx, ry, 0, 0, Math.PI * 2)
          this.context.stroke()
        }
        this.context.restore()
      }
    },
    /**
     * Count foreground pixels in the buffer.
     *
     * Parameters:
     *   none
     */
    countForegroundPixels() {
      if (!this.maskBuffer) {
        return 0
      }
      let count = 0
      for (let index = 0; index < this.maskBuffer.length; index += 1) {
        if (this.maskBuffer[index]) {
          count += 1
        }
      }
      return count
    },
    /**
     * Compute the bounding box of the rough range.
     *
     * Parameters:
     *   none
     */
    computeBoundingBox() {
      let minX = this.maskWidth
      let minY = this.maskHeight
      let maxX = -1
      let maxY = -1
      for (let y = 0; y < this.maskHeight; y += 1) {
        for (let x = 0; x < this.maskWidth; x += 1) {
          if (!this.maskBuffer[y * this.maskWidth + x]) {
            continue
          }
          minX = Math.min(minX, x)
          minY = Math.min(minY, y)
          maxX = Math.max(maxX, x)
          maxY = Math.max(maxY, y)
        }
      }
      if (maxX < 0 || maxY < 0) {
        return null
      }
      return [minX, minY, maxX + 1, maxY + 1]
    },
    /**
     * Export the cropped rough-range mask as PNG Base64 (bounding box only, to reduce upload size).
     *
     * Parameters:
     *   box: mask coordinates [x1, y1, x2, y2]
     */
    exportCroppedMaskPngBase64(box) {
      if (!box || box.length < 4 || !this.maskBuffer) {
        return ''
      }
      const x1 = Math.max(0, Math.floor(box[0]))
      const y1 = Math.max(0, Math.floor(box[1]))
      const x2 = Math.min(this.maskWidth, Math.ceil(box[2]))
      const y2 = Math.min(this.maskHeight, Math.ceil(box[3]))
      const cropW = Math.max(1, x2 - x1)
      const cropH = Math.max(1, y2 - y1)
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      const context = canvas.getContext('2d')
      const imageData = context.createImageData(cropW, cropH)
      for (let y = 0; y < cropH; y += 1) {
        for (let x = 0; x < cropW; x += 1) {
          const srcIndex = (y + y1) * this.maskWidth + (x + x1)
          const value = this.maskBuffer[srcIndex] ? 255 : 0
          const offset = (y * cropW + x) * 4
          imageData.data[offset] = value
          imageData.data[offset + 1] = value
          imageData.data[offset + 2] = value
          imageData.data[offset + 3] = 255
        }
      }
      context.putImageData(imageData, 0, 0)
      const dataUrl = canvas.toDataURL('image/png')
      return dataUrl.split(',')[1] || ''
    },
    /**
     * Export the full rough-range mask as PNG Base64 (whole image, legacy-compatible).
     *
     * Parameters:
     *   none
     */
    exportMaskPngBase64() {
      const box = this.computeBoundingBox()
      if (box) {
        return this.exportCroppedMaskPngBase64(box)
      }
      const canvas = document.createElement('canvas')
      canvas.width = this.maskWidth
      canvas.height = this.maskHeight
      const context = canvas.getContext('2d')
      const imageData = context.createImageData(this.maskWidth, this.maskHeight)
      for (let index = 0; index < this.maskBuffer.length; index += 1) {
        const value = this.maskBuffer[index] ? 255 : 0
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
     * Whether any foreground pixels exist (used to decide if SAM2 can run).
     *
     * Parameters:
     *   none
     */
    hasForegroundPixels() {
      return this.countForegroundPixels() > 0
    },
    /**
     * Build the rough-range prompt payload (does not emit the submit event).
     *
     * Parameters:
     *   none
     */
    buildPromptPayload() {
      if (!this.countForegroundPixels()) {
        return null
      }
      const box = this.computeBoundingBox()
      const payload = {
        promptType: 'mask',
        box,
        roughMaskPng: this.exportMaskPngBase64()
      }
      if (this.commitOnStroke && this.tool === 'rectangle' && box) {
        payload.promptType = 'box'
        payload.roughMaskPng = null
      }
      return payload
    },
    /**
     * Finish drawing and notify the parent.
     *
     * Parameters:
     *   none
     */
    finishPrompt() {
      const payload = this.buildPromptPayload()
      if (!payload) {
        return
      }
      this.$emit('prompt-ready', payload)
      this.$emit('drawing-change', false)
    },
    /**
     * Ensure the paint buffer is initialized.
     *
     * Parameters:
     *   reset: whether to clear and rebuild
     */
    ensureMaskBuffer(reset = false) {
      const size = Math.max(1, this.maskWidth * this.maskHeight)
      if (reset || !this.maskBuffer || this.maskBuffer.length !== size) {
        this.maskBuffer = new Uint8Array(size)
      }
    },
    /**
     * Start drawing the rough range.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseDown(event) {
      if (!this.active) {
        return
      }
      const point = this.getCanvasPoint(event)
      if (!point) {
        return
      }
      this.drawing = true
      this.$emit('drawing-change', true)
      if (this.tool === 'brush') {
        this.ensureMaskBuffer(this.commitOnStroke)
        this.beginBrushStrokePreview()
        this.paintDisk(point)
        this.appendBrushStrokePreview(point)
        return
      }
      this.dragStart = point
      this.dragCurrent = point
      this.renderPreview()
    },
    /**
     * Update the drawing in progress.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseMove(event) {
      if (!this.drawing || !this.active) {
        return
      }
      const point = this.getCanvasPoint(event)
      if (!point) {
        return
      }
      if (this.tool === 'brush') {
        this.paintDisk(point)
        this.appendBrushStrokePreview(point)
        return
      }
      this.dragCurrent = point
      this.renderPreview({ lite: true })
    },
    /**
     * Finish drawing and submit the prompt.
     *
     * Parameters:
     *   event: mouse event
     */
    handleMouseUp(event) {
      if (!this.drawing) {
        return
      }
      if (event) {
        this.handleMouseMove(event)
      }
      if (this.tool === 'brush') {
        this.drawing = false
        this.endBrushStrokePreview()
        this.renderPreview()
        if (this.commitOnStroke) {
          this.finishPrompt()
        } else {
          this.$emit('drawing-change', this.hasForegroundPixels())
        }
        return
      }
      if (!this.dragStart || !this.dragCurrent) {
        this.cancelDrawing()
        return
      }
      const start = this.dragStart
      const end = this.dragCurrent
      if (this.commitOnStroke) {
        this.ensureMaskBuffer(true)
      } else {
        this.ensureMaskBuffer(false)
      }
      if (this.tool === 'rectangle') {
        this.fillRectangle(start, end)
      } else if (this.tool === 'circle') {
        this.fillEllipse(start, end)
      }
      this.drawing = false
      this.dragStart = null
      this.dragCurrent = null
      this.renderPreview()
      if (this.commitOnStroke) {
        this.finishPrompt()
      } else {
        this.$emit('drawing-change', this.hasForegroundPixels())
      }
    }
  }
}
</script>

<style scoped>
.sam2-rough-canvas {
  position: absolute;
  cursor: crosshair;
  opacity: 0.72;
  pointer-events: auto;
}
</style>
