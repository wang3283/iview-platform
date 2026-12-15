/**
 * Split out of Annotation.vue: training / evaluation / publishing.
 * Moved without behavior change; method names are unchanged, aggregated by annotationListMethodsMixin.
 */
import { formatUserWithName } from '../../../utils/userDisplay.js'

export default {
  methods: {
    onApproveTraining (taskId, approved) {
      const tip = approved
        ? this.$t('annotation.confirm.approveTraining')
        : this.$t('annotation.confirm.rejectTraining')
      this.$confirm(tip, this.$t('annotation.confirm.reviewTitle'), { type: approved ? 'info' : 'warning' })
        .then(() => {
          return this.$api.annotation.approveTraining(taskId, approved)
        })
        .then((r) => {
          const d = (r && r.data) || {}
          this.$message.success(approved
            ? this.$t('annotation.messages.approved', { status: d.status })
            : this.$t('annotation.messages.rejected'))
          this.fetchTasks()
          if (approved) {
            this.applyDatasetPrefillFromTask(taskId, d)
          }
        })
        .catch((err) => {
          if (err !== 'cancel') {
            this.$message.error(this.$t('annotation.messages.adminRequired'))
          }
        })
    },
    useDatasetForTrain (row) {
      if (!row) return
      this.trainForm.dataset_id = row.dataset_id
      this.datasetDetailDrawer = false
      this.pageTab = 'training'
      this.openTrainDialog()
    },
    openTrainDialog () {
      this.loadTrainDatasetOptions()
      this.trainFrameworkPicker = true
    },
    onTrainFrameworkPick (framework) {
      this.trainFramework = framework || 'yolo26'
      this.trainDialog = true
    },
    onTrainDialogVisible (visible) {
      this.trainDialog = visible
      if (!visible) {
        this.trainFramework = 'yolo26'
      }
    },
    goCreateStatistics (taskId) {
      if (!taskId) return
      this.$router.push({
        path: '/compare',
        query: {
          annotation_task_id: taskId
        }
      })
    },
    // ===== Training =====
    fetchTrainings (page) {
      if (page) this.trainPage = page
      const keepIds = this.selectedTrainingIds.slice()
      const sortMap = {
        training_id: 'created_at',
        created_at: 'created_at',
        model_name: 'model_name',
        status: 'status',
        started_time: 'started_time',
        finished_time: 'finished_time'
      }
      const params = {
        page: this.trainPage,
        page_size: this.trainPageSize,
        sort_by: sortMap[this.trainSort.prop] || this.trainSort.prop || 'created_at',
        sort_order: this.trainSort.order === 'ascending' ? 'asc' : 'desc'
      }
      const kw = (this.trainFilter.keyword || '').trim()
      if (kw) params.keyword = kw
      if (this.trainFilter.status) params.status = this.trainFilter.status
      const mt = (this.trainFilter.model_type || '').trim()
      if (mt) params.model_type = mt
      this.trainingSelectionRestoring = true
      this.$api.annotation.listTrainings(params)
        .then((r) => {
          const d = (r && r.data) || {}
          this.trainings = d.items || []
          this.trainTotal = d.total || 0
          this.selectedTrainingIds = keepIds
          this.$nextTick(() => {
            this.restoreTrainingTableSelection()
            this.trainingSelectionRestoring = false
          })
        })
        .catch(() => {
          this.trainingSelectionRestoring = false
        })
    },
    restoreTrainingTableSelection () {
      const ids = this.selectedTrainingIds || []
      if (!ids.length) return
      const table = this.resolveShellRef('trainingTableRef')
      if (!table || !table.toggleRowSelection) return
      const idSet = new Set(ids)
      this.trainings.forEach((row) => {
        if (idSet.has(row.training_id)) {
          table.toggleRowSelection(row, true)
        }
      })
    },
    onTrainingSortChange ({ prop, order }) {
      this.trainSort.prop = prop || 'created_at'
      this.trainSort.order = order || 'descending'
      this.clearTrainingSelection()
      this.fetchTrainings(1)
    },
    onTrainingSelectionChange (rows) {
      if (this.trainingSelectionRestoring) return
      this.selectedTrainingIds = (rows || []).map((r) => r.training_id).filter(Boolean)
    },
    clearTrainingSelection () {
      this.selectedTrainingIds = []
      const ref = this.resolveShellRef('trainingTableRef')
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    trainingCanPublish (row) {
      if (!row || row.status !== 'completed') return false
      const mid = row.model_id || row.output_model_id
      if (!mid) return false
      return row.model_published !== true
    },
    trainingIsPublished (row) {
      if (!row || row.status !== 'completed') return false
      const mid = row.model_id || row.output_model_id
      return !!mid && row.model_published === true
    },
    formatTrainingCreator (row) {
      if (!row) return '—'
      return formatUserWithName(
        row.creator_username,
        row.creator_full_name,
        row.created_by,
        this.$i18n && this.$i18n.locale
      )
    },
    onBatchDeleteTrainings () {
      if (!this.selectedTrainingIds.length) return
      this.$confirm(
        this.$t('annotation.training.deleteConfirm', { count: this.selectedTrainingIds.length }),
        this.$t('annotation.training.deleteConfirmTitle'),
        { type: 'warning' }
      ).then(() => {
        this.trainDeleteLoading = true
        return this.$api.annotation.batchDeleteTrainings({
          training_ids: this.selectedTrainingIds
        })
      }).then((r) => {
        const d = (r && r.data) || {}
        const n = d.affected || 0
        const skipped = d.skipped || []
        if (skipped.length) {
          this.$message.warning(this.$t('annotation.training.deletePartial', {
            n,
            skipped: skipped.length
          }))
        } else {
          this.$message.success(this.$t('annotation.training.deleteDone', { n }))
        }
        this.clearTrainingSelection()
        this.fetchTrainings()
      }).catch((err) => {
        if (err !== 'cancel') this.fetchTrainings()
      }).finally(() => { this.trainDeleteLoading = false })
    },
    trainStatusType (s) {
      if (s === 'completed') return 'success'
      if (s === 'running') return 'warning'
      if (s === 'failed' || s === 'rejected') return 'danger'
      if (s === 'pending_approval') return 'info'
      if (s === 'cancelled') return 'regular'
      return 'info'
    },
    trainStatusLabel (s) {
      const map = {
        pending_approval: this.$t('annotation.trainStatus.pending_approval'),
        pending: this.$t('annotation.trainStatus.pending'),
        running: this.$t('annotation.trainStatus.running'),
        completed: this.$t('annotation.trainStatus.completed'),
        failed: this.$t('annotation.trainStatus.failed'),
        cancelled: this.$t('annotation.trainStatus.cancelled'),
        rejected: this.$t('annotation.trainStatus.rejected')
      }
      return map[s] || s || '-'
    },
    onTrainSubmit (payload) {
      this.trainLoading = true
      this.$api.annotation.validateDatasetForTraining(payload.dataset_id)
        .then((r) => {
          const check = (r && r.data) || {}
          if (!check.ready) {
            return this.showAnnotationIncompletePrompt(check)
          }
          return true
        })
        .then((proceed) => {
          if (!proceed) return null
          return this.$api.annotation.startTraining(payload)
        })
        .then((r) => {
          if (!r) return
          const tid = (r && r.data && r.data.training_id) || ''
          this.$message.success(this.$t('annotation.messages.trainStarted', { id: tid }))
          this.trainDialog = false
          this.trainFramework = 'yolo26'
          this.fetchTrainings()
          if (tid) {
            this.openTrainStatus(tid)
          }
        })
        .catch((err) => {
          const detail = err && err.response && err.response.data && err.response.data.detail
          if (detail && detail.ready === false) {
            this.showAnnotationIncompletePrompt(detail)
          }
        })
        .finally(() => { this.trainLoading = false })
    },
    /** Progress bar percentage: prefer current_epoch/total_epochs, so progress=1 is not read as 100% */
    trainProgressPct (row) {
      const cur = Number(row && row.current_epoch)
      const tot = Number(row && row.total_epochs)
      if (Number.isFinite(cur) && Number.isFinite(tot) && tot > 0) {
        return Math.round(Math.min(100, Math.max(0, (cur / tot) * 100)))
      }
      const p = Number(row && row.progress)
      if (!Number.isFinite(p)) return 0
      // The backend returns 0~1 by convention; occasional 0~100 is tolerated
      const pct = p <= 1 ? p * 100 : p
      return Math.round(Math.min(100, Math.max(0, pct)))
    },
    openTrainStatus (trainingId) {
      this.trainStatusDrawer = true
      this.refreshTrainStatusDetail(trainingId)
    },
    /** Poll training details and logs (drawer open and task in progress) */
    startTrainDetailPoll () {
      this.stopTrainDetailPoll()
      this.trainDetailPollTimer = setInterval(() => {
        this.refreshTrainStatusDetail()
      }, 2000)
    },
    stopTrainDetailPoll () {
      if (this.trainDetailPollTimer) {
        clearInterval(this.trainDetailPollTimer)
        this.trainDetailPollTimer = null
      }
    },
    refreshTrainStatusDetail (trainingId) {
      const tid = trainingId
        || (this.trainStatus && this.trainStatus.training_id)
      if (!tid) return
      this.$api.annotation.trainingStatus(tid)
        .then((r) => {
          this.trainStatus = (r && r.data) || null
          const st = this.trainStatus && this.trainStatus.status
          if (st && !['pending', 'running'].includes(st)) {
            this.fetchTrainings()
          }
        })
        .catch(() => {})
    },
    onCancelTraining (trainingId) {
      if (!trainingId) return
      this.$confirm(
        this.$t('annotation.training.cancelConfirm'),
        this.$t('annotation.training.cancel'),
        { type: 'warning' }
      ).then(() => {
        this.trainCancelLoading = trainingId
        return this.$api.annotation.cancelTraining(trainingId)
      }).then(() => {
        this.$message.success(this.$t('annotation.training.cancelDone'))
        this.fetchTrainings()
        if (this.trainStatus && this.trainStatus.training_id === trainingId) {
          this.openTrainStatus(trainingId)
        }
      }).catch((err) => {
        if (err !== 'cancel') {
          this.fetchTrainings()
        }
      }).finally(() => {
        if (this.trainCancelLoading === trainingId) {
          this.trainCancelLoading = ''
        }
      })
    },
    onPublishFromTraining ({ model_id, description }) {
      if (!model_id) return
      this.publishLoading = true
      this.$api.annotation.publishModel(model_id, true, description)
        .then((r) => {
          const d = (r && r.data) || {}
          const xal = d.xal_sync
          let msg = this.$t('annotation.messages.publishDone')
          if (xal && xal.xal_server_model_id && !xal.error && !xal.skipped) {
            msg = this.$t('annotation.messages.publishDoneXalReload')
          } else if (xal && (xal.error || xal.skipped)) {
            msg = this.$t('annotation.messages.publishDoneXalPending')
          }
          this.$message.success(msg)
          this.openTrainStatus(this.trainStatus.training_id)
          this.fetchTrainings()
        })
        .catch(() => {})
        .finally(() => { this.publishLoading = false })
    },
    onEvaluateFromTraining () {
      const mid = this.trainStatus && (this.trainStatus.model_id || this.trainStatus.output_model_id)
      if (mid) this.openModelDrawer(mid)
    },
    // ===== Model evaluation / publishing =====
    openModelDrawer (modelId) {
      this.modelDrawer = true
      this.modelInfo = { model_id: modelId }
      this.onEvaluate(modelId)
    },
    onEvaluate (modelId) {
      const mid = typeof modelId === 'string' ? modelId
        : (this.modelInfo && this.modelInfo.model_id)
      if (!mid) return
      this.evalLoading = true
      this.$api.annotation.evaluateModel(mid)
        .then((r) => { this.modelInfo = (r && r.data) || this.modelInfo })
        .catch(() => {})
        .finally(() => { this.evalLoading = false })
    },
    /** Re-evaluate the model in the current drawer on all test set images */
    onRunEvaluate () {
      const mid = this.modelInfo && this.modelInfo.model_id
      if (!mid) return
      this.evalLoading = true
      this.$api.annotation.runModelEvaluation(mid)
        .then((r) => { this.modelInfo = (r && r.data) || this.modelInfo })
        .catch(() => {})
        .finally(() => { this.evalLoading = false })
    },
    onPublish (flag) {
      const mid = this.modelInfo && this.modelInfo.model_id
      if (!mid) return
      const desc = (this.modelPublishDescription || this.modelInfo.description || '').trim()
      if (flag && desc.length < 8) {
        this.$message.warning(this.$t('annotation.yolo26.descriptionRequired'))
        return
      }
      this.publishLoading = true
      this.$api.annotation.publishModel(mid, flag, flag ? desc : null)
        .then((r) => {
          if (!flag) {
            this.$message.success(this.$t('annotation.messages.unpublishDone'))
          } else {
            const d = (r && r.data) || {}
            const xal = d.xal_sync
            let msg = this.$t('annotation.messages.publishDone')
            if (xal && xal.xal_server_model_id && !xal.error && !xal.skipped) {
              msg = this.$t('annotation.messages.publishDoneXalReload')
            } else if (xal && (xal.error || xal.skipped)) {
              msg = this.$t('annotation.messages.publishDoneXalPending')
            }
            this.$message.success(msg)
          }
          this.onEvaluate(mid)
          this.fetchTrainings()
        })
        .catch(() => {})
        .finally(() => { this.publishLoading = false })
    },
  }
}
