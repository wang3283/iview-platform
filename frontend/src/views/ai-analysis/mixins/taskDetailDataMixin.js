/**
 * Split out of TaskDetail.vue.
 * Moved without behavior change; method names unchanged, aggregated by taskDetailMethodsMixin.
 */
export default {
  methods: {

    refreshResultsScale (imageIds) {
      const ids = imageIds && imageIds.length ? imageIds : (this.results || []).map((r) => r.image_id)
      if (!ids.length) return Promise.resolve()
      const tasks = ids.map((id) =>
        this.$api.image.detail(id).then((resp) => {
          const d = (resp && resp.data) || {}
          const scale = d.scale || {}
          this.patchResultScale(id, {
            is_calibrated: !!scale.is_calibrated,
            pixel_size_um: scale.pixel_size_um,
            scale_bar_pixel_length: scale.scale_bar_pixel_length,
            scale_bar_real_length: scale.scale_bar_real_length,
            scale_bar_unit: scale.scale_bar_unit,
            calibration_method: scale.calibration_method
          })
        }).catch(() => {})
      )
      return Promise.all(tasks)
    },
    fetch () {
      this.loading = true
      const tid = this.taskId
      this.$api.analysis.annotationLink(tid)
        .then((r) => { this.annotationLink = (r && r.data) || {} })
        .catch(() => { this.annotationLink = {} })

      this.$api.analysis.progress(tid)
        .then((r) => { this.progress = (r && r.data) || {} })
        .catch(() => { this.progress = {} })

      this.$api.analysis.results(tid, { page_size: 100 })
        .then((r) => {
          this.results = (r && r.data && r.data.items) || []
          if (this.results.length) {
            this.onRowClick(this.results[0], false)
            this.pageTab = 'review'
          }
          return this.$api.analysis.summaryOptional(tid)
        })
        .then((r) => {
          const data = (r && r.data) || {}
          this.taskSummary = data
          if (data.detected_classes && data.detected_classes.length) {
            this.classSummary = data.detected_classes
          }
          if (data.results && data.results.length && !this.results.length) {
            this.results = data.results
            this.onRowClick(this.results[0], false)
          }
        })
        .catch(() => {})
        .finally(() => {
          this.loading = false
          this.loadAllTaskObjects()
          this.loadGroupContext()
        })
    },
    loadAllTaskObjects () {
      this.taskObjectsLoading = true
      const pageSize = 500
      const loadPage = (page, acc) => {
        return this.$api.analysis.objects(this.taskId, { page, page_size: pageSize })
          .then((r) => {
            const data = (r && r.data) || {}
            const items = data.items || []
            const merged = acc.concat(items)
            const total = data.total || merged.length
            if (merged.length < total) {
              return loadPage(page + 1, merged)
            }
            this.taskObjects = merged
          })
      }
      return loadPage(1, [])
        .catch(() => { this.taskObjects = [] })
        .finally(() => { this.taskObjectsLoading = false })
    },
    syncTaskObject (objectId, patch) {
      const item = (this.taskObjects || []).find((o) => o.object_id === objectId)
      if (item) Object.assign(item, patch)
    },
    loadRawImage (imageId) {
      if (!imageId) {
        this.rawImageUrl = ''
        return
      }
      this.$api.image.detail(imageId)
        .then((r) => {
          const d = (r && r.data) || {}
          const preview = d.display_url || d.thumbnail_url || d.file_url
          this.rawImageUrl = preview ? this.$mediaUrl(preview) : ''
        })
        .catch(() => { this.rawImageUrl = '' })
    },
    reloadObjects () {
      if (!this.selectedImage) return Promise.resolve()
      return this.$api.analysis.objects(this.taskId, { image_id: this.selectedImage, page_size: 500 })
        .then((r) => {
          this.objects = (r && r.data && r.data.items) || []
          if (this.selectedRow) {
            this.selectedRow.object_count = this.objects.length
          }
          return this.loadAllTaskObjects()
        })
    },
    onManualObjectCreated (data) {
      this.reloadObjects().then(() => {
        return this.$api.analysis.summaryOptional(this.taskId)
      }).then((r) => {
        const summary = (r && r.data) || {}
        if (summary.detected_classes && summary.detected_classes.length) {
          this.classSummary = summary.detected_classes
        }
      }).catch(() => {}).then(() => {
        if (data && data.object_id) {
          this.highlightObjectId = data.object_id
        }
        this.editMode = 'create'
        this.editObjectId = ''
        this.pageTab = 'edit'
        const cls = (data && data.class_name) || this.manualClassName
        this.$message.success(this.$t('aiAnalysis.taskDetail.classAdded', { label: classLabel(cls) }))
      })
    },
    finishAddObjects () {
      this.editMode = 'create'
      this.editObjectId = ''
      this.pageTab = 'review'
      this.$nextTick(() => this.focusReviewViewer())
    },
    onRefreshMetrics () {
      this.scaleLoading = true
      this.$api.analysis.refreshMetrics(this.taskId)
        .then((r) => {
          const d = r && r.data
          const n = (d && d.updated_objects) || 0
          const cal = (d && d.calibrated_count) || 0
          const missing = (d && d.missing_scale_images) || []
          if (n > 0) {
            this.$message.success(this.$t('aiAnalysis.taskDetail.areaUpdated', { n, cal }))
          } else if (missing.length) {
            this.$message.warning(this.$t('aiAnalysis.taskDetail.scaleMissing', { count: missing.length }))
          } else {
            this.$message.info(this.$t('aiAnalysis.taskDetail.noObjectsToUpdate'))
          }
          return this.fetch()
        })
        .then(() => {
          if (this.selectedRow) {
            this.onRowClick(this.selectedRow)
          }
          this.loadAllTaskObjects()
        })
        .catch(() => {
          this.$message.error(this.$t('aiAnalysis.taskDetail.scaleRecalcFailed'))
        })
        .finally(() => { this.scaleLoading = false })
    },
    onScaleLabelUpdated ({ scale, recalc }) {
      const imageId = (scale && scale.image_id) || this.selectedImage
      if (imageId) {
        this.patchResultScale(imageId, scale)
      }
      if (recalc && recalc.updated_objects > 0) {
        this.$message.success(this.$t('aiAnalysis.taskDetail.metricsRecalculated', { count: recalc.updated_objects }))
      }
      this.loadAllTaskObjects()
      if (this.selectedRow && this.selectedImage === imageId) {
        this.onRowClick(this.selectedRow)
      }
      if (imageId) {
        return this.refreshResultsScale([imageId])
      }
      return Promise.resolve()
    },
    patchResultScale (imageId, scale) {
      if (!imageId || !scale) return
      const row = (this.results || []).find((r) => r.image_id === imageId)
      if (!row) return
      row.scale_calibrated = !!(scale.is_calibrated || (scale.pixel_size_um && scale.pixel_size_um > 0))
      row.pixel_size_um = scale.pixel_size_um
      row.scale_bar_pixel_length = scale.scale_bar_pixel_length
      row.scale_bar_real_length = scale.scale_bar_real_length
      row.scale_bar_unit = scale.scale_bar_unit
      row.calibration_method = scale.calibration_method
    },
  }
}
