/**
 * Split out of Statistics.vue: task list, creation, polling, batch delete.
 * Moved without behavior changes; method names unchanged; aggregated by statsMethodsMixin.
 */
export default {
  methods: {

    fetchTasks (page) {
      if (page) this.taskPage = page
      const params = {
        page: this.taskPage,
        page_size: this.taskPageSize
      }
      const kw = (this.taskFilter.keyword || '').trim()
      if (kw) params.keyword = kw
      if (this.taskFilter.status) params.status = this.taskFilter.status
      const aid = (this.form.analysis_task_id || '').trim()
      if (aid) params.analysis_task_id = aid
      this.$api.statistics.listTasks(params)
        .then((r) => {
          const data = (r && r.data) || {}
          this.tasks = data.items || []
          this.taskTotal = data.total || 0
        })
    },
    onStatsTaskSelectionChange (rows) {
      this.selectedStatsTaskIds = (rows || []).map((r) => r.statistics_task_id).filter(Boolean)
    },
    clearStatsSelection () {
      this.selectedStatsTaskIds = []
      const ref = this.$refs.statsTaskTableRef
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    onBatchDeleteStatsTasks () {
      if (!this.selectedStatsTaskIds.length) return
      this.$confirm(
        this.$t('compare.stats.confirmDeleteStats', { count: this.selectedStatsTaskIds.length }),
        this.$t('compare.stats.warnTitle'),
        { type: 'warning' }
      ).then(() => {
        this.statsDeleteLoading = true
        return this.$api.statistics.batchDeleteTasks({
          statistics_task_ids: this.selectedStatsTaskIds
        })
      }).then((r) => {
        const n = (r && r.data && r.data.affected) || 0
        this.$message.success(this.$t('compare.messages.statsDeleted', { n }))
        if (this.taskId && this.selectedStatsTaskIds.indexOf(this.taskId) >= 0) {
          this.taskId = ''
        }
        this.clearStatsSelection()
        this.fetchTasks(this.taskPage)
      }).catch(() => {}).finally(() => { this.statsDeleteLoading = false })
    },
    onTaskSortChange () {
      /* Server-side pagination; column header sorting currently uses the default newest-first order */
    },
    openTask (row) {
      if (!row || !row.statistics_task_id) return
      this.pageTab = 'analysis'
      this.taskId = row.statistics_task_id
      if (row.analysis_task_id) {
        this.form.analysis_task_id = row.analysis_task_id
        this.fetchSourceHints()
      }
      if (row.target_code) {
        this.form.target_codes = String(row.target_code).split(',')
          .map((s) => s.trim()).filter(Boolean)
      }
      this.fetchAll()
      if (this.embedded) {
        this.$emit('summary-created', {
          statistics_task_id: this.taskId,
          analysis_task_id: this.form.analysis_task_id || ''
        })
      }
    },
    onCreate () {
      if (this.creatingSummary) return
      if (!this.form.analysis_task_id) {
        this.$message.warning(this.$t('compare.messages.aiTaskIdRequired'))
        return
      }
      if (!this.form.target_codes || !this.form.target_codes.length) {
        this.$message.warning(this.$t('compare.messages.targetRequired'))
        return
      }
      const codes = this.form.target_codes.slice()
      const statsCfg = { metric: this.metric }
      const editor = this.$refs.statsGroupEditor
      if (editor) {
        const groups = editor.getGroupConfig()
        const hasMembers = groups && Object.keys(groups).some(
          (name) => Array.isArray(groups[name]) && groups[name].length > 0
        )
        if (hasMembers) {
          statsCfg.groups = groups
        }
      }
      const payload = {
        analysis_task_id: this.form.analysis_task_id,
        target_code: codes.join(','),
        filter_config: {
          target_codes: codes,
          min_confidence: this.filterMinConf,
          only_reviewed: !!this.filterOnlyReviewed,
          only_included: true
        },
        statistics_config: statsCfg
      }
      this.creatingSummary = true
      this.createProgressText = this.$t('compare.stats.submitting')
      this.createProgressPercent = 5
      this.pageTab = 'analysis'
      this.objects = []
      this.imageRows = []
      this.sampleRows = []
      this.groupRows = []
      this.outliers = []
      // Async submit: returns statistics_task_id immediately; Celery runs the four-level summary in the background
      this.$api.statistics.submitAsync(payload)
        .then((r) => {
          this.taskId = (r && r.data && r.data.statistics_task_id) || ''
          if (!this.taskId) {
            return Promise.reject(new Error(this.$t('compare.stats.noTaskIdReturned')))
          }
          this.createProgressText = this.$t('compare.stats.progressSubmitted', { id: this.taskId })
          this.createProgressPercent = 15
          this.fetchTasks(1)
          return this.pollStatisticsUntilDone(this.taskId)
        })
        .then(() => {
          this.$message.success(this.$t('compare.messages.summaryDone'))
          this.fetchTasks(1)
          this.$emit('summary-created', {
            statistics_task_id: this.taskId,
            analysis_task_id: this.form.analysis_task_id
          })
          return this.fetchAll()
        })
        .then(() => {
          if (this.taskId && !this.objects.length && !this.imageRows.length) {
            this.$message.warning(this.$t('compare.stats.noObjectsAfterSummary'))
          }
        })
        .catch((err) => {
          const msg = (err && err.message) || this.$t('compare.stats.summaryFailed')
          if (msg.indexOf(this.$t('compare.stats.noTaskIdReturned')) < 0) {
            this.$message.error(msg)
          }
          if (!this.taskId) {
            this.pageTab = 'manage'
          }
        })
        .finally(() => {
          this.creatingSummary = false
          this.createProgressText = ''
          this.createProgressPercent = 0
          this.stopStatsPolling()
        })
    },
    stopStatsPolling () {
      if (this.statsPollTimer) {
        clearInterval(this.statsPollTimer)
        this.statsPollTimer = null
      }
    },
    pollStatisticsUntilDone (statisticsTaskId) {
      const tid = (statisticsTaskId || '').trim()
      if (!tid) return Promise.reject(new Error(this.$t('compare.stats.invalidStatsTaskId')))
      this.stopStatsPolling()
      const tick = () => this.fetchStatisticsTaskStatus(tid)
      return tick().then((row) => {
        const status = (row && row.status) || ''
        if (status === 'completed') {
          this.createProgressPercent = 100
          this.createProgressText = this.$t('compare.stats.progressLoadDetail')
          return row
        }
        if (status === 'failed') {
          return Promise.reject(new Error(this.$t('compare.stats.summaryExecFailed', { id: tid })))
        }
        if (status === 'pending') {
          this.createProgressText = this.$t('compare.stats.summaryQueued', { id: tid })
          this.createProgressPercent = 20
        } else if (status === 'running') {
          this.createProgressText = this.$t('compare.stats.summaryComputing', { id: tid })
          this.createProgressPercent = 45
        }
        return new Promise((resolve, reject) => {
          let attempts = 0
          const maxAttempts = 300
          this.statsPollTimer = setInterval(() => {
            attempts += 1
            tick()
              .then((taskRow) => {
                const st = (taskRow && taskRow.status) || ''
                if (st === 'pending') {
                  this.createProgressText = this.$t('compare.stats.summaryQueued', { id: tid })
                  this.createProgressPercent = Math.min(40, 15 + attempts)
                } else if (st === 'running') {
                  this.createProgressText = this.$t('compare.stats.summaryComputing', { id: tid })
                  this.createProgressPercent = Math.min(90, 40 + attempts)
                }
                if (st === 'completed') {
                  this.stopStatsPolling()
                  this.createProgressPercent = 100
                  this.createProgressText = this.$t('compare.stats.progressLoadDetail')
                  resolve(taskRow)
                } else if (st === 'failed') {
                  this.stopStatsPolling()
                  reject(new Error(this.$t('compare.stats.summaryExecFailed', { id: tid })))
                } else if (attempts >= maxAttempts) {
                  this.stopStatsPolling()
                  reject(new Error(this.$t('compare.stats.summaryTimeout')))
                }
              })
              .catch((err) => {
                this.stopStatsPolling()
                reject(err)
              })
          }, 2000)
        })
      })
    },
    fetchStatisticsTaskStatus (statisticsTaskId) {
      return this.$api.statistics.listTasks({
        keyword: statisticsTaskId,
        page: 1,
        page_size: 5
      }).then((r) => {
        const items = (r && r.data && r.data.items) || []
        const hit = items.find((t) => t.statistics_task_id === statisticsTaskId)
        return hit || { statistics_task_id: statisticsTaskId, status: 'pending' }
      })
    },
  }
}
