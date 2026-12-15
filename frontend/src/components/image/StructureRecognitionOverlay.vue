<template>
  <div
    ref="stageRef"
    class="structure-overlay-stage"
    :style="stageStyle"
  >
    <img
      v-if="imageUrl"
      ref="imgRef"
      :src="imageUrl"
      class="structure-overlay-img"
      alt=""
      loading="eager"
      draggable="false"
      @load="onImageLoad"
    />
    <svg
      v-if="viewBox && drawItems.length"
      class="structure-overlay-svg"
      :viewBox="viewBox"
      preserveAspectRatio="xMidYMid meet"
    >
      <template v-for="item in drawItems" :key="item.id">
        <polygon
          v-if="item.type === 'polygon'"
          :points="item.points"
          :fill="item.style.showFill ? item.color : 'none'"
          :fill-opacity="item.style.showFill ? item.style.fillOpacity : 0"
          :stroke="item.style.showStroke ? item.color : 'none'"
          :stroke-width="item.style.showStroke ? 2.5 : 0"
          vector-effect="non-scaling-stroke"
        />
        <rect
          v-else-if="item.type === 'rect'"
          :x="item.bbox[0]"
          :y="item.bbox[1]"
          :width="item.bbox[2]"
          :height="item.bbox[3]"
          :fill="item.style.showFill ? item.color : 'none'"
          :fill-opacity="item.style.showFill ? item.style.fillOpacity : 0"
          :stroke="item.style.showStroke ? item.color : 'none'"
          :stroke-width="item.style.showStroke ? 2.5 : 0"
          vector-effect="non-scaling-stroke"
        />
      </template>
    </svg>
  </div>
</template>

<script>
import { resolveClassDisplayColor } from '../../utils/classColor.js'

const MAX_DISPLAY_HEIGHT = 460

export default {
  name: 'StructureRecognitionOverlay',
  props: {
    imageUrl: {
      type: String,
      default: ''
    },
    objects: {
      type: Array,
      default: () => []
    },
    classList: {
      type: Array,
      default: () => []
    },
    selectedClass: {
      type: String,
      default: ''
    },
    imageWidth: {
      type: Number,
      default: 0
    },
    imageHeight: {
      type: Number,
      default: 0
    },
    fillOpacity: {
      type: Number,
      default: 0.38
    }
  },
  data () {
    return {
      naturalWidth: 0,
      naturalHeight: 0,
      resizeObserver: null
    }
  },
  computed: {
    intrinsicSize () {
      const w = Number(this.imageWidth) || this.naturalWidth || 0
      const h = Number(this.imageHeight) || this.naturalHeight || 0
      if (!w || !h) return null
      return { w, h }
    },
    // Prefer API pixel size for the viewBox, so the SVG still renders when img.naturalWidth is 0 while the tab is hidden
    viewBox () {
      if (!this.intrinsicSize) return ''
      return `0 0 ${this.intrinsicSize.w} ${this.intrinsicSize.h}`
    },
    // Give the stage a non-zero placeholder before the tab is shown, so the absolute SVG does not have zero size
    stageStyle () {
      if (!this.intrinsicSize) return null
      const ratio = this.intrinsicSize.w / this.intrinsicSize.h
      let height = MAX_DISPLAY_HEIGHT
      let width = Math.round(height * ratio)
      if (width > 920) {
        width = 920
        height = Math.round(width / ratio)
      }
      return {
        width: `${width}px`,
        height: `${height}px`
      }
    },
    colorMap () {
      const map = {}
      const rows = this.classList || []
      rows.forEach((row) => {
        if (row && row.code) {
          map[row.code] = resolveClassDisplayColor(row.code, null, rows)
        }
      })
      return map
    },
    displayModeMap () {
      const map = {}
      ;(this.classList || []).forEach((row) => {
        if (row && row.code) {
          const mode = row.display_mode || row.displayMode
          if (mode) {
            map[row.code] = this.normalizeDisplayMode(mode)
          }
        }
      })
      return map
    },
    drawItems () {
      const list = (this.objects || []).filter((o) => {
        if (this.selectedClass && o.class_code !== this.selectedClass) return false
        return this.hasShape(o)
      })
      return list.map((o) => {
        const color = this.colorMap[o.class_code]
          || resolveClassDisplayColor(o.class_code, null, this.classList)
        const style = this.resolveShapeStyle(o.class_code)
        const poly = this.normalizePolygon(o.polygon)
        if (poly) {
          return {
            id: o.id,
            type: 'polygon',
            points: poly.map((p) => `${p[0]},${p[1]}`).join(' '),
            color,
            style
          }
        }
        const bbox = this.normalizeBbox(o.bbox)
        if (bbox) {
          return {
            id: o.id,
            type: 'rect',
            bbox,
            color,
            style
          }
        }
        return null
      }).filter(Boolean)
    }
  },
  watch: {
    imageUrl () {
      this.naturalWidth = 0
      this.naturalHeight = 0
      this.scheduleImageSync()
    },
    imageWidth () {
      this.scheduleImageSync()
      this.$nextTick(() => this.bindResizeObserver())
    },
    objects: {
      handler () {
        this.scheduleImageSync()
      },
      deep: true
    }
  },
  mounted () {
    this.scheduleImageSync()
    this.bindResizeObserver()
  },
  beforeUnmount () {
    this.unbindResizeObserver()
  },
  methods: {
    bindResizeObserver () {
      if (typeof ResizeObserver === 'undefined') return
      this.unbindResizeObserver()
      const stage = this.$refs.stageRef
      if (!stage) return
      this.resizeObserver = new ResizeObserver(() => {
        this.scheduleImageSync()
      })
      this.resizeObserver.observe(stage)
    },
    unbindResizeObserver () {
      if (this.resizeObserver) {
        this.resizeObserver.disconnect()
        this.resizeObserver = null
      }
    },
    hasShape (o) {
      const poly = this.normalizePolygon(o && o.polygon)
      if (poly && poly.length >= 3) return true
      const bbox = this.normalizeBbox(o && o.bbox)
      return !!(bbox && bbox[2] > 0 && bbox[3] > 0)
    },
    normalizePolygon (raw) {
      if (!raw) return null
      let poly = raw
      if (typeof poly === 'string') {
        try {
          poly = JSON.parse(poly)
        } catch (e) {
          return null
        }
      }
      if (!Array.isArray(poly) || poly.length < 3) return null
      const pts = []
      poly.forEach((p) => {
        if (Array.isArray(p) && p.length >= 2) {
          const x = Number(p[0])
          const y = Number(p[1])
          if (Number.isFinite(x) && Number.isFinite(y)) pts.push([x, y])
          return
        }
        if (p && typeof p === 'object') {
          const x = Number(p.x != null ? p.x : p[0])
          const y = Number(p.y != null ? p.y : p[1])
          if (Number.isFinite(x) && Number.isFinite(y)) pts.push([x, y])
        }
      })
      return pts.length >= 3 ? pts : null
    },
    normalizeBbox (bbox) {
      if (!Array.isArray(bbox) || bbox.length < 4) return null
      const a = bbox.map(Number)
      if (a[2] > a[0] && a[3] > a[1]) {
        return [a[0], a[1], a[2] - a[0], a[3] - a[1]]
      }
      return [a[0], a[1], a[2], a[3]]
    },
    normalizeDisplayMode (mode) {
      const value = String(mode || 'contour').trim().toLowerCase()
      if (value === 'fill' || value === 'both' || value === 'contour') {
        return value
      }
      return 'contour'
    },
    /**
     * Choose fill/stroke by class displayMode (SBFSEM matches the workspace; with no config, same as the EM default)
     *
     * Parameters:
     *   classCode (string): class code
     *
     * Returns:
     *   { showFill, showStroke, fillOpacity }
     */
    resolveShapeStyle (classCode) {
      const mode = this.displayModeMap[classCode]
      if (!mode) {
        return {
          showFill: true,
          showStroke: true,
          fillOpacity: this.fillOpacity
        }
      }
      const showFill = mode === 'fill' || mode === 'both'
      const showStroke = mode === 'contour' || mode === 'both'
      return {
        showFill,
        showStroke,
        fillOpacity: showFill ? 0.43 : 0
      }
    },
    onImageLoad () {
      const img = this.$refs.imgRef
      if (!img) return
      this.naturalWidth = img.naturalWidth || 0
      this.naturalHeight = img.naturalHeight || 0
    },
    scheduleImageSync () {
      this.$nextTick(() => {
        const img = this.$refs.imgRef
        if (img && img.complete && img.naturalWidth) {
          this.onImageLoad()
        }
      })
    }
  }
}
</script>

<style scoped>
.structure-overlay-stage {
  position: relative;
  display: inline-block;
  line-height: 0;
  max-width: 100%;
  max-height: 460px;
  overflow: hidden;
}

.structure-overlay-img {
  display: block;
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 460px;
  object-fit: contain;
  user-select: none;
  -webkit-user-drag: none;
  pointer-events: none;
}

.structure-overlay-svg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  z-index: 2;
  pointer-events: none;
}
</style>
