
/**
 * Format a scientific measure (with thousands separators)
 * @param {*} v raw value
 * @param {number} digits decimal places
 */
export function formatMetric (v, digits = 4) {
  if (v == null || v === '') return '-'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  const d = Math.max(0, Number(digits) || 0)
  return n.toLocaleString('en-US', {
    minimumFractionDigits: d,
    maximumFractionDigits: d
  })
}

/**
 * Format a p value: below 1e-15 shows "< 1e-15" (smaller values are unreliable in double precision and may be computed as 0),
 * below 0.001 uses scientific notation, otherwise 4 decimals
 * @param {*} v raw p value
 */
export function formatPValue (v) {
  if (v == null || v === '') return '-'
  const p = Number(v)
  if (!Number.isFinite(p)) return '-'
  if (p < 1e-15) return '< 1e-15'
  if (p < 0.001) return p.toExponential(2)
  return p.toFixed(4)
}

/**
 * Format a confidence score
 * @param {*} v raw value
 * @param {number} digits decimal places
 */
export function formatConf (v, digits = 4) {
  return formatMetric(v, digits)
}

/**
 * Format the pixel size (μm)
 * @param {*} v raw value
 */
export function formatPixelSize (v) {
  if (v == null || v === '') return '-'
  const n = Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toFixed(6)
}
