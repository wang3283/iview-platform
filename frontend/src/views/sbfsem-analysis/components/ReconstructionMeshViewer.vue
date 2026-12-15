<template>
  <div class="reconstruction-mesh-viewer">
    <div ref="containerRef" class="reconstruction-mesh-viewer-canvas" />
    <div v-if="loading || stackLoading" class="reconstruction-mesh-viewer-status">
      {{ statusText }}
    </div>
    <div v-else-if="error" class="reconstruction-mesh-viewer-status reconstruction-mesh-viewer-error">
      {{ error }}
    </div>
    <div v-else class="reconstruction-mesh-viewer-hint">
      {{ $t('sbfsem.viewer.meshHint') }}
    </div>
    <div v-if="showCaptureControls" class="reconstruction-mesh-viewer-capture">
      <el-button size="small" @click="emitCapture('#0f172a')">{{ $t('sbfsem.viewer.capturePng') }}</el-button>
      <el-button size="small" @click="emitCapture('#ffffff')">{{ $t('sbfsem.viewer.captureWhite') }}</el-button>
      <el-button size="small" @click="emitCapture('transparent')">{{ $t('sbfsem.viewer.captureTransparent') }}</el-button>
    </div>
  </div>
</template>

<script>
import meshViewerSceneMixin from './mesh-viewer/meshViewerSceneMixin.js'
import meshViewerLoadersMixin from './mesh-viewer/meshViewerLoadersMixin.js'
import meshViewerStackMixin from './mesh-viewer/meshViewerStackMixin.js'

export default {
  name: 'ReconstructionMeshViewer',
  mixins: [meshViewerSceneMixin, meshViewerLoadersMixin, meshViewerStackMixin],
  props: {
    meshUrl: {
      type: String,
      default: ''
    },
    meshColor: {
      type: String,
      default: '#22c55e'
    },
    meshLayers: {
      type: Array,
      default: () => []
    },
    displayStyle: {
      type: String,
      default: 'both'
    },
    stackConfig: {
      type: Object,
      default: null
    },
    showMesh: {
      type: Boolean,
      default: true
    },
    showStack: {
      type: Boolean,
      default: true
    },
    visibleStackCount: {
      type: Number,
      default: 0
    },
    zExaggeration: {
      type: Number,
      default: 1
    },
    clipEnabled: {
      type: Boolean,
      default: false
    },
    clipAxis: {
      type: String,
      default: 'z'
    },
    clipPosition: {
      type: Number,
      default: 50
    },
    height: {
      type: String,
      default: '320px'
    },
    highlightedLabelIds: {
      type: Array,
      default: () => []
    },
    dimmedLabelIds: {
      type: Array,
      default: () => []
    },
    componentHighlights: {
      type: Array,
      default: () => []
    },
    showCaptureControls: {
      type: Boolean,
      default: false
    },
    active: {
      type: Boolean,
      default: true
    }
  },
  emits: ['stack-animation-change', 'capture-request'],
  data() {
    return {
      loading: false,
      stackLoading: false,
      error: '',
      renderer: null,
      scene: null,
      camera: null,
      controls: null,
      contentGroup: null,
      meshGroup: null,
      highlightGroup: null,
      stackGroup: null,
      stackPlanes: [],
      animationId: null,
      resizeObserver: null,
      reloadToken: 0,
      stackReloadToken: 0,
      activeLayerSignature: '',
      loadingLayerSignature: '',
      scheduledLayerSignature: '',
      activeStackSignature: '',
      activeClipPlane: null,
      reloadTimer: null,
      stackAnimationTimer: null,
      stackAnimationPlaying: false,
      reconstructionCenter: null,
      reconstructionBounds: null,
      envMapTexture: null,
      needsRender: true,
      pageVisible: typeof document === 'undefined' ? true : !document.hidden
    }
  },
  watch: {
    meshUrl() {
      this.reloadMesh()
    },
    meshColor() {
      this.applyMeshColors()
    },
    meshLayers: {
      handler() {
        const signature = this.buildLayerSignature(this.getActiveLayers())
        if (signature && signature === this.activeLayerSignature && this.meshGroup && this.meshGroup.children.length > 0) {
          this.applyMeshDisplayStyle()
          if (this.showStack) {
            this.reloadStackTextures()
          }
          return
        }
        this.scheduleReloadMesh()
      },
      deep: true,
      immediate: true
    },
    stackConfig: {
      handler() {
        this.scheduleReloadStack()
      },
      deep: true
    },
    showMesh() {
      this.applyContentVisibility()
    },
    showStack() {
      this.applyContentVisibility()
      if (this.showStack) {
        this.scheduleReloadStack()
      } else {
        this.clearStackGroup()
        this.activeStackSignature = ''
      }
      this.applyStackVisibility()
    },
    visibleStackCount() {
      this.applyStackVisibility()
      this.renderScene()
    },
    zExaggeration() {
      this.applyZExaggeration()
    },
    clipEnabled() {
      this.applyClippingPlane()
    },
    clipAxis() {
      this.applyClippingPlane()
    },
    clipPosition() {
      this.applyClippingPlane()
    },
    displayStyle() {
      this.applyMeshDisplayStyle()
    },
    highlightedLabelIds: {
      handler() {
        this.applyMeshEmphasis()
      },
      deep: true
    },
    dimmedLabelIds: {
      handler() {
        this.applyMeshEmphasis()
      },
      deep: true
    },
    componentHighlights: {
      handler() {
        this.applyComponentHighlights()
      },
      deep: true
    },
    active(value) {
      if (value) {
        this.markNeedsRender()
        this.handleResize()
      }
    },
    height() {
      this.handleResize()
    }
  },
  computed: {
    /**
     * Loading status text.
     */
    statusText() {
      if (this.stackLoading) {
        return this.$t('sbfsem.viewer.meshLoadingStack')
      }
      return this.$t('sbfsem.viewer.meshLoading')
    },
    /**
     * Whether the render loop should run (parent visible and browser tab visible).
     */
    shouldDriveRenderLoop() {
      return Boolean(this.active && this.pageVisible)
    }
  },
  mounted() {
    this.initScene()
    this.bindResize()
    this.bindVisibilityPause()
    this.$nextTick(() => {
      if (this.getActiveLayers().length) {
        this.reloadMeshNow()
      }
      if (this.showStack && this.hasStackConfig()) {
        this.reloadStackNow()
      }
    })
  },
  beforeUnmount() {
    this.unbindVisibilityPause()
    this.stopStackAnimation()
    if (this.reloadTimer) {
      clearTimeout(this.reloadTimer)
      this.reloadTimer = null
    }
    this.disposeScene()
  },
}
</script>

<style scoped>
.reconstruction-mesh-viewer {
  position: relative;
  width: 100%;
  min-height: 240px;
  height: 100%;
  display: flex;
  flex-direction: column;
}

.reconstruction-mesh-viewer-canvas {
  width: 100%;
  flex: 1 1 auto;
  min-height: 240px;
  height: 100%;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--em-border, rgba(184, 226, 228, 0.16));
}

.reconstruction-mesh-viewer-status,
.reconstruction-mesh-viewer-hint {
  position: absolute;
  left: 12px;
  top: 12px;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: 12px;
  color: var(--em-text-regular, #d8e2e4);
  background: var(--em-bg-panel, rgba(10, 17, 22, 0.94));
  pointer-events: none;
}

.reconstruction-mesh-viewer-error {
  color: var(--em-color-danger, #d97972);
}

.reconstruction-mesh-viewer-capture {
  position: absolute;
  right: 12px;
  top: 12px;
  display: flex;
  gap: 6px;
  padding: 4px;
  border-radius: 8px;
  background: var(--em-bg-panel, rgba(10, 17, 22, 0.94));
}
</style>
