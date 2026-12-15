import { getLocale } from './locale.js'

/** Whether the UI is English */
export function isEnLocale () {
  return String(getLocale() || '').toLowerCase().startsWith('en')
}

/**
 * Text of a back-end error message for display (the back end returns English messages)
 * @param {string} msg original error
 * @param {number} [code] business error code (unused; kept for call compatibility)
 * @returns {string}
 */
export function translateBackendMessage (msg, code) {
  return String(msg || '').trim()
}
