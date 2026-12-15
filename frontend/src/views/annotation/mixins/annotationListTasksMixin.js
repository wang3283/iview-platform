/**
 * Split out of Annotation.vue: task list / create / conflicts / import.
 * Moved without behavior change; method names unchanged, aggregated by annotationListMethodsMixin.
 */
import { openBlobDownload } from '../../../utils/download.js'
import { normalizeTargetCodes } from '../../../utils/targetCode.js'
import { annotationTaskStatusLabel } from '../../../utils/annotationI18n.js'
import { getCurrentUser } from '../../../utils/auth.js'
import { defaultQuickTaskName } from '../../../utils/quickAnnotation.js'
import { formatUserWithName } from '../../../utils/userDisplay.js'

export default {
  methods: {
    formatDatetime (val) {
      if (!val) return '—'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    formatTaskCreator (row) {
      if (!row) return '—'
      return formatUserWithName(
        row.creator_username,
        row.creator_full_name,
        row.creator_id,
        this.$i18n && this.$i18n.locale
      )
    },
    formatTaskAnnotator (row) {
      if (!row) return '—'
      return formatUserWithName(
        row.annotator_username,
        row.annotator_full_name,
        row.annotator_id,
        this.$i18n && this.$i18n.locale
      )
    },
    fetchTasks (page) {
      if (page) this.taskPage = page
      const params = {
        page: this.taskPage,
        page_size: this.taskPageSize,
        sort_by: this.taskSort.prop || 'created_at',
        sort_order: this.taskSort.order === 'ascending' ? 'asc' : 'desc'
      }
      const routeImageId = this.$route.query.image_id
      if (routeImageId && !this.listAllTasks) {
        params.image_id = String(routeImageId)
        params.scope = 'all'
      } else {
        params.scope = this.taskListScope
      }
      const kw = (this.taskFilter.keyword || '').trim()
      if (kw) params.keyword = kw
      if (this.taskFilter.status) params.status = this.taskFilter.status
      this.$api.annotation.listTasks(params)
        .then((r) => {
          const data = (r && r.data) || {}
          this.tasks = data.items || []
          this.taskTotal = data.total || 0
          this.refreshAllTaskProgress()
        })
        .catch(() => {})
    },
    onTaskScopeChange () {
      this.taskFilter.status = ''
      this.clearTaskSelection()
      this.fetchTasks(1)
    },
    onTaskSortChange ({ prop, order }) {
      const sortMap = {
        task_id: 'created_at'
      }
      this.taskSort.prop = sortMap[prop] || prop || 'created_at'
      this.taskSort.order = order || 'descending'
      this.fetchTasks(1)
    },
    onTaskSelectionChange (rows) {
      this.selectedTaskIds = (rows || []).map((r) => r.task_id).filter(Boolean)
    },
    clearTaskSelection () {
      this.selectedTaskIds = []
      const ref = this.resolveShellRef('taskTableRef')
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    onBatchDeleteTasks () {
      if (!this.selectedTaskIds.length) return
      this.$confirm(
        this.$t('annotation.confirm.deleteTasks', { count: this.selectedTaskIds.length }),
        this.$t('annotation.confirm.deleteTasksTitle'),
        { type: 'warning' }
      ).then(() => {
        this.taskDeleteLoading = true
        return this.$api.annotation.batchDeleteTasks({ task_ids: this.selectedTaskIds })
      }).then((r) => {
        const d = (r && r.data) || {}
        const n = d.affected || 0
        const skipped = d.skipped || []
        const denied = d.denied || []
        if (skipped.length || denied.length) {
          this.$message.warning(this.$t('annotation.messages.tasksDeletedPartialDenied', {
            n,
            skipped: skipped.length,
            denied: denied.length
          }))
        } else {
          this.$message.success(this.$t('annotation.messages.tasksDeleted', { n }))
        }
        this.clearTaskSelection()
        this.fetchTasks()
      }).catch(() => {}).finally(() => { this.taskDeleteLoading = false })
    },
    refreshAllTaskProgress () {
      const ids = (this.tasks || []).map((t) => t.task_id).slice(0, 20)
      ids.forEach((tid) => {
        this.$api.annotation.taskProgress(tid)
          .then((r) => {
            const d = (r && r.data) || {}
            this.taskProgressMap = {
              ...this.taskProgressMap,
              [tid]: `${d.labeled || 0}/${d.total || 0}`
            }
          })
          .catch(() => {})
      })
    },
    taskProgressText (taskId) {
      return this.taskProgressMap[taskId] || '-'
    },
    reloadDictTarget () {
      this.$api.system.listTargetType().then((r) => { this.dictTarget = r.data || [] })
    },
    applyPickedImageIds (ids) {
      const unique = [...new Set((ids || []).map((s) => String(s || '').trim()).filter(Boolean))]
      this.form.image_ids_text = unique.join(', ')
      if (unique.length > 1 && (!this.form.task_name || this.form.task_name === this.$t('annotation.defaults.taskName'))) {
        this.form.task_name = defaultQuickTaskName('', unique.length)
      }
    },
    openImagePicker () {
      const ref = this.resolveShellRef('imagePickDialog')
      if (!ref || !ref.start) {
        this.$message.error(this.$t('annotation.messages.imagePickerUnavailable'))
        return
      }
      const current = this.form.image_ids_text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
      ref.start({ initialIds: current })
        .then((ids) => {
          if (ids && ids.length) {
            this.applyPickedImageIds(ids)
          }
        })
    },
    goImageDbForPick () {
      this.$router.push({ path: '/image-db', query: { pick_for: 'annotation' } })
    },
    onCreate () {
      const ids = this.form.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) {
        this.$message.warning(this.$t('annotation.messages.imageIdsRequired'))
        return
      }
      const codes = normalizeTargetCodes(this.form.target_codes_arr)
      if (!codes.length) {
        this.$message.warning(this.$t('annotation.messages.targetRequired'))
        return
      }
      if (this.form.run_prelabel_after_create && this.form.annotation_type === 'classification') {
        this.$message.warning(this.$t('annotation.messages.classificationNoPrelabel'))
        return
      }
      if (this.form.run_prelabel_after_create && !this.xalServerReady && !this.form.prelabel_model_id) {
        this.$message.warning(this.$t('annotation.messages.xalNotReady'))
        return
      }
      this.createLoading = true
      const me = getCurrentUser() || {}
      this.$api.annotation.createTask({
        task_name: this.form.task_name,
        image_ids: ids,
        target_codes: codes.join(','),
        annotation_type: this.form.annotation_type,
        enable_ai_prelabel: this.form.run_prelabel_after_create,
        pretrained_model_id: this.form.prelabel_model_id || null,
        // Default the current user as annotator, to avoid "unassigned" and a blank operator
        annotator_id: me.user_id || null
      }).then((r) => {
        const taskId = (r && r.data && r.data.task_id) || ''
        this.$api.system.ensureTargetTypes(codes).catch(() => {})
        this.reloadDictTarget()
        if (!this.form.run_prelabel_after_create || !taskId) {
          this.$message.success(this.$t('annotation.messages.taskCreated'))
          this.fetchTasks()
          return
        }
        return this.$api.annotation.prelabel({
          annotation_task_id: taskId,
          model_id: this.form.prelabel_model_id || undefined,
          backend: 'auto'
        }).then((pr) => {
          const d = (pr && pr.data) || {}
          const backendLabel = d.backend === 'xal_server'
            ? this.$t('annotation.messages.prelabelBackendXal')
            : this.$t('annotation.messages.prelabelBackendLocal')
          this.$message.success(this.$t('annotation.messages.taskCreated'))
          this.$message.success(this.$t('annotation.messages.prelabelSubmitted', { backend: backendLabel }))
          this.fetchTasks()
        }).catch(() => {
          this.$message.success(this.$t('annotation.messages.taskCreated'))
          this.$message.warning(this.$t('annotation.messages.prelabelFailed'))
          this.fetchTasks()
        })
      }).catch(() => {}).finally(() => { this.createLoading = false })
    },
    onEdit (taskId) {
      this.$router.push(`/annotation/${taskId}`)
    },
    onTaskMore (command, row) {
      if (!row || !row.task_id) return
      const tid = row.task_id
      if (command === 'import') this.openImport(tid, 'xal')
      else if (command === 'coco_import') this.openImport(tid, 'coco')
      else if (command === 'coco_export') this.onCocoExport(tid)
      else if (command === 'conflict') this.openConflictDrawer(tid)
    },
    // Export COCO JSON
    onCocoExport (taskId) {
      this.$api.annotation.cocoExport(taskId).then((resp) => {
        const blob = resp && resp.data
        if (openBlobDownload(blob, `${taskId}-coco.json`)) {
          this.$message.success(this.$t('annotation.messages.cocoDownloading'))
        }
      })
    },
    openConflictDrawer (taskId) {
      this.conflictTaskId = taskId
      this.conflictDrawer = true
      this.refreshConflicts()
    },
    refreshConflicts () {
      if (!this.conflictTaskId) return
      this.conflictLoading = true
      this.$api.annotation.taskConflicts(this.conflictTaskId)
        .then((r) => {
          const d = (r && r.data) || {}
          this.conflictItems = d.conflicts || []
          this.conflictTotal = d.total || 0
          this.conflictIouThreshold = d.iou_threshold || 0.5
        })
        .catch(() => {
          this.conflictItems = []
          this.conflictTotal = 0
        })
        .finally(() => { this.conflictLoading = false })
    },
    onMergeAllConflicts () {
      if (!this.conflictTaskId || this.conflictMergeLoading) return
      this.conflictMergeLoading = true
      this.$api.annotation.mergeConflicts(this.conflictTaskId, {
        strategy: this.conflictMergeStrategy
      })
        .then((r) => {
          const d = (r && r.data) || {}
          this.$message.success(this.$t('annotation.messages.merged', {
            merged: d.merged || 0,
            remaining: d.remaining_conflicts || 0
          }))
          this.refreshConflicts()
          this.refreshAllTaskProgress()
        })
        .finally(() => { this.conflictMergeLoading = false })
    },
    onMergeConflictPick (row, winnerObjectId) {
      if (!this.conflictTaskId || this.conflictMergeLoading) return
      this.conflictMergeLoading = true
      this.$api.annotation.mergeConflicts(this.conflictTaskId, {
        strategy: 'manual',
        conflict_ids: [row.conflict_id],
        winner_object_id: winnerObjectId
      })
        .then((r) => {
          const d = (r && r.data) || {}
          this.$message.success(this.$t('annotation.messages.mergedShort', {
            remaining: d.remaining_conflicts || 0
          }))
          this.refreshConflicts()
          this.refreshAllTaskProgress()
        })
        .finally(() => { this.conflictMergeLoading = false })
    },
    openImport (taskId, mode) {
      this.xalImportTaskId = taskId
      this.importMode = (mode === 'coco') ? 'coco' : 'xal'
      this.xalImportDialog = true
    },
    onImportFileChange (uploadFile) {
      const file = uploadFile && uploadFile.raw
      if (!file || !this.xalImportTaskId || this.xalImportLoading) return
      this.xalImportLoading = true
      const api = (this.importMode === 'coco')
        ? this.$api.annotation.cocoImportFile(this.xalImportTaskId, file)
        : this.$api.annotation.xalImportFile(this.xalImportTaskId, file)
      api
        .then((resp) => {
          const data = (resp && resp.data) || {}
          const prog = data.progress || {}
          const fileLabel = (this.importMode === 'coco')
            ? this.$t('annotation.importResult.cocoFile')
            : this.$t('annotation.importResult.labelFile')
          let msg = this.$t('annotation.importResult.done', {
            imported: data.imported || 0,
            fileLabel
          })
          if (prog.status_changed) {
            msg += this.$t('annotation.importResult.statusArrow', { status: prog.status })
          } else if (prog.status) {
            msg += this.$t('annotation.importResult.statusProgress', {
              status: prog.status,
              labeled: prog.labeled,
              total: prog.total
            })
          }
          if (data.conflict_count > 0) {
            msg += this.$t('annotation.importResult.conflicts', { count: data.conflict_count })
          }
          this.$message.success(msg)
          this.xalImportDialog = false
          this.fetchTasks()
        })
        .finally(() => { this.xalImportLoading = false })
    },
    taskStatusClass (s) {
      if (['done', 'in_training_set'].includes(s)) return 'success-sig'
      if (['need_revision'].includes(s)) return 'danger-sig'
      if (['pending_review', 'labeling'].includes(s)) return 'warning-sig'
      return 'regular-sig'
    },
    taskStatusLabel (s) {
      return annotationTaskStatusLabel(this.$t.bind(this), s)
    },
  }
}
