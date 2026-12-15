export default {
  watch: {
    'reconstruction3d.labelIds': {
      handler() {
        this.reconstruction3d.componentAnalysis = null
        this.reconstruction3d.componentAnalysisLoadedAt = 0
        this.reconstruction3d.layerStack = null
        this.reconstruction3d.layerStackLoadedAt = 0
        if (!this.isReconstructionTabActive) {
          return
        }
        this.$nextTick(() => {
          this.loadLayerStackInfo(true)
            .then(() => {
              this.refreshMainMeshViewer()
              this.ensureStackVisibleCount()
            })
            .catch(() => {})
        })
      },
      deep: true
    },
    'reconstruction3d.labelDisplayStyles': {
      handler() {
        if (!this.isReconstructionTabActive) {
          return
        }
        this.refreshMainMeshViewer()
        const viewer = this.meshViewerRef()
        if (viewer && typeof viewer.reloadStackTextures === 'function') {
          viewer.reloadStackTextures()
        }
      },
      deep: true
    }
  }
}
