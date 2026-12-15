// Site-wide: ResizeObserver on chart containers redraws charts on rotation / sidebar changes
const observed = new WeakMap()

function resizeTarget (el) {
  try {
    if (el.__echarts__ && typeof el.__echarts__.resize === 'function') {
      el.__echarts__.resize()
      return
    }
    const inst = window.echarts && window.echarts.getInstanceByDom && window.echarts.getInstanceByDom(el)
    if (inst && inst.resize) { inst.resize(); return }
    if (el._fullLayout && window.Plotly && Plotly.Plots && Plotly.Plots.resize) {
      Plotly.Plots.resize(el)
    }
  } catch (_) {}
}

export function bindIviaChartResize (root = typeof document !== 'undefined' ? document.body : null) {
  if (!root || typeof ResizeObserver === 'undefined') return
  if (root.__iviaChartRo) return
  const ro = new ResizeObserver((entries) => {
    for (const ent of entries) resizeTarget(ent.target)
  })
  root.__iviaChartRo = ro
  const scan = () => {
    root.querySelectorAll('.echarts, [_echarts_instance_], .js-plotly-plot, .chart-box, .result-chart').forEach((el) => {
      if (observed.get(el)) return
      observed.set(el, true)
      ro.observe(el)
    })
  }
  scan()
  const mo = new MutationObserver(() => scan())
  mo.observe(root, { childList: true, subtree: true })
  window.addEventListener('orientationchange', () => setTimeout(scan, 200))
}

export function applyIviaChartResizeAttr () {
  if (typeof document === 'undefined') return
  if (!document.documentElement.classList.contains('ivia-mobile-adapt')) return
  bindIviaChartResize(document.body)
}
