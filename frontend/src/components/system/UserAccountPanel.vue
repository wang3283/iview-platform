<template>
  <div class="user-account-panel">
    <el-card class="em-card section-card" shadow="never" v-loading="profileLoading">
      <div class="em-section-title">{{ $t('system.account.profileTitle') }}</div>
      <el-descriptions v-if="profile" :column="2" border size="small" class="profile-desc">
        <el-descriptions-item :label="$t('system.account.username')">
          {{ profile.username || $t('system.dash') }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.fullName')">
          {{ profile.full_name || $t('system.dash') }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.email')">
          {{ profile.email || $t('system.dash') }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.institution')">
          {{ profile.institution || $t('system.dash') }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.role')">
          {{ roleLabel(profile.role) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.status')">
          {{ statusLabel(profile.status) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.groups')" :span="2">
          <span v-if="!(profile.research_groups || []).length" class="em-muted">
            {{ $t('system.userPerm.unassigned') }}
          </span>
          <el-tag
            v-for="g in (profile.research_groups || [])"
            :key="g.group_id"
            size="small"
            style="margin-right: 6px"
          >
            {{ g.group_name || g.group_id }}
            <span v-if="g.member_role" class="role-tag">({{ memberRoleLabel(g.member_role) }})</span>
          </el-tag>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.lastLogin')">
          {{ formatTime(profile.last_login_at) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('system.account.createdAt')">
          {{ formatTime(profile.created_at) }}
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card class="em-card section-card" shadow="never">
      <div class="em-section-title">{{ $t('system.account.passwordTitle') }}</div>
      <p class="em-muted hint">{{ $t('system.account.passwordHint') }}</p>
      <el-form
        ref="pwdFormRef"
        :model="pwdForm"
        :rules="pwdRules"
        label-width="100px"
        size="small"
        class="pwd-form"
      >
        <el-form-item :label="$t('system.account.oldPassword')" prop="old_password">
          <el-input
            v-model="pwdForm.old_password"
            type="password"
            show-password
            autocomplete="current-password"
            style="max-width: 320px"
          />
        </el-form-item>
        <el-form-item :label="$t('system.account.newPassword')" prop="new_password">
          <el-input
            v-model="pwdForm.new_password"
            type="password"
            show-password
            autocomplete="new-password"
            style="max-width: 320px"
          />
        </el-form-item>
        <el-form-item :label="$t('system.account.confirmPassword')" prop="confirm_password">
          <el-input
            v-model="pwdForm.confirm_password"
            type="password"
            show-password
            autocomplete="new-password"
            style="max-width: 320px"
          />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" :loading="pwdLoading" @click="onChangePassword">
            {{ $t('system.account.savePassword') }}
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<script>
export default {
  name: 'UserAccountPanel',
  data () {
    const validateConfirm = (rule, value, callback) => {
      if (value !== this.pwdForm.new_password) {
        callback(new Error(this.$t('system.account.passwordMismatch')))
      } else {
        callback()
      }
    }
    return {
      profile: null,
      profileLoading: false,
      pwdForm: {
        old_password: '',
        new_password: '',
        confirm_password: ''
      },
      pwdRules: {
        old_password: [
          { required: true, message: this.$t('system.account.oldPasswordRequired'), trigger: 'blur' }
        ],
        new_password: [
          { required: true, message: this.$t('system.account.newPasswordRequired'), trigger: 'blur' },
          { min: 6, message: this.$t('system.account.passwordMin'), trigger: 'blur' }
        ],
        confirm_password: [
          { required: true, message: this.$t('system.account.confirmRequired'), trigger: 'blur' },
          { validator: validateConfirm, trigger: 'blur' }
        ]
      },
      pwdLoading: false
    }
  },
  mounted () {
    this.loadProfile()
  },
  methods: {
    loadProfile () {
      this.profileLoading = true
      this.$api.auth.me()
        .then((r) => {
          this.profile = (r && r.data) || null
        })
        .catch(() => { this.profile = null })
        .finally(() => { this.profileLoading = false })
    },
    formatTime (val) {
      if (!val) return this.$t('system.dash')
      return String(val).replace('T', ' ').substring(0, 19)
    },
    roleLabel (code) {
      const key = `system.account.roleNames.${code}`
      const text = this.$t(key)
      return text !== key ? text : (code || this.$t('system.dash'))
    },
    statusLabel (val) {
      const map = {
        active: this.$t('system.userPerm.statusActive'),
        pending: this.$t('system.userPerm.statusPending'),
        inactive: this.$t('system.userPerm.statusInactive'),
        banned: this.$t('system.userPerm.statusBanned')
      }
      return map[val] || val || this.$t('system.dash')
    },
    memberRoleLabel (role) {
      if (role === 'leader') return this.$t('system.member.roleLeader')
      if (role === 'member') return this.$t('system.member.roleMember')
      return role || ''
    },
    onChangePassword () {
      this.$refs.pwdFormRef.validate((valid) => {
        if (!valid) return
        this.pwdLoading = true
        this.$api.auth.changePassword({
          old_password: this.pwdForm.old_password,
          new_password: this.pwdForm.new_password
        })
          .then(() => {
            this.$message.success(this.$t('system.account.passwordUpdated'))
            this.pwdForm = {
              old_password: '',
              new_password: '',
              confirm_password: ''
            }
            this.$refs.pwdFormRef.resetFields()
          })
          .finally(() => { this.pwdLoading = false })
      })
    }
  }
}
</script>

<style scoped>
.user-account-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.section-card {
  padding: 4px 0;
}

.profile-desc {
  margin-top: 12px;
}

.hint {
  margin: 0 0 12px;
  font-size: 13px;
}

.pwd-form {
  max-width: 480px;
  margin-top: 8px;
}

.role-tag {
  margin-left: 2px;
  opacity: 0.85;
}
</style>
