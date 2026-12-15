export default {
  methods: {

    /**
     * Initialize the canvas context and label buffer.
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
      if (!this.labelBuffer || this.labelBuffer.length !== this.maskWidth * this.maskHeight) {
        this.resetBuffer()
      }
      this.renderPreview()
    },
    /**
     * Reset the label buffer to all zeros.
     *
     * Parameters:
     *   none
     */
    resetBuffer() {
      const size = Math.max(1, this.maskWidth * this.maskHeight)
      this.labelBuffer = new Uint8Array(size)
    },
    /**
     * Convert a hex color to RGB.
     *
     * Parameters:
     *   hex: color string
     */
    hexToRgb(hex) {
      const value = String(hex || '#22c55e').replace('#', '')
      if (value.length !== 6) {
        return { r: 34, g: 197, b: 94 }
      }
      return {
        r: parseInt(value.slice(0, 2), 16),
        g: parseInt(value.slice(2, 4), 16),
        b: parseInt(value.slice(4, 6), 16)
      }
    },
    /**
     * Get the display style of the given annotation type.
     *
     * Parameters:
     *   labelValue: annotation type ID
     */
    getLabelDisplayMode(labelValue) {
      const modes = this.labelDisplayModes || {}
      const mode = modes[labelValue] || modes[String(labelValue)] || 'contour'
      if (mode === 'fill' || mode === 'both' || mode === 'contour') {
        return mode
      }
      return 'contour'
    },
    /**
     * Merge multiple renderPreview calls within one frame to reduce redraw load on the 2048 canvas.
     */
    scheduleRenderPreview(options = {}) {
      this.pendingRenderOptions = options
      if (this.renderPreviewRafId) {
        return
      }
      this.renderPreviewRafId = window.requestAnimationFrame(() => {
        this.renderPreviewRafId = null
        const pending = this.pendingRenderOptions || {}
        this.pendingRenderOptions = null
        this.renderPreview(pending)
      })
    },
    /**
     * Get a reusable overlay ImageData to avoid reallocating a large array for every slice.
     */
    ensureOverlayImageData() {
      const key = `${this.maskWidth}x${this.maskHeight}`
      if (!this.overlayImageData || this.overlayImageDataKey !== key) {
        this.overlayImageData = this.context.createImageData(this.maskWidth, this.maskHeight)
        this.overlayImageDataKey = key
      }
      return this.overlayImageData
    },
    /**
     * Render a color preview from labelBuffer.
     *
     * Parameters:
     *   options.lite: skip contour recomputation while painting to improve performance
     */
    renderPreview(options = {}) {
      if (!this.context || !this.labelBuffer) {
        return
      }
      this.context.clearRect(0, 0, this.maskWidth, this.maskHeight)
      if (!this.showPreviewOverlay) {
        return
      }
      const lite = Boolean(options.lite)
      this.drawLabelOverlay({ skipContour: lite })
      if (!lite) {
        this.drawPickedOutlines()
      }
      this.drawExemplarOutlines()
    },
  }
}
