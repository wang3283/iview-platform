import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import * as ElementIcons from '@element-plus/icons-vue'

import App from './App.vue'
import router from './router/index.js'
import api from './api/api.js'
import i18n, { applyLocale } from './i18n/index.js'
import { getLocale } from './utils/locale.js'
import { resolveMediaUrl } from './utils/download.js'
import { getToken } from './utils/auth.js'
import { initTheme } from './utils/theme.js'
import { applyMobileAdaptAttr } from './utils/iviaUi.js'
import { applyIviaChartResizeAttr } from './utils/iviaChartResize.js'

import './assets/css/variables.css'
import './assets/css/common.css'
import './styles/ivia-mobile.css'

initTheme()
applyMobileAdaptAttr()
applyIviaChartResizeAttr()
// Browser tab title / html lang follow the UI language
applyLocale(getLocale())

const app = createApp(App)

app.use(ElementPlus)
app.use(i18n)
for (const [name, comp] of Object.entries(ElementIcons)) {
  app.component(name, comp)
}
app.use(router)

app.config.globalProperties.$api = api
app.config.globalProperties.$config = api.config
app.config.globalProperties.$mediaUrl = resolveMediaUrl

/**
 * When logged in, call /auth/me first to renew the media-auth cookie, then mount the app, avoiding 401 on first-screen images
 * Failures (not logged in / expired) do not block mounting; the router and interceptors handle them
 */
function ensureMediaCookie () {
  const token = getToken()
  if (!token) return Promise.resolve()
  return fetch(`${api.config.API_BASE_URL}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
    credentials: 'same-origin'
  }).catch(() => {})
}

ensureMediaCookie().then(() => {
  app.mount('#app')
})
