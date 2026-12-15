// Display of the warnings returned by the statistics / comparison back end.
// The back end returns English sentences; the same warning can come from both the
// summary and the test step, so the list is de-duplicated.

/**
 * Text of one statistics warning
 * @param {Function} t vue-i18n $t (unused; kept for call compatibility)
 * @param {string} locale current locale (unused)
 * @param {string} text warning returned by the back end
 * @returns {string}
 */
export function translateStatWarning (t, locale, text) {
  return String(text || '')
}

/**
 * Texts of a list of warnings, without duplicates
 * @param {Function} t
 * @param {string} locale
 * @param {string[]} list
 */
export function translateStatWarnings (t, locale, list) {
  const out = []
  ;(list || []).forEach((w) => {
    const s = translateStatWarning(t, locale, w)
    if (out.indexOf(s) < 0) out.push(s)
  })
  return out
}
