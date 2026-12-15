/**
 * Split out of Ingest.vue: upload, metadata build/validation, progress, metadata editing, scale bar.
 * Moved without behavior change; method names unchanged, aggregated by ingestMethodsMixin.
 * The annotation import message shows the number of old objects cleared (cleared_objects).
 */

export default {
  methods: {
    onFileChange (file) {
      this.fileList.push(file)
    },
    onFileRemove (file) {
      const idx = this.fileList.findIndex((f) => f.uid === file.uid)
      if (idx >= 0) this.fileList.splice(idx, 1)
    },
    buildDefaultMeta () {
      const meta = { ...this.meta }
      if (!meta.research_group_id && this.defaultPlatformGroupId) {
        meta.research_group_id = this.defaultPlatformGroupId
      }
      const op = String(meta.operator || '').trim()
      if (op) {
        meta.operator = op
      } else {
        delete meta.operator
      }
      if (!meta.project_id) {
        delete meta.project_id
      }
      const scaleRaw = meta.scale_label_um
      const scaleNum = parseFloat(scaleRaw)
      if (scaleRaw == null || scaleRaw === '' || !Number.isFinite(scaleNum) || scaleNum <= 0) {
        delete meta.scale_label_um
      } else {
        meta.scale_label_um = scaleNum
      }
      const magRaw = meta.magnification
      const magNum = parseFloat(magRaw)
      if (magRaw == null || magRaw === '' || !Number.isFinite(magNum) || magNum <= 0) {
        delete meta.magnification
      } else {
        meta.magnification = magNum
      }
      return meta
    },
    validateUploadMeta () {
      if (!this.meta.sample_type_code) {
        this.$message.warning(this.$t('ingest.message.needSpecies'))
        return false
      }
      if (!this.meta.organ || !String(this.meta.organ).trim()) {
        this.$message.warning(this.$t('ingest.message.needOrgan'))
        return false
      }
      if (!this.meta.microscope_code) {
        this.$message.warning(this.$t('ingest.message.needMicroscope'))
        return false
      }
      return true
    },
    addLabelMatchKeys (map, name, imageId) {
      if (!name || !imageId) return
      const base = String(name).split(/[/\\]/).pop()
      const lower = base.toLowerCase()
      map[lower] = imageId
      const dot = lower.lastIndexOf('.')
      if (dot > 0) {
        map[lower.slice(0, dot)] = imageId
      }
    },
    buildImageMapFromResult () {
      const map = {}
      this.result.forEach((row) => {
        if (!row.image_id || !row.image_name) return
        this.addLabelMatchKeys(map, row.image_name, row.image_id)
      })
      return map
    },
    showLabelImportResult (data) {
      if (!data || data.error) {
        if (data && data.error) {
          this.$message.error(data.error)
        }
        return
      }
      const unmatched = data.unmatched_count || 0
      const cleared = data.cleared_objects || 0
      const clearedTip = cleared > 0
        ? this.$t('ingest.message.labelsCleared', { cleared })
        : ''
      if (unmatched > 0) {
        this.$message.warning(this.$t('ingest.message.labelsImportedPartial', {
          objects: data.imported || 0,
          images: data.matched_images || 0,
          unmatched
        }) + clearedTip)
      } else {
        this.$message.success(this.$t('ingest.message.labelsImported', {
          objects: data.imported || 0,
          images: data.matched_images || 0
        }) + clearedTip)
      }
    },
    onUpload () {
      if (!this.fileList.length) return
      if (!this.validateUploadMeta()) return
      const rawFiles = this.fileList.map((f) => f.raw).filter(Boolean)
      this.uploading = true
      const totalFiles = rawFiles.length
      this.uploadProgress = {
        visible: true,
        percent: 0,
        phase: this.$t('ingest.progress.uploading'),
        detail: `0 / ${totalFiles}`
      }
      this.$api.ingest.upload(
        rawFiles,
        this.buildDefaultMeta(),
        null,
        (evt) => {
          if (!evt.total) return
          const uploadPart = Math.min(35, Math.round((evt.loaded / evt.total) * 35))
          this.uploadProgress.percent = uploadPart
          this.uploadProgress.detail = this.$t('ingest.progress.uploadedKb', {
            kb: Math.round(evt.loaded / 1024)
          })
        }
      )
        .then((resp) => {
          const data = (resp && resp.data) || {}
          const ids = data.image_ids || []
          this.lastUploadBatchId = data.batch_id || ''
          const uploadNames = data.upload_names || []
          if (data.expanded_image_count && data.expanded_image_count !== rawFiles.length) {
            this.$message.info(this.$t('ingest.message.zipExpanded', {
              count: data.expanded_image_count
            }))
          }
          this.result = ids.map((id, idx) => ({
            image_id: id,
            image_name: uploadNames[idx] || (rawFiles[idx] && rawFiles[idx].name),
            species: this.meta.species || '',
            organ: this.meta.organ || '',
            microscope_code: this.meta.microscope_code || '',
            tissue: this.meta.tissue || '',
            scale_detected: false,
            scale_calibrated: false,
            scaleLoading: false,
            preview_url: ''
          }))
          this.fileList = []
          this.uploadProgress.phase = this.$t('ingest.progress.postProcess')
          this.uploadProgress.percent = Math.max(this.uploadProgress.percent, 38)
          return this.waitPostProcess(ids, data.celery_task_id)
            .then(() => {
              this.uploadProgress.percent = 100
              this.uploadProgress.phase = this.$t('ingest.progress.done')
              this.uploadProgress.detail = this.$t('ingest.progress.allReady', { count: ids.length })
              this.$message.success(this.$t('ingest.message.uploadSuccess', { count: ids.length }))
              this.loadUploadHistory()
            })
        })
        .catch(() => {
          this.uploadProgress.visible = false
        })
        .finally(() => { this.uploading = false })
    },
    waitPostProcess (ids, celeryTaskId) {
      return new Promise((resolve) => {
        let tries = 0
        const maxTries = 40
        const tick = () => {
          tries += 1
          this.$api.ingest.batchProgress(ids, celeryTaskId)
            .then((resp) => {
              const data = (resp && resp.data) || {}
              const pct = data.overall_percent != null ? data.overall_percent : data.percent
              this.uploadProgress.percent = Math.min(99, 38 + Math.round((pct || 0) * 0.6))
              this.uploadProgress.detail = this.$t('ingest.progress.ready', {
                ready: data.ready || 0,
                total: data.total || ids.length
              })
              this.refreshResultFromProgress(data.items || [])
              if (data.all_ready || tries >= maxTries) {
                if (!data.all_ready && tries >= maxTries) {
                  this.$message.warning(this.$t('ingest.message.previewSlow'))
                }
                resolve()
                return
              }
              setTimeout(tick, 1500)
            })
            .catch(() => {
              if (tries >= maxTries) resolve()
              else setTimeout(tick, 2000)
            })
        }
        setTimeout(tick, 800)
      })
    },
    refreshResultFromProgress (items) {
      items.forEach((it) => {
        const row = this.result.find((r) => r.image_id === it.image_id)
        if (!row || !it.ready) return
        this.$api.image.detail(it.image_id).then((resp) => {
          const d = (resp && resp.data) || {}
          row.preview_url = d.display_url || d.thumbnail_url || row.preview_url
          row.species = d.species || row.species
          row.tissue = d.tissue || row.tissue
          row.image_name = d.image_name || row.image_name
          if (d.scale) {
            row.scale_detected = !!d.scale.scale_bar_pixel_length
            row.scale_calibrated = !!d.scale.is_calibrated
            row.scaleInfo = { ...d.scale }
          }
        }).catch(() => {})
      })
    },
    openEditMeta (row) {
      this.$api.image.detail(row.image_id).then((resp) => {
        const d = (resp && resp.data) || {}
        this.editForm = {
          image_id: d.image_id,
          image_name: d.image_name,
          microscope_code: d.microscope_code,
          sample_type_code: d.sample_type_code,
          species: d.species || '',
          tissue: d.tissue || '',
          cell_level: d.cell_level || '',
          organ: d.organ || '',
          treatment: d.treatment || '',
          replicate_id: d.replicate_id || '',
          operator: d.operator || '',
          research_group_id: d.research_group_id || null,
          project_id: d.project_id || null
        }
        this.editDialog = true
      })
    },
    submitEditMeta () {
      if (!this.editForm || !this.editForm.image_id) return
      this.editSaving = true
      const payload = { ...this.editForm }
      const id = payload.image_id
      delete payload.image_id
      this.$api.image.update(id, payload)
        .then(() => {
          this.$message.success(this.$t('ingest.message.metaSaved'))
          const row = this.result.find((r) => r.image_id === id)
          if (row) {
            row.image_name = payload.image_name
            row.species = payload.species
            row.organ = payload.organ
            row.microscope_code = payload.microscope_code
            row.tissue = payload.tissue
          }
          this.editDialog = false
        })
        .finally(() => { this.editSaving = false })
    },
    onRowScaleUpdated (row, { scale }) {
      if (!row || !scale) return
      row.scale_calibrated = !!(scale.is_calibrated || (scale.pixel_size_um && scale.pixel_size_um > 0))
      row.scale_detected = !!scale.scale_bar_pixel_length
      row.scaleInfo = { ...(row.scaleInfo || {}), ...scale }
    },
    onAutoScale (row) {
      if (!row || !row.image_id) return
      row.scaleLoading = true
      this.$api.ingest.autoScale(row.image_id)
        .then((r) => {
          const data = (r && r.data) || {}
          row.scale_detected = !!data.pixel_detected
          row.scale_calibrated = !!data.is_calibrated
          if (data.is_calibrated) {
            this.$message.success(this.$t('ingest.message.ocrSuccess', {
              length: data.scale_bar_real_length,
              unit: data.scale_bar_unit
            }))
          } else if (data.pixel_detected) {
            this.$message.warning(this.$t('ingest.message.ocrNeedLength'))
          } else {
            this.$message.warning(this.$t('ingest.message.ocrNotFound'))
          }
          row.scaleInfo = { ...(row.scaleInfo || {}), ...data }
        })
        .finally(() => { row.scaleLoading = false })
    },
  }
}
