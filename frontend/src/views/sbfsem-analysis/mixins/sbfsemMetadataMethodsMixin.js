export default {
  methods: {
    /**
     * Parse the SBFSEM API response (axios response / {code,data} / bare object)
     *
     * Parameters:
     *   response: API response
     *
     * Returns:
     *   object: payload data
     */
    extractSbfsemPayload (response) {
      if (!response || typeof response !== 'object') {
        return {}
      }
      if (response.status != null && response.headers && response.data != null) {
        const body = response.data
        if (body && typeof body === 'object' && body.code === 0 && body.data != null) {
          return body.data
        }
        return typeof body === 'object' ? body : {}
      }
      if (response.code === 0 && response.data != null) {
        return response.data
      }
      if (
        response.scaleImageUrl != null
        || response.scale_image_url != null
        || response.resolvedPixelUm != null
        || response.sliceCount != null
      ) {
        return response
      }
      if (response.data && typeof response.data === 'object') {
        return response.data
      }
      return response
    },
    /**
     * Sync the form and display state from stackInfo.metadata
     */
    syncStackMetadataFromStackInfo () {
      const meta = (this.stackInfo && this.stackInfo.metadata) || null
      this.stackMetadata = meta ? { ...meta } : null
      if (!meta) {
        return
      }
      this.stackMetadataForm = {
        pixelUm: meta.pixelUm != null
          ? meta.pixelUm
          : (meta.resolvedPixelUm != null ? meta.resolvedPixelUm : null),
        sliceZUm: meta.sliceZUm != null
          ? meta.sliceZUm
          : (meta.resolvedSliceZUm != null ? meta.resolvedSliceZUm : null),
        calibrationSliceCount: meta.calibrationSliceCount != null
          ? meta.calibrationSliceCount
          : (meta.sliceCount != null ? meta.sliceCount : null),
        zExtentUm: meta.zExtentUm != null ? meta.zExtentUm : null
      }
    },
    /**
     * Reset the calibration form to the current stack metadata
     */
    resetStackMetadataForm () {
      this.syncStackMetadataFromStackInfo()
    },
    /**
     * Save the stack physical calibration (total Z thickness + calibrated slice count; XY only via two-point calibration)
     */
    saveStackMetadata () {
      if (!this.stackInfo) {
        return Promise.resolve()
      }
      const form = this.stackMetadataForm || {}
      const payload = {
        auto_z_from_extent: true
      }
      if (form.pixelUm != null && form.pixelUm >= 0) {
        payload.pixel_um = form.pixelUm
      }
      if (form.sliceZUm != null && form.sliceZUm >= 0) {
        payload.slice_z_um = form.sliceZUm
      }
      if (form.calibrationSliceCount != null && form.calibrationSliceCount > 0) {
        payload.calibration_slice_count = Math.round(form.calibrationSliceCount)
      }
      if (form.zExtentUm != null && form.zExtentUm >= 0) {
        payload.z_extent_um = form.zExtentUm
      }
      this.stackMetadataSaving = true
      return this.sbfsem.stack.updateMetadata(payload)
        .then((response) => {
          const data = this.extractSbfsemPayload(response)
          this.applyStackMetadataPatch(data)
          this.$message.success(this.$t('sbfsem.messages.stackCalibrationSaved'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.stackMetadataSaving = false
        })
    },
    /**
     * Upload the scale bar reference image
     * @param {File} file - reference image file
     */
    uploadStackScaleImage (file) {
      if (!file || !this.stackInfo) {
        return Promise.resolve()
      }
      let localPreviewUrl = ''
      if (typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
        localPreviewUrl = URL.createObjectURL(file)
        this.applyStackMetadataPatch({
          scaleImageUrl: localPreviewUrl,
          _localPreview: true
        })
      }
      this.stackMetadataUploading = true
      return this.sbfsem.stack.uploadScaleImage(file)
        .then((response) => {
          const data = this.extractSbfsemPayload(response)
          this.applyStackMetadataPatch(data)
          if (localPreviewUrl) {
            URL.revokeObjectURL(localPreviewUrl)
          }
          this.$message.success(this.$t('sbfsem.messages.scaleReferenceUploaded'))
        })
        .catch((error) => {
          if (localPreviewUrl) {
            URL.revokeObjectURL(localPreviewUrl)
          }
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.stackMetadataUploading = false
        })
    },
    /**
     * Compute the XY pixel size by two-point calibration
     * @param {Object} payload - calibration parameters
     * @returns {Promise<boolean>} whether it succeeded
     */
    applyStackScaleCalibration (payload) {
      if (!this.stackInfo) {
        return Promise.resolve(false)
      }
      this.stackMetadataSaving = true
      return this.sbfsem.stack.applyScaleCalibration(payload)
        .then((response) => {
          const data = this.extractSbfsemPayload(response)
          this.applyStackMetadataPatch(data)
          this.$message.success(this.$t('sbfsem.messages.xyCalibrationDone'))
          return true
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
          return false
        })
        .finally(() => {
          this.stackMetadataSaving = false
        })
    },
    /**
     * Merge the metadata patch into stackInfo and local state
     * @param {Object} patch - metadata fields returned by the back end
     */
    applyStackMetadataPatch (patch) {
      if (!patch || typeof patch !== 'object') {
        return
      }
      const prev = this.stackMetadata || (this.stackInfo && this.stackInfo.metadata) || {}
      const nextMeta = {
        ...prev,
        ...patch,
        _cacheBust: Date.now()
      }
      if (patch.scaleImageUrl || patch.scale_image_url) {
        nextMeta._localPreview = false
      }
      this.stackMetadata = nextMeta
      if (this.stackInfo) {
        const xy = nextMeta.resolvedPixelUm
        const z = nextMeta.resolvedSliceZUm
        if (this.stackInfo.calibration) {
          this.stackInfo.calibration.xyMicronPerPixel = xy
          this.stackInfo.calibration.zMicronPerSlice = z
          this.stackInfo.calibration.source = `${nextMeta.xySource || ''}/${nextMeta.zSource || ''}`
        }
        if (!this.stackInfo.metadata || typeof this.stackInfo.metadata !== 'object') {
          this.stackInfo.metadata = {}
        }
        Object.assign(this.stackInfo.metadata, nextMeta)
      }
      this.stackMetadataForm = {
        pixelUm: nextMeta.pixelUm != null
          ? nextMeta.pixelUm
          : (nextMeta.resolvedPixelUm != null ? nextMeta.resolvedPixelUm : null),
        sliceZUm: nextMeta.sliceZUm != null
          ? nextMeta.sliceZUm
          : (nextMeta.resolvedSliceZUm != null ? nextMeta.resolvedSliceZUm : null),
        calibrationSliceCount: nextMeta.calibrationSliceCount != null
          ? nextMeta.calibrationSliceCount
          : (nextMeta.sliceCount != null ? nextMeta.sliceCount : null),
        zExtentUm: nextMeta.zExtentUm != null ? nextMeta.zExtentUm : null
      }
      if (this.reconstruction3d && nextMeta.resolvedPixelUm && nextMeta.resolvedSliceZUm) {
        const ratio = nextMeta.resolvedSliceZUm / nextMeta.resolvedPixelUm
        this.reconstruction3d.spacing = {
          z: nextMeta.resolvedSliceZUm,
          y: nextMeta.resolvedPixelUm,
          x: nextMeta.resolvedPixelUm
        }
        this.reconstruction3d.anisotropyRatio = ratio
      }
    }
  }
}
