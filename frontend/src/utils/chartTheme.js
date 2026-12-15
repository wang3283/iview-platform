// Wong colorblind-friendly palette, low saturation, print-friendly

import { readCssVar } from './theme.js'

/** Primary group/series colors (data colors, independent of the UI theme) */
export const JOURNAL_PALETTE = [
  '#0072B2',
  '#E69F00',
  '#009E73',
  '#CC79A7',
  '#56B4E9',
  '#D55E00',
  '#F0E442',
  '#999999'
]

/**
 * Read the ECharts base style for the current theme
 * @returns {Object}
 */
export function getJournalChartBase () {
  const fontColor = readCssVar('--em-chart-font')
  const titleColor = readCssVar('--em-text-primary')
  const legendColor = readCssVar('--em-chart-tick')
  const axisLine = readCssVar('--em-chart-axis-line')
  const gridColor = readCssVar('--em-chart-grid')
  const tooltipBg = readCssVar('--em-float-badge-bg')
  const tooltipBorder = readCssVar('--em-border-light')
  const tooltipText = readCssVar('--em-text-regular')

  return {
    backgroundColor: 'transparent',
    animationDuration: 320,
    textStyle: {
      color: fontColor,
      fontFamily: 'Helvetica Neue, Helvetica, Arial, "PingFang SC", "Microsoft YaHei", sans-serif',
      fontSize: 12
    },
    title: {
      left: 'center',
      top: 6,
      textStyle: { color: titleColor, fontSize: 14, fontWeight: 600 }
    },
    legend: {
      textStyle: { color: legendColor, fontSize: 11 },
      top: 30,
      type: 'scroll',
      itemWidth: 12,
      itemHeight: 8,
      itemGap: 12
    },
    grid: {
      left: 64,
      right: 28,
      top: 56,
      bottom: 52,
      containLabel: true
    },
    xAxis: {
      nameGap: 30,
      nameLocation: 'middle',
      nameTextStyle: { color: legendColor, fontSize: 12, padding: [8, 0, 0, 0] },
      axisLine: { lineStyle: { color: axisLine, width: 1.1 } },
      axisTick: { show: true, alignWithLabel: true },
      axisLabel: { color: legendColor, fontSize: 11, hideOverlap: true },
      splitLine: { show: false }
    },
    yAxis: {
      nameGap: 46,
      nameLocation: 'middle',
      nameTextStyle: { color: legendColor, fontSize: 12 },
      // Turn off onZero: with a numeric X axis containing 0, the Y axis line would be pulled to the middle of the chart
      axisLine: { show: true, onZero: false, lineStyle: { color: axisLine, width: 1.1 } },
      axisTick: { show: false },
      axisLabel: { color: legendColor, fontSize: 11 },
      splitLine: { show: true, lineStyle: { color: gridColor, type: 'dashed', width: 1 } }
    },
    tooltip: {
      backgroundColor: tooltipBg,
      borderColor: tooltipBorder,
      borderWidth: 1,
      extraCssText: 'box-shadow: 0 6px 18px rgba(15,23,42,0.12); border-radius: 8px;',
      textStyle: { color: tooltipText, fontSize: 12 },
      confine: true
    }
  }
}

/**
 * Get a journal palette color by index
 * @param {number} idx
 * @returns {string}
 */
export function journalColor (idx) {
  const i = Number(idx) || 0
  return JOURNAL_PALETTE[((i % JOURNAL_PALETTE.length) + JOURNAL_PALETTE.length) % JOURNAL_PALETTE.length]
}

/**
 * Merge an ECharts option with the journal base theme
 * @param {Object} option
 * @param {{ omitTitle?: boolean }} [opts] - when omitTitle is true, hide the in-chart title (the figure card already has one)
 * @returns {Object}
 */
export function applyJournalTheme (option, opts = {}) {
  const base = JSON.parse(JSON.stringify(getJournalChartBase()))
  const merged = Object.assign({}, base, option || {})
  const omitTitle = Boolean(opts && opts.omitTitle)
  if (omitTitle) {
    merged.title = { show: false }
    if (merged.grid) {
      const top = merged.grid.top
      merged.grid = Object.assign({}, merged.grid, {
        top: typeof top === 'number' ? Math.min(top, 40) : 36
      })
    }
  } else if (option && option.title) {
    merged.title = Object.assign({}, base.title, option.title)
  }
  if (option && option.grid) {
    merged.grid = Object.assign({}, base.grid, option.grid)
  }
  if (option && option.xAxis) {
    const xa = Array.isArray(option.xAxis) ? option.xAxis : [option.xAxis]
    merged.xAxis = xa.map((x) => Object.assign({}, base.xAxis, x))
  }
  if (option && option.yAxis) {
    const ya = Array.isArray(option.yAxis) ? option.yAxis : [option.yAxis]
    merged.yAxis = ya.map((y) => Object.assign({}, base.yAxis, y))
  }
  if (option && option.legend && Array.isArray(option.legend.data)) {
    merged.legend = Object.assign({}, merged.legend || {}, {
      data: option.legend.data.filter((n) => n && n !== 'Mean')
    })
  } else if (merged.legend && Array.isArray(merged.legend.data)) {
    merged.legend = Object.assign({}, merged.legend, {
      data: merged.legend.data.filter((n) => n && n !== 'Mean')
    })
  }
  return enforceChartThemeColors(merged)
}

/**
 * After merging the ECharts option, force axis/title/legend UI colors to follow the theme (series data colors are not overridden)
 * @param {Object} merged
 * @returns {Object}
 */
function enforceChartThemeColors (merged) {
  const base = getJournalChartBase()
  merged.textStyle = Object.assign({}, merged.textStyle, {
    color: base.textStyle.color,
    fontFamily: base.textStyle.fontFamily
  })
  if (merged.title && merged.title.show !== false) {
    merged.title = Object.assign({}, merged.title, {
      textStyle: Object.assign({}, merged.title.textStyle, base.title.textStyle)
    })
  }
  if (merged.legend) {
    merged.legend = Object.assign({}, merged.legend, {
      textStyle: Object.assign({}, merged.legend.textStyle, base.legend.textStyle)
    })
  }
  const fixAxis = (axis, baseAxis) => {
    if (!axis) return axis
    const one = (a) => {
      const next = Object.assign({}, a)
      next.axisLine = Object.assign({}, baseAxis.axisLine, a.axisLine, {
        lineStyle: Object.assign(
          {},
          baseAxis.axisLine.lineStyle,
          a.axisLine && a.axisLine.lineStyle,
          baseAxis.axisLine.lineStyle
        )
      })
      next.axisLabel = Object.assign({}, baseAxis.axisLabel, a.axisLabel, {
        color: baseAxis.axisLabel.color
      })
      if (a.splitLine === false) {
        next.splitLine = false
      } else {
        next.splitLine = Object.assign({}, baseAxis.splitLine, a.splitLine, {
          lineStyle: Object.assign(
            {},
            baseAxis.splitLine.lineStyle,
            a.splitLine && a.splitLine.lineStyle,
            baseAxis.splitLine.lineStyle
          )
        })
      }
      return next
    }
    return Array.isArray(axis) ? axis.map(one) : one(axis)
  }
  merged.xAxis = fixAxis(merged.xAxis, base.xAxis)
  merged.yAxis = fixAxis(merged.yAxis, base.yAxis)
  if (merged.tooltip) {
    merged.tooltip = Object.assign({}, base.tooltip, merged.tooltip, {
      textStyle: Object.assign(
        {},
        base.tooltip.textStyle,
        merged.tooltip.textStyle,
        base.tooltip.textStyle
      )
    })
  }
  return merged
}

/**
 * Significance annotation text
 * @param {number|null} p
 * @returns {string}
 */
export function statSigLabel (p) {
  if (p == null || Number.isNaN(Number(p))) return 'ns'
  const v = Number(p)
  if (v < 0.001) return '***'
  if (v < 0.01) return '**'
  if (v < 0.05) return '*'
  return 'ns'
}

/**
 * Add a between-group significance bracket on top of the bar chart (shows only the first pair)
 * @param {Object} option - ECharts option
 * @param {Array<{group_a, group_b, p_value, label}>} pairwise
 * @param {string[]} categories - x-axis group names
 */
export function attachStatBrackets (option, pairwise, categories) {
  if (!pairwise || !pairwise.length || !categories || !categories.length) {
    return option
  }
  const first = pairwise.find((p) => p.label && p.label !== 'ns') || pairwise[0]
  if (!first) return option
  const ia = categories.indexOf(first.group_a)
  const ib = categories.indexOf(first.group_b)
  if (ia < 0 || ib < 0) return option
  const yVals = []
  ;(option.series || []).forEach((s) => {
    if (s.type === 'bar' && Array.isArray(s.data)) {
      s.data.forEach((d) => {
        const v = typeof d === 'object' ? d.value : d
        if (v != null) yVals.push(Number(v))
      })
    }
  })
  const ymax = yVals.length ? Math.max(...yVals) : 0
  const yBase = ymax * 1.08
  const label = first.label || statSigLabel(first.adjusted_p_value ?? first.p_value)
  const graphics = option.graphic || []
  graphics.push({
    type: 'group',
    left: 'center',
    top: 20,
    children: [
      {
        type: 'text',
        style: {
          text: `${first.group_a} vs ${first.group_b}: p=${Number(first.p_value).toExponential(2)} (${label})`,
          fill: readCssVar('--em-chart-tick'),
          font: '11px monospace'
        },
        top: 0
      }
    ]
  })
  return Object.assign({}, option, {
    graphic: graphics,
    yAxis: Object.assign({}, option.yAxis, { max: yBase * 1.15 })
  })
}
