// English-only: getLocale always returns en-US; setLocale is a no-op

import { DEFAULT_LOCALE } from '../i18n/constants.js'

export const LOCALE_CHANGE_EVENT = 'emview-locale-change'

/**
 * Current locale (always en-US)
 * @returns {string}
 */
export function getLocale () {
  return DEFAULT_LOCALE
}

/**
 * Kept for compatibility: the UI is English-only, nothing is stored or broadcast
 * @param {string} _locale
 * @returns {string}
 */
export function setLocale (_locale) {
  return DEFAULT_LOCALE
}
