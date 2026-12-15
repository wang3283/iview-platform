import { isDemoReadonlyUser } from '../../../utils/auth.js'

export default {
  computed: {
    /** Reviewer / read-only demo account */
    demoReadonly () {
      return isDemoReadonlyUser()
    },
    /** Whether stack write operations are available (never for demo accounts) */
    stackWritable () {
      return !this.demoReadonly
    },
maxSliceIndex() {
      if (!this.stackInfo) {
        return 0
      }
      return Math.max(0, this.stackInfo.sliceCount - 1)
    },
currentSliceName() {
      if (!this.stackInfo || !this.stackInfo.slices[this.sliceIndex]) {
        return ''
      }
      return this.stackInfo.slices[this.sliceIndex]
    },
imageSizeText() {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return '-'
      }
      return `${this.stackInfo.firstSlice.width} x ${this.stackInfo.firstSlice.height} px`
    },
bitDepthText() {
      if (!this.stackInfo || !this.stackInfo.firstSlice) {
        return '-'
      }
      return `${this.stackInfo.firstSlice.mode} / ${this.stackInfo.firstSlice.bitsPerSample}`
    },
calibrationText() {
      const meta = this.stackMetadata || (this.stackInfo && this.stackInfo.metadata)
      if (meta && meta.resolvedPixelUm) {
        const xy = `${Number(meta.resolvedPixelUm).toFixed(6)} um/px`
        const zVal = meta.resolvedSliceZUm != null ? Number(meta.resolvedSliceZUm) : null
        const z = zVal != null ? `${zVal.toFixed(4)} um/slice` : '-'
        return { xy, z }
      }
      if (!this.stackInfo || !this.stackInfo.calibration) {
        return {
          xy: '-',
          z: '-'
        }
      }
      return {
        xy: `${this.stackInfo.calibration.xyMicronPerPixel} um/px`,
        z: `${this.stackInfo.calibration.zMicronPerSlice} um/slice`
      }
    },
sliceTableData() {
      if (!this.stackInfo) {
        return []
      }
      return this.stackInfo.slices.map((name, index) => ({
        index: index + 1,
        sliceIndex: index,
        name
      }))
    },
canGoPrevSlice() {
      return Boolean(this.stackInfo && this.stackInfo.sliceCount > 0)
    },
canGoNextSlice() {
      return Boolean(this.stackInfo && this.stackInfo.sliceCount > 0)
    },
sliceIndexDisplay: {
      get() {
        return this.sliceIndex + 1
      },
      set(value) {
        if (!this.stackInfo) {
          return
        }
        const nextIndex = Math.max(0, Math.min(this.maxSliceIndex, Number(value) - 1))
        if (Number.isNaN(nextIndex)) {
          return
        }
        if (typeof this.changeSliceIndex === 'function') {
          this.changeSliceIndex(nextIndex)
          return
        }
        this.sliceIndex = nextIndex
      }
    },
imageStageLoading() {
      return this.loading
    },
orthogonalPositionMax() {
      const roi = this.getOrthogonalRoi()
      if (this.orthogonal.axis === 'xz') {
        return Math.max(0, roi.height - 1)
      }
      return Math.max(0, roi.width - 1)
    },
orthogonalPositionLabel() {
      if (this.orthogonal.axis === 'xz') {
        return this.$t('sbfsem.ws.orthogonalPositionXz')
      }
      return this.$t('sbfsem.ws.orthogonalPositionYz')
    },
orthogonalPositionHint() {
      if (this.orthogonal.axis === 'xz') {
        return this.$t('sbfsem.ws.orthogonalHintXz')
      }
      return this.$t('sbfsem.ws.orthogonalHintYz')
    },
viewerTransformStyle() {
      return {
        transform: `translate(${this.viewerPanX}px, ${this.viewerPanY}px) scale(${this.viewerZoom})`
      }
    },
viewerZoomLabel() {
      return `${Math.round(this.viewerZoom * 100)}%`
    },
  }
}
