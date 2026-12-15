
/**
 * Resolve the vue-i18n locale into an en / zh branch
 * @param {string} [locale]
 * @returns {boolean}
 */
export function isEnglishLocale (locale) {
  return String(locale || 'zh-CN').toLowerCase().startsWith('en')
}

/**
 * Return the display name of a dictionary item for the current language
 * @param {{ name_zh?: string, name_en?: string, name?: string, code?: string }} item
 * @param {string} [locale]
 * @returns {string}
 */
export function dictLabel (item, locale) {
  if (!item) return ''
  const en = isEnglishLocale(locale)
  const primary = en
    ? (item.name_en || item.name_zh || item.name)
    : (item.name_zh || item.name_en || item.name)
  return primary || item.code || ''
}

/**
 * Dictionary item label; the Chinese UI may append the English name, the English UI returns only name_en
 * @param {{ name_zh?: string, name_en?: string, name?: string, code?: string }} item
 * @param {string} [locale]
 * @param {{ withCode?: boolean }} [options]
 * @returns {string}
 */
export function dictLabelWithCode (item, locale, options = {}) {
  const label = dictLabel(item, locale)
  if (!label) return ''
  if (!options.withCode || !item) return label
  // English UI: show only name_en, no Chinese/code, so recordings never show bilingual labels
  if (isEnglishLocale(locale)) {
    return label
  }
  const en = String(item.name_en || '').trim()
  const secondary = (en && en !== label) ? en : ''
  return secondary ? `${label} (${secondary})` : label
}
