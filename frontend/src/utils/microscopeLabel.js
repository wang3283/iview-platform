
/** Preset microscopes: the UI does not show the internal code */
const PRESET_LABELS = {
  TEM: { 'zh-CN': 'TEM', 'en-US': 'TEM' },
  SEM: { 'zh-CN': 'SEM', 'en-US': 'SEM' },
  SBFSEM: { 'zh-CN': 'SBFSEM', 'en-US': 'SBFSEM' },
  PHOTO: { 'zh-CN': 'Ordinary photo', 'en-US': 'Ordinary photo' }
}

/**
 * Slice stack microscope set (front-end display layer): kept in sync with back-end STACK_MICROSCOPE_CODES
 */
export const STACK_MICROSCOPE_CODES = ['SBFSEM']

/**
 * Whether microscope_code is a slice stack microscope
 * @param {string} code microscope_code
 */
export function isStackMicroscope (code) {
  return STACK_MICROSCOPE_CODES.includes(String(code || '').trim().toUpperCase())
}

/**
 * Resolve the current UI language
 * @param {string} locale vue-i18n locale
 */
export function resolveMicroscopeLocale (locale) {
  if (!locale) return 'zh-CN'
  return String(locale).toLowerCase().startsWith('en') ? 'en-US' : 'zh-CN'
}

/**
 * Single microscope code → user-visible name
 * @param {string} code microscope_code
 * @param {object} [options]
 * @param {string} [options.locale]
 * @param {string} [options.nameZh] dictionary Chinese name
 * @param {string} [options.nameEn] dictionary English name
 */
export function formatMicroscopeLabel (code, options = {}) {
  const loc = resolveMicroscopeLocale(options.locale)
  const c = String(code || '').trim().toUpperCase()
  if (!c) return '—'

  const preset = PRESET_LABELS[c]
  if (preset) {
    return preset[loc] || preset['zh-CN']
  }

  const nameZh = options.nameZh
  const nameEn = options.nameEn
  const dictName = loc === 'en-US'
    ? (nameEn || nameZh)
    : (nameZh || nameEn)
  if (dictName && String(dictName).trim().toUpperCase() !== c) {
    return dictName
  }
  return dictName || c
}

/**
 * image record / detail object
 */
export function formatMicroscopeFromRecord (record, locale) {
  if (!record) return '—'
  return formatMicroscopeLabel(record.microscope_code, {
    locale,
    nameZh: record.microscope_name,
    nameEn: record.microscope_name_en
  })
}

/**
 * dictionary dropdown item label
 */
export function formatMicroscopeDictOption (opt, locale) {
  if (!opt) return '—'
  return formatMicroscopeLabel(opt.code, {
    locale,
    nameZh: opt.name_zh,
    nameEn: opt.name_en
  })
}

/**
 * Comma-separated microscope_codes in batch history
 */
export function formatMicroscopeCodesList (codesStr, locale, dictList = []) {
  const raw = String(codesStr || '').trim()
  if (!raw || raw === '—') return '—'
  const dictMap = {}
  ;(dictList || []).forEach((row) => {
    if (row && row.code) dictMap[String(row.code).toUpperCase()] = row
  })
  return raw.split(/[,;\s]+/).map((part) => {
    const c = part.trim()
    if (!c) return ''
    const d = dictMap[c.toUpperCase()]
    return formatMicroscopeLabel(c, {
      locale,
      nameZh: d && d.name_zh,
      nameEn: d && d.name_en
    })
  }).filter(Boolean).join(', ')
}
