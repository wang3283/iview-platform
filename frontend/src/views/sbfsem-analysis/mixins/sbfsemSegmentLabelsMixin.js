
export default {
  methods: {
    /**
     * Sync the annotation types used by 3D reconstruction.
     *
     * Parameters:
     *   none
     */
    syncReconstructionLabel() {
      if (!this.segment.labels.length) {
        this.reconstruction3d.labelIds = []
        return
      }
      const validIds = this.segment.labels.map((item) => item.id)
      let selected = (this.reconstruction3d.labelIds || []).filter((id) => validIds.includes(id))
      if (!selected.length) {
        selected = validIds.slice()
      }
      const current = this.reconstruction3d.labelIds || []
      const unchanged = current.length === selected.length &&
        current.every((id, index) => id === selected[index])
      if (!unchanged) {
        this.reconstruction3d.labelIds = selected
      }
    },

    /**
     * Check whether an annotation type is selected.
     *
     * Parameters:
     *   none
     */
    ensureSegmentLabelReady() {
      if (!this.segment.labels.length) {
        this.$message.warning(this.$t('sbfsem.messages.createLabelTypeFirst'))
        return false
      }
      if (!this.segment.activeLabelId) {
        this.$message.warning(this.$t('sbfsem.messages.selectActiveLabel'))
        return false
      }
      return true
    },

    /**
     * Create an annotation type.
     *
     * Parameters:
     *   none
     */
    createSegmentLabel() {
      const name = (this.segment.newLabelName || '').trim()
      if (!name) {
        this.$message.warning(this.$t('sbfsem.messages.enterLabelTypeName'))
        return
      }
      this.segment.labelSaving = true
      this.sbfsem.segmentation.createLabel(name)
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.segment.newLabelName = ''
          this.$message.success(this.$t('sbfsem.messages.labelTypeCreated', { name }))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelSaving = false
        })
    },

    /**
     * Switch the current annotation type.
     *
     * Parameters:
     *   labelId: annotation ID
     */
    handleActiveLabelChange(labelId) {
      this.sbfsem.segmentation.setActiveLabel(labelId)
        .then((response) => {
          this.applySegmentMeta(response.data)
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Enter annotation type name editing.
     *
     * Parameters:
     *   label: annotation type object
     */
    startSegmentLabelEdit(label) {
      this.segment.editingLabelId = label.id
      this.segment.editingLabelName = label.name
    },

    /**
     * Cancel annotation type editing.
     *
     * Parameters:
     *   none
     */
    cancelSegmentLabelEdit() {
      this.segment.editingLabelId = null
      this.segment.editingLabelName = ''
    },

    /**
     * Save the annotation type name change.
     *
     * Parameters:
     *   labelId: annotation ID
     */
    saveSegmentLabelEdit(labelId) {
      const name = (this.segment.editingLabelName || '').trim()
      if (!name) {
        this.$message.warning(this.$t('sbfsem.messages.enterLabelTypeName'))
        return
      }
      const current = this.segment.labels.find((item) => item.id === labelId)
      if (current && current.name === name) {
        this.cancelSegmentLabelEdit()
        return
      }
      this.segment.labelSaving = true
      this.sbfsem.segmentation.updateLabel(labelId, { name })
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.cancelSegmentLabelEdit()
          this.$message.success(this.$t('sbfsem.messages.labelTypeUpdated'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelSaving = false
        })
    },

    /**
     * Delete an annotation type and its mask pixels in all layers.
     *
     * Parameters:
     *   labelId: annotation ID
     */
    deleteSegmentLabel(labelId) {
      const label = this.segment.labels.find((item) => item.id === labelId)
      this.segment.labelDeletingId = labelId
      this.sbfsem.segmentation.deleteLabel(labelId)
        .then((response) => {
          if (this.segment.editingLabelId === labelId) {
            this.cancelSegmentLabelEdit()
          }
          this.applySegmentMeta(response.data)
          if (this.segmentPainterRef()) {
            this.segmentPainterRef().clearLocal()
          }
          this.loadMaskStats()
          this.loadSegmentMaskForCurrentSlice()
          if (this.segment.showOverlay) {
            this.refreshPreview()
          }
          const labelName = label ? label.name : ''
          this.$message.success(labelName ? this.$t('sbfsem.messages.labelTypeDeleted', { name: labelName }) : this.$t('sbfsem.messages.labelTypeDeletedGeneric'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelDeletingId = null
        })
    },

    /**
     * Get the display name of an annotation type.
     *
     * Parameters:
     *   labelId: annotation type ID
     */
    getSegmentLabelName(labelId) {
      const label = (this.segment.labels || []).find((item) => item.id === labelId)
      return label ? (label.name || this.$t('sbfsem.messages.labelTypeDefaultName', { id: labelId })) : this.$t('sbfsem.messages.labelTypeDefaultName', { id: labelId })
    },

    /**
     * Change the display style of one annotation type.
     *
     * Parameters:
     *   labelId: annotation type ID
     *   displayMode: contour / fill / both
     */
    updateSegmentLabelDisplayMode(labelId, displayMode) {
      const current = this.segment.labels.find((item) => item.id === labelId)
      if (!current || (current.displayMode || 'contour') === displayMode) {
        return
      }
      this.segment.labelSaving = true
      this.sbfsem.segmentation.updateLabel(labelId, { display_mode: displayMode })
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.refreshSegmentOverlayDisplay()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelSaving = false
        })
    },

    /**
     * Change the display color of one annotation type.
     *
     * Parameters:
     *   labelId: annotation type ID
     *   color: hex color value
     */
    updateSegmentLabelColor(labelId, color) {
      const cleanColor = String(color || '').trim()
      if (!cleanColor) {
        return
      }
      const current = this.segment.labels.find((item) => item.id === labelId)
      if (!current || current.color === cleanColor) {
        return
      }
      this.segment.labelSaving = true
      this.sbfsem.segmentation.updateLabel(labelId, { color: cleanColor })
        .then((response) => {
          this.applySegmentMeta(response.data)
          this.refreshSegmentOverlayDisplay()
          if (this.segment.showOverlay) {
            this.refreshPreview()
          }
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelSaving = false
        })
    },

    /**
     * Set all annotation types to the same display style.
     *
     * Parameters:
     *   displayMode: contour / fill / both
     */
    applyBatchLabelDisplayMode(displayMode) {
      const labels = this.segment.labels || []
      if (!labels.length) {
        return
      }
      const pendingLabels = labels.filter((item) => (item.displayMode || 'contour') !== displayMode)
      if (!pendingLabels.length) {
        this.refreshSegmentOverlayDisplay()
        return
      }
      this.segment.labelSaving = true
      Promise.all(
        pendingLabels.map((label) => this.sbfsem.segmentation.updateLabel(label.id, { display_mode: displayMode }))
      )
        .then((responses) => {
          this.applySegmentMeta(responses[responses.length - 1].data)
          this.segment.batchDisplayMode = displayMode
          this.refreshSegmentOverlayDisplay()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.segment.labelSaving = false
        })
    },
  }
}

