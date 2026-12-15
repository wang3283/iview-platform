
export const THEME_STORAGE_KEY = 'emview.theme'
export const THEME_APPLIED_ATTR = 'data-theme'

/** @typedef {'light'|'dark'|'system'} ThemePreference */
/** @typedef {'light'|'dark'} AppliedTheme */

const MEDIA_QUERY = '(prefers-color-scheme: dark)'

/**
 * Read the system color preference
 * @returns {AppliedTheme}
 */
export function getSystemTheme () {
  if (typeof window === 'undefined' || !window.matchMedia) {
    return 'dark'
  }
  return window.matchMedia(MEDIA_QUERY).matches ? 'dark' : 'light'
}

/**
 * Validate the user preference
 * @param {string|null|undefined} value
 * @returns {ThemePreference}
 */
export function normalizeThemePreference (value) {
  if (value === 'light' || value === 'dark' || value === 'system') {
    return value
  }
  return 'system'
}

/**
 * Read the user theme preference (follows the system by default)
 * @returns {ThemePreference}
 */
export function getThemePreference () {
  if (typeof localStorage === 'undefined') {
    return 'system'
  }
  return normalizeThemePreference(localStorage.getItem(THEME_STORAGE_KEY))
}

/**
 * Resolve the user preference to the theme actually applied
 * @param {ThemePreference} preference
 * @returns {AppliedTheme}
 */
export function resolveAppliedTheme (preference) {
  if (preference === 'light' || preference === 'dark') {
    return preference
  }
  return getSystemTheme()
}

/**
 * Theme currently in effect
 * @returns {AppliedTheme}
 */
export function getAppliedTheme () {
  return resolveAppliedTheme(getThemePreference())
}

/**
 * Write html[data-theme]
 * @param {AppliedTheme} theme
 */
export function applyThemeToDocument (theme) {
  if (typeof document === 'undefined') {
    return
  }
  document.documentElement.setAttribute(THEME_APPLIED_ATTR, theme)
  document.documentElement.style.colorScheme = theme
}

/**
 * Set the user theme preference and apply it immediately
 * @param {ThemePreference} preference
 */
export function setThemePreference (preference) {
  const normalized = normalizeThemePreference(preference)
  if (typeof localStorage !== 'undefined') {
    localStorage.setItem(THEME_STORAGE_KEY, normalized)
  }
  applyThemeToDocument(resolveAppliedTheme(normalized))
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('emview-theme-change', {
      detail: {
        preference: normalized,
        applied: resolveAppliedTheme(normalized)
      }
    }))
  }
}

let systemListenerBound = false

/**
 * When the system theme changes, sync if the user chose "follow system"
 */
function bindSystemThemeListener () {
  if (systemListenerBound || typeof window === 'undefined' || !window.matchMedia) {
    return
  }
  systemListenerBound = true
  const mq = window.matchMedia(MEDIA_QUERY)
  const onChange = () => {
    if (getThemePreference() === 'system') {
      applyThemeToDocument(getSystemTheme())
      window.dispatchEvent(new CustomEvent('emview-theme-change', {
        detail: {
          preference: 'system',
          applied: getSystemTheme()
        }
      }))
    }
  }
  if (typeof mq.addEventListener === 'function') {
    mq.addEventListener('change', onChange)
  } else if (typeof mq.addListener === 'function') {
    mq.addListener(onChange)
  }
}

/**
 * Initialize the theme at app start (logic shared by main.js and the index.html preload script)
 */
export function initTheme () {
  applyThemeToDocument(getAppliedTheme())
  bindSystemThemeListener()
}

/**
 * Read a CSS variable (for JS rendering such as charts / Konva)
 * @param {string} name e.g. --em-text-primary
 * @param {HTMLElement} [el]
 * @returns {string}
 */
export function readCssVar (name, el) {
  if (typeof document === 'undefined') {
    return ''
  }
  const target = el || document.documentElement
  return getComputedStyle(target).getPropertyValue(name).trim()
}
