export default {
  methods: {
    /**
     * Notify the main view to refresh the 3D preview mesh.
     *
     * Parameters:
     *   None
     */
    refreshMainMeshViewer() {
      this.$nextTick(() => {
        const viewer = this.meshViewerRef()
        if (viewer && typeof viewer.scheduleReloadMesh === 'function') {
          viewer.scheduleReloadMesh()
        } else if (viewer && typeof viewer.reloadMeshNow === 'function') {
          viewer.reloadMeshNow()
        }
        if (
          viewer &&
          this.reconstruction3d.previewMode !== 'mesh' &&
          typeof viewer.scheduleReloadStack === 'function'
        ) {
          viewer.scheduleReloadStack()
        }
        if (viewer && typeof viewer.applyMeshEmphasis === 'function') {
          viewer.applyMeshEmphasis()
        }
        if (viewer && typeof viewer.applyComponentHighlights === 'function') {
          viewer.applyComponentHighlights()
        }
      })
    },
    /**
     * Ensure at least one layer is shown in stack/all mode so visibleCount does not stay at 0.
     *
     * Parameters:
     *   None
     */
    ensureStackVisibleCount() {
      if (this.reconstructionStackSliceCount <= 0) {
        return
      }
      const mode = this.reconstruction3d.previewMode
      if (mode !== 'all' && mode !== 'stack') {
        return
      }
      const visible = Number(this.reconstruction3d.stackAnimation.visibleCount) || 0
      if (visible <= 0) {
        this.reconstruction3d.stackAnimation.visibleCount = this.reconstructionStackSliceCount
      }
    },
    /**
     * Autoplay the stack animation only in stack preview mode.
     *
     * Parameters:
     *   None
     */
    maybeAutoPlayStackPreview() {
      if (this.reconstruction3d.previewMode !== 'stack') {
        return
      }
      this.$nextTick(() => {
        this.playStackAnimation()
      })
    },
    /**
     * Reset the 3D camera view of the main view.
     *
     * Parameters:
     *   None
     */
    resetMeshViewerCamera() {
      const viewer = this.meshViewerRef()
      if (viewer && typeof viewer.resetCamera === 'function') {
        viewer.resetCamera()
      }
    },
    /**
     * Initialize the 3D preview style of each label.
     *
     * Parameters:
     *   None
     */
    initReconstructionLabelStyles() {
      const previous = this.reconstruction3d.labelDisplayStyles || {}
      const styles = {}
      this.segment.labels.forEach((label) => {
        const existing = previous[label.id]
        if (!existing || existing === 'contour') {
          styles[label.id] = 'both'
        } else {
          styles[label.id] = existing
        }
      })
      this.reconstruction3d.labelDisplayStyles = styles
    },
    /**
     * Get the 3D preview style of the given label.
     *
     * Parameters:
     *   labelId: label ID
     */
    getLabelDisplayStyle(labelId) {
      const styles = this.reconstruction3d.labelDisplayStyles || {}
      return styles[labelId] || 'both'
    },
    /**
     * Set the 3D preview style of the given label.
     *
     * Parameters:
     *   labelId: label ID
     *   style: display style
     */
    setLabelDisplayStyle(labelId, style) {
      this.reconstruction3d.labelDisplayStyles = {
        ...(this.reconstruction3d.labelDisplayStyles || {}),
        [labelId]: style
      }
      this.$nextTick(() => {
        const viewer = this.meshViewerRef()
        if (viewer && typeof viewer.applyMeshDisplayStyle === 'function') {
          viewer.applyMeshDisplayStyle()
        }
        if (
          viewer &&
          this.reconstruction3d.previewMode !== 'mesh' &&
          typeof viewer.scheduleReloadStack === 'function'
        ) {
          viewer.scheduleReloadStack()
        }
      })
    },
    /**
     * Play the stack animation.
     *
     * Parameters:
     *   None
     */
    playStackAnimation(retryCount = 0) {
      const viewer = this.meshViewerRef()
      if (!viewer || typeof viewer.playStackAnimation !== 'function') {
        return
      }
      if (viewer.stackLoading || !viewer.stackPlanes || !viewer.stackPlanes.length) {
        if (retryCount < 40) {
          window.setTimeout(() => {
            this.playStackAnimation(retryCount + 1)
          }, 200)
        }
        return
      }
      viewer.playStackAnimation(this.reconstruction3d.stackAnimation.speedMs)
    },
    /**
     * Pause the stack animation.
     *
     * Parameters:
     *   None
     */
    pauseStackAnimation() {
      const viewer = this.meshViewerRef()
      if (viewer && typeof viewer.stopStackAnimation === 'function') {
        viewer.stopStackAnimation()
      }
    },
    /**
     * Reset the stack animation.
     *
     * Parameters:
     *   None
     */
    resetStackAnimation() {
      const viewer = this.meshViewerRef()
      if (viewer && typeof viewer.resetStackAnimation === 'function') {
        viewer.resetStackAnimation()
      } else {
        this.reconstruction3d.stackAnimation.visibleCount = 0
        this.reconstruction3d.stackAnimation.playing = false
      }
    },
    /**
     * Switch the content of the 3D main view.
     *
     * Parameters:
     *   mode: all / stack / mesh
     */
    handleReconstructionPreviewModeChange(mode) {
      const applyStackVisibility = () => {
        if (mode === 'all' || mode === 'stack') {
          this.ensureStackVisibleCount()
        }
        this.refreshMainMeshViewer()
      }
      if ((mode === 'all' || mode === 'stack') && this.reconstructionStackSliceCount <= 0) {
        this.loadLayerStackInfo(true)
          .then(applyStackVisibility)
          .catch(applyStackVisibility)
        return
      }
      applyStackVisibility()
    },
    /**
     * Sync the stack animation state.
     *
     * Parameters:
     *   payload: animation state
     */
    handleStackAnimationChange(payload) {
      if (!payload) {
        return
      }
      this.reconstruction3d.stackAnimation.playing = Boolean(payload.playing)
      this.reconstruction3d.stackAnimation.visibleCount = Number(payload.visibleCount) || 0
    },
    /**
     * When a connected component is selected, locate its Z range in the 3D view and switch to stack preview.
     *
     * Parameters:
     *   key: connected component key; skipped if empty
     */
    focusComponentInViewer(key) {
      if (!key) {
        return
      }
      const row = this.componentExplorerAllRows.find((item) => item.key === key)
      if (!row || row.zMin == null || row.zMax == null) {
        return
      }
      const zSpan = Math.max(Number(row.zMax) - Number(row.zMin) + 1, 1)
      const stackCount = this.reconstructionStackSliceCount
      if (stackCount > 0) {
        this.reconstruction3d.stackAnimation.visibleCount = Math.min(zSpan, stackCount)
        if (this.reconstruction3d.previewMode === 'mesh') {
          this.reconstruction3d.previewMode = 'both'
        }
      }
    },
    /**
     * Export a PNG screenshot of the current 3D viewport.
     *
     * Parameters:
     *   background: background color, e.g. #ffffff / #000000 / transparent
     */
    exportReconstructionViewportPng(background) {
      const viewer = this.meshViewerRef && this.meshViewerRef()
      if (!viewer || typeof viewer.capturePngBlob !== 'function') {
        this.$message.warning(this.$t('sbfsem.reconstructionCapture.unavailable'))
        return Promise.resolve(null)
      }
      return viewer.capturePngBlob({ background: background || '#0f172a' })
        .then((blob) => {
          if (!blob) {
            this.$message.warning(this.$t('sbfsem.reconstructionCapture.failed'))
            return null
          }
          const url = URL.createObjectURL(blob)
          const link = document.createElement('a')
          const jobName = this.reconstruction3d.activeJobName || 'preview'
          link.href = url
          link.download = `${this.stackId}_${jobName}_3d.png`
          link.click()
          URL.revokeObjectURL(url)
          this.$message.success(this.$t('sbfsem.reconstructionCapture.success'))
          return blob
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.reconstructionCapture.failed'))
          return null
        })
    },
    /**
     * Callback of the viewport screenshot button.
     *
     * Parameters:
     *   payload: { background }
     */
    handleReconstructionCaptureRequest(payload) {
      const background = payload && payload.background
      return this.exportReconstructionViewportPng(background)
    }
  }
}
