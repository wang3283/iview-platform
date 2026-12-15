// Display helpers for text that the back end writes into reconstruction results
// (method summary, joined label names). The back end writes English text, so both
// helpers return it unchanged; they are kept so callers stay the same.

/**
 * Method summary for display
 * @param {string} text back-end summary, e.g. "Surface Nets · slice-wise fill · Z bridging"
 * @param {string} locale current locale (unused)
 */
export function localizeMethodSummary (text, locale) {
  return String(text || '')
}

/**
 * Joined label names for display
 * @param {string} name label name (several labels joined with ", ")
 * @param {string} locale current locale (unused)
 */
export function localizeLabelNames (name, locale) {
  return String(name || '')
}
