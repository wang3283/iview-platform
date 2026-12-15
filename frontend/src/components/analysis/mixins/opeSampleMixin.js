/**
 * opeSampleMixin: split out of ObjectPolygonEditor, behavior unchanged.
 */

export default {
  methods: {
    onBrushSpacingChange () {
      this.updateCursorRadius()
    },
    /** Brush path sampling interval (image pixels, converted to stage coordinates by zoom) */
    sampleMinDist () {
      const scale = this.currentScale()
      return Math.max(0.6, this.brushSampleSpacing / scale)
    },
    /** Contour simplification tolerance: slightly smaller with denser sampling to avoid too many corners */
    sampleSimplifyEpsilon () {
      const scale = this.currentScale()
      return Math.max(0.5, (this.brushSampleSpacing / scale) * 0.28)
    },
    /**
     * Cursor diameter in stage coordinates. createCursor / updateCursorRadius halve it for the Konva radius.
     * sam-brush must equal image-pixel diameter * scale to align visually with the painted disc.
     */
    cursorRadius () {
      if (this.interactionMode === 'sam-brush' || this.interactionMode === 'sam-line') {
        const scale = this.currentScale()
        const diameter = Math.max(4, Number(this.samBrushSize) || 24)
        return Math.max(8, diameter * scale)
      }
      return Math.max(4, this.brushSampleSpacing * 1.1)
    },
  }
}
