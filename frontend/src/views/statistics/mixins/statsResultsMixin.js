/**
 * Statistics results: detail fetching, export, tests, PCA.
 */
import { openMediaDownload } from '../../../utils/download.js'

export default {
  methods: {

    fetchAll () {
      if (!this.taskId) return Promise.resolve()
      this.summaryLoading = true
      return Promise.all([
        this.$api.statistics.objects(this.taskId, { page_size: 500 })
          .then((r) => { this.objects = (r && r.data && r.data.items) || [] }),
        this.$api.statistics.imageSummary(this.taskId)
          .then((r) => { this.imageRows = (r && r.data) || [] }),
        this.$api.statistics.sampleSummary(this.taskId)
          .then((r) => { this.sampleRows = (r && r.data) || [] }),
        this.$api.statistics.groupSummary(this.taskId)
          .then((r) => { this.groupRows = (r && r.data) || [] }),
        this.$api.statistics.outliers(this.taskId, 3.5)
          .then((r) => { this.outliers = (r && r.data) || [] })
      ]).finally(() => { this.summaryLoading = false })
    },
    onExport () {
      this.$api.statistics.exportExcel(this.taskId, 'all', true)
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.messages.downloadStarted', { path: data.file_path }))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
    },
    onExportCsv () {
      this.$api.statistics.exportCsv(this.taskId, 'all')
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.messages.downloadStarted', { path: data.file_path }))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
    },
    goCompare () {
      if (this.embedded) {
        if (!this.taskId) {
          this.$message.warning(this.$t('compare.messages.selectSummaryFirst'))
          return
        }
        this.$emit('start-compare', {
          statistics_task_id: this.taskId,
          analysis_task_id: this.form.analysis_task_id || ''
        })
        return
      }
      const query = { tab: 'result', statistics_task_id: this.taskId }
      if (this.form.analysis_task_id) {
        query.analysis_task_id = this.form.analysis_task_id
      }
      this.$router.push({ path: '/compare', query })
    },

    // ===== Significance test =====
    onRunTests () {
      if (!this.taskId) return
      if (!this.testForm.methods || !this.testForm.methods.length) {
        this.$message.warning(this.$t('compare.messages.selectMethods'))
        return
      }
      this.testLoading = true
      this.$api.statistics.runTests(this.taskId, {
        metric_name: this.testForm.metric_name,
        methods: this.testForm.methods,
        adjust_method: this.testForm.adjust_method,
        class_name: this.testForm.class_name || undefined,
        level: this.testForm.level,
        summary_stat: this.testForm.summary_stat
      }).then((r) => { this.testResult = (r && r.data) || null })
        .catch(() => { this.testResult = null })
        .finally(() => { this.testLoading = false })
    },
    onPcaCluster () {
      if (!this.taskId) {
        this.$message.warning(this.$t('compare.messages.selectStatsTask'))
        return
      }
      this.pcaLoading = true
      this.$api.statistics.pcaCluster(this.taskId, {
        n_clusters: this.pcaForm.n_clusters
      })
        .then((r) => { this.pcaResult = (r && r.data) || null })
        .catch(() => { this.pcaResult = null })
        .finally(() => { this.pcaLoading = false })
    }
  }
}
