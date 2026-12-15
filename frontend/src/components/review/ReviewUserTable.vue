<template>
  <div class="review-user-table">
    <div class="toolbar-row">
      <el-radio-group
        v-if="showQueueSwitch"
        v-model="queue"
        size="small"
        @change="onQueueChange"
      >
        <el-radio-button value="pending">
          {{ $t('review.users.queuePending') }}
        </el-radio-button>
        <el-radio-button value="all">
          {{ $t('review.users.queueAll') }}
        </el-radio-button>
      </el-radio-group>
      <el-input
        v-model="keyword"
        size="small"
        clearable
        class="keyword-input"
        :placeholder="$t('review.users.keywordPlaceholder')"
        @keyup.enter="fetchList"
      />
      <el-select
        v-if="queue === 'all'"
        v-model="statusFilter"
        size="small"
        clearable
        class="status-select"
        :placeholder="$t('review.table.statusFilter')"
        @change="fetchList"
      >
        <el-option
          v-for="s in statusOptions"
          :key="s.value"
          :label="s.label"
          :value="s.value"
        />
      </el-select>
      <el-select
        v-if="queue === 'all'"
        v-model="roleFilter"
        size="small"
        clearable
        class="role-select"
        :placeholder="$t('review.users.roleFilter')"
        @change="fetchList"
      >
        <el-option
          v-for="r in roleOptions"
          :key="r.role_code"
          :label="r.role_name_zh"
          :value="r.role_code"
        />
      </el-select>
      <el-button size="small" @click="fetchList">{{ $t('review.refresh') }}</el-button>
      <el-button
        v-if="selectedIds.length"
        size="small"
        type="danger"
        plain
        :loading="deleteLoading"
        @click="onBatchDelete"
      >
        {{ $t('review.table.batchDelete', { n: selectedIds.length }) }}
      </el-button>
      <span class="em-muted total-hint">{{ $t('review.table.total', { total }) }}</span>
    </div>

    <p class="tab-hint em-muted">
      {{ queue === 'pending' ? $t('review.users.hintPending') : $t('review.users.hintAll') }}
    </p>

    <div class="em-table-scroll-wrap">
    <el-table
      v-loading="loading"
      :data="items"
      stripe
      size="small"
      row-key="user_id"
      :empty-text="queue === 'pending' ? $t('review.users.emptyPending') : $t('review.users.emptyAll')"
      @selection-change="onSelectionChange"
      @sort-change="onSortChange"
    >
      <el-table-column type="selection" width="42" />
      <el-table-column
        prop="username"
        :label="$t('review.users.colUsername')"
        width="120"
        sortable="custom"
      />
      <el-table-column
        prop="full_name"
        :label="$t('review.users.colFullName')"
        width="100"
        sortable="custom"
        show-overflow-tooltip
      />
      <el-table-column
        prop="email"
        :label="$t('review.users.colEmail')"
        min-width="140"
        sortable="custom"
        show-overflow-tooltip
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      />
      <el-table-column
        prop="institution"
        :label="$t('review.users.colInstitution')"
        min-width="120"
        show-overflow-tooltip
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      />
      <el-table-column
        v-if="queue === 'pending'"
        prop="register_group_name"
        :label="$t('review.users.colRegisterGroup')"
        min-width="120"
        show-overflow-tooltip
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      />
      <el-table-column
        v-if="queue === 'pending'"
        prop="register_group_leader_name"
        :label="$t('review.users.colRegisterLeader')"
        min-width="110"
        show-overflow-tooltip
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      />
      <el-table-column
        v-if="queue === 'pending'"
        prop="register_project_name"
        :label="$t('review.users.colRegisterProject')"
        min-width="120"
        show-overflow-tooltip
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      />
      <el-table-column
        v-if="queue === 'all'"
        prop="role"
        :label="$t('review.users.colRole')"
        width="120"
        sortable="custom"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s">
          <el-select
            v-if="s.row.username !== 'admin'"
            v-model="s.row.role"
            size="small"
            @change="onRoleChange(s.row)"
          >
            <el-option
              v-for="r in assignableRoles"
              :key="r.role_code"
              :label="r.role_name_zh"
              :value="r.role_code"
            />
          </el-select>
          <span v-else>{{ roleLabel(s.row.role) }}</span>
        </template>
      </el-table-column>
      <el-table-column
        prop="status"
        :label="$t('review.table.colStatus')"
        width="120"
        sortable="custom"
      >
        <template #default="s">
          <el-select
            v-if="queue === 'all' && s.row.username !== 'admin'"
            v-model="s.row.status"
            size="small"
            @change="onStatusChange(s.row)"
          >
            <el-option
              v-for="opt in statusOptions"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
          <span v-else :class="'sig-badge ' + statusClass(s.row.status) + '-sig'">
            {{ statusLabel(s.row.status) }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        v-if="queue === 'pending'"
        :label="$t('review.users.colRoleAfter')"
        width="130"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s">
          <el-select v-model="pendingRoleMap[s.row.user_id]" size="small">
            <el-option
              v-for="r in assignableRoles"
              :key="r.role_code"
              :label="r.role_name_zh"
              :value="r.role_code"
            />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column
        prop="created_at"
        :label="queue === 'pending' ? $t('review.users.colAppliedAt') : $t('review.table.colCreated')"
        width="155"
        sortable="custom"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s"><code>{{ formatTime(s.row.created_at) }}</code></template>
      </el-table-column>
      <el-table-column
        v-if="queue === 'all'"
        prop="last_login_at"
        :label="$t('review.users.colLastLogin')"
        width="155"
        sortable="custom"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s"><code>{{ formatTime(s.row.last_login_at) }}</code></template>
      </el-table-column>
      <el-table-column
        v-if="queue === 'all' && showSystemActions"
        :label="$t('review.users.colMicroscopeScope')"
        min-width="150"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s">
          <template v-if="s.row.role === 'engineer'">
            <el-tag
              v-for="code in (s.row.microscope_scopes || [])"
              :key="code"
              size="small"
              style="margin-right: 4px"
            >
              {{ microscopeScopeLabel(code) }}
            </el-tag>
            <span v-if="!(s.row.microscope_scopes || []).length" class="em-muted">
              {{ $t('review.users.scopeUnlimited') }}
            </span>
          </template>
          <span v-else class="em-muted">-</span>
        </template>
      </el-table-column>
      <el-table-column
        v-if="queue === 'all' && showSystemActions"
        :label="$t('review.users.colGroups')"
        min-width="140"
        class-name="em-col-hide-mobile"
        label-class-name="em-col-hide-mobile"
      >
        <template #default="s">
          <span v-if="!(s.row.research_groups || []).length" class="em-muted">-</span>
          <el-tag
            v-for="g in (s.row.research_groups || [])"
            :key="g.group_id"
            size="small"
            style="margin-right: 4px"
          >
            {{ g.group_name || g.group_id }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column
        v-if="showSystemActions && queue === 'all'"
        :label="$t('review.colAction')"
        width="240"
        fixed="right"
      >
        <template #default="s">
          <el-button size="small" link type="primary" @click="openAssignGroups(s.row)">
            {{ $t('review.users.assignGroups') }}
          </el-button>
          <el-button
            v-if="s.row.role === 'engineer'"
            size="small"
            link
            type="primary"
            @click="openAssignMicroscopeScope(s.row)"
          >
            {{ $t('review.users.assignMicroscopeScope') }}
          </el-button>
          <el-button size="small" link type="primary" @click="openResetPassword(s.row)">
            {{ $t('review.users.resetPassword') }}
          </el-button>
        </template>
      </el-table-column>
      <el-table-column
        v-if="queue === 'pending'"
        :label="$t('review.colAction')"
        width="160"
        fixed="right"
      >
        <template #default="s">
          <el-button size="small" type="primary" link @click="onReview(s.row, true)">
            {{ $t('review.users.approve') }}
          </el-button>
          <el-button size="small" type="danger" link @click="onReview(s.row, false)">
            {{ $t('review.users.reject') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    </div>

    <el-dialog v-model="groupDialog" :title="groupApproveMode ? $t('review.users.approveTitle') : $t('review.users.assignGroupsTitle')" :width="dialogWidth" destroy-on-close>
      <p class="dialog-hint">{{ $t('review.users.userLabel') }}<strong>{{ groupUser.username }}</strong></p>
      <p v-if="groupApproveMode" class="dialog-hint">
        {{ $t('review.users.applyInfo', { group: groupUser.register_group_name || '-', project: groupUser.register_project_name || '-', leader: groupUser.register_group_leader_name || '-' }) }}
      </p>
      <el-select
        v-model="groupSelected"
        multiple
        filterable
        :placeholder="$t('review.users.selectGroups')"
        style="width: 100%"
      >
        <el-option
          v-for="g in allGroups"
          :key="g.group_id"
          :label="g.group_name"
          :value="g.group_id"
        />
      </el-select>
      <template #footer>
        <el-button @click="groupDialog = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="groupSaving" :disabled="groupApproveMode && !(groupSelected && groupSelected.length)" @click="onSaveGroups">{{ groupApproveMode ? $t('review.users.approveSubmit') : $t('common.actions.save') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="scopeDialog"
      :title="$t('review.users.assignMicroscopeScopeTitle')"
      :width="dialogWidth"
      destroy-on-close
    >
      <p class="dialog-hint">{{ $t('review.users.userLabel') }}<strong>{{ scopeUser.username }}</strong></p>
      <el-alert type="info" :closable="false" show-icon class="mb-scope-hint">
        {{ $t('review.users.microscopeScopeHint') }}
      </el-alert>
      <el-checkbox-group v-model="scopeSelected">
        <el-checkbox
          v-for="opt in microscopeScopeOptions"
          :key="opt.code"
          :label="opt.code"
        >
          {{ opt.label }}
        </el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="scopeDialog = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="scopeSaving" @click="onSaveMicroscopeScope">
          {{ $t('common.actions.save') }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="resetPwdDialog" :title="$t('review.users.resetPwdTitle')" :width="dialogWidthSm" destroy-on-close>
      <p class="dialog-hint">{{ $t('review.users.userLabel') }}<strong>{{ resetPwdUser.username }}</strong></p>
      <el-input
        v-model="resetPwdValue"
        type="password"
        show-password
        :placeholder="$t('review.users.newPwdPlaceholder')"
      />
      <template #footer>
        <el-button @click="resetPwdDialog = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="resetPwdLoading" @click="onResetPassword">{{ $t('review.users.confirmReset') }}</el-button>
      </template>
    </el-dialog>

    <el-pagination
      v-if="total > pageSize"
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :page-size="pageSize"
      :current-page="page"
      @current-change="onPageChange"
    />
  </div>
</template>

<script>
export default {
  name: 'ReviewUserTable',
  props: {
    showQueueSwitch: {
      type: Boolean,
      default: true
    },
    initialQueue: {
      type: String,
      default: 'pending'
    },
    showSystemActions: {
      type: Boolean,
      default: false
    }
  },
  emits: ['changed'],
  data () {
    return {
      queue: this.initialQueue,
      keyword: '',
      statusFilter: '',
      roleFilter: '',
      items: [],
      total: 0,
      page: 1,
      pageSize: 20,
      loading: false,
      deleteLoading: false,
      selectedIds: [],
      sortBy: 'created_at',
      sortOrder: 'desc',
      roleOptions: [],
      pendingRoleMap: {},
      allGroups: [],
      groupDialog: false,
      groupSaving: false,
      groupUser: { user_id: '', username: '' },
      groupApproveMode: false,
      groupSelected: [],
      scopeDialog: false,
      scopeSaving: false,
      scopeUser: { user_id: '', username: '' },
      scopeSelected: [],
      resetPwdDialog: false,
      resetPwdLoading: false,
      resetPwdUser: { user_id: '', username: '' },
      resetPwdValue: ''
    }
  },
  computed: {
    dialogWidth () {
      if (typeof window !== 'undefined' && window.innerWidth <= 767) return '92%'
      return '480px'
    },
    dialogWidthSm () {
      if (typeof window !== 'undefined' && window.innerWidth <= 767) return '92%'
      return '420px'
    },
    statusOptions () {
      return [
        { value: 'active', label: this.$t('review.users.statusActive') },
        { value: 'pending', label: this.$t('review.users.statusPending') },
        { value: 'inactive', label: this.$t('review.users.statusInactive') },
        { value: 'banned', label: this.$t('review.users.statusBanned') }
      ]
    },
    assignableRoles () {
      return this.roleOptions.filter((r) => r.role_code !== 'admin')
    },
    microscopeScopeOptions () {
      return [
        { code: 'SEM', label: this.$t('review.users.scopeSem') },
        { code: 'TEM', label: this.$t('review.users.scopeTem') }
      ]
    }
  },
  mounted () {
    this.loadRoles()
    if (this.showSystemActions) {
      this.loadAllGroups()
    }
    this.fetchList()
  },
  methods: {
    loadRoles () {
      this.$api.system.getPermissionMatrix()
        .then((r) => {
          const d = (r && r.data) || {}
          this.roleOptions = d.roles || []
        })
        .catch(() => { this.roleOptions = [] })
    },
    loadAllGroups () {
      this.$api.system.listResearchGroups({ page_size: 200 })
        .then((r) => {
          const d = (r && r.data) || {}
          this.allGroups = d.items || []
        })
        .catch(() => { this.allGroups = [] })
    },
    formatTime (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    roleLabel (code) {
      const r = this.roleOptions.find((x) => x.role_code === code)
      return (r && r.role_name_zh) || code || '-'
    },
    microscopeScopeLabel (code) {
      if (code === 'SEM') return this.$t('review.users.scopeSem')
      if (code === 'TEM') return this.$t('review.users.scopeTem')
      return code || '-'
    },
    statusLabel (val) {
      const opt = this.statusOptions.find((s) => s.value === val)
      return (opt && opt.label) || val || '-'
    },
    statusClass (val) {
      if (val === 'active') return 'success'
      if (val === 'pending') return 'warning'
      if (val === 'banned') return 'danger'
      return 'info'
    },
    onQueueChange () {
      this.page = 1
      this.selectedIds = []
      this.statusFilter = ''
      this.roleFilter = ''
      this.fetchList()
    },
    onPageChange (p) {
      this.page = p
      this.fetchList()
    },
    onSelectionChange (rows) {
      this.selectedIds = (rows || []).map((r) => r.user_id)
    },
    onSortChange ({ prop, order }) {
      this.sortBy = prop || 'created_at'
      this.sortOrder = order === 'ascending' ? 'asc' : 'desc'
      this.page = 1
      this.fetchList()
    },
    fetchList () {
      this.loading = true
      const params = {
        keyword: this.keyword,
        sort_by: this.sortBy,
        sort_order: this.sortOrder,
        page: this.page,
        page_size: this.pageSize
      }
      const req = this.queue === 'pending'
        ? this.$api.system.listPendingUsers(params)
        : this.$api.system.listUsers({
          ...params,
          status: this.statusFilter,
          role: this.roleFilter
        })
      req
        .then((r) => {
          const d = (r && r.data) || {}
          this.items = d.items || []
          this.total = d.total || 0
          if (this.queue === 'pending') {
            const map = { ...this.pendingRoleMap }
            this.items.forEach((u) => {
              if (!map[u.user_id]) map[u.user_id] = 'user'
            })
            this.pendingRoleMap = map
          }
        })
        .catch(() => {
          this.items = []
          this.total = 0
        })
        .finally(() => { this.loading = false })
    },
    onReview (row, approved) {
      if (approved) {
        this.groupApproveMode = true
        this.groupUser = { ...row }
        this.groupSelected = []
        if (!this.allGroups.length) this.loadAllGroups()
        this.groupDialog = true
        return
      }
      this.$confirm(
        this.$t('review.users.rejectConfirm', { name: row.username }),
        this.$t('common.actions.confirm'),
        { type: 'warning' }
      ).then(() => this.submitReview(row, false, []))
        .catch(() => {})
    },
    submitReview (row, approved, groupIds) {
      const role = this.pendingRoleMap[row.user_id] || 'user'
      return this.$api.system.reviewUserRegistration(row.user_id, { approved, role, group_ids: groupIds })
        .then(() => {
          this.$message.success(approved ? this.$t('review.users.reviewDone') : this.$t('review.users.reviewRejected'))
          this.fetchList()
          this.$emit('changed')
        })
    },
    onRoleChange (row) {
      this.$api.system.updateUserRole(row.user_id, { role: row.role })
        .then(() => {
          this.$message.success(this.$t('review.users.roleUpdated'))
          this.fetchList()
          if (row.role === 'engineer') {
            this.openAssignMicroscopeScope(row)
          }
        })
        .catch(() => { this.fetchList() })
    },
    onStatusChange (row) {
      this.$api.system.updateUserStatus(row.user_id, { status: row.status })
        .then(() => {
          this.$message.success(this.$t('review.users.statusUpdated'))
        })
        .catch(() => { this.fetchList() })
    },
    onBatchDelete () {
      if (!this.selectedIds.length) return
      this.$confirm(
        this.$t('review.users.deleteConfirm', { n: this.selectedIds.length }),
        this.$t('review.confirmTitle'),
        { type: 'warning' }
      )
        .then(() => {
          this.deleteLoading = true
          return this.$api.system.batchDeleteUsers({ user_ids: this.selectedIds })
        })
        .then((r) => {
          const d = (r && r.data) || {}
          const deleted = d.deleted_count || 0
          const skipped = d.skipped_count || 0
          if (deleted === 0 && skipped > 0) {
            this.$message.warning(this.$t('review.users.deleteNoneSkipped', { n: skipped }))
          } else {
            let msg = this.$t('review.table.deleteDone', { n: deleted })
            if (skipped > 0) {
              msg += this.$t('review.table.deleteSkipped', { n: skipped })
            }
            this.$message.success(msg)
          }
          this.selectedIds = []
          this.fetchList()
          this.$emit('changed')
        })
        .catch(() => {})
        .finally(() => { this.deleteLoading = false })
    },
    openAssignGroups (row) {
      this.groupApproveMode = false
      this.groupUser = { user_id: row.user_id, username: row.username }
      this.groupSelected = (row.research_groups || []).map((g) => g.group_id)
      this.groupDialog = true
    },
    onSaveGroups () {
      if (this.groupApproveMode) {
        this.groupSaving = true
        this.submitReview(this.groupUser, true, this.groupSelected || [])
          .then(() => { this.groupDialog = false; this.groupApproveMode = false })
          .catch(() => {})
          .finally(() => { this.groupSaving = false })
        return
      }
      this.groupSaving = true
      this.$api.system.setUserGroups(this.groupUser.user_id, {
        group_ids: this.groupSelected || []
      })
        .then(() => {
          this.$message.success(this.$t('review.users.groupsUpdated'))
          this.groupDialog = false
          this.fetchList()
        })
        .finally(() => { this.groupSaving = false })
    },
    openAssignMicroscopeScope (row) {
      this.scopeUser = { user_id: row.user_id, username: row.username }
      this.scopeSelected = [...(row.microscope_scopes || [])]
      this.scopeDialog = true
    },
    onSaveMicroscopeScope () {
      this.scopeSaving = true
      this.$api.system.setUserMicroscopeScopes(this.scopeUser.user_id, {
        microscope_scopes: this.scopeSelected || []
      })
        .then(() => {
          this.$message.success(this.$t('review.users.microscopeScopeUpdated'))
          this.scopeDialog = false
          this.fetchList()
        })
        .finally(() => { this.scopeSaving = false })
    },
    openResetPassword (row) {
      this.resetPwdUser = { user_id: row.user_id, username: row.username }
      this.resetPwdValue = ''
      this.resetPwdDialog = true
    },
    onResetPassword () {
      const pwd = (this.resetPwdValue || '').trim()
      if (pwd.length < 6) {
        this.$message.warning(this.$t('review.users.pwdMinLength'))
        return
      }
      this.resetPwdLoading = true
      this.$api.system.resetUserPassword(this.resetPwdUser.user_id, { new_password: pwd })
        .then(() => {
          this.$message.success(this.$t('review.users.pwdResetDone', {
            username: this.resetPwdUser.username
          }))
          this.resetPwdDialog = false
        })
        .finally(() => { this.resetPwdLoading = false })
    }
  }
}
</script>

<style scoped>
.review-user-table {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.keyword-input {
  width: 220px;
}

.status-select,
.role-select {
  width: 130px;
}

.total-hint {
  margin-left: auto;
  font-size: 12px;
}

.tab-hint {
  margin: 0;
  font-size: 13px;
}

.pager {
  margin-top: 8px;
  justify-content: flex-end;
}

.dialog-hint {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--em-text-secondary);
}

.mb-scope-hint {
  margin-bottom: 12px;
}

@media (max-width: 767px) {
  .keyword-input,
  .status-select,
  .role-select {
    width: 100%;
  }

  .total-hint {
    margin-left: 0;
    width: 100%;
  }

  .toolbar-row :deep(.el-radio-group) {
    display: flex;
    flex-wrap: wrap;
  }
}
</style>
