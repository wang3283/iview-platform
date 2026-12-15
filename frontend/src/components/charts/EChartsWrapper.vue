<template>
  <div ref="chartRef" :style="{ width: width, height: height }"></div>
</template>

<script>
import { use, init } from 'echarts/core'
import {
  BarChart,
  BoxplotChart,
  CustomChart,
  HeatmapChart,
  LineChart,
  RadarChart,
  ScatterChart,
  PieChart
} from 'echarts/charts'
import {
  DataZoomComponent,
  DatasetComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  TransformComponent,
  VisualMapComponent
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { applyJournalTheme } from '../../utils/chartTheme.js'
import { readCssVar } from '../../utils/theme.js'

use([
  BarChart,
  BoxplotChart,
  CustomChart,
  HeatmapChart,
  LineChart,
  RadarChart,
  ScatterChart,
  PieChart,
  DataZoomComponent,
  DatasetComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  MarkPointComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  TransformComponent,
  VisualMapComponent,
  CanvasRenderer
])

export default {
  name: 'EChartsWrapper',
  props: {
    option: { type: Object, required: true },
    width: { type: String, default: '100%' },
    height: { type: String, default: '360px' },
    /** Whether to merge the journal theme (on by default) */
    themed: { type: Boolean, default: true },
    /** Hide the in-chart title when themed is true */
    compact: { type: Boolean, default: false }
  },
  data () {
    return { chart: null, themeBound: false }
  },
  mounted () {
    this.initChart()
    window.addEventListener('emview-theme-change', this.onThemeChange)
    this.themeBound = true
  },
  beforeUnmount () {
    window.removeEventListener('resize', this.handleResize)
    if (this.themeBound) {
      window.removeEventListener('emview-theme-change', this.onThemeChange)
      this.themeBound = false
    }
    if (this.chart) this.chart.dispose()
  },
  watch: {
    option: {
      handler () {
        this.renderChart()
      },
      deep: true
    },
    themed () { this.renderChart() },
    compact () { this.renderChart() }
  },
  methods: {
    /**
     * The backend cannot send JS functions: inject renderItem into custom series with emKind=violin.
     * Fill and stroke are separate, with an optional median line, so overall opacity does not wash out the outline.
     */
    hydrateViolinSeries (option) {
      if (!option || !Array.isArray(option.series)) return option
      // The median line uses the main text color of the theme so it stays visible in dark themes
      const medianColor = readCssVar('--em-text-primary') || '#111827'
      const series = option.series.map((s) => {
        if (!s || s.type !== 'custom' || s.emKind !== 'violin') return s
        const data = Array.isArray(s.data) ? s.data : []
        return {
          ...s,
          coordinateSystem: 'cartesian2d',
          clip: s.clip === true,
          renderItem (params, api) {
            const item = data[params.dataIndex] || {}
            const poly = item.polygon || []
            if (!poly.length) return null
            const points = []
            for (let i = 0; i < poly.length; i++) {
              const pt = poly[i]
              if (!pt || pt.length < 2) continue
              points.push(api.coord([pt[0], pt[1]]))
            }
            if (points.length < 3) return null
            const style = item.itemStyle || {}
            const color = style.color || api.visual('color') || '#0072B2'
            const fillOpacity = style.opacity != null ? style.opacity : 0.42
            const borderOpacity = style.borderOpacity != null ? style.borderOpacity : 0.95
            const children = [
              {
                type: 'polygon',
                shape: { points },
                style: {
                  fill: color,
                  stroke: 'transparent',
                  opacity: fillOpacity
                },
                emphasis: {
                  style: { opacity: Math.min(0.62, fillOpacity + 0.14) }
                }
              },
              {
                type: 'polygon',
                shape: { points },
                style: {
                  fill: 'transparent',
                  stroke: color,
                  opacity: borderOpacity,
                  lineWidth: 1.6,
                  lineJoin: 'round'
                }
              }
            ]
            const med = item.medianLine
            if (Array.isArray(med) && med.length >= 2) {
              const p0 = api.coord(med[0])
              const p1 = api.coord(med[1])
              if (p0 && p1) {
                children.push({
                  type: 'line',
                  shape: { x1: p0[0], y1: p0[1], x2: p1[0], y2: p1[1] },
                  style: {
                    stroke: medianColor,
                    lineWidth: 2,
                    opacity: 0.9,
                    lineCap: 'round'
                  }
                })
              }
            }
            return {
              type: 'group',
              children
            }
          }
        }
      })
      return { ...option, series }
    },
    /**
     * A category X axis rounds fractional coordinates: violin outlines, jittered points and significance bracket midpoints get squashed or misplaced.
     * When such layers are detected, a hidden numeric X axis (-0.5 ~ n-0.5, aligned with category centers) is overlaid to carry them.
     * @param {Object} option
     * @returns {Object}
     */
    attachJitterAxis (option) {
      if (!option || !Array.isArray(option.series)) return option
      const xAxes = Array.isArray(option.xAxis) ? option.xAxis : (option.xAxis ? [option.xAxis] : [])
      const cat = xAxes[0]
      if (!cat || cat.type !== 'category' || xAxes.length > 1) return option
      const cats = Array.isArray(cat.data) ? cat.data : []
      if (!cats.length) return option
      const isFrac = (v) => typeof v === 'number' && Math.abs(v - Math.round(v)) > 1e-6
      const needs = (s) => {
        if (!s) return false
        if (s.type === 'custom' && s.emKind === 'violin') return true
        if (s.type === 'scatter' && Array.isArray(s.data)) {
          return s.data.some((d) => Array.isArray(d) && isFrac(d[0]))
        }
        return false
      }
      if (!option.series.some(needs)) return option
      const valueAxis = {
        type: 'value',
        min: -0.5,
        max: cats.length - 0.5,
        show: false,
        splitLine: false,
        axisLine: { show: false },
        axisLabel: { show: false },
        axisTick: { show: false }
      }
      const series = option.series.map((s) => (needs(s) ? { ...s, xAxisIndex: 1 } : s))
      // Significance annotation coordinates contain fractions like 0.5; move them to an empty series on the numeric axis
      const marks = []
      const cleaned = series.map((s) => {
        if (s.xAxisIndex === 1 || (!s.markPoint && !s.markLine)) return s
        if (s.markPoint) marks.push(['markPoint', s.markPoint])
        if (s.markLine) marks.push(['markLine', s.markLine])
        const next = { ...s }
        delete next.markPoint
        delete next.markLine
        return next
      })
      if (marks.length) {
        const holder = { type: 'scatter', name: '__sig__', xAxisIndex: 1, data: [], silent: true, z: 6 }
        marks.forEach(([k, v]) => { holder[k] = v })
        cleaned.push(holder)
      }
      return { ...option, xAxis: [cat, valueAxis], series: cleaned }
    },
    buildOption () {
      const raw = this.option || {}
      const hydrated = this.attachJitterAxis(this.hydrateViolinSeries(raw))
      if (!this.themed) return hydrated
      return applyJournalTheme(hydrated, { omitTitle: this.compact })
    },
    initChart () {
      this.chart = init(this.$refs.chartRef)
      this.renderChart()
      window.addEventListener('resize', this.handleResize)
    },
    renderChart () {
      if (!this.chart) return
      this.chart.setOption(this.buildOption(), true)
    },
    handleResize () {
      if (this.chart) this.chart.resize()
    },
    onThemeChange () {
      this.renderChart()
    },
    /** For the parent to export PNG / get the instance */
    getChartInstance () {
      return this.chart
    },
    getDataUrl (opts) {
      if (!this.chart) return ''
      return this.chart.getDataURL(Object.assign({ type: 'png', pixelRatio: 2 }, opts || {}))
    }
  }
}
</script>
