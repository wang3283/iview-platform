// UI flag: localStorage ivia_ui_flags overrides the defaults; ivia_ui_legacy=1 restores all new styles at once

/** UI flag defaults */
const UI_FLAG_DEFAULTS = {}
const UI_FLAGS_KEY = 'ivia_ui_flags'
const UI_LEGACY_KEY = 'ivia_ui_legacy'

function readJson (key) {
  try {
    const raw = localStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch (e) {
    return null
  }
}

/**
 * Read a UI flag.
 * Parameter: name - flag name
 * Returns: boolean
 */
export function iviaUiFlag (name) {
  try {
    if (localStorage.getItem(UI_LEGACY_KEY) === '1') return false
  } catch (e) { /* private mode: use the default */ }
  const o = readJson(UI_FLAGS_KEY)
  if (o && typeof o[name] === 'boolean') return o[name]
  return !!UI_FLAG_DEFAULTS[name]
}

// Mobile adaptation flag (root class ivia-mobile-adapt; styles attached separately)
export function iviaMobileAdaptOn () {
  return iviaUiFlag('mobileAdapt', true) && !iviaUiFlag('legacy', false)
}
export function applyMobileAdaptAttr () {
  if (typeof document === 'undefined') return
  const on = iviaMobileAdaptOn()
  document.documentElement.classList.toggle('ivia-mobile-adapt', !!on)
}
