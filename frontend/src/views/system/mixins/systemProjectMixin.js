/**
 * Split out of System.vue.
 * Moved without behavior change; method names unchanged, aggregated by systemMethodsMixin.
 * Supports editing project names (dialog + update API) and research group name/description.
 */
export default {
  methods: {

    refreshProjects () {
      return this.$api.system.listProject({ page_size: 200 })
        .then((r) => { this.projects = (r && r.data && r.data.items) || [] })
        .catch(() => { this.projects = [] })
    },
    /**
     * Whether the project is editable (same as delete permission: platform role or member of the owning research group)
     * @param {Object} row
     * @returns {boolean}
     */
    canEditProject (row) {
      return this.canDeleteProject(row)
    },
    loadGroups () {
      const req = this.isAdmin || this.isPlatformOperator
        ? this.$api.system.listResearchGroups({ page_size: 200 })
        : this.$api.system.myGroups()
      return req.then((r) => {
        const d = r.data
        this.researchGroups = (d && d.items) ? d.items : (d || [])
        this.userGroupIds = this.researchGroups.map((g) => g.group_id).filter(Boolean)
        if (this.researchGroups.length === 1) {
          this.form.research_group_id = this.researchGroups[0].group_id
        }
      }).catch(() => {
        this.researchGroups = []
        this.userGroupIds = []
      })
    },
    canDeleteProject (row) {
      if (this.isPlatformOperator) return true
      if (!row || !row.research_group_id) return false
      return this.userGroupIds.includes(row.research_group_id)
    },
    /**
     * Batch delete projects
     * @param {Array} rows Selected rows
     */
    onBatchDeleteProjects (rows) {
      const ids = (rows || []).filter((r) => this.canDeleteProject(r)).map((r) => r.project_id).filter(Boolean)
      if (!ids.length) return
      this.$confirm(
        this.$t('system.table.batchDeleteConfirm', { n: ids.length }),
        this.$t('system.confirm.title'),
        { type: 'warning' }
      ).then(() => {
        this.batchProjectDeleting = true
        return Promise.all(ids.map((id) => this.$api.system.deleteProject(id)))
      }).then(() => {
        this.$message.success(this.$t('system.messages.deleted'))
        this.refreshProjects()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
        const msg = (err && err.message) || this.$t('system.messages.deleteFailed')
        this.$message.error(msg)
      }).finally(() => { this.batchProjectDeleting = false })
    },
    /**
     * Batch delete research groups
     * @param {Array} rows Selected rows
     */
    onBatchDeleteGroups (rows) {
      const ids = (rows || []).map((r) => r.group_id).filter(Boolean)
      if (!ids.length) return
      this.$confirm(
        this.$t('system.table.batchDeleteConfirm', { n: ids.length }),
        this.$t('system.confirm.title'),
        { type: 'warning' }
      ).then(() => {
        this.batchGroupDeleting = true
        return Promise.all(ids.map((id) => this.$api.system.deleteResearchGroup(id)))
      }).then(() => {
        this.$message.success(this.$t('system.messages.deleted'))
        this.loadGroups()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => { this.batchGroupDeleting = false })
    },
    onCreateProject () {
      if (!this.canManageProjects) {
        this.$message.warning(this.$t('system.project.noGroupHint'))
        return
      }
      if (!this.form.project_name) {
        this.$message.warning(this.$t('system.messages.projectNameRequired'))
        return
      }
      if (this.researchGroups.length > 1 && !this.form.research_group_id && !this.isPlatformOperator) {
        this.$message.warning(this.$t('system.project.selectGroupRequired'))
        return
      }
      const payload = { ...this.form }
      if (!payload.research_group_id && this.researchGroups.length === 1) {
        payload.research_group_id = this.researchGroups[0].group_id
      }
      this.$api.system.createProject(payload)
        .then(() => {
          this.$message.success(this.$t('system.messages.projectCreated'))
          this.form.project_name = ''
          this.refreshProjects()
        })
    },
    /**
     * Open the edit project dialog
     * @param {Object} row
     */
    openEditProject (row) {
      if (!row || !this.canEditProject(row)) return
      this.editProjectForm = {
        project_id: row.project_id,
        project_name: row.project_name || '',
        principal_investigator: row.principal_investigator || '',
        description: row.description || ''
      }
      this.editProjectDialog = true
    },
    /**
     * Submit updates of fields such as project name
     */
    onUpdateProject () {
      const form = this.editProjectForm || {}
      const name = (form.project_name || '').trim()
      if (!name) {
        this.$message.warning(this.$t('system.messages.projectNameRequired'))
        return
      }
      if (!form.project_id) return
      this.editProjectSaving = true
      this.$api.system.updateProject(form.project_id, {
        project_name: name,
        principal_investigator: (form.principal_investigator || '').trim() || null,
        description: form.description
      }).then(() => {
        this.$message.success(this.$t('system.messages.projectUpdated'))
        this.editProjectDialog = false
        this.refreshProjects()
      }).catch((err) => {
        const msg = (err && err.message) || this.$t('system.messages.updateFailed')
        this.$message.error(msg)
      }).finally(() => { this.editProjectSaving = false })
    },
    onDeleteProject (projectId) {
      this.$confirm(this.$t('system.confirm.deleteProject'), this.$t('system.confirm.title'), { type: 'warning' })
        .then(() => this.$api.system.deleteProject(projectId))
        .then(() => {
          this.$message.success(this.$t('system.messages.deleted'))
          this.refreshProjects()
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          const msg = (err && err.message) || this.$t('system.messages.deleteFailed')
          this.$message.error(msg)
        })
    },
    onCreateGroup () {
      if (!this.groupForm.group_name) {
        this.$message.warning(this.$t('system.messages.groupNameRequired'))
        return
      }
      this.$api.system.createResearchGroup(this.groupForm)
        .then(() => {
          this.$message.success(this.$t('system.messages.groupCreated'))
          this.groupForm = { group_name: '', description: '' }
          this.loadGroups()
        })
    },
    /**
     * Open the edit research group dialog
     * @param {Object} row
     */
    openEditGroup (row) {
      if (!row || !row.group_id) return
      this.editGroupForm = {
        group_id: row.group_id,
        group_name: row.group_name || '',
        description: row.description || ''
      }
      this.editGroupDialog = true
    },
    /**
     * Submit research group name/description updates
     */
    onUpdateGroup () {
      const form = this.editGroupForm || {}
      const name = (form.group_name || '').trim()
      if (!name) {
        this.$message.warning(this.$t('system.messages.groupNameRequired'))
        return
      }
      if (!form.group_id) return
      this.editGroupSaving = true
      this.$api.system.updateResearchGroup(form.group_id, {
        group_name: name,
        description: form.description
      }).then(() => {
        this.$message.success(this.$t('system.messages.groupUpdated'))
        this.editGroupDialog = false
        this.loadGroups()
      }).catch((err) => {
        const msg = (err && err.message) || this.$t('system.messages.updateFailed')
        this.$message.error(msg)
      }).finally(() => { this.editGroupSaving = false })
    },
    onDeleteGroup (groupId) {
      this.$confirm(this.$t('system.confirm.deleteGroup'), this.$t('system.confirm.title'), { type: 'warning' })
        .then(() => this.$api.system.deleteResearchGroup(groupId))
        .then(() => {
          this.$message.success(this.$t('system.messages.deleted'))
          this.loadGroups()
        })
        .catch(() => {})
    },
    openMembers (row) {
      this.activeGroupId = row.group_id
      this.memberDialogTitle = this.$t('system.member.dialogTitle', { name: row.group_name })
      this.memberDialog = true
      this.memberUserId = ''
      this.$api.system.listUsers({ page_size: 200 })
        .then((r) => {
          this.memberUserOptions = (r.data && r.data.items) || []
        })
        .catch(() => { this.memberUserOptions = [] })
      this.$api.system.listGroupMembers(row.group_id)
        .then((r) => { this.groupMembers = r.data || [] })
    },
    onAddMember () {
      if (!this.memberUserId) return
      this.$api.system.addGroupMember(this.activeGroupId, {
        user_id: this.memberUserId,
        member_role: 'member'
      }).then(() => {
        this.$message.success(this.$t('system.messages.memberAdded'))
        this.memberUserId = ''
        return this.$api.system.listGroupMembers(this.activeGroupId)
      }).then((r) => {
        this.groupMembers = r.data || []
      })
    },
    memberRoleLabel (role) {
      if (role === 'leader') return this.$t('system.member.roleLeader')
      if (role === 'member') return this.$t('system.member.roleMember')
      return role || this.$t('system.dash')
    },
    applyRouteTab () {
      const raw = (this.$route.query.tab || '').trim()
      const alias = {
        projects: 'project',
        project: 'project',
        groups: 'group',
        group: 'group',
        account: 'account',
        profile: 'account'
      }
      const tab = alias[raw] || raw
      if (tab === 'dict' || tab === 'about') {
        this.mainTab = 'project'
        return
      }
      const adminTabs = ['group', 'dictReview', 'metaReview', 'usersPerm', 'xalServer']
      if (tab && adminTabs.includes(tab) && !this.isAdmin) {
        this.mainTab = 'account'
        return
      }
      if (tab && ['account', 'project', ...adminTabs].includes(tab)) {
        this.mainTab = tab
        return
      }
      this.mainTab = this.isAdmin ? 'project' : 'account'
    },
    formatDatetime (val) {
      if (!val) return this.$t('system.dash')
      return String(val).replace('T', ' ').substring(0, 19)
    },
  }
}
