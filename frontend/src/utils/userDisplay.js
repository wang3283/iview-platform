
/**
 * @param {string} [username]
 * @param {string} [fullName]
 * @param {string} [fallback]
 * @param {string} [locale]
 * @returns {string}
 */
export function formatUserWithName (username, fullName, fallback, locale) {
  const user = String(username || '').trim()
  const full = String(fullName || '').trim()
  const fb = String(fallback || '').trim()
  const en = String(locale || '').toLowerCase().startsWith('en')
  const open = en ? ' (' : '('
  const close = en ? ')' : ')'
  if (user) {
    if (full && full !== user) return `${user}${open}${full}${close}`
    return user
  }
  if (fb && fb !== 'unknown') return fb
  return '—'
}
