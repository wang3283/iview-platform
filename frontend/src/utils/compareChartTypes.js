
/** Chart types that still use Plotly (true violin / density surface, etc.) */
export const PLOTLY_CHART_TYPES = []  // Violin is now ECharts; keep an empty array + isPlotlyChartType as fallback

/** Charts for "group x continuous measure" (aligned with compare_svc_charts) */
export const COMPARE_GROUP_CHART_TYPES = [
  { value: 'scatter_bar', group: 'compare', recommended: true, engine: 'echarts' },
  { value: 'bar_sem', group: 'compare', recommended: false, engine: 'echarts' },
  { value: 'bar', group: 'summary', recommended: false, engine: 'echarts' },
  // Default recommendation (all ECharts; formerly avoided prefetching vendor-plotly)
  { value: 'scatter_violin', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'violin', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'density', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'box', group: 'distribution', recommended: true, engine: 'echarts' },
  { value: 'ecdf', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'hist', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'strip', group: 'distribution', recommended: false, engine: 'echarts' },
  { value: 'heatmap', group: 'summary', recommended: false, engine: 'echarts' },
  { value: 'radar', group: 'summary', recommended: false, engine: 'echarts' }
]

/** Extra charts for the chart set (PCA etc., not using the compare aggregate API) */
export const COMPARE_GALLERY_EXTRA_TYPES = [
  { value: 'pca_sample', group: 'multivariate', recommended: true, engine: 'echarts' }
]

/** Group multi-select for the chart set */
export const CHART_TYPE_GROUP_ORDER = ['compare', 'distribution', 'summary', 'multivariate']

/** Extra main-chart types (multi-target etc.) */
export const COMPARE_MAIN_EXTRA_TYPES = [
  { value: 'all_targets', group: 'multi' }
]

export const ALL_GALLERY_CHART_TYPE_DEFS = COMPARE_GROUP_CHART_TYPES.concat(
  COMPARE_GALLERY_EXTRA_TYPES
)

export const DEFAULT_GALLERY_CHART_TYPES = ALL_GALLERY_CHART_TYPE_DEFS
  .filter((t) => t.recommended)
  .map((t) => t.value)

export const DEFAULT_MAIN_CHART_TYPE = 'scatter_bar'

const LS_GALLERY_TYPES = 'emview.compare.galleryChartTypes'

/**
 * Read the chart types selected for the chart set
 * @returns {string[]}
 */
export function loadGalleryChartTypeSelection () {
  try {
    const raw = localStorage.getItem(LS_GALLERY_TYPES)
    if (!raw) return DEFAULT_GALLERY_CHART_TYPES.slice()
    const parsed = JSON.parse(raw)
    if (Array.isArray(parsed) && parsed.length) return parsed
  } catch (e) { /* ignore */ }
  return DEFAULT_GALLERY_CHART_TYPES.slice()
}

/**
 * Save the chart-type selection for the chart set
 * @param {string[]} types
 */
export function saveGalleryChartTypeSelection (types) {
  try {
    localStorage.setItem(LS_GALLERY_TYPES, JSON.stringify(types || []))
  } catch (e) { /* ignore */ }
}

/**
 * Vue i18n chart type label
 * @param {Function} t vue-i18n $t
 * @param {string} value chart type id
 */
export function chartTypeLabel (t, value) {
  const key = `compare.chartTypes.${value}`
  const label = t(key)
  return label === key ? value : label
}

/**
 * Build the option list with labels
 * @param {Function} t
 * @param {Array<{value:string,group?:string}>} defs
 */
export function chartTypeOptions (t, defs) {
  return (defs || []).map((row) => ({
    value: row.value,
    label: chartTypeLabel(t, row.value),
    group: row.group || 'other'
  }))
}

/**
 * Group by compare / distribution / summary for the chart-set multi-select UI
 * @param {Function} t
 * @param {Array} defs
 */
export function chartTypeOptionsByGroup (t, defs = ALL_GALLERY_CHART_TYPE_DEFS) {
  const all = chartTypeOptions(t, defs)
  return CHART_TYPE_GROUP_ORDER.map((gid) => ({
    id: gid,
    label: t(`compare.gallery.chartTypeGroups.${gid}`),
    options: all.filter((o) => o.group === gid)
  })).filter((g) => g.options.length)
}

/**
 * Whether Plotly rendering is still needed
 * @param {string} value
 */
export function isPlotlyChartType (value) {
  return PLOTLY_CHART_TYPES.indexOf(value) >= 0
}
