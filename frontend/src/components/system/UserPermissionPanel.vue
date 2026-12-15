<template>
  <div class="user-perm-panel">
    <el-tabs v-model="innerTab" class="inner-tabs">
      <el-tab-pane :label="$t('system.userPerm.tabUsers')" name="users">
        <el-alert type="info" :closable="false" show-icon class="mb">
          {{ $t('system.userPerm.reviewCenterHint') }}
          <router-link to="/review-center?tab=userReview" class="review-link">
            {{ $t('system.userPerm.goReviewCenter') }}
          </router-link>
        </el-alert>
        <div class="toolbar">
          <el-button size="small" @click="openCreateDialog">{{ $t('system.userPerm.adminCreate') }}</el-button>
          <el-button size="small" @click="importDialog = true">{{ $t('system.userPerm.batchImport') }}</el-button>
        </div>
        <ReviewUserTable
          :show-queue-switch="false"
          :show-system-actions="true"
          initial-queue="all"
          class="user-table-wrap"
          @changed="loadMatrix"
        />
      </el-tab-pane>

      <el-tab-pane :label="$t('system.userPerm.tabMatrix')" name="matrix">
        <el-alert type="warning" :closable="false" show-icon class="mb">
          {{ $t('system.userPerm.matrixHint') }}
        </el-alert>
        <div v-loading="matrixLoading" class="matrix-wrap">
          <EmClientTable
            v-if="permCatalog.length"
            :rows="permCatalog"
            row-key="key"
            :filter-keys="['group_zh', 'label_zh', 'key']"
            :selectable="true"
            :deletable="false"
            :default-page-size="20"
          >
            <el-table-column prop="group_zh" :label="$t('system.userPerm.colGroup')" width="100" sortable="custom" fixed />
            <el-table-column prop="label_zh" :label="$t('system.userPerm.colPerm')" min-width="140" sortable="custom" fixed />
            <el-table-column
              v-for="role in roleOptions"
              :key="role.role_code"
              :label="role.role_name_zh"
              width="110"
              align="center"
            >
              <template #default="scope">
                <el-switch
                  v-if="role.role_code !== 'admin'"
                  v-model="matrixLocal[role.role_code][scope.row.key]"
                  :disabled="matrixSaving === role.role_code"
                  @change="onPermSwitch(role.role_code)"
                />
                <span v-else class="admin-all">{{ $t('system.userPerm.adminAll') }}</span>
              </template>
            </el-table-column>
          </EmClientTable>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="createDialog" :title="$t('system.userPerm.createUserTitle')" width="480px" destroy-on-close>
      <el-form :model="createForm" label-width="88px" size="small">
        <el-form-item :label="$t('system.userPerm.username')" required>
          <el-input v-model="createForm.username" />
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.password')" required>
          <el-input v-model="createForm.password" type="password" show-password />
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.role')">
          <el-select v-model="createForm.role" style="width: 100%">
            <el-option v-for="r in roleOptions" :key="r.role_code" :label="r.role_name_zh" :value="r.role_code" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.fullName')">
          <el-input v-model="createForm.full_name" />
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.email')">
          <el-input v-model="createForm.email" />
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.institution')">
          <el-input v-model="createForm.institution" />
        </el-form-item>
        <el-form-item
          v-if="createForm.role === 'engineer'"
          :label="$t('system.userPerm.microscopeScope')"
        >
          <el-checkbox-group v-model="createForm.microscope_scopes">
            <el-checkbox label="SEM">{{ $t('system.userPerm.scopeSem') }}</el-checkbox>
            <el-checkbox label="TEM">{{ $t('system.userPerm.scopeTem') }}</el-checkbox>
          </el-checkbox-group>
          <p class="em-muted create-scope-hint">{{ $t('system.userPerm.microscopeScopeHint') }}</p>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialog = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="createLoading" @click="onCreateUser">{{ $t('system.userPerm.create') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="importDialog" :title="$t('system.userPerm.importTitle')" width="560px" destroy-on-close>
      <el-alert type="info" :closable="false" show-icon class="mb">
        {{ $t('system.userPerm.importHint') }}
      </el-alert>
      <el-radio-group v-model="importFmt" size="small" class="import-fmt">
        <el-radio-button value="json">JSON</el-radio-button>
        <el-radio-button value="csv">CSV</el-radio-button>
      </el-radio-group>
      <el-input v-model="importText" type="textarea" :rows="10" :placeholder="$t('system.userPerm.pasteImport')" style="margin-top: 10px" />
      <el-form inline size="small" style="margin-top: 10px">
        <el-form-item :label="$t('system.userPerm.defaultRole')">
          <el-select v-model="importDefaultRole" style="width: 120px">
            <el-option v-for="r in roleOptions" :key="r.role_code" :label="r.role_name_zh" :value="r.role_code" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('system.userPerm.autoActivate')">
          <el-switch v-model="importAutoActivate" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="importDialog = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="importLoading" @click="onBatchImport">{{ $t('system.userPerm.importBtn') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import ReviewUserTable from '../review/ReviewUserTable.vue'
import EmClientTable from '../common/EmClientTable.vue'

export default {
  name: 'UserPermissionPanel',
  components: { ReviewUserTable, EmClientTable },
  data () {
    return {
      innerTab: 'users',
      roleOptions: [],
      permCatalog: [],
      matrixLocal: {},
      matrixLoading: false,
      matrixSaving: '',
      createDialog: false,
      createLoading: false,
      createForm: {
        username: '',
        password: '',
        role: 'user',
        email: '',
        full_name: '',
        institution: '',
        microscope_scopes: []
      },
      importDialog: false,
      importText: '',
      importFmt: 'json',
      importDefaultRole: 'user',
      importAutoActivate: true,
      importLoading: false
    }
  },
  mounted () {
    this.loadMatrix()
  },
  methods: {
    refreshAll () {
      this.loadMatrix()
    },
    loadMatrix () {
      this.matrixLoading = true
      this.$api.system.getPermissionMatrix()
        .then((r) => {
          const d = (r && r.data) || {}
          this.permCatalog = d.catalog || []
          this.roleOptions = d.roles || []
          const matrix = d.matrix || {}
          const local = {}
          Object.keys(matrix).forEach((code) => {
            local[code] = { ...(matrix[code] || {}) }
          })
          this.matrixLocal = local
        })
        .catch(() => {
          this.permCatalog = []
        })
        .finally(() => { this.matrixLoading = false })
    },
    openCreateDialog () {
      this.createForm = {
        username: '',
        password: '',
        role: 'user',
        email: '',
        full_name: '',
        institution: '',
        microscope_scopes: []
      }
      this.createDialog = true
    },
    onCreateUser () {
      if (!this.createForm.username || !this.createForm.password) {
        this.$message.warning(this.$t('system.messages.credentialsRequired'))
        return
      }
      this.createLoading = true
      const payload = {
        username: (this.createForm.username || '').trim(),
        password: this.createForm.password,
        role: this.createForm.role,
        email: (this.createForm.email || '').trim() || undefined,
        full_name: (this.createForm.full_name || '').trim() || undefined,
        institution: (this.createForm.institution || '').trim() || undefined
      }
      if (payload.role === 'engineer') {
        payload.microscope_scopes = this.createForm.microscope_scopes || []
      }
      this.$api.system.adminCreateUser(payload)
        .then(() => {
          this.$message.success(this.$t('system.messages.userCreated'))
          this.createDialog = false
        })
        .finally(() => { this.createLoading = false })
    },
    onPermSwitch (roleCode) {
      if (!roleCode || roleCode === 'admin') return
      // Read the matrix after v-model writes back, to avoid reading the old pre-toggle value
      this.$nextTick(() => {
        this.matrixSaving = roleCode
        const perms = { ...(this.matrixLocal[roleCode] || {}) }
        this.$api.system.updateRolePermissions(roleCode, { permissions: perms })
          .then(() => {
            this.$message.success(this.$t('system.messages.permsSaved'))
          })
          .catch((err) => {
            const detail = err && err.response && err.response.data && err.response.data.detail
            const msg = detail
              || (err && err.message)
              || this.$t('system.messages.permsSaveFailed')
            this.$message.error(typeof msg === 'string' ? msg : JSON.stringify(msg))
            this.loadMatrix()
          })
          .finally(() => { this.matrixSaving = '' })
      })
    },
    onBatchImport () {
      if (!this.importText.trim()) {
        this.$message.warning(this.$t('system.messages.importPasteRequired'))
        return
      }
      this.importLoading = true
      this.$api.system.batchImportUsers({
        raw: this.importText,
        fmt: this.importFmt,
        default_role: this.importDefaultRole,
        auto_activate: this.importAutoActivate
      })
        .then((r) => {
          const d = (r && r.data) || {}
          this.$message.success(this.$t('system.messages.importDone', {
            created: d.created_count || 0,
            skipped: d.skipped_count || 0,
            errors: d.error_count || 0
          }))
          this.importDialog = false
          this.importText = ''
        })
        .finally(() => { this.importLoading = false })
    }
  }
}
</script>

<style scoped>
.user-perm-panel {
  min-height: 200px;
}
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.mb {
  margin-bottom: 12px;
}
.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
.matrix-wrap {
  overflow-x: auto;
}
.admin-all {
  color: var(--em-text-secondary);
  font-size: 12px;
}
.user-table-wrap {
  margin-top: 12px;
}
.review-link {
  margin-left: 6px;
}
.import-fmt {
  margin-bottom: 4px;
}
.reset-hint {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--em-text-secondary);
}
.create-scope-hint {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.4;
}
</style>
