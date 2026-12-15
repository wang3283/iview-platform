/**
 * Split out of Statistics.vue: routing, source tasks, hints, groups.
 * Moved without behavior change; method names are unchanged, aggregated by statsMethodsMixin.
 */
import { mapGroupSetToEditor, pickSourceTaskId } from '../../../utils/groupSetWorkflow.js'

export default {
  methods: {

    /** Summary task ID passed in by the parent page (Compare summary detail tab) -> local taskId, then fetch the four-level details */
    syncExternalTaskId (rawId) {
      const id = ((rawId != null ? rawId : this.externalTaskId) || '').trim()
      if (!id) return
      const changed = id !== this.taskId
      if (changed) {
        this.taskId = id
      }
      // taskId is empty when a new embedded instance is created; reload when the parent page switches tasks
      if (changed || !(this.objects.length || this.imageRows.length)) {
        this.fetchAll()
      }
    },
    applyRouteQuery () {
      if (this.$route.query.analysis_task_id) {
        this.form.analysis_task_id = String(this.$route.query.analysis_task_id)
      }
      if (this.$route.query.annotation_task_id) {
        this.form.analysis_task_id = String(this.$route.query.annotation_task_id)
      }
      const stFromRoute = (this.$route.query.statistics_task_id || '').trim()
      const mayApplyStatsRoute = !this.embedded || this.forcedTab === 'analysis'
      if (stFromRoute && mayApplyStatsRoute) {
        this.taskId = stFromRoute
        this.pageTab = 'analysis'
        this.fetchAll()
      }
      if (this.$route.query.tab === 'analysis') {
        this.pageTab = 'analysis'
      }
      if (this.$route.query.tab === 'manage') {
        this.pageTab = 'manage'
      }
      if (this.$route.query.target_code) {
        const raw = String(this.$route.query.target_code)
        this.form.target_codes = raw.split(',').map((s) => s.trim()).filter(Boolean)
      }
      if (this.$route.query.target_codes) {
        const raw = String(this.$route.query.target_codes)
        this.form.target_codes = raw.split(',').map((s) => s.trim()).filter(Boolean)
      }
      if (this.form.analysis_task_id) {
        this.validateSourceTaskId().then(() => {
          this.fetchSourceHints()
          this.fetchTasks(1)
        })
      }
      if (this.$route.query.ensure_summary === '1') {
        const mayAutoSummary = !this.embedded || this.forcedTab === 'manage'
        const stRoute = (this.$route.query.statistics_task_id || '').trim()
        // Do not auto-create a summary when a summary task ID exists, to avoid repeated summary-created events pushing Compare back to the summary detail
        if (mayAutoSummary && !stRoute && !this.taskId) {
          this.ensureSummaryPending = true
        }
      }
      const groupSetId = (this.$route.query.group_set_id || '').trim()
      if (groupSetId) {
        this.loadGroupSetFromRoute(groupSetId)
      }
      if (this.$route.query.open_groups === '1') {
        this.statsGroupOpen = ['groups']
      }
    },
    /** Bring in experiment groups and recommended source tasks from the library group set (Compare summary settings / quantitative statistics) */
    loadGroupSetFromRoute (setId) {
      const sid = (setId || '').trim()
      if (!sid) return Promise.resolve()
      return this.$api.image.getGroupSet(sid).then((r) => {
        const data = (r && r.data) || {}
        this.statsGroupSetId = data.set_id || sid
        this.statsGroupSetName = data.set_name || ''
        this.statsGroups = mapGroupSetToEditor(data)
        const src = pickSourceTaskId(data)
        if (src) {
          this.form.analysis_task_id = src
          return this.validateSourceTaskId().then(() => {
            this.fetchSourceHints()
            this.fetchTasks(1)
            this.tryEnsureSummary()
          })
        }
        if (data.groups_span_multiple_tasks) {
          this.$message.warning(this.$t('compare.stats.groupsSpanTasks'))
        } else if ((data.annotated_image_count || 0) > 0) {
          this.$message.info(this.$t('compare.stats.pickSourceForAnnotated'))
        }
        return null
      }).catch(() => {})
    },
    validateSourceTaskId () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) return Promise.resolve()
      return this.$api.statistics.sourceHints(aid)
        .then(() => {})
        .catch(() => {
          this.form.analysis_task_id = ''
          this.sourceHints = null
          this.detectedClasses = []
        })
    },
    tryEnsureSummary () {
      if (!this.ensureSummaryPending) return
      if (this.embedded && this.forcedTab !== 'manage') return
      if (!this.form.analysis_task_id || !this.detectedClasses.length) return
      if (this.latestStatsForAi && this.statsGroupsMatch(this.latestStatsForAi.groups)) {
        this.openTask(this.latestStatsForAi)
        this.ensureSummaryPending = false
        return
      }
      this.ensureSummaryPending = false
      this.loadAiGroupsIfEmpty().finally(() => {
        this.onCreate()
      })
    },
    /**
     * With a group set, reuse an existing summary only if its groups match the set exactly, otherwise create a new summary from the set;
     * without a group set, open the most recent summary as usual
     */
    statsGroupsMatch (summaryGroups) {
      const cur = this.statsGroups || []
      if (!this.statsGroupSetId || !cur.length) return true
      const norm = (m) => JSON.stringify(Object.keys(m || {}).sort()
        .map((k) => [k, ((m || {})[k] || []).map(String).sort()]))
      const c = {}
      cur.forEach((x) => {
        const nm = String((x && x.group_name) || '').trim()
        const ids = (x && x.image_ids && x.image_ids.length)
          ? x.image_ids
          : ((x && x.images) || []).map((i) => i.image_id)
        if (nm && ids && ids.length) c[nm] = ids
      })
      return norm(summaryGroups) === norm(c)
    },
    onSourceTaskChange () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) {
        this.sourceHints = null
        this.detectedClasses = []
        this.fetchTasks(1)
        return
      }
      this.validateSourceTaskId().then(() => {
        this.fetchSourceHints()
        this.fetchTasks(1)
        this.loadAiGroupsIfEmpty()
      })
    },
    loadAiGroupsIfEmpty () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) return Promise.resolve()
      const hasMembers = (this.statsGroups || []).some((g) =>
        (g.images && g.images.length) || (g.image_ids && g.image_ids.length)
      )
      // Read task groups only for AI tasks, so annotation tasks do not report "analysis task does not exist"
      if (hasMembers || !/^AI-/i.test(aid)) return Promise.resolve()
      return this.$api.analysis.taskGroups(aid)
        .then((r) => {
          const data = (r && r.data) || {}
          const groupOpts = data.groups || []
          const imageGroups = data.image_groups || {}
          if (!groupOpts.length) return
          const mapped = groupOpts.map((g) => {
            const gname = g.group_name || ''
            const images = []
            Object.keys(imageGroups).forEach((imgId) => {
              const info = imageGroups[imgId]
              if (info && info.group_name === gname) {
                images.push({ image_id: imgId, image_name: imgId })
              }
            })
            return {
              group_name: gname,
              image_ids: images.map((i) => i.image_id),
              images
            }
          })
          if (mapped.some((g) => g.images.length)) {
            this.statsGroups = mapped
            if (data.set_name) this.statsGroupSetName = data.set_name
            if (data.set_id || data.group_set_id) {
              this.statsGroupSetId = data.set_id || data.group_set_id
            }
          }
        })
        .catch(() => {})
    },
    clearAiFilter () {
      this.form.analysis_task_id = ''
      this.sourceHints = null
      this.detectedClasses = []
      this.fetchTasks(1)
    },
    goSourceDetail () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) return
      const ttype = (this.sourceHints && this.sourceHints.task_type) || 'ai'
      if (ttype === 'annotation') {
        this.$router.push({ path: '/annotation', query: { task_id: aid } })
        return
      }
      this.$router.push({ path: `/ai-analysis/${aid}` })
    },
    fetchRecentSourceTasks () {
      const aiReq = this.$api.analysis.listTasks({ page: 1, page_size: 100, status: 'completed' })
      const annReq = this.$api.annotation.listTasks({ page: 1, page_size: 100, scope: 'all' })
      return Promise.all([aiReq, annReq])
        .then(([aiR, annR]) => {
          const aiItems = ((aiR && aiR.data && aiR.data.items) || []).map((t) => ({
            ...t,
            _sourceType: 'ai'
          }))
          const annItems = ((annR && annR.data && annR.data.items) || [])
            // List all tasks where annotation has started
            .filter((t) => !['unassigned', 'pending_label'].includes(t.status))
            .map((t) => ({
              task_id: t.task_id,
              task_name: t.task_name,
              image_count: t.image_count,
              _sourceType: 'annotation'
            }))
          this.recentSourceTasks = aiItems.concat(annItems)
          return this.validateSourceTaskId()
        })
        .catch(() => {
          this.recentSourceTasks = []
          return this.validateSourceTaskId()
        })
    },
    validateCurrentSourceTask () {
      return this.validateSourceTaskId()
    },
    selectAllDetected () {
      this.form.target_codes = (this.detectedClasses || [])
        .map((c) => c.dict_code || c.class_name)
        .filter(Boolean)
    },
    fetchSourceHints () {
      const aid = (this.form.analysis_task_id || '').trim()
      if (!aid) {
        this.detectedClasses = []
        this.sourceHints = null
        return Promise.resolve()
      }
      return this.$api.statistics.sourceHints(aid)
        .then((r) => {
          const data = (r && r.data) || {}
          this.sourceHints = data
          this.detectedClasses = (data.detected_classes || []).map((c) => ({
            class_name: c,
            dict_code: c
          }))
          if (!this.form.target_codes.length && this.detectedClasses.length) {
            this.form.target_codes = this.detectedClasses.map((c) =>
              c.dict_code || c.class_name
            ).filter(Boolean)
          }
          return this.loadAiGroupsIfEmpty()
        })
        .then(() => {
          this.tryEnsureSummary()
        })
        .catch(() => {
          this.detectedClasses = []
          this.sourceHints = null
        })
    },
  }
}
