
/** Currently valid workflow statuses (excluding the legacy "archived") */
export const IMAGE_STATUS_LIST = ['unorganized', 'pending_label', 'annotated']

/** Legacy statuses (only to display old data; not offered for new or batch status changes) */
export const LEGACY_IMAGE_STATUSES = ['qc_passed', 'used_in_training', 'ai_analyzed', 'report_generated']

/**
 * Status dropdown options (including the current value if it is a legacy status)
 * @param {Function} labelFn - (status) => string
 * @param {string|null} current - current image status
 */
export function buildStatusOptions (labelFn, current) {
  const set = new Set(IMAGE_STATUS_LIST)
  if (current && !set.has(current)) {
    set.add(current)
  }
  return Array.from(set).map((value) => ({
    value,
    label: labelFn(value)
  }))
}
