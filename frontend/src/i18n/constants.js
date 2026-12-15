// The user interface is English-only (en-US)

/** localStorage key */
export const LOCALE_STORAGE_KEY = 'emview.locale'

/** Default locale */
export const DEFAULT_LOCALE = 'en-US'

/** Browser language to platform locale */
export const BROWSER_LOCALE_MAP = {
  en: 'en-US',
  'en-US': 'en-US',
  'en-GB': 'en-US'
}

/**
 * Supported locales
 */
export const SUPPORTED_LOCALES = [
  {
    code: 'en-US',
    label: 'English',
    shortLabel: 'EN',
    elementPlusLocale: 'en'
  }
]

/**
 * Validate and normalize a locale (en-US only)
 * @param {string|null|undefined} value
 * @returns {string}
 */
export function normalizeLocale (value) {
  const codes = SUPPORTED_LOCALES.map((item) => item.code)
  if (value && codes.includes(value)) {
    return value
  }
  return DEFAULT_LOCALE
}

/**
 * Initial locale from the browser language (always en-US)
 * @returns {string}
 */
export function detectBrowserLocale () {
  return DEFAULT_LOCALE
}
