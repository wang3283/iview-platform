import axios from 'axios'
import { ElMessage } from 'element-plus'

import config from './config.js'
import { getToken, goLogin, isDemoReadonlyUser } from '../utils/auth.js'
import { getLocale } from '../utils/locale.js'
import { translateBackendMessage } from '../utils/backendMessage.js'

// Business codes aligned with the backend utils/errors.py
const CODE_UNAUTHORIZED = 10003
const CODE_FORBIDDEN = 10004
const CODE_TOKEN_EXPIRED = 20002
const CODE_LOGIN_FAILED = 20001
const DEMO_READONLY_MSG = 'Demo account: changes will not be saved'

/** Demo read-only hint (follows the UI language) */
function demoReadonlyText () {
  return translateBackendMessage(DEMO_READONLY_MSG)
}

let _sessionExpiredNotified = false

function requestUrl (cfg) {
  return (cfg && cfg.url) || ''
}

function isAuthEntryRequest (url) {
  return url.includes('/auth/login') || url.includes('/auth/register')
}

function shouldForceRelogin (status, code, url) {
  if (isAuthEntryRequest(url)) return false
  if (status === 401) {
    if (code === CODE_LOGIN_FAILED) return false
    return true
  }
  if (status === 403 && code === CODE_LOGIN_FAILED) return true
  return false
}

function isDemoReadonlyMessage (msg, code) {
  if (code === CODE_FORBIDDEN && msg && String(msg).includes('Demo account')) return true
  return String(msg || '') === DEMO_READONLY_MSG
}

function resolveAuthMessage (status, code, fallback) {
  if (isDemoReadonlyMessage(fallback, code)) return DEMO_READONLY_MSG
  if (code === CODE_TOKEN_EXPIRED) return fallback || 'Login expired, please sign in again'
  if (code === CODE_LOGIN_FAILED && status === 401) return fallback || 'Incorrect username or password'
  if (code === CODE_LOGIN_FAILED && status === 403) return fallback || 'Account disabled'
  if (status === 403 && code === CODE_FORBIDDEN) return fallback || 'No permission'
  if (status === 401 || status === 403) return fallback || 'Login expired, please sign in again'
  // The gateway nginx defaults to client_max_body_size of about 1m, so a whole large-image upload gets 413 directly
  if (status === 413) {
    return 'Upload size exceeds the gateway limit (about 1 MB). Refresh the page and retry (chunked upload is enabled); if it still fails, ask the administrator to set client_max_body_size 200m for /emview in the gateway nginx'
  }
  return fallback || 'Request failed'
}

function notifySessionExpired (msg) {
  if (_sessionExpiredNotified) return
  _sessionExpiredNotified = true
  ElMessage.error(msg)
  goLogin()
}

// API modules
import system from './system.js'
import auth from './auth.js'
import image from './image.js'
import ingest from './ingest.js'
import analysis from './analysis.js'
import annotation from './annotation.js'
import statistics from './statistics.js'
import compare from './compare.js'
import download from './download.js'
import sbfsem from './sbfsem.js'

const http = axios.create({
  baseURL: config.API_BASE_URL,
  timeout: 60000
})

/** POST requests allowed to pass, aligned with backend demo_readonly pure computation (excludes apply-predict / save) */
const DEMO_COMPUTE_POST_RE = [
  /\/annotation\/xal-server\/predict(?:\?|$)/,
  /\/annotation\/emview\/predict(?:\?|$)/,
  /\/annotation\/dataset\/preview-metadata-labels(?:\?|$)/,
  /\/sbfsem\/stacks\/[^/?]+\/reconstruction\/preview(?:\?|$)/
]

/** Demo account requests still blocked but without a hint (background requests such as usage heartbeat, automatic scale) */
const DEMO_SILENT_WRITE_RE = [
  /\/ingest\/scale\/[^/?]+\/auto(?:\?|$)/
]

function isDemoComputeAllowedUrl (url) {
  const u = String(url || '')
  return DEMO_COMPUTE_POST_RE.some((re) => re.test(u))
}

function isDemoSilentWriteUrl (url) {
  const u = String(url || '')
  return DEMO_SILENT_WRITE_RE.some((re) => re.test(u))
}

function isWriteHttpMethod (method) {
  const m = String(method || 'get').toLowerCase()
  return m === 'post' || m === 'put' || m === 'patch' || m === 'delete'
}

http.interceptors.request.use(
  (cfg) => {
    const token = getToken()
    cfg.headers = cfg.headers || {}
    if (token) {
      cfg.headers['Authorization'] = `Bearer ${token}`
    }
    cfg.headers['X-Lang'] = String(getLocale() || '').toLowerCase().startsWith('en') ? 'en' : 'zh'
    // Read-only review: block write requests on the front end first and show a yellow warning at once (the backend remains the fallback)
    if (isDemoReadonlyUser() && isWriteHttpMethod(cfg.method)) {
      const url = requestUrl(cfg)
      if (!isAuthEntryRequest(url) && !isDemoComputeAllowedUrl(url)) {
        const silent = !!(cfg && cfg.skipErrorToast) || isDemoSilentWriteUrl(url)
        if (!silent) {
          ElMessage.warning(demoReadonlyText())
        }
        const err = new Error(DEMO_READONLY_MSG)
        err.__demoReadonlyBlocked = true
        err.config = cfg
        return Promise.reject(err)
      }
    }
    return cfg
  },
  (err) => Promise.reject(err)
)

http.interceptors.response.use(
  (resp) => {
    const data = resp.data
    if (data && typeof data === 'object' && 'code' in data) {
      if (data.code === 0) {
        return data
      }
      const msg = data.message || 'Request failed'
      if (data.code === CODE_TOKEN_EXPIRED || data.code === CODE_UNAUTHORIZED) {
        notifySessionExpired(translateBackendMessage(resolveAuthMessage(401, data.code, msg), data.code))
        return Promise.reject(new Error(msg))
      }
      if (isDemoReadonlyMessage(msg, data.code)) {
        ElMessage.warning(demoReadonlyText())
        return Promise.reject(new Error(DEMO_READONLY_MSG))
      }
      ElMessage.error(translateBackendMessage(msg, data.code))
      return Promise.reject(new Error(msg))
    }
    return resp
  },
  (err) => {
    if (err && err.__demoReadonlyBlocked) {
      return Promise.reject(err)
    }
    const status = err && err.response && err.response.status
    const data = err && err.response && err.response.data
    const code = data && data.code
    const url = requestUrl(err.config)
    const msg = (data && data.message) || err.message || 'Network error'

    if (shouldForceRelogin(status, code, url)) {
      notifySessionExpired(translateBackendMessage(resolveAuthMessage(status, code, msg), code))
    } else if (!(err.config && err.config.skipErrorToast)) {
      const isTimeout = err.code === 'ECONNABORTED'
        || /timeout/i.test(String((data && data.message) || err.message || ''))
      if (isTimeout && requestUrl(err.config).includes('/xal-server/apply-predict')) {
        // XalPredictPanel shows a more specific timeout message, to avoid a duplicate English toast
      } else if (isDemoReadonlyMessage(msg, code)) {
        ElMessage.warning(demoReadonlyText())
      } else {
        ElMessage.error(translateBackendMessage(resolveAuthMessage(status, code, msg), code))
      }
    }
    return Promise.reject(err)
  }
)

export default {
  http,
  config,
  system: system(http),
  auth: auth(http),
  image: image(http),
  ingest: ingest(http),
  analysis: analysis(http),
  annotation: annotation(http),
  statistics: statistics(http),
  compare: compare(http),
  download: download(http),
  sbfsem: sbfsem(http)
}
