
/**
 * AI analysis task status
 * @param {(key: string) => string} t
 * @param {string|null|undefined} status
 */
export function aiTaskStatusLabel (t, status) {
  const s = (status || '').toLowerCase()
  const key = `aiAnalysis.taskStatus.${s}`
  const text = t(key)
  return text !== key ? text : (status || t('aiAnalysis.taskStatus.unknown'))
}

/**
 * Quantitative summary task status
 * @param {(key: string) => string} t
 * @param {string|null|undefined} status
 */
export function statsTaskStatusLabel (t, status) {
  const s = (status || '').toLowerCase()
  const key = `compare.statsTaskStatus.${s}`
  const text = t(key)
  return text !== key ? text : (status || '-')
}
