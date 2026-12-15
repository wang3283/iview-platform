/**
 * Standalone annotation import (standalone label), split out of Ingest.vue.
 * Method names unchanged; aggregated by ingestMethodsMixin.
 */
export default {
  methods: {
    resolveStandaloneBatchIds () {
      const ids = []
      this.standaloneBatchIds.forEach((key) => {
        String(key).split('|').forEach((bid) => {
          if (bid) ids.push(bid)
        })
      })
      return [...new Set(ids)]
    },
    startStandaloneLabelImport (row) {
      if (!row || !row.batch_id) return
      this.pageTab = 'label'
      const table = this.$refs.historyTable
      if (table) {
        table.clearSelection()
        table.toggleRowSelection(row, true)
      } else {
        this.standaloneBatchIds = [row.batch_id]
      }
      this.scrollToStandaloneImport()
    },
    onStandaloneLabelFileChange (file, fileList) {
      this.standaloneLabelFileList = fileList || []
    },
    onStandaloneLabelFileRemove (file, fileList) {
      this.standaloneLabelFileList = fileList || []
    },
    onStandaloneImportLabels () {
      const batchIds = this.resolveStandaloneBatchIds()
      const files = (this.standaloneLabelFileList || []).map((f) => f.raw).filter(Boolean)
      if (!batchIds.length || !files.length) {
        this.$message.warning(this.$t('ingest.message.standaloneNeedBatchAndFile'))
        return
      }
      this.standaloneLabelImporting = true
      const opts = {
        task_name: this.standaloneLabelTaskName || this.$t('ingest.defaultLabelTask'),
        target_codes: this.standaloneLabelTargetCodes || ''
      }
      let chain = Promise.resolve(null)
      files.forEach((file) => {
        chain = chain.then(() => {
          return this.$api.ingest.importLabelsForBatch(file, batchIds, opts).then((resp) => {
            const data = (resp && resp.data) || {}
            this.showLabelImportResult(data)
            return data
          })
        })
      })
      chain
        .then(() => {
          this.standaloneLabelFileList = []
          this.loadUploadHistory()
        })
        .catch((err) => {
          const data = (err && err.response && err.response.data) || {}
          const msg = data.message || data.detail || (err && err.message)
            || this.$t('ingest.message.standaloneImportFailed')
          this.$message.error(msg)
        })
        .finally(() => { this.standaloneLabelImporting = false })
    },
  }
}
