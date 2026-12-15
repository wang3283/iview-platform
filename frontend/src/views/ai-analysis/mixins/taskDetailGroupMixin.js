export default {
  methods: {

    groupNameForImage (imageId) {
      if (!imageId) return ''
      const ig = this.imageGroupMap[imageId]
      return (ig && ig.group_name) || ''
    },
    loadGroupContext () {
      if (!this.taskId) return Promise.resolve()
      return this.$api.analysis.taskGroups(this.taskId)
        .then((r) => {
          this.groupContext = (r && r.data) || {}
          this.taskGroupSetId = this.groupContext.set_id || this.groupContext.group_set_id || ''
          this.taskGroupSetName = this.groupContext.set_name || ''
          this.syncEditorGroupsFromSet()
        })
        .catch(() => {})
    },
    syncEditorGroupsFromSet () {
      const sid = this.taskGroupSetId
      if (!sid) {
        this.taskEditorGroups = (this.groupOptions || []).map((g) => ({
          group_name: g.group_name,
          image_ids: []
        }))
        return
      }
      this.$api.image.getGroupSet(sid).then((r) => {
        const d = (r && r.data) || {}
        this.taskEditorGroups = (d.groups || []).map((g) => ({
          group_name: g.group_name,
          image_ids: g.image_ids || [],
          images: g.images || []
        }))
        this.taskGroupSetName = d.set_name || this.taskGroupSetName
      }).catch(() => {})
    },
    openGroupDrawer () {
      this.syncEditorGroupsFromSet()
      this.groupDrawer = true
    },
    // Can only bind group sets already saved in the library (new sets are not created here)
    saveTaskGroupEditor () {
      if (!(this.taskGroupSetId || '').trim()) {
        this.$message.warning(this.$t('aiAnalysis.taskDetail.pickSetFirst'))
        return
      }
      this.groupSaving = true
      const groups = (this.taskEditorGroups || []).map((g) => ({
        group_name: g.group_name,
        image_ids: (g.image_ids && g.image_ids.length)
          ? g.image_ids
          : (g.images || []).map((i) => i.image_id)
      }))
      this.$api.analysis.saveTaskGroups(this.taskId, {
        set_name: this.taskGroupSetName,
        set_id: (this.taskGroupSetId || '').trim() || null,
        groups
      })
        .then(() => {
          this.$message.success(this.$t('aiAnalysis.taskDetail.groupsSaved'))
          this.groupDrawer = false
          return this.loadGroupContext()
        })
        .finally(() => { this.groupSaving = false })
    },
    onAssignGroup (imageId, groupName) {
      if (!imageId) return
      this.$api.analysis.assignImageGroup(this.taskId, imageId, groupName || null)
        .then((r) => {
          this.groupContext = (r && r.data) || this.groupContext
          this.$message.success(this.$t('aiAnalysis.taskDetail.groupsUpdated'))
        })
    },
  }
}
