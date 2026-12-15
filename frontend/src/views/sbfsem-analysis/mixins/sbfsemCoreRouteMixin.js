
export default {
  methods: {
shouldUseSegmentOverlay() {
      // The main view contour is rendered on the SegmentPainter canvas; the side-panel comparison image still uses the server-side mask-preview.
      return false
    },
applyRouteControlTab() {
      const tab = String(this.$route.query.tab || '').trim()
      const allowed = ['browse', 'alignment', 'segment', 'reconstruction', 'files']
      if (allowed.includes(tab)) {
        this.activeControlTab = tab
      }
      if (String(this.$route.query.reconRoiDraw || '') === '1') {
        this.applyReconstructionRoiDrawRouteHint()
      } else {
        this.applyReconstructionRoiShapeRouteHint()
      }
      this.applyRouteSliceQuery()
    },
applyRouteSliceQuery() {
      // ?slice= is the slice number shown in the UI (1-based); ignored until stack info is loaded (applied after loadStack completes)
      if (!this.stackInfo) {
        return
      }
      const raw = this.$route && this.$route.query && this.$route.query.slice
      if (raw == null || raw === '') {
        return
      }
      const layerNo = parseInt(String(raw), 10)
      if (Number.isNaN(layerNo) || layerNo < 1) {
        return
      }
      const safeIndex = Math.min(layerNo - 1, this.maxSliceIndex)
      if (this.sliceIndex !== safeIndex) {
        if (typeof this.changeSliceIndex === 'function') {
          this.changeSliceIndex(safeIndex)
        } else {
          this.sliceIndex = safeIndex
        }
      }
    },
applyReconstructionRoiDrawRouteHint() {
      if (!this.stackInfo) {
        return
      }
      const draft = this.normalizeReconstructionRoiDraft(
        this.reconstruction3d.reconstructionRoiDraft || this.createDefaultReconstructionRoiDraft()
      )
      this.reconstruction3d.reconstructionRoiDraft = draft
      const routeShape = String(this.$route.query.reconRoiShape || '').toLowerCase()
      this.reconstructionRoiTool = ['rectangle', 'ellipse', 'polygon'].includes(routeShape)
        ? routeShape
        : (draft.shapeType || 'rectangle')
      this.roi.x = draft.x
      this.roi.y = draft.y
      this.roi.width = draft.width
      this.roi.height = draft.height
      this.roi.showOverlay = true
      this.reconstructionRoiDrawMode = true
      this.resetReconstructionRoiPolygonDraft()
      this.activeControlTab = 'browse'
    },
  }
}
