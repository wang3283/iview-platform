<template>
  <el-card v-if="visible" class="em-card compare-gallery-card" shadow="never">
    <div class="gallery-head panel-head">
      <div>
        <div class="em-section-title">{{ $t('compare.gallery.title') }}</div>
        <p class="gallery-desc em-muted">{{ $t('compare.gallery.desc') }}</p>
      </div>
      <div class="gallery-head-actions">
        <el-button size="small" type="primary" :loading="galleryLoading"
                   :disabled="!taskId" @click="buildGalleryCharts">
          {{ $t('compare.gallery.generate') }}
        </el-button>
        <el-button size="small" :disabled="!galleryItems.length || reportExporting"
                   :loading="reportExporting" @click="onExportGalleryReportPdf">
          {{ $t('compare.gallery.exportReportPdf') }}
        </el-button>
      </div>
    </div>

    <div class="gallery-controls">
      <div class="gallery-control-block">
        <span class="control-label">{{ $t('compare.gallery.chartTypes') }}</span>
        <div class="chart-type-groups">
          <div v-for="grp in chartTypeGroups" :key="grp.id" class="chart-type-group-row">
            <span class="group-label">{{ grp.label }}</span>
            <el-checkbox-group v-model="selectedChartTypes" class="chart-type-group"
                               @change="onChartTypesChange">
              <el-checkbox v-for="opt in grp.options" :key="opt.value"
                           :value="opt.value">{{ opt.label }}</el-checkbox>
            </el-checkbox-group>
          </div>
        </div>
      </div>
      <div v-if="selectedChartTypes.includes('pca_sample')" class="pca-inline-opts">
        <span class="control-label">{{ $t('compare.gallery.pcaClustersK') }}</span>
        <el-input-number v-model="pcaNClusters" :min="2" :max="12" size="small"
                         @change="onPcaClustersChange" />
        <span class="em-muted pca-opt-hint">{{ $t('compare.gallery.pcaGroupColorHint') }}</span>
      </div>
      <p class="layout-hint em-muted">{{ $t('compare.gallery.layoutHint') }}</p>
    </div>

    <el-alert v-if="pcaWarning" type="warning" show-icon :closable="false"
              :title="pcaWarning" class="gallery-error-alert" />

    <div v-if="galleryLoading" class="chart-loading">{{ $t('compare.gallery.generating') }}</div>
    <el-alert v-else-if="galleryLoadError" type="warning" show-icon :closable="false"
              :title="galleryLoadError" class="gallery-error-alert" />
    <el-empty v-else-if="!galleryItems.length"
              :description="$t('compare.gallery.empty')" />

    <div v-else ref="galleryGridRef" class="gallery-grid">
      <div v-for="(item, idx) in galleryItems"
           :key="item.id"
           class="chart-box"
           :class="{ 'chart-box--drag-over': dragOverIndex === idx }"
           :style="chartBoxStyle(item)"
           draggable="true"
           @dragstart="onDragStart(idx, $event)"
           @dragover.prevent="onDragOver(idx)"
           @dragleave="dragOverIndex = -1"
           @drop.prevent="onDrop(idx)">
        <div class="chart-header">
          <span class="drag-hint" :title="$t('compare.gallery.dragHint')">⋮⋮</span>
          <span class="chart-title">{{ item.title }}</span>
          <div class="chart-actions">
            <el-button link type="primary" size="small" @click="onExportItemPng(item)">
              PNG
            </el-button>
            <el-button link type="primary" size="small" @click="onExportItemPdf(item)">
              PDF
            </el-button>
          </div>
        </div>
        <EChartsWrapper v-if="item.engine === 'echarts' && item.config"
                        :ref="(el) => setChartRef(item.id, el)"
                        :option="item.config"
                        :compact="true"
                        :height="item.heightPx + 'px'"
                        class="actual-plot" />
        <div v-else class="gallery-stale-plotly">
          <el-empty :description="item.staleHint || $t('compare.gallery.echartsOnlyHint')" :image-size="48">
            <el-button type="primary" size="small" :loading="galleryLoading" @click="buildGalleryCharts">
              {{ $t('compare.gallery.regenerateBtn') }}
            </el-button>
          </el-empty>
        </div>
        <div class="resize-handle resize-handle--corner"
             :title="$t('compare.gallery.resizeHint')"
             @mousedown.prevent="onResizeStart(item, $event)" />
        <div class="resize-handle resize-handle--edge-e"
             :title="$t('compare.gallery.resizeWidthHint')"
             @mousedown.prevent="onResizeWidthStart(item, $event)" />
      </div>
    </div>
  </el-card>
</template>

<script>
import EChartsWrapper from '../charts/EChartsWrapper.vue'
import { morphMetricLabel } from '../../utils/morphMetrics.js'
import { openMediaDownload } from '../../utils/download.js'
import {
  chartTypeOptionsByGroup,
  loadGalleryChartTypeSelection,
  saveGalleryChartTypeSelection,
  chartTypeLabel
} from '../../utils/compareChartTypes.js'
import { getLocale, LOCALE_CHANGE_EVENT } from '../../utils/locale.js'

const WIDTH_PCT_MIN = 22
const WIDTH_PCT_MAX = 100
const HEIGHT_PX_MIN = 240
const HEIGHT_PX_MAX = 900

let _galleryIdSeq = 1

export default {
  name: 'CompareGallery',
  components: { EChartsWrapper },
  props: {
    taskId: { type: String, default: '' },
    statisticsTaskId: { type: String, default: '' },
    aggregateCtrl: { type: Object, required: true },
    selectedMetrics: { type: Array, default: () => [] }
  },
  data () {
    return {
      selectedChartTypes: loadGalleryChartTypeSelection(),
      chartTypeGroups: [],
      pcaNClusters: 3,
      pcaWarning: '',
      galleryItems: [],
      galleryLoading: false,
      galleryLoadError: '',
      reportExporting: false,
      chartRefs: {},
      dragFromIndex: -1,
      dragOverIndex: -1,
      resizing: null
    }
  },
  computed: {
    visible () {
      return !!(this.taskId || '').trim()
    }
  },
  watch: {
    taskId (val, oldVal) {
      if (val && val !== oldVal) {
        this.galleryItems = []
        this.loadLayoutFromStorage()
        this.buildGalleryCharts()
      }
      if (!val) {
        this.galleryItems = []
      }
    },
    selectedMetrics: {
      deep: true,
      handler () {
        if (this.taskId && this.selectedChartTypes.length) {
          this.buildGalleryCharts()
        }
      }
    },
    statisticsTaskId (val, oldVal) {
      if (val && val !== oldVal && this.selectedChartTypes.includes('pca_sample')) {
        this.buildGalleryCharts()
      }
    }
  },
  mounted () {
    this.chartTypeGroups = chartTypeOptionsByGroup(this.$t.bind(this))
    this.loadLayoutFromStorage()
    if (this.taskId) {
      this.buildGalleryCharts()
    }
    window.addEventListener('mousemove', this.onResizeMove)
    window.addEventListener('mouseup', this.onResizeEnd)
    window.addEventListener(LOCALE_CHANGE_EVENT, this.onLocaleOrThemeChange)
    window.addEventListener('emview-theme-change', this.onLocaleOrThemeChange)
  },
  beforeUnmount () {
    window.removeEventListener('mousemove', this.onResizeMove)
    window.removeEventListener('mouseup', this.onResizeEnd)
    window.removeEventListener(LOCALE_CHANGE_EVENT, this.onLocaleOrThemeChange)
    window.removeEventListener('emview-theme-change', this.onLocaleOrThemeChange)
  },
  methods: {
    chartBoxStyle (item) {
      const w = item.widthPct || 50
      return {
        flex: `0 0 calc(${w}% - 12px)`,
        minWidth: '280px'
      }
    },
    onChartTypesChange (val) {
      saveGalleryChartTypeSelection(val)
      if (this.taskId && val && val.length) {
        this.buildGalleryCharts()
      } else if (!val || !val.length) {
        this.galleryItems = []
      }
    },
    layoutStorageKey () {
      const tid = (this.taskId || '').trim()
      return tid ? `emview.compare.galleryLayout.${tid}` : ''
    },
    loadLayoutFromStorage () {
      const key = this.layoutStorageKey()
      if (!key) return
      try {
        const raw = localStorage.getItem(key)
        this._savedLayout = raw ? JSON.parse(raw) : null
      } catch (e) {
        this._savedLayout = null
      }
    },
    persistLayout () {
      const key = this.layoutStorageKey()
      if (!key) return
      const payload = this.galleryItems.map((it) => ({
        id: it.id,
        metric: it.metric,
        chart_type: it.chart_type,
        widthPct: it.widthPct,
        heightPx: it.heightPx
      }))
      try {
        localStorage.setItem(key, JSON.stringify(payload))
      } catch (e) { /* ignore */ }
    },
    applySavedLayout (items) {
      const saved = this._savedLayout
      if (!saved || !saved.length) return items
      const map = {}
      saved.forEach((s) => {
        const k = `${s.metric}::${s.chart_type}`
        map[k] = s
      })
      return items.map((it) => {
        const hit = map[`${it.metric}::${it.chart_type}`]
        if (!hit) return it
        return Object.assign({}, it, {
          widthPct: hit.widthPct || it.widthPct,
          heightPx: hit.heightPx || it.heightPx
        })
      })
    },
    setChartRef (id, el) {
      if (el) {
        this.chartRefs[id] = el
      } else if (this.chartRefs[id]) {
        delete this.chartRefs[id]
      }
    },
    onLocaleOrThemeChange () {
      if (this.taskId && this.selectedChartTypes.length) {
        this.buildGalleryCharts()
      }
    },
    onPcaClustersChange () {
      if (this.taskId && this.selectedChartTypes.includes('pca_sample')) {
        this.buildGalleryCharts()
      }
    },
    /** Look up the summary ST ID from the comparison task (when the URL only carries CMP) */
    resolveStatisticsTaskId () {
      const sid = (this.statisticsTaskId || '').trim()
      if (sid) return Promise.resolve(sid)
      const cmp = (this.taskId || '').trim()
      if (!cmp) return Promise.resolve('')
      return this.$api.compare.listTasks({ page: 1, page_size: 100 })
        .then((r) => {
          const items = (r && r.data && r.data.items) || []
          const hit = items.find((t) => t.comparison_task_id === cmp)
          return (hit && hit.statistics_task_id) || ''
        })
        .catch(() => '')
    },
    fetchPcaGalleryItem (stId) {
      return this.$api.statistics.pcaCluster(stId, {
        n_clusters: this.pcaNClusters,
        label_mode: 'group',
        locale: getLocale()
      }).then((r) => {
        const data = (r && r.data) || {}
        const points = data.points || []
        if (data.status === 'insufficient_data' || !points.length) {
          this.pcaWarning = data.message || this.$t('compare.gallery.pcaInsufficient')
          return null
        }
        this.pcaWarning = ''
        const id = `g-${_galleryIdSeq++}`
        return {
          id,
          metric: '__pca__',
          chart_type: 'pca_sample',
          engine: 'echarts',
          title: chartTypeLabel(this.$t.bind(this), 'pca_sample'),
          config: this.buildPcaEchartsOption(data),
          widthPct: 55,
          heightPx: 400
        }
      }).catch((err) => {
        this.pcaWarning = (err && err.message) || this.$t('compare.gallery.pcaInsufficient')
        return null
      })
    },
    /** PCA scatter ECharts option (consistent with Statistics, avoids loading plotly in the gallery) */
    buildPcaEchartsOption (res) {
      const points = (res && res.points) || []
      const ev = (res && res.explained_variance) || []
      const useGroup = ((res && res.label_mode) || 'cluster') === 'group'
      const palette = [
        '#0072B2', '#E69F00', '#009E73', '#CC79A7',
        '#56B4E9', '#D55E00', '#F0E442', '#999999'
      ]
      const buckets = new Map()
      points.forEach((p) => {
        let key
        if (useGroup) key = p.group || '—'
        else {
          const c = Number.isFinite(p.cluster) ? p.cluster : 0
          key = `Cluster ${c + 1}`
        }
        if (!buckets.has(key)) buckets.set(key, [])
        buckets.get(key).push(p)
      })
      const legend = Array.from(buckets.keys())
      const series = legend.map((name, i) => ({
        name,
        type: 'scatter',
        symbolSize: 10,
        itemStyle: { color: palette[i % palette.length], opacity: 0.85 },
        data: (buckets.get(name) || []).map((p) => ({
          value: [p.pc1, p.pc2],
          image_id: p.image_id
        }))
      }))
      const pc1 = ev.length ? `PC1 (${(ev[0] * 100).toFixed(1)}%)` : 'PC1'
      const pc2 = ev.length > 1 ? `PC2 (${(ev[1] * 100).toFixed(1)}%)` : 'PC2'
      return {
        title: {
          text: chartTypeLabel(this.$t.bind(this), 'pca_sample') + ` · n=${res.n_samples || points.length}`,
          left: 'center',
          textStyle: { fontSize: 13 }
        },
        tooltip: {
          trigger: 'item',
          formatter (params) {
            const d = params.data || {}
            const xy = d.value || params.value || []
            return `${d.image_id || ''}<br/>${params.seriesName || ''}<br/>PC1: ${xy[0]}<br/>PC2: ${xy[1]}`
          }
        },
        legend: { data: legend, top: 28, type: 'scroll' },
        grid: { left: 56, right: 28, top: 72, bottom: 48 },
        xAxis: { type: 'value', name: pc1, nameLocation: 'middle', nameGap: 28, scale: true },
        yAxis: { type: 'value', name: pc2, nameLocation: 'middle', nameGap: 40, scale: true },
        series
      }
    },
    buildGalleryCharts () {
      const tid = (this.taskId || '').trim()
      const metrics = (this.selectedMetrics || []).slice()
      const types = (this.selectedChartTypes || []).slice()
      const metricTypes = types.filter((t) => t !== 'pca_sample')
      const wantPca = types.includes('pca_sample')
      this.galleryLoadError = ''
      this.pcaWarning = ''
      if (!tid) return Promise.resolve()
      if (!types.length) {
        this.galleryItems = []
        this.galleryLoadError = this.$t('compare.gallery.needTypesOrMetrics')
        return Promise.resolve()
      }
      if (metricTypes.length && !metrics.length) {
        this.galleryItems = []
        this.galleryLoadError = this.$t('compare.gallery.needTypesOrMetrics')
        return Promise.resolve()
      }
      if (!metricTypes.length && !wantPca) {
        this.galleryItems = []
        this.galleryLoadError = this.$t('compare.gallery.needTypesOrMetrics')
        return Promise.resolve()
      }
      this.galleryLoading = true
      this.galleryItems = []
      return this.resolveStatisticsTaskId()
        .then((stId) => {
          const reqs = []
          metrics.forEach((metric) => {
            metricTypes.forEach((chartType) => {
              reqs.push(
                this.$api.compare.aggregate(tid, {
                  chart_type: chartType,
                  metric,
                  level: this.aggregateCtrl.level,
                  target_code: this.aggregateCtrl.target_code || undefined,
                  stat_method: this.aggregateCtrl.stat_method,
                  adjust_method: this.aggregateCtrl.adjust_method,
                  locale: getLocale()
                }).then((r) => {
                  const data = (r && r.data) || {}
                  const cfg = data.chart_config || {}
                  const engine = data.chart_engine || 'echarts'
                  const hasEcharts = engine === 'echarts' && Array.isArray(cfg.series) && cfg.series.length
                  if (!hasEcharts) return null
                  const id = `g-${_galleryIdSeq++}`
                  return {
                    id,
                    metric,
                    chart_type: chartType,
                    engine,
                    title: `${morphMetricLabel(metric)} · ${chartTypeLabel(this.$t.bind(this), chartType)}`,
                    config: cfg,
                    widthPct: 50,
                    heightPx: 360
                  }
                }).catch(() => null)
              )
            })
          })
          if (wantPca) {
            if (!stId) {
              this.pcaWarning = this.$t('compare.gallery.pcaNeedStatsTask')
            } else {
              reqs.push(this.fetchPcaGalleryItem(stId))
            }
          }
          return Promise.all(reqs)
        })
        .then((rows) => {
          let items = (rows || []).filter(Boolean)
          items = this.applySavedLayout(items)
          this.galleryItems = items
          if (!items.length) {
            const parts = []
            if (this.pcaWarning) parts.push(this.pcaWarning)
            if (!parts.length) parts.push(this.$t('compare.gallery.empty'))
            this.galleryLoadError = parts.join('; ')
          } else {
            this.galleryLoadError = ''
            this.persistLayout()
          }
        })
        .catch((err) => {
          this.galleryItems = []
          this.galleryLoadError = (err && err.message) || this.$t('compare.gallery.failed')
        })
        .finally(() => { this.galleryLoading = false })
    },
    getChartRef (item) {
      return this.chartRefs[item.id]
    },
    downloadDataUrl (dataUrl, filename) {
      if (!dataUrl) return false
      const a = document.createElement('a')
      a.href = dataUrl
      a.download = filename
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      return true
    },
    captureItemImage (item, format) {
      const chart = this.getChartRef(item)
      if (!chart || !chart.getDataUrl) {
        return Promise.reject(new Error(this.$t('compare.messages.chartNotReady')))
      }
      const safe = (item.title || 'chart').replace(/[^\w\u4e00-\u9fff.-]+/g, '_')
      const ext = format === 'svg' ? 'svg' : 'png'
      const raw = chart.getDataUrl({ type: ext === 'svg' ? 'svg' : 'png', pixelRatio: 2 })
      return Promise.resolve(raw).then((url) => ({
        url,
        filename: `iview-${safe}.${ext}`,
        format: ext
      }))
    },
    onExportItemPng (item) {
      this.captureItemImage(item, 'png')
        .then(({ url, filename }) => {
          if (this.downloadDataUrl(url, filename)) {
            this.$message.success(this.$t('compare.messages.chartExported'))
          }
        })
        .catch((err) => {
          this.$message.warning((err && err.message) || this.$t('compare.gallery.failed'))
        })
    },
    onExportItemPdf (item) {
      this.captureItemImage(item, 'png')
        .then(({ url, filename, format }) => {
          const base64 = url.split(',')[1] || url
          return this.$api.compare.exportGalleryPdf(this.taskId, {
            images: [{ title: item.title, data_base64: base64, format }],
            filename: filename.replace(/\.png$/i, '.pdf')
          })
        })
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.gallery.pdfDone'))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
        .catch((err) => {
          this.$message.warning((err && err.message) || this.$t('compare.gallery.failed'))
        })
    },
    onExportGalleryReportPdf () {
      if (!this.galleryItems.length) return
      this.reportExporting = true
      const captures = this.galleryItems.map((item) =>
        this.captureItemImage(item, 'png').then(({ url, format }) => ({
          title: item.title,
          data_base64: url.split(',')[1] || url,
          format
        }))
      )
      Promise.all(captures)
        .then((images) => this.$api.compare.exportGalleryPdf(this.taskId, { images }))
        .then((r) => {
          const data = r && r.data
          if (data && openMediaDownload(data)) {
            this.$message.success(this.$t('compare.gallery.reportDone'))
          } else {
            this.$message.warning(this.$t('compare.messages.exportNoUrl'))
          }
        })
        .catch((err) => {
          this.$message.warning((err && err.message) || this.$t('compare.gallery.failed'))
        })
        .finally(() => { this.reportExporting = false })
    },
    onDragStart (idx, ev) {
      this.dragFromIndex = idx
      if (ev && ev.dataTransfer) {
        ev.dataTransfer.effectAllowed = 'move'
        ev.dataTransfer.setData('text/plain', String(idx))
      }
    },
    onDragOver (idx) {
      this.dragOverIndex = idx
    },
    onDrop (toIdx) {
      const from = this.dragFromIndex
      this.dragFromIndex = -1
      this.dragOverIndex = -1
      if (from < 0 || from === toIdx) return
      const list = this.galleryItems.slice()
      const [row] = list.splice(from, 1)
      list.splice(toIdx, 0, row)
      this.galleryItems = list
      this.persistLayout()
    },
    galleryGridWidth () {
      const grid = this.$refs.galleryGridRef
      return (grid && grid.clientWidth) ? grid.clientWidth : 960
    },
    onResizeStart (item, ev) {
      this.resizing = {
        id: item.id,
        mode: 'corner',
        startX: ev.clientX,
        startY: ev.clientY,
        startW: item.widthPct || 50,
        startH: item.heightPx || 360,
        gridWidth: this.galleryGridWidth()
      }
    },
    onResizeWidthStart (item, ev) {
      this.resizing = {
        id: item.id,
        mode: 'width',
        startX: ev.clientX,
        startW: item.widthPct || 50,
        gridWidth: this.galleryGridWidth()
      }
    },
    onResizeMove (ev) {
      if (!this.resizing) return
      const idx = this.galleryItems.findIndex((it) => it.id === this.resizing.id)
      if (idx < 0) return
      const gap = 16
      const gridW = Math.max(this.resizing.gridWidth || 960, 320)
      if (this.resizing.mode === 'width' || this.resizing.mode === 'corner') {
        const deltaX = ev.clientX - this.resizing.startX
        const pctDelta = ((deltaX + gap * 0.5) / gridW) * 100
        const nextW = Math.min(
          WIDTH_PCT_MAX,
          Math.max(WIDTH_PCT_MIN, this.resizing.startW + pctDelta)
        )
        this.galleryItems[idx].widthPct = Math.round(nextW)
      }
      if (this.resizing.mode === 'corner') {
        const deltaY = ev.clientY - this.resizing.startY
        const nextH = Math.min(
          HEIGHT_PX_MAX,
          Math.max(HEIGHT_PX_MIN, this.resizing.startH + deltaY)
        )
        this.galleryItems[idx].heightPx = Math.round(nextH)
      }
    },
    onResizeEnd () {
      if (this.resizing) {
        this.persistLayout()
        this.resizing = null
      }
    }
  }
}
</script>

<style scoped>
.compare-gallery-card {
  margin-bottom: 12px;
}
.gallery-head {
  align-items: flex-start;
}
.gallery-head-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}
.gallery-desc {
  margin: 4px 0 0;
  font-size: 12px;
}
.gallery-controls {
  margin-bottom: 12px;
}
.gallery-control-block {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 8px 16px;
}
.control-label {
  font-size: 12px;
  color: var(--em-text-secondary);
  min-width: 72px;
  padding-top: 6px;
}
.chart-type-group {
  flex: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
}
.layout-hint {
  margin: 8px 0 0;
  font-size: 12px;
}
.pca-inline-opts {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-top: 10px;
}
.pca-opt-hint {
  font-size: 12px;
}
.gallery-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: flex-start;
}
.chart-box {
  position: relative;
  padding: 12px 12px 20px;
  background-color: var(--em-bg-field);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
  box-sizing: border-box;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.chart-box--drag-over {
  border-color: var(--em-color-primary);
  box-shadow: 0 0 0 2px var(--em-color-primary-soft);
}
.chart-header {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  font-size: 12px;
}
.drag-hint {
  cursor: grab;
  color: var(--em-text-secondary);
  user-select: none;
  font-weight: 700;
  letter-spacing: -2px;
}
.chart-title {
  flex: 1;
  line-height: 1.4;
  word-break: break-word;
}
.chart-actions {
  flex-shrink: 0;
}
.resize-handle {
  position: absolute;
  opacity: 0.5;
  z-index: 2;
}
.resize-handle:hover {
  opacity: 1;
}
.resize-handle--corner {
  right: 4px;
  bottom: 4px;
  width: 16px;
  height: 16px;
  cursor: nwse-resize;
  border-right: 2px solid var(--em-text-secondary);
  border-bottom: 2px solid var(--em-text-secondary);
}
.resize-handle--edge-e {
  top: 28px;
  right: 0;
  width: 8px;
  bottom: 24px;
  cursor: ew-resize;
  border-right: 2px solid var(--em-color-primary);
  border-radius: 0 2px 2px 0;
}
.chart-type-groups {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.chart-type-group-row {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 6px 12px;
}
.group-label {
  font-size: 11px;
  color: var(--em-text-secondary);
  min-width: 56px;
  padding-top: 6px;
}
.chart-loading {
  padding: 48px 0;
  text-align: center;
  color: var(--em-text-secondary);
}
.gallery-error-alert {
  margin-bottom: 8px;
}
.actual-plot {
  width: 100%;
  min-height: 200px;
  background-color: var(--em-bg-field);
  border-radius: var(--em-radius-sm);
}
</style>
