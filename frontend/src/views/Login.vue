<template>
  <div class="login-page">
    <div class="photo-layer"></div>
    <div class="beam-layer"></div>
    <div class="scan-layer"></div>
    <div class="grain-layer"></div>

    <main class="login-shell">
      <section class="intro-panel" aria-label="Platform introduction">
        <img class="brand-logo" :src="brandLogoSrc" :alt="$t('common.appName')" />
        <div class="system-kicker">{{ $t('auth.login.kicker') }}</div>
        <h1>{{ $t('auth.login.headline') }}</h1>
        <p class="intro-copy">
          {{ $t('auth.login.intro') }}
        </p>

        <div class="instrument-line">
          <span>{{ $t('auth.login.instrument.tem') }}</span>
          <span>{{ $t('auth.login.instrument.sem') }}</span>
          <span>{{ $t('auth.login.instrument.seg') }}</span>
        </div>

        <div class="capability-grid">
          <div class="capability-item">
            <strong>{{ $t('auth.login.capability.aiTitle') }}</strong>
            <span>{{ $t('auth.login.capability.aiDesc') }}</span>
          </div>
          <div class="capability-item">
            <strong>{{ $t('auth.login.capability.annTitle') }}</strong>
            <span>{{ $t('auth.login.capability.annDesc') }}</span>
          </div>
          <div class="capability-item">
            <strong>{{ $t('auth.login.capability.modelTitle') }}</strong>
            <span>{{ $t('auth.login.capability.modelDesc') }}</span>
          </div>
        </div>
      </section>

      <section class="login-card" aria-label="Sign in">
        <div class="card-head">
          <div>
            <div class="eyebrow">{{ $t('auth.login.secureAccess') }}</div>
            <h2>{{ $t('auth.login.title') }}</h2>
          </div>
        </div>

        <el-form :model="form" ref="formRef" :rules="rules" :validate-on-rule-change="false" label-position="top" class="login-form">
          <el-form-item :label="$t('auth.login.username')" prop="username">
            <el-input
              v-model="form.username"
              :placeholder="$t('auth.login.usernamePlaceholder')"
              prefix-icon="User"
              size="large"
            />
          </el-form-item>
          <el-form-item :label="$t('auth.login.password')" prop="password">
            <el-input
              v-model="form.password"
              type="password"
              show-password
              :placeholder="$t('auth.login.passwordPlaceholder')"
              prefix-icon="Lock"
              size="large"
              @keyup.enter="onSubmit"
            />
          </el-form-item>
          <el-button type="primary" :loading="loading" class="submit" size="large" @click="onSubmit">
            {{ $t('auth.login.submit') }}
          </el-button>
        </el-form>

        <div class="register-link">
          {{ $t('auth.login.noAccount') }}
          <router-link to="/register">{{ $t('auth.login.registerLink') }}</router-link>
        </div>
      </section>
    </main>

    <footer class="copyright">
      <div class="copyright-text">
        <div>{{ $t('common.copyright.line1') }}</div>
        <div>{{ $t('common.copyright.line2Login') }}</div>
      </div>
      <div class="login-footer-controls">
        <div class="login-theme-switch">
          <span class="theme-switch-label">{{ $t('common.theme.label') }}</span>
          <el-radio-group
            v-model="themePreference"
            size="small"
            class="theme-radio-group"
            @change="onThemePreferenceChange"
          >
            <el-radio-button value="system">{{ $t('common.theme.system') }}</el-radio-button>
            <el-radio-button value="dark">{{ $t('common.theme.dark') }}</el-radio-button>
            <el-radio-button value="light">{{ $t('common.theme.light') }}</el-radio-button>
          </el-radio-group>
        </div>
      </div>
    </footer>
  </div>
</template>

<script>
import { clearAuth, setToken, setCurrentUser } from '../utils/auth.js'
import {
  getAppliedTheme,
  getThemePreference,
  setThemePreference
} from '../utils/theme.js'
import logoDark from '../assets/logo/emview-logo.svg'
import logoLight from '../assets/logo/emview-logo-light.svg'

export default {
  name: 'Login',
  data () {
    return {
      loading: false,
      form: { username: '', password: '' },
      themePreference: getThemePreference(),
      appliedTheme: getAppliedTheme()
    }
  },
  computed: {
    rules () {
      return {
        username: [{ required: true, message: this.$t('auth.validation.usernameRequired'), trigger: 'blur' }],
        password: [{ required: true, message: this.$t('auth.validation.passwordRequired'), trigger: 'blur' }]
      }
    },
    brandLogoSrc () {
      return this.appliedTheme === 'light' ? logoLight : logoDark
    }
  },
  mounted () {
    clearAuth()
    window.addEventListener('emview-theme-change', this.onThemeChange)
  },
  beforeUnmount () {
    window.removeEventListener('emview-theme-change', this.onThemeChange)
  },
  methods: {
    onThemeChange (event) {
      const detail = event && event.detail
      this.appliedTheme = (detail && detail.applied) || getAppliedTheme()
      if (detail && detail.preference) {
        this.themePreference = detail.preference
      }
    },
    onThemePreferenceChange (value) {
      setThemePreference(value)
      this.themePreference = value
      this.appliedTheme = getAppliedTheme()
    },
    onSubmit () {
      this.$refs.formRef.validate((ok) => {
        if (!ok) return
        this.loading = true
        this.$api.auth.login(this.form)
          .then((resp) => {
            const data = (resp && resp.data) || {}
            setToken(data.token)
            setCurrentUser(data.user)
            this.$message.success(this.$t('auth.login.success'))
            this.$router.replace('/dashboard')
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
.login-page {
  min-height: 100vh;
  position: relative;
  overflow: hidden;
  isolation: isolate;
  background: var(--em-login-page-gradient);
  transition: background 0.25s ease;
}

.photo-layer,
.beam-layer,
.scan-layer,
.grain-layer {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.photo-layer {
  /* No scale(1.01), to avoid a 7px overflow past the right of the viewport */
  z-index: -4;
  background-image: var(--em-login-photo-overlay), url('../assets/images/login-em-background.png');
  background-size: cover;
  background-position: 46% center;
  opacity: var(--em-login-photo-opacity);
  filter: var(--em-login-photo-filter);
  transition: opacity 0.25s ease, filter 0.25s ease;
}

.beam-layer {
  z-index: -3;
  background: var(--em-login-layer-beam);
  mix-blend-mode: screen;
  opacity: 0.36;
  animation: beam-drift 14s ease-in-out infinite alternate;
}

.scan-layer {
  z-index: -2;
  background: var(--em-login-layer-scan);
  background-size: 100% 40%, 100% 100%;
  opacity: 0.2;
  animation: scan-move 7s linear infinite;
}

.grain-layer {
  z-index: -1;
  background: var(--em-login-layer-grain);
  opacity: 0.34;
}

.login-shell {
  min-height: 100vh;
  width: min(1160px, calc(100% - 64px));
  margin: 0 auto;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 400px;
  align-items: center;
  gap: 92px;
  padding: 64px 0 90px;
}

.intro-panel {
  max-width: 560px;
  color: var(--em-text-primary);
  text-shadow: var(--em-login-intro-shadow);
}

.brand-logo {
  width: 194px;
  max-width: 78%;
  height: auto;
  display: block;
  margin-bottom: 32px;
}

.system-kicker {
  display: inline-flex;
  align-items: center;
  min-height: 24px;
  padding: 0 0 0 10px;
  border-left: 2px solid var(--em-color-primary);
  background: transparent;
  color: var(--em-active-text);
  font-size: 13px;
  font-weight: 650;
  letter-spacing: 0;
}

.intro-panel h1 {
  margin: 18px 0 16px;
  max-width: 560px;
  font-size: clamp(36px, 3.6vw, 50px);
  line-height: 1.16;
  font-weight: 720;
  letter-spacing: 0;
}

.intro-copy {
  max-width: 560px;
  margin: 0;
  color: var(--em-text-regular);
  font-size: 17px;
  line-height: 1.72;
  font-weight: 450;
}

.instrument-line {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 26px;
}

.instrument-line span {
  padding: 6px 10px;
  border: 1px solid var(--em-border-light);
  background: var(--em-login-chip-bg);
  color: var(--em-text-regular);
  font-size: 11px;
  font-weight: 550;
  border-radius: 4px;
}

.capability-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0;
  margin-top: 30px;
  max-width: 560px;
  border-top: 1px solid var(--em-border-base);
  border-bottom: 1px solid var(--em-border-base);
}

.capability-item {
  min-height: 72px;
  padding: 13px 15px;
  border: 0;
  border-right: 1px solid var(--em-border-base);
  background: transparent;
  border-radius: 0;
}

.capability-item:first-child {
  padding-left: 0;
}

.capability-item:last-child {
  border-right: 0;
  padding-right: 0;
}

.capability-item strong {
  display: block;
  color: var(--em-accent-emphasis-text);
  font-size: 13px;
  margin-bottom: 5px;
}

.capability-item span {
  display: block;
  color: var(--em-text-regular);
  font-size: 12px;
  line-height: 1.45;
}

.login-card {
  position: relative;
  width: 100%;
  padding: 34px 32px 30px;
  border: 1px solid var(--em-border-light);
  background: var(--em-login-card-gradient), var(--em-bg-card);
  box-shadow: var(--em-login-card-shadow);
  backdrop-filter: blur(18px);
  border-radius: 6px;
  transition: background 0.25s ease, border-color 0.25s ease, box-shadow 0.25s ease;
}

.login-card::before {
  content: '';
  position: absolute;
  inset: 0;
  border-top: 2px solid var(--em-login-card-top-accent);
  border-radius: 6px;
  pointer-events: none;
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 28px;
}

.eyebrow {
  color: var(--em-color-primary);
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0;
}

.card-head h2 {
  margin: 8px 0 0;
  color: var(--em-text-primary);
  font-size: 28px;
  line-height: 1.15;
  font-weight: 700;
  letter-spacing: 0;
}

.login-form :deep(.el-form-item) {
  margin-bottom: 22px;
}

.login-form :deep(.el-form-item__label) {
  color: var(--em-text-regular);
  font-weight: 600;
}

.login-form :deep(.el-input__wrapper) {
  min-height: 48px;
  background-color: var(--em-bg-field);
  border-radius: 4px;
  box-shadow: 0 0 0 1px var(--em-border-base) inset;
}

.login-form :deep(.el-input__wrapper.is-focus) {
  box-shadow:
    0 0 0 1px var(--em-border-strong) inset,
    0 0 0 4px var(--em-login-input-focus-ring);
}

.submit {
  width: 100%;
  height: 50px;
  margin-top: 4px;
  border: none;
  border-radius: 4px;
  font-weight: 800;
  letter-spacing: 0;
}

.register-link {
  margin-top: 16px;
  text-align: center;
  font-size: 13px;
  color: var(--em-text-secondary);
}

.register-link a {
  color: var(--em-color-primary);
  font-weight: 600;
  text-decoration: none;
}

.copyright {
  position: absolute;
  left: 50%;
  bottom: 14px;
  width: min(1180px, calc(100% - 40px));
  transform: translateX(-50%);
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px 24px;
  color: var(--em-login-copyright);
  font-size: 11px;
  line-height: 1.5;
  z-index: 2;
}

.copyright-text {
  flex: 1;
  min-width: 220px;
}

.login-footer-controls {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 10px;
  min-width: 200px;
}

.login-theme-switch {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 6px;
  width: 100%;
}

.theme-switch-label {
  color: var(--em-text-placeholder);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.06em;
}

.theme-radio-group :deep(.el-radio-button__inner) {
  padding: 6px 10px;
  font-size: 11px;
  background: var(--em-bg-field);
  color: var(--em-text-secondary);
  border-color: var(--em-border-base) !important;
  box-shadow: none !important;
}

.theme-radio-group :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  background: var(--em-menu-active-bg);
  color: var(--em-active-text);
  border-color: var(--em-border-light) !important;
}

@keyframes beam-drift {
  from {
    transform: translate3d(-1.5%, -0.5%, 0);
  }
  to {
    transform: translate3d(1.5%, 0.5%, 0);
  }
}

@keyframes scan-move {
  from {
    background-position: 0 -60vh, 0 0;
  }
  to {
    background-position: 0 120vh, 0 0;
  }
}

@media (max-width: 980px) {
  .login-shell {
    grid-template-columns: 1fr;
    gap: 34px;
    width: min(640px, calc(100% - 32px));
    align-items: start;
    padding-bottom: 120px;
  }

  .intro-panel {
    padding-top: 26px;
  }

  .login-card {
    margin-bottom: 28px;
  }

  .copyright {
    flex-direction: column;
    align-items: stretch;
  }

  .login-footer-controls {
    align-items: stretch;
    width: 100%;
  }

  .login-theme-switch {
    align-items: stretch;
  }
}

@media (max-width: 640px) {
  .photo-layer {
    background-position: 38% center;
    opacity: calc(var(--em-login-photo-opacity) * 0.72);
  }

  .login-shell {
    gap: 22px;
    padding: 22px 0 100px;
  }

  .intro-panel {
    padding-top: 0;
  }

  .system-kicker {
    min-height: 24px;
    padding: 0 9px;
    font-size: 10px;
  }

  .brand-logo {
    width: 176px;
    margin-bottom: 20px;
  }

  .intro-panel h1 {
    margin: 14px 0 10px;
    font-size: 32px;
  }

  .intro-copy {
    font-size: 16px;
    line-height: 1.45;
  }

  .instrument-line {
    gap: 7px;
    margin-top: 16px;
  }

  .instrument-line span {
    padding: 5px 7px;
    font-size: 10px;
  }

  .capability-grid {
    display: none;
  }

  .login-card {
    margin-bottom: 12px;
    padding: 26px 20px;
  }

  .card-head h2 {
    font-size: 26px;
  }

  .copyright {
    position: relative;
    left: auto;
    bottom: auto;
    width: calc(100% - 32px);
    margin: -4px auto 18px;
    transform: none;
    font-size: 10px;
  }
}
</style>
