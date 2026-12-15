
/**
 * Workflow status display (filter/list/detail, values match the back end)
 * @param {(key: string) => string} t
 * @param {string|null|undefined} status
 */
export function workflowStatusLabel (t, status) {
  if (!status) return '—'
  const normalized = status === 'archived' ? 'unorganized' : status
  const path = `imageDb.statusMap.${normalized}`
  const text = t(path)
  return text === path ? normalized : text
}

/**
 * AI review status display
 * @param {(key: string) => string} t
 * @param {string|null|undefined} code
 */
export function aiReviewStatusLabel (t, code) {
  if (!code) return '—'
  const path = `imageDb.aiReview.${code}`
  const text = t(path)
  return text === path ? code : text
}

/**
 * QC status display (pass / need_check / not_recommended)
 * @param {(key: string) => string} t
 * @param {string|null|undefined} code
 */
export function qualityStatusLabel (t, code) {
  if (!code) return '—'
  const path = `imageDb.qualityStatus.${code}`
  const text = t(path)
  return text === path ? code : text
}
