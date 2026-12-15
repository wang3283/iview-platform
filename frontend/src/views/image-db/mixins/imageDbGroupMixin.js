import { goCompareWithGroupSet, pickSourceTaskId } from '../../../utils/groupSetWorkflow.js'
import { groupColor } from '../../../utils/groupColors.js'

export default {
  methods: {
    // The group panel is docked on the right; no need to check images first
    openGroupDialog () {
      this.groupDialog = true
    },
    toggleGroupDock () {
      this.groupDialog = !this.groupDialog
    },
    /** Card badge: the group the image belongs to { name, color }, null if ungrouped */
    groupTagFor (id) {
      return this.groupTagMap[id] || null
    },
    groupRingStyle (id) {
      const tag = this.groupTagMap[id]
      return tag ? { '--group-ring': tag.color } : null
    },
    /** Grouping signature (group names + sorted image_ids), used to detect unsaved changes */
    groupSig () {
      return JSON.stringify((this.groupForm.groups || []).map((g) => [
        g.group_name || '',
        ((g.image_ids && g.image_ids.length) ? g.image_ids : (g.images || []).map((i) => i.image_id)).slice().sort()
      ]))
    },
    /** Uncheck these images after adding them to a group, so the next group can be checked */
    onGroupSeedApplied (ids) {
      const done = new Set(ids || [])
      this.selected = this.selected.filter((id) => !done.has(id))
    },
    /** Open the group panel from route ?group_set_id=...&open_groups=1 (statistics and AI pages, "Edit groups in the image library") */
    applyGroupDockFromRoute () {
      const q = this.$route.query || {}
      const setId = q.group_set_id ? String(q.group_set_id).trim() : ''
      if (!setId && q.open_groups !== '1') return
      this.groupDialog = true
      if (!setId || setId === this.groupForm.setId) return
      this.$nextTick(() => {
        const editor = this.$refs.groupEditor
        if (editor && editor.onLoadSet) editor.onLoadSet(setId)
      })
    },
    onGroupSetSaved (data) {
      if (data && data.set_id) {
        this.groupForm.setId = data.set_id
      }
      this.$nextTick(() => { this.groupSnapshot = this.groupSig() })
      this.$message.success(this.$t('imageDb.message.groupSaved'))
    },
    /** After saving the set, jump to group comparison / quantitative summary (with the recommended source task) */
    goCompareWithSavedGroup (ensureSummary) {
      const setId = (this.groupForm.setId || '').trim()
      if (!setId) {
        this.$message.warning(this.$t('imageDb.message.saveGroupFirst'))
        return
      }
      // Save first when there are unsaved changes, otherwise statistics use the old grouping
      if (this.groupDirty) {
        this.$message.warning(this.$t('imageDb.group.saveChangesFirst'))
        return
      }
      this.$api.image.getGroupSet(setId).then((r) => {
        const data = (r && r.data) || {}
        const src = pickSourceTaskId(data)
        if (!src && (data.annotated_image_count || 0) < 1) {
          this.$message.warning(this.$t('imageDb.message.needAnnotationOrTask'))
          return
        }
        this.groupDialog = false
        goCompareWithGroupSet(this.$router, {
          groupSetId: setId,
          sourceTaskId: src,
          tab: 'setup',
          ensureSummary: !!ensureSummary
        })
      }).catch(() => {
        this.$message.error(this.$t('imageDb.message.groupLoadFailed'))
      })
    },
    goAiAnalysisWithGroup () {
      const editor = this.$refs.groupEditor
      const setId = (this.groupForm.setId || '').trim()
      if (!setId) {
        this.$message.warning(this.$t('imageDb.message.saveGroupFirst'))
        return
      }
      if (this.groupDirty) {
        this.$message.warning(this.$t('imageDb.group.saveChangesFirst'))
        return
      }
      let ids = []
      if (editor && editor.getAllImageIds) {
        ids = editor.getAllImageIds()
      }
      if (!ids.length) {
        this.$message.warning(this.$t('imageDb.message.noImagesInGroup'))
        return
      }
      this.groupDialog = false
      this.$router.push({
        path: '/ai-analysis',
        query: {
          group_set_id: setId,
          image_ids: ids.join(','),
          open_groups: '1'
        }
      })
    },
    onGroupSetDeleted (setId) {
      if (this.groupForm.setId === setId) {
        this.groupForm.setId = ''
        this.groupForm.setName = ''
        this.groupForm.groups = []
      }
    },
    onLoadGroupSetFromManager (setId) {
      if (!setId) return
      this.groupManageDialog = false
      this.groupDialog = true
      this.$nextTick(() => {
        const editor = this.$refs.groupEditor
        if (editor && editor.onLoadSet) {
          editor.onLoadSet(setId)
        }
      })
    },
    onGroupSetsBatchDeleted (ids) {
      const removed = new Set(ids || [])
      if (this.groupForm.setId && removed.has(this.groupForm.setId)) {
        this.groupForm.setId = ''
        this.groupForm.setName = ''
        this.groupForm.groups = []
      }
    },
  }
}
