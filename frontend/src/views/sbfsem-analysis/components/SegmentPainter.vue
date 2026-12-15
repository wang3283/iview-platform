<template>
  <canvas
    v-show="active"
    ref="canvasRef"
    class="segment-canvas"
    :class="{
      'segment-canvas-select': interactive && tool === 'select',
      'segment-canvas-pass-through': !interactive || passThroughClicks,
      'segment-canvas-fill': hasFillDisplayMode
    }"
    :width="maskWidth"
    :height="maskHeight"
    :style="canvasStyle"
    @mousedown.prevent="handleMouseDown"
    @mousemove.prevent="handleMouseMove"
    @mouseup.prevent="handleMouseUp"
    @mouseleave.prevent="handleMouseUp"
  />
</template>
<script>
import segmentPainterMethodsMixin from './mixins/segmentPainterMethodsMixin.js'

export default {
  name: 'SegmentPainter',
  mixins: [segmentPainterMethodsMixin],
  props: {
    active: {
      type: Boolean,
      default: false
    },
    maskWidth: {
      type: Number,
      default: 1
    },
    maskHeight: {
      type: Number,
      default: 1
    },
    canvasStyle: {
      type: Object,
      default() {
        return {}
      }
    },
    tool: {
      type: String,
      default: 'brush'
    },
    brushSize: {
      type: Number,
      default: 24
    },
    labelId: {
      type: Number,
      default: 1
    },
    labelColors: {
      type: Object,
      default() {
        return { 1: '#22c55e' }
      }
    },
    labelDisplayModes: {
      type: Object,
      default() {
        return {}
      }
    },
    interactive: {
      type: Boolean,
      default: true
    },
    passThroughClicks: {
      type: Boolean,
      default: false
    },
    showPreviewOverlay: {
      type: Boolean,
      default: true
    },
    exemplarAnchors: {
      type: Array,
      default() {
        return []
      }
    }
  },
  emits: ['saved', 'edited', 'edit-start', 'pick-change', 'select-pick'],
  computed: {
    hasFillDisplayMode() {
      const modes = this.labelDisplayModes || {}
      return Object.values(modes).some((mode) => mode === 'fill' || mode === 'both')
    }
  },
  data() {
    return {
      drawing: false,
      context: null,
      labelBuffer: null,
      contourPoints: [],
      contourSnapshot: null,
      maskLoadState: 'idle',
      maskSyncKey: '',
      expectedSyncKey: '',
      pickedRegions: [],
      previewBaseSnapshot: null,
      strokePreviewPoints: [],
      renderPreviewRafId: null,
      pendingRenderOptions: null,
      overlayImageData: null,
      overlayImageDataKey: ''
    }
  },
  watch: {
    active(value) {
      if (value) {
        this.$nextTick(() => {
          this.initContext()
        })
      }
    },
    canvasStyle: {
      deep: true,
      handler() {
        this.scheduleRenderPreview()
      }
    },
    maskWidth() {
      this.$nextTick(() => {
        this.resetBuffer()
        this.initContext()
      })
    },
    maskHeight() {
      this.$nextTick(() => {
        this.resetBuffer()
        this.initContext()
      })
    },
    tool() {
      this.cancelContour()
      if (this.tool !== 'select') {
        this.clearPickedRegions(false)
      }
    },
    labelColors: {
      deep: true,
      handler() {
        this.scheduleRenderPreview()
      }
    },
    labelDisplayModes: {
      deep: true,
      handler() {
        this.scheduleRenderPreview()
      }
    },
    labelId() {
      this.scheduleRenderPreview()
    },
    showPreviewOverlay() {
      this.scheduleRenderPreview()
    },
    exemplarAnchors: {
      deep: true,
      handler() {
        this.scheduleRenderPreview()
      }
    }
  },
  beforeUnmount() {
    if (this.renderPreviewRafId) {
      window.cancelAnimationFrame(this.renderPreviewRafId)
      this.renderPreviewRafId = null
    }
  },
}
</script>

<style scoped>
.segment-canvas {
  position: absolute;
  cursor: crosshair;
  opacity: 0.55;
  pointer-events: auto;
}

.segment-canvas-contour {
  opacity: 0.65;
}

.segment-canvas-fill {
  opacity: 0.72;
}

.segment-canvas-select {
  opacity: 0.72;
  cursor: pointer;
}

.segment-canvas-pass-through {
  pointer-events: none;
}

.segment-canvas-select.segment-canvas-pass-through {
  pointer-events: none;
}
</style>
