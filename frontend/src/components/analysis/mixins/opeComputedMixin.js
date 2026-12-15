/**
 * opeComputedMixin: split out of ObjectPolygonEditor, behavior unchanged.
 */

export default {
  computed: {
    zoomPercent () {
      return Math.round(this.fitScale * this.viewZoom * 100)
    },
    contentSize () {
      const s = this.fitScale * this.viewZoom
      return {
        w: Math.max(1, Math.ceil(this.imageSize.w * s)),
        h: Math.max(1, Math.ceil(this.imageSize.h * s))
      }
    },
    canScroll () {
      const c = this.contentSize
      return c.w > this.viewportSize.w + 2 || c.h > this.viewportSize.h + 2
    },
    modeHint () {
      if (this.interactionLocked) {
        return this.$t('polygonEditor.hintSamBusy')
      }
      if (this.interactionMode === 'sam-point') {
        return this.$t('polygonEditor.hintSamPoint')
      }
      if (this.interactionMode === 'sam-rect') {
        return this.$t('polygonEditor.hintSamRect')
      }
      if (this.interactionMode === 'sam-brush') {
        return this.samBrushTool === 'erase'
          ? this.$t('polygonEditor.hintSamBrushErase')
          : this.$t('polygonEditor.hintSamBrush')
      }
      if (this.interactionMode === 'sam-polygon') {
        return this.$t('polygonEditor.hintSamPolygon')
      }
      if (this.interactionMode === 'sam-line') {
        return this.$t('polygonEditor.hintSamLine')
      }
      if (this.objectPickMode) {
        return this.$t('polygonEditor.hintPick')
      }
      if (this.mode === 'create') {
        return this.$t('polygonEditor.hintCreate')
      }
      if (this.isObjectRejected()) {
        return this.$t('polygonEditor.hintRejected')
      }
      return this.$t('polygonEditor.hintEdit')
    }
  }
}
