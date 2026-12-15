export default {
  methods: {
    /**
     * Get the mask undo stack of the current slice.
     *
     * Parameters:
     *   None
     */
    getMaskHistoryState() {
      const key = String(this.sliceIndex)
      if (!this.maskEditHistory[key]) {
        this.maskEditHistory[key] = {
          undo: [],
          redo: []
        }
      }
      return this.maskEditHistory[key]
    },

    /**
     * Build a mask undo-stack entry (mask + SAM2 prompt points).
     *
     * Parameters:
     *   maskSnapshot: label buffer snapshot
     */
    buildMaskHistoryEntry(maskSnapshot) {
      return {
        mask: maskSnapshot,
        sam2: this.exportSam2PointsState()
      }
    },

    /**
     * Support legacy undo records that store only a Uint8Array.
     *
     * Parameters:
     *   entry: undo stack entry
     */
    normalizeMaskHistoryEntry(entry) {
      if (entry instanceof Uint8Array) {
        return { mask: entry, sam2: null }
      }
      return entry
    },

    /**
     * Push the snapshot onto the undo stack of the current slice.
     *
     * Parameters:
     *   snapshot: label buffer snapshot
     */
    appendMaskUndoSnapshot(snapshot) {
      if (!snapshot) {
        return
      }
      const history = this.getMaskHistoryState()
      history.redo = []
      history.undo.push(this.buildMaskHistoryEntry(snapshot))
      if (history.undo.length > 30) {
        history.undo.shift()
      }
    },

    /**
     * Capture a mask snapshot of the current slice (works in brush and SAM2 modes).
     *
     * Parameters:
     *   None
     */
    captureMaskUndoSnapshot() {
      try {
        const painter = this.segmentPainterRef()
        if (painter && typeof painter.exportLabelSnapshot === 'function') {
          const snapshot = painter.exportLabelSnapshot()
          if (snapshot) {
            this.appendMaskUndoSnapshot(snapshot)
            return Promise.resolve()
          }
        }
      } catch (error) {
        // A failed undo snapshot must not block the following clear/save
      }
      const hasMask = Boolean(
        this.segment.maskStats &&
        this.segment.maskStats.hasMask
      )
      if (!hasMask) {
        return Promise.resolve()
      }
      if (!this.segment.maskWidth || !this.segment.maskHeight) {
        return Promise.resolve()
      }
      return this.fetchMaskSnapshotFromUrl(this.buildSegmentMaskUrl(this.sliceIndex))
        .then((snapshot) => {
          if (snapshot) {
            this.appendMaskUndoSnapshot(snapshot)
          }
        })
        .catch(() => null)
    },

    /**
     * Read a label buffer snapshot from the mask URL.
     *
     * Parameters:
     *   url: mask URL
     */
    fetchMaskSnapshotFromUrl(url) {
      return new Promise((resolve) => {
        const image = new Image()
        image.crossOrigin = 'anonymous'
        image.onload = () => {
          try {
            const canvas = document.createElement('canvas')
            canvas.width = this.segment.maskWidth
            canvas.height = this.segment.maskHeight
            const context = canvas.getContext('2d')
            context.drawImage(image, 0, 0, canvas.width, canvas.height)
            const imageData = context.getImageData(0, 0, canvas.width, canvas.height)
            const snapshot = new Uint8Array(this.segment.maskWidth * this.segment.maskHeight)
            for (let index = 0; index < snapshot.length; index += 1) {
              const value = imageData.data[index * 4]
              snapshot[index] = value > 0 ? value : 0
            }
            resolve(snapshot)
          } catch (error) {
            resolve(new Uint8Array(this.segment.maskWidth * this.segment.maskHeight))
          }
        }
        image.onerror = () => {
          resolve(new Uint8Array(this.segment.maskWidth * this.segment.maskHeight))
        }
        image.src = url
      })
    },

    /**
     * Save the label snapshot to the back end.
     *
     * Parameters:
     *   snapshot: label buffer
     */
    saveMaskSnapshot(snapshot) {
      if (!snapshot || !this.segment.maskWidth || !this.segment.maskHeight) {
        return Promise.resolve()
      }
      const canvas = document.createElement('canvas')
      canvas.width = this.segment.maskWidth
      canvas.height = this.segment.maskHeight
      const context = canvas.getContext('2d')
      const imageData = context.createImageData(canvas.width, canvas.height)
      for (let index = 0; index < snapshot.length; index += 1) {
        const value = snapshot[index]
        const offset = index * 4
        imageData.data[offset] = value
        imageData.data[offset + 1] = value
        imageData.data[offset + 2] = value
        imageData.data[offset + 3] = 255
      }
      context.putImageData(imageData, 0, 0)
      return new Promise((resolve, reject) => {
        canvas.toBlob((blob) => {
          if (!blob) {
            resolve()
            return
          }
          this.sbfsem.segmentation.saveMask(this.sliceIndex, blob, this.getMaskAlignedOptions())
            .then((response) => {
              this.applySegmentMeta(response.data)
              this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationChanged'))
              this.loadMaskStats()
              this.loadSegmentMaskForCurrentSlice()
              if (this.segment.showOverlay) {
                this.refreshPreview()
              }
              resolve(response)
            })
            .catch(reject)
        }, 'image/png')
      })
    },

    /**
     * Save the current mask snapshot before editing (EMview-style undo stack).
     *
     * Parameters:
     *   None
     */
    pushMaskUndoSnapshot() {
      this.captureMaskUndoSnapshot()
    },

    /**
     * Save the brush mask to the back end.
     *
     * Parameters:
     *   None
     */
    persistPainterMask(options = {}) {
      const painter = this.segmentPainterRef()
      if (!painter) {
        return Promise.resolve()
      }
      const syncKey = this.buildSegmentMaskSyncKey(this.sliceIndex)
      if (!options.skipSyncCheck && !painter.isMaskReadyForSave(syncKey)) {
        return Promise.reject(new Error(this.$t('sbfsem.messages.errors.maskNotSynced')))
      }
      if (!options.skipUnsafeCheck && this.shouldBlockUnsafeMaskSave(painter)) {
        this.$message.warning(this.$t('sbfsem.messages.saveBlockedMaskMismatch'))
        return this.syncSegmentOverlayAfterLayout()
      }
      return painter.exportMaskBlob()
        .then((blob) => {
          if (!blob) {
            return null
          }
          return this.sbfsem.segmentation.saveMask(this.sliceIndex, blob, this.getMaskAlignedOptions())
        })
        .then((response) => {
          if (!response) {
            return
          }
          this.applySegmentMeta(response.data)
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.annotationChanged'))
          this.rememberLoadedMaskSnapshot(this.sliceIndex)
          this.segment.maskDirty = false
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          if (this.segment.showOverlay) {
            this.refreshPreview()
          }
        })
    },

    /**
     * Undo the last mask edit on the current slice.
     *
     * Parameters:
     *   None
     */
    undoMaskEdit() {
      const history = this.getMaskHistoryState()
      if (!history.undo.length) {
        return
      }
      const painter = this.segmentPainterRef()
      const usePainter = this.shouldRestoreMaskViaPainter(painter)
      const currentPromise = usePainter
        ? Promise.resolve(painter.exportLabelSnapshot())
        : this.fetchMaskSnapshotFromUrl(this.buildSegmentMaskUrl(this.sliceIndex))
      currentPromise
        .then((current) => {
          if (current) {
            history.redo.push(this.buildMaskHistoryEntry(current))
          }
          const previous = this.normalizeMaskHistoryEntry(history.undo.pop())
          if (!previous || !previous.mask) {
            throw new Error(this.$t('sbfsem.messages.errors.undoRecordInvalid'))
          }
          this.importSam2PointsState(previous.sam2)
          if (usePainter) {
            painter.restoreLabelSnapshot(previous.mask)
            return this.persistPainterMask({ skipUnsafeCheck: true, skipSyncCheck: true })
          }
          return this.saveMaskSnapshot(previous.mask)
        })
        .then(() => {
          this.segment.maskDirty = false
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          this.$message.success(this.$t('sbfsem.messages.undoSuccess'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Redo the undone mask edit on the current slice.
     *
     * Parameters:
     *   None
     */
    redoMaskEdit() {
      const history = this.getMaskHistoryState()
      if (!history.redo.length) {
        return
      }
      const painter = this.segmentPainterRef()
      const usePainter = this.shouldRestoreMaskViaPainter(painter)
      const currentPromise = usePainter
        ? Promise.resolve(painter.exportLabelSnapshot())
        : this.fetchMaskSnapshotFromUrl(this.buildSegmentMaskUrl(this.sliceIndex))
      currentPromise
        .then((current) => {
          if (current) {
            history.undo.push(this.buildMaskHistoryEntry(current))
          }
          const next = this.normalizeMaskHistoryEntry(history.redo.pop())
          if (!next || !next.mask) {
            throw new Error(this.$t('sbfsem.messages.errors.redoRecordInvalid'))
          }
          this.importSam2PointsState(next.sam2)
          if (usePainter) {
            painter.restoreLabelSnapshot(next.mask)
            return this.persistPainterMask({ skipUnsafeCheck: true, skipSyncCheck: true })
          }
          return this.saveMaskSnapshot(next.mask)
        })
        .then(() => {
          this.segment.maskDirty = false
          this.loadMaskStats()
          this.loadSegmentMaskObjects()
          this.$message.success(this.$t('sbfsem.messages.redoSuccess'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Decide whether undo/redo should run through the SegmentPainter canvas.
     *
     * Parameters:
     *   painter: canvas component reference
     */
    shouldRestoreMaskViaPainter(painter) {
      return Boolean(
        painter &&
        this.segmentPainterMounted &&
        typeof painter.exportLabelSnapshot === 'function' &&
        typeof painter.restoreLabelSnapshot === 'function'
      )
    },
  }
}

