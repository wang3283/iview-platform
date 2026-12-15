import { openBlobDownload } from '../../../utils/download.js'

export default {
  methods: {
    /**
     * Batch-export the selected history records as ZIP.
     *
     * Parameters:
     *   none
     */
    exportSelectedHistoryJobs() {
      const selected = this.reconstruction3d.historySelected || []
      if (!selected.length) {
        return
      }
      const names = selected.map((item) => item.jobName)
      this.reconstruction3d.historyExporting = true
      return this.sbfsem.reconstruction.exportJobs(names)
        .then((response) => {
          const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
          const filename = `recon-export-${stamp}.zip`
          openBlobDownload(response.data, filename)
          this.$message.success(this.$t('sbfsem.messages.historyExported', { count: names.length }))
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.messages.exportFailed'))
        })
        .finally(() => {
          this.reconstruction3d.historyExporting = false
        })
    },

    /**
     * Resolve the directory name of the reconstruction job that can currently be exported.
     *
     * Parameters:
     *   none
     */
    resolveCurrentExportJobName() {
      const active = String(this.reconstruction3d.activeJobName || '').trim()
      if (active) {
        return active
      }
      const result = this.reconstruction3d.lastResult || {}
      const jobName = String(result.jobName || result.job_name || '').trim()
      if (jobName) {
        return jobName
      }
      if (result.preview || !active) {
        return '_preview'
      }
      return ''
    },

    /**
     * Export the given reconstruction job directory as ZIP (including _preview).
     *
     * Parameters:
     *   jobName: job directory name
     */
    exportReconstructionJobZip(jobName) {
      const name = String(jobName || '').trim()
      if (!name) {
        this.$message.warning(this.$t('sbfsem.reconstructionDownload.noJob'))
        return Promise.resolve(false)
      }
      this.reconstruction3d.jobExporting = true
      this.reconstruction3d.jobExportingName = name
      return this.sbfsem.reconstruction.exportJob(name)
        .then((response) => {
          const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
          const safeName = name.replace(/[^\w.-]+/g, '_')
          const filename = `recon-${this.stackId}-${safeName}-${stamp}.zip`
          openBlobDownload(response.data, filename)
          this.$message.success(this.$t('sbfsem.reconstructionDownload.exportSuccess', { jobName: name }))
          return true
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.reconstructionDownload.exportFailed'))
          return false
        })
        .finally(() => {
          this.reconstruction3d.jobExporting = false
          this.reconstruction3d.jobExportingName = ''
        })
    },

    /**
     * Export the current preview or a historical reconstruction job as ZIP.
     *
     * Parameters:
     *   none
     */
    exportCurrentReconstructionJob() {
      const jobName = this.resolveCurrentExportJobName()
      if (!jobName) {
        this.$message.warning(this.$t('sbfsem.reconstructionDownload.noJob'))
        return Promise.resolve(false)
      }
      return this.exportReconstructionJobZip(jobName)
    },

    /**
     * Write the missing label.tif / labels.ome.zarr of the current job and refresh the manifest.
     */
    exportCurrentLabelFormats() {
      const jobName = this.resolveCurrentExportJobName()
      if (!jobName) {
        this.$message.warning(this.$t('sbfsem.reconstructionDownload.noJob'))
        return Promise.resolve(false)
      }
      this.reconstruction3d.labelExporting = true
      return this.sbfsem.reconstruction.exportJobLabels(jobName)
        .then((response) => {
          const manifest = response.data || response
          if (manifest && typeof manifest === 'object') {
            this.reconstruction3d.lastResult = manifest
            if (manifest.jobName) {
              this.reconstruction3d.activeJobName = manifest.jobName
            }
          }
          this.$message.success(this.$t('sbfsem.reconstructionDownload.labelExportSuccess', { jobName }))
          return true
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.reconstructionDownload.labelExportFailed'))
          return false
        })
        .finally(() => {
          this.reconstruction3d.labelExporting = false
        })
    },

    /**
     * Export the Fiji/Blender/Imaris-compatible data package of the current job.
     */
    exportCurrentExternalToolsPackage() {
      const jobName = this.resolveCurrentExportJobName()
      if (!jobName) {
        this.$message.warning(this.$t('sbfsem.reconstructionDownload.noJob'))
        return Promise.resolve(false)
      }
      this.reconstruction3d.externalExporting = true
      return this.sbfsem.reconstruction.exportExternalTools(jobName)
        .then((response) => {
          const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
          const safeName = jobName.replace(/[^\w+-]+/g, '_')
          const filename = `external-${this.stackId}-${safeName}-${stamp}.zip`
          openBlobDownload(response.data, filename)
          this.$message.success(this.$t('sbfsem.reconstructionDownload.externalExportSuccess', { jobName }))
          return true
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.reconstructionDownload.externalExportFailed'))
          return false
        })
        .finally(() => {
          this.reconstruction3d.externalExporting = false
        })
    },

    /**
     * Export the napari data package of the current job as ZIP.
     */
    exportCurrentNapariPackage() {
      const jobName = this.resolveCurrentExportJobName()
      if (!jobName) {
        this.$message.warning(this.$t('sbfsem.reconstructionDownload.noJob'))
        return Promise.resolve(false)
      }
      this.reconstruction3d.napariExporting = true
      return this.sbfsem.reconstruction.exportNapariPackage(jobName)
        .then((response) => {
          const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
          const safeName = jobName.replace(/[^\w+-]+/g, '_')
          const filename = `napari-${this.stackId}-${safeName}-${stamp}.zip`
          openBlobDownload(response.data, filename)
          this.$message.success(this.$t('sbfsem.reconstructionDownload.napariExportSuccess', { jobName }))
          return true
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.reconstructionDownload.napariExportFailed'))
          return false
        })
        .finally(() => {
          this.reconstruction3d.napariExporting = false
        })
    },

    /**
     * Export the label-level statistics CSV of the current reconstruction result.
     */
    exportCurrentReconstructionStatisticsCsv () {
      const rows = this.reconstructionResultMeshes || []
      if (!rows.length) {
        this.$message.warning(this.$t('sbfsem.messages.noStatsToExport'))
        return
      }
      const headers = [
        'label_id', 'label_name', 'slice_count',
        'volume_um3', 'surface_area_um2', 'foreground_voxels',
        'vertex_count', 'face_count'
      ]
      const escapeCsv = (value) => {
        const text = value == null ? '' : String(value)
        if (/[",\n]/.test(text)) {
          return `"${text.replace(/"/g, '""')}"`
        }
        return text
      }
      const lines = [headers.join(',')]
      rows.forEach((row) => {
        const m = row.measurements || {}
        lines.push([
          row.labelId,
          escapeCsv(row.labelName),
          row.sliceCount,
          m.volumeUm3,
          m.surfaceAreaUm2,
          m.foregroundVoxels,
          m.vertexCount,
          m.faceCount
        ].join(','))
      })
      const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
      const jobName = this.reconstruction3d.activeJobName || 'preview'
      openBlobDownload(blob, `${this.stackId}_${jobName}_statistics.csv`)
    },

    /**
     * Open statistics.csv from the manifest (if generated).
     */
    openReconstructionStatisticsFile () {
      const result = this.reconstruction3d.lastResult
      const csvUrl = result && result.files && result.files.statisticsCsv
      if (!csvUrl) {
        this.exportCurrentReconstructionStatisticsCsv()
        return
      }
      window.open(csvUrl, '_blank')
    },

    /**
     * Open statistics.xlsx from the manifest (if generated).
     */
    openReconstructionStatisticsXlsx () {
      const result = this.reconstruction3d.lastResult
      const xlsxUrl = result && result.files && result.files.statisticsXlsx
      if (!xlsxUrl) {
        this.$message.warning(this.$t('sbfsem.messages.noStatisticsXlsx'))
        return
      }
      window.open(xlsxUrl, '_blank')
    },
  }
}

