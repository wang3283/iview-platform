
import i18n from '../i18n/index.js'

/** Comparable morphometry fields in the AI recognition / summary object tables */
export const MORPHOMETRY_METRICS = [
  { value: 'area_real_um2' },
  { value: 'major_axis_um' },
  { value: 'minor_axis_um' },
  { value: 'perimeter_real_um' },
  { value: 'equivalent_diameter_um' },
  { value: 'roundness' },
  { value: 'aspect_ratio' },
  { value: 'circularity' }
]

/** Measures included in group comparison by default */
export const DEFAULT_COMPARE_METRICS = ['area_real_um2', 'roundness']

/**
 * Field -> display label (i18n)
 * @param {string} code field name
 * @returns {string}
 */
export function morphMetricLabel (code) {
  const key = `compare.morphMetrics.${code}`
  const t = i18n.global.t(key)
  if (t && t !== key) return t
  const row = MORPHOMETRY_METRICS.find((m) => m.value === code)
  return row ? row.value : code
}
