
const TIME_POINT_PREFIX = 'Time point:'
const BATCH_PREFIX = 'Batch:'

/**
 * Parse image.tags into structured group information
 * @param {string|null|undefined} tags
 */
export function parseSampleTags (tags) {
  const result = {
    time_point: '',
    batch_tag: '',
    custom_groups: [],
    free_tags: []
  }
  if (!tags) return result
  String(tags).split(',').forEach((part) => {
    const text = part.trim()
    if (!text) return
    if (text.startsWith(TIME_POINT_PREFIX)) {
      result.time_point = text.slice(TIME_POINT_PREFIX.length)
    } else if (text.startsWith(BATCH_PREFIX)) {
      result.batch_tag = text.slice(BATCH_PREFIX.length)
    } else if (text.includes(':')) {
      const idx = text.indexOf(':')
      result.custom_groups.push({
        label: text.slice(0, idx).trim(),
        value: text.slice(idx + 1).trim()
      })
    } else {
      result.free_tags.push(text)
    }
  })
  return result
}

/**
 * Build the image.tags string
 */
export function buildSampleTags ({
  time_point: timePoint,
  batch_tag: batchTag,
  custom_groups: customGroups
}) {
  const parts = []
  const tp = String(timePoint || '').trim()
  if (tp) parts.push(`${TIME_POINT_PREFIX}${tp}`)
  const bt = String(batchTag || '').trim()
  if (bt) parts.push(`${BATCH_PREFIX}${bt}`)
  ;(customGroups || []).forEach((row) => {
    const label = String(row.label || '').trim()
    const value = String(row.value || '').trim()
    if (label && value) {
      const item = `${label}:${value}`
      if (!parts.includes(item)) parts.push(item)
    }
  })
  return parts.length ? parts.join(',') : ''
}
