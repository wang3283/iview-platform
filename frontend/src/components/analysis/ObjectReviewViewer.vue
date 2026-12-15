<template>
  <div
    class="object-review-viewer"
    tabindex="0"
    @focus="focused = true"
    @blur="focused = false"
  >
    <div v-if="imageUrl" class="review-stage" ref="stageRef">
      <img
        ref="imgRef"
        :src="imageUrl"
        class="review-image"
        alt="review"
        @load="onImageLoad"
      />
      <svg
        v-if="naturalWidth && naturalHeight"
        class="marker-layer"
        :viewBox="`0 0 ${naturalWidth} ${naturalHeight}`"
        preserveAspectRatio="xMidYMid meet"
      >
        <g
          v-for="item in markerItems"
          :key="item.object_id"
          class="marker-group"
          :class="markerClass(item)"
        >
          <polygon
            v-if="item.polygonPoints"
            :points="item.polygonPoints"
            class="marker-poly marker-shape"
            :stroke-width="item.polyStroke"
            @click.stop="onShapeClick(item)"
            @dblclick.stop="onShapeDblClick(item)"
          />
          <rect
            v-else-if="item.bbox"
            :x="item.bbox[0]"
            :y="item.bbox[1]"
            :width="item.bbox[2]"
            :height="item.bbox[3]"
            class="marker-box marker-shape"
            @click.stop="onShapeClick(item)"
            @dblclick.stop="onShapeDblClick(item)"
          />
          <template v-if="showBadge(item)">
            <circle
              :cx="item.cx"
              :cy="item.cy"
              :r="markerStyle.r"
              class="marker-badge"
              :stroke-width="markerStyle.stroke"
              @click.stop="onBadgeClick(item)"
            />
            <text
              :x="item.cx"
              :y="item.cy + markerStyle.labelOffset"
              text-anchor="middle"
              class="marker-label"
              :font-size="markerStyle.fontSize"
              :stroke-width="markerStyle.textStroke"
            >{{ item.index }}</text>
          </template>
          <text
            v-else-if="isDense && item.object_id === highlightId"
            :x="item.cx"
            :y="item.cy + markerStyle.denseLabelOffset"
            text-anchor="middle"
            class="marker-label marker-label-dense"
            :font-size="markerStyle.denseFontSize"
            :stroke-width="markerStyle.textStroke"
          >{{ item.index }}</text>
        </g>
      </svg>
    </div>
    <el-empty v-else description="No annotated image" />

    <div v-if="imageUrl" class="review-legend" :class="{ compact: compact }">
      <template v-if="compact">
        <span class="legend-hint">
          {{ isDense ? $t('aiAnalysis.reviewViewer.denseHint') : $t('aiAnalysis.reviewViewer.compactHint') }}
        </span>
      </template>
      <template v-else>
        <span class="legend-item kept">● Kept (included in statistics)</span>
        <span class="legend-item rejected">● Discarded</span>
        <span class="legend-item pending">● Pending</span>
        <span class="legend-item manual">● Manually added</span>
        <span class="legend-hint">Click an outline to select it; double-click to refine; click the number to toggle keep/discard; press Delete to discard the selected one</span>
      </template>
    </div>
  </div>
</template>

<script>
export default {
  name: 'ObjectReviewViewer',
  props: {
    imageUrl: {
      type: String,
      default: ''
    },
    objects: {
      type: Array,
      default: () => []
    },
    highlightId: {
      type: String,
      default: ''
    },
    compact: {
      type: Boolean,
      default: false
    },
    denseThreshold: {
      type: Number,
      default: 35
    }
  },
  emits: ['toggle', 'select', 'edit'],
  data () {
    return {
      naturalWidth: 0,
      naturalHeight: 0,
      focused: false
    }
  },
  computed: {
    isDense () {
      return (this.objects || []).length >= this.denseThreshold
    },
    markerStyle () {
      if (!this.naturalWidth || !this.naturalHeight) {
        return {
          r: 16,
          fontSize: 13,
          stroke: 1.2,
          labelOffset: 4,
          textStroke: 2,
          denseFontSize: 11,
          denseLabelOffset: 3
        }
      }
      const minDim = Math.min(this.naturalWidth, this.naturalHeight)
      const dense = this.isDense
      const r = dense
        ? Math.max(10, Math.min(16, minDim * 0.018))
        : Math.max(14, Math.min(24, minDim * 0.024))
      return {
        r,
        fontSize: Math.max(11, r * 0.78),
        stroke: Math.max(1.2, r * 0.08),
        labelOffset: r * 0.28,
        textStroke: Math.max(1.5, r * 0.12),
        denseFontSize: Math.max(10, minDim * 0.022),
        denseLabelOffset: Math.max(3, minDim * 0.006)
      }
    },
    markerItems () {
      const polyStroke = Math.max(1.2, this.markerStyle.r * 0.12)
      return (this.objects || []).map((o, idx) => {
        const bbox = this.normalizeBbox(o.bbox)
        const polygonPoints = this.polygonToPoints(o.polygon)
        const center = this.resolveCenter(o.polygon, bbox)
        return {
          object_id: o.object_id,
          index: idx + 1,
          bbox,
          polygonPoints,
          polyStroke,
          cx: center[0],
          cy: center[1],
          included: o.included !== false,
          review_status: o.review_status || 'pending',
          source: o.source || 'ai'
        }
      })
    }
  },
  watch: {
    imageUrl () {
      this.naturalWidth = 0
      this.naturalHeight = 0
    },
    highlightId () {
      this.scrollToHighlight()
    }
  },
  methods: {
    showBadge (item) {
      if (!this.isDense) return true
      return item.object_id === this.highlightId
    },
    normalizeBbox (bbox) {
      if (!bbox || bbox.length < 4) return null
      const a = bbox.map(Number)
      if (a[2] > a[0] && a[3] > a[1]) {
        return [a[0], a[1], a[2] - a[0], a[3] - a[1]]
      }
      return [a[0], a[1], a[2], a[3]]
    },
    polygonToPoints (polygon) {
      if (!polygon || polygon.length < 3) return ''
      return polygon.map((p) => `${Number(p[0])},${Number(p[1])}`).join(' ')
    },
    resolveCenter (polygon, bbox) {
      if (polygon && polygon.length >= 3) {
        let sx = 0
        let sy = 0
        polygon.forEach((p) => {
          sx += Number(p[0])
          sy += Number(p[1])
        })
        return [sx / polygon.length, sy / polygon.length]
      }
      if (bbox) {
        return [bbox[0] + bbox[2] / 2, bbox[1] + bbox[3] / 2]
      }
      return [0, 0]
    },
    onImageLoad () {
      const img = this.$refs.imgRef
      if (!img) return
      this.naturalWidth = img.naturalWidth || 0
      this.naturalHeight = img.naturalHeight || 0
      this.scrollToHighlight()
    },
    markerClass (item) {
      const hl = item.object_id === this.highlightId
      const rejected = item.included === false || item.review_status === 'rejected'
      const accepted = item.included !== false && item.review_status === 'accepted'
      const manual = item.source === 'manual' || item.source === 'corrected'
      return {
        'is-highlight': hl,
        'is-rejected': rejected,
        'is-accepted': accepted && !rejected,
        'is-pending': !rejected && !accepted,
        'is-manual': manual && item.source === 'manual',
        'is-dense': this.isDense
      }
    },
    onShapeClick (item) {
      this.$emit('select', item.object_id)
    },
    onShapeDblClick (item) {
      this.$emit('select', item.object_id)
      this.$emit('edit', item.object_id)
    },
    onBadgeClick (item) {
      this.$emit('select', item.object_id)
      this.$emit('toggle', item.object_id)
    },
    scrollToHighlight () {
      if (!this.highlightId) return
      this.$nextTick(() => {
        const el = this.$refs.stageRef
        if (el && el.scrollIntoView) {
          el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
        }
      })
    }
  }
}
</script>

<style scoped>
.object-review-viewer {
  width: 100%;
  outline: none;
}

.object-review-viewer:focus {
  outline: none;
}

.object-review-viewer:focus .review-stage {
  box-shadow: none;
}

.review-stage {
  position: relative;
  display: inline-block;
  max-width: 100%;
  background: var(--em-viewer-stage-bg);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
  line-height: 0;
}

.review-image {
  display: block;
  max-width: 100%;
  height: auto;
  user-select: none;
}

.marker-layer {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.marker-group {
  pointer-events: none;
}

.marker-shape {
  pointer-events: all;
  cursor: crosshair;
}

.marker-badge {
  pointer-events: all;
  cursor: pointer;
  fill: var(--em-marker-badge-fill);
  stroke: var(--em-marker-badge-stroke);
}

.marker-poly {
  fill: var(--em-marker-poly-fill);
  stroke: var(--em-marker-poly-stroke);
  stroke-width: 1.5;
  vector-effect: non-scaling-stroke;
}

.marker-group.is-dense .marker-poly {
  fill: var(--em-marker-dense-poly-fill, var(--em-marker-poly-fill));
  stroke: var(--em-marker-dense-poly-stroke, var(--em-marker-poly-stroke));
}

.marker-group.is-accepted .marker-poly {
  fill: var(--em-marker-accepted-poly-fill);
  stroke: var(--em-marker-accepted-poly-stroke);
}

.marker-group.is-rejected .marker-poly {
  fill: var(--em-marker-rejected-poly-fill);
  stroke: var(--em-marker-rejected-poly-stroke);
  opacity: 0.55;
}

.marker-group.is-manual .marker-poly {
  fill: var(--em-marker-manual-poly-fill);
  stroke: var(--em-marker-manual-poly-stroke);
  stroke-dasharray: 10 6;
}

.marker-box {
  fill: var(--em-marker-box-fill);
  stroke: var(--em-marker-box-stroke);
  stroke-width: 1.5;
  stroke-dasharray: 6 4;
  vector-effect: non-scaling-stroke;
}

.marker-group.is-accepted .marker-box {
  fill: var(--em-marker-accepted-box-fill);
  stroke: var(--em-marker-accepted-box-stroke);
}

.marker-group.is-rejected .marker-box {
  fill: var(--em-marker-rejected-box-fill);
  stroke: var(--em-marker-rejected-box-stroke);
  opacity: 0.55;
}

.marker-group.is-highlight .marker-box,
.marker-group.is-highlight .marker-poly {
  stroke-width: 2.5;
  stroke-dasharray: none;
  filter: drop-shadow(0 0 2px var(--em-marker-highlight-glow));
}

.marker-group.is-accepted .marker-badge {
  stroke: var(--em-marker-badge-accepted-stroke);
  fill: var(--em-marker-badge-accepted-fill);
}

.marker-group.is-rejected .marker-badge {
  stroke: var(--em-marker-badge-rejected-stroke);
  fill: var(--em-marker-badge-rejected-fill);
}

.marker-group.is-manual .marker-badge {
  stroke: var(--em-marker-badge-manual-stroke);
  fill: var(--em-marker-badge-manual-fill);
}

.marker-group.is-highlight .marker-badge {
  filter: drop-shadow(0 0 4px var(--em-marker-highlight-glow));
}

.marker-label {
  fill: var(--em-text-primary);
  font-weight: 800;
  font-family: var(--em-font-mono);
  pointer-events: none;
  stroke: var(--em-marker-label-stroke);
  paint-order: stroke fill;
}

.marker-label-dense {
  font-weight: 700;
}

.review-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--em-text-secondary);
}

.review-legend.compact {
  margin-top: 6px;
  gap: 0;
}

.review-legend.compact .legend-hint {
  font-size: 11px;
}

.legend-item.kept {
  color: var(--em-color-success);
}

.legend-item.rejected {
  color: var(--em-color-danger);
}

.legend-item.pending {
  color: var(--em-color-warning);
}

.legend-item.manual {
  color: var(--em-color-primary);
}

.legend-hint {
  color: var(--em-text-placeholder);
  font-size: 11px;
}
</style>
