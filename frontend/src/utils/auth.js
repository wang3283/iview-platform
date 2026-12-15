import config from '../api/config.js'

const TOKEN_KEY = 'emview_token'
const USER_KEY = 'emview_user'

export function getToken () {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken (token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

export function getCurrentUser () {
  const raw = localStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch (e) {
    return null
  }
}

export function setCurrentUser (user) {
  if (user) {
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  } else {
    localStorage.removeItem(USER_KEY)
  }
}

/**
 * Whether this is a read-only demo account (role reviewer, backend demo_readonly flag, or login name reviewer)
 * @param {object|null} [user]
 * @returns {boolean}
 */
export function isDemoReadonlyUser (user) {
  const u = user || getCurrentUser()
  if (!u) return false
  if (u.demo_readonly === true) return true
  const role = String(u.role || '').trim().toLowerCase()
  if (role === 'reviewer') return true
  const name = String(u.username || '').trim().toLowerCase()
  return name === 'reviewer'
}

/**
 * Clear the local login state and tell the backend to clear the media auth cookie (failures ignored)
 */
export function clearAuth () {
  if (getToken()) {
    fetch(`${config.API_BASE_URL}/auth/logout`, { method: 'POST', credentials: 'same-origin' })
      .catch(() => {})
  }
  setToken(null)
  setCurrentUser(null)
}

// Prevent repeated popups and redirects on concurrent 401s
let _loginRedirecting = false

// Redirect to the login page (without vue-router, via window.location.href)
export function goLogin () {
  if (_loginRedirecting) return
  clearAuth()
  if (window.location.pathname !== config.LOGIN_PATH) {
    _loginRedirecting = true
    window.location.href = config.LOGIN_PATH
  }
}

export function getLoginPath () {
  return config.LOGIN_PATH
}
