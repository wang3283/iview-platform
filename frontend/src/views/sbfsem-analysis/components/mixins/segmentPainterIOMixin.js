export default {
  methods: {

    /**
     * Export a snapshot of the label buffer (for undo/restore).
     *
     * Parameters:
     *   none
     */
    exportLabelSnapshot() {
      if (!this.labelBuffer) {
        return null
      }
      return new Uint8Array(this.labelBuffer)
    },
    /**
     * Restore the label buffer from a snapshot.
     *
     * Parameters:
     *   snapshot: Uint8Array snapshot
     */
    restoreLabelSnapshot(snapshot) {
      if (!snapshot || !this.labelBuffer) {
        return
      }
      this.labelBuffer.set(snapshot)
      this.renderPreview()
    },
    /**
     * Load a mask from a PNG URL into the label buffer.
     *
     * Parameters:
     *   url: mask image URL
     */
    loadMaskFromUrl(url, syncKey = '', options = {}) {
      const preservePicks = options.preservePicks === true
      if (!this.maskWidth || !this.maskHeight) {
        return Promise.resolve(false)
      }
      this.expectedSyncKey = syncKey || ''
      this.maskLoadState = 'loading'
      this.initContext()
      return new Promise((resolve) => {
        const image = new Image()
        image.crossOrigin = 'anonymous'
        image.onload = () => {
          if (syncKey && this.expectedSyncKey !== syncKey) {
            resolve(false)
            return
          }
          const tempCanvas = document.createElement('canvas')
          tempCanvas.width = this.maskWidth
          tempCanvas.height = this.maskHeight
          const tempContext = tempCanvas.getContext('2d')
          tempContext.drawImage(image, 0, 0, this.maskWidth, this.maskHeight)
          const imageData = tempContext.getImageData(0, 0, this.maskWidth, this.maskHeight)
          this.resetBuffer()
          for (let index = 0; index < this.labelBuffer.length; index += 1) {
            const offset = index * 4
            const value = imageData.data[offset]
            this.labelBuffer[index] = value > 0 ? value : 0
          }
          this.contourSnapshot = null
          this.contourPoints = []
          if (!preservePicks) {
            this.clearPickedRegions(false)
          }
          this.maskSyncKey = syncKey || ''
          this.maskLoadState = 'ready'
          this.renderPreview()
          resolve(true)
        }
        image.onerror = () => {
          this.maskLoadState = this.countForegroundPixels() > 0 ? 'ready' : 'idle'
          resolve(false)
        }
        image.src = url
      })
    },
    /**
     * Count foreground pixels of the current mask.
     *
     * Parameters:
     *   none
     */
    countForegroundPixels() {
      if (!this.labelBuffer) {
        return 0
      }
      let count = 0
      for (let index = 0; index < this.labelBuffer.length; index += 1) {
        if (this.labelBuffer[index]) {
          count += 1
        }
      }
      return count
    },
    /**
     * Whether the buffer is in sync with the given slice/alignment state and safe to save.
     *
     * Parameters:
     *   syncKey: expected sync key
     */
    isMaskReadyForSave(syncKey) {
      if (this.maskLoadState !== 'ready') {
        return false
      }
      if (syncKey && this.maskSyncKey !== syncKey) {
        return false
      }
      return true
    },
    /**
     * Clear the local label buffer.
     *
     * Parameters:
     *   none
     */
    clearLocal() {
      this.resetBuffer()
      this.contourSnapshot = null
      this.contourPoints = []
      this.clearPickedRegions(false)
      if (this.context) {
        this.context.clearRect(0, 0, this.maskWidth, this.maskHeight)
      }
    },
    /**
     * Export the current label buffer as a PNG Blob.
     *
     * Parameters:
     *   none
     */
    exportMaskBlob() {
      if (!this.labelBuffer) {
        return Promise.resolve(null)
      }
      const exportCanvas = document.createElement('canvas')
      exportCanvas.width = this.maskWidth
      exportCanvas.height = this.maskHeight
      const exportContext = exportCanvas.getContext('2d')
      const imageData = exportContext.createImageData(this.maskWidth, this.maskHeight)
      for (let index = 0; index < this.labelBuffer.length; index += 1) {
        const value = this.labelBuffer[index]
        const offset = index * 4
        imageData.data[offset] = value
        imageData.data[offset + 1] = value
        imageData.data[offset + 2] = value
        imageData.data[offset + 3] = 255
      }
      exportContext.putImageData(imageData, 0, 0)
      return new Promise((resolve) => {
        exportCanvas.toBlob((blob) => {
          resolve(blob)
        }, 'image/png')
      })
    },
  }
}
