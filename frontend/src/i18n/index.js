// English-only: load en-US messages only

import { createI18n } from 'vue-i18n'
import en from 'element-plus/dist/locale/en.mjs'

import { DEFAULT_LOCALE, SUPPORTED_LOCALES } from './constants.js'
import enUSMessages from './messages/en-US/index.js'

/** Element Plus locale map */
export const ELEMENT_PLUS_LOCALES = {
  'en-US': en
}

/**
 * Get the Element Plus locale object for the platform locale
 * @param {string} locale
 */
export function getElementPlusLocale (locale) {
  return ELEMENT_PLUS_LOCALES[locale] || ELEMENT_PLUS_LOCALES[DEFAULT_LOCALE]
}

const i18n = createI18n({
  legacy: true,
  globalInjection: true,
  locale: DEFAULT_LOCALE,
  fallbackLocale: DEFAULT_LOCALE,
  messages: {
    'en-US': enUSMessages
  }
})

export { SUPPORTED_LOCALES }
export default i18n

/**
 * Apply the UI locale (en-US only): i18n, document title and html lang
 * @param {string} _locale
 */
export function applyLocale (_locale) {
  i18n.global.locale = DEFAULT_LOCALE
  if (typeof document !== 'undefined') {
    document.title = 'iview platform'
    document.documentElement.setAttribute('lang', 'en')
  }
}
