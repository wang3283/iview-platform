<template>
  <div class="register-page">
    <div class="photo-layer"></div>
    <main class="register-shell">
      <section class="register-card">
        <div class="card-head">
          <h2>{{ $t('auth.register.title') }}</h2>
          <p class="sub">{{ $t('auth.register.subtitle') }}</p>
        </div>
        <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large">
          <el-form-item :label="$t('auth.register.username')" prop="username">
            <el-input v-model="form.username" :placeholder="$t('auth.register.usernamePlaceholder')" />
          </el-form-item>
          <el-form-item :label="$t('auth.register.password')" prop="password">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              :placeholder="$t('auth.register.passwordPlaceholder')"
            />
          </el-form-item>
          <el-form-item :label="$t('auth.register.confirmPassword')" prop="confirmPassword">
            <el-input v-model="form.confirmPassword" type="password" show-password />
          </el-form-item>
          <el-form-item :label="$t('auth.register.fullName')" prop="full_name">
            <el-input v-model="form.full_name" :placeholder="$t('auth.register.fullNamePlaceholder')" />
          </el-form-item>
          <el-form-item :label="$t('auth.register.email')">
            <el-input v-model="form.email" />
          </el-form-item>
          <el-form-item :label="$t('auth.register.institution')">
            <el-input v-model="form.institution" />
          </el-form-item>
          <el-form-item :label="$t('auth.register.researchGroup')" prop="register_group_name">
            <el-input
              v-model="form.register_group_name"
              :placeholder="$t('auth.register.researchGroupPlaceholder')"
            />
          </el-form-item>
          <el-form-item :label="$t('auth.register.groupLeader')" prop="register_group_leader_name">
            <el-input
              v-model="form.register_group_leader_name"
              :placeholder="$t('auth.register.groupLeaderPlaceholder')"
            />
          </el-form-item>
          <el-form-item :label="$t('auth.register.project')" prop="register_project_name">
            <el-input
              v-model="form.register_project_name"
              :placeholder="$t('auth.register.projectPlaceholder')"
            />
          </el-form-item>
          <p class="field-hint em-muted">{{ $t('auth.register.groupProjectHint') }}</p>
          <el-button type="primary" class="submit" :loading="loading" @click="onSubmit">
            {{ $t('auth.register.submit') }}
          </el-button>
        </el-form>
        <div class="foot-link">
          {{ $t('auth.register.hasAccount') }}
          <router-link to="/login">{{ $t('auth.register.backLogin') }}</router-link>
        </div>
      </section>
    </main>
  </div>
</template>

<script>
export default {
  name: 'Register',
  data () {
    return {
      loading: false,
      form: {
        username: '',
        password: '',
        confirmPassword: '',
        full_name: '',
        email: '',
        institution: '',
        register_group_name: '',
        register_group_leader_name: '',
        register_project_name: ''
      }
    }
  },
  computed: {
    rules () {
      const validateConfirm = (rule, value, callback) => {
        if (value !== this.form.password) {
          callback(new Error(this.$t('auth.validation.passwordMismatch')))
          return
        }
        callback()
      }
      return {
        username: [{ required: true, message: this.$t('auth.validation.registerUsernameRequired'), trigger: 'blur' }],
        password: [
          { required: true, message: this.$t('auth.validation.passwordRequired'), trigger: 'blur' },
          { min: 6, message: this.$t('auth.validation.passwordMin'), trigger: 'blur' }
        ],
        confirmPassword: [
          { required: true, message: this.$t('auth.validation.confirmPasswordRequired'), trigger: 'blur' },
          { validator: validateConfirm, trigger: 'blur' }
        ],
        full_name: [
          { required: true, message: this.$t('auth.validation.fullNameRequired'), trigger: 'blur' }
        ],
        register_group_name: [
          { required: true, message: this.$t('auth.validation.researchGroupRequired'), trigger: 'blur' }
        ],
        register_group_leader_name: [
          { required: true, message: this.$t('auth.validation.groupLeaderRequired'), trigger: 'blur' }
        ],
        register_project_name: [
          { required: true, message: this.$t('auth.validation.projectRequired'), trigger: 'blur' }
        ]
      }
    }
  },
  methods: {
    onSubmit () {
      this.$refs.formRef.validate((ok) => {
        if (!ok) return
        this.loading = true
        this.$api.auth.register({
          username: this.form.username,
          password: this.form.password,
          email: this.form.email || null,
          full_name: this.form.full_name.trim(),
          institution: this.form.institution || null,
          register_group_name: this.form.register_group_name.trim(),
          register_group_leader_name: this.form.register_group_leader_name.trim(),
          register_project_name: this.form.register_project_name.trim()
        })
          .then((resp) => {
            const msg = (resp && resp.message) || this.$t('auth.register.success')
            this.$message.success(msg)
            this.$router.replace('/login')
          })
          .catch(() => {})
          .finally(() => {
            this.loading = false
          })
      })
    }
  }
}
</script>

<style scoped>
.register-page {
  min-height: 100vh;
  position: relative;
  background: var(--em-login-page-gradient);
}
.photo-layer {
  position: absolute;
  inset: 0;
  opacity: 0.35;
  background: url('../assets/images/login-em-background.png') center/cover;
  pointer-events: none;
}
.register-shell {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 20px;
}
.register-card {
  width: min(440px, 100%);
  padding: 32px;
  border: 1px solid var(--em-border-light);
  background: var(--em-bg-card);
  box-shadow: var(--em-login-card-shadow);
}
.card-head h2 {
  margin: 0 0 8px;
  font-size: 26px;
}
.sub {
  margin: 0;
  color: var(--em-text-secondary);
  font-size: 14px;
}
.field-hint {
  margin: -4px 0 12px;
  font-size: 12px;
  line-height: 1.5;
}
.submit {
  width: 100%;
  margin-top: 8px;
}
.foot-link {
  margin-top: 16px;
  text-align: center;
  font-size: 13px;
  color: var(--em-text-secondary);
}
.foot-link a {
  color: var(--em-color-primary);
  font-weight: 600;
  text-decoration: none;
}

@media (max-width: 640px) {
  .register-shell {
    padding: 24px 12px;
    align-items: flex-start;
  }
  .register-card {
    padding: 24px 18px;
  }
}
</style>
