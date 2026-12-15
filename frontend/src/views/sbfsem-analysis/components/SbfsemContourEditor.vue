<template>
  <div class="sbfsem-contour-editor">
    <ObjectPolygonEditor
      ref="polygonEditorRef"
      :key="editorKey"
      :image-url="imageUrl"
      mode="create"
      save-context="external"
      :class-name="className"
      :peer-objects="peerObjects"
      :highlight-object-ids="highlightObjectIds"
      :peer-overlay-strong="true"
      :object-pick-mode="objectPickMode"
      :fill-parent="true"
      :toolbar-variant="toolbarVariant"
      :use-external-base-image="useExternalBaseImage"
      :external-image-width="externalImageWidth"
      :external-image-height="externalImageHeight"
      :brush-spacing="brushSpacing"
      :manual-stroke-close="manualStrokeClose"
      interaction-mode="draw"
      @polygon-complete="onPolygonComplete"
      @peer-pick="onPeerPick"
    />
  </div>
</template>

<script>
import ObjectPolygonEditor from '../../../components/analysis/ObjectPolygonEditor.vue'

export default {
  name: 'SbfsemContourEditor',
  components: { ObjectPolygonEditor },
  props: {
    imageUrl: {
      type: String,
      default: ''
    },
    className: {
      type: String,
      default: ''
    },
    peerObjects: {
      type: Array,
      default() {
        return []
      }
    },
    highlightObjectIds: {
      type: Array,
      default() {
        return []
      }
    },
    objectPickMode: {
      type: Boolean,
      default: false
    },
    /** full = complete toolbar; compact = brush spacing and save only; hidden = no toolbar */
    toolbarVariant: {
      type: String,
      default: 'hidden'
    },
    useExternalBaseImage: {
      type: Boolean,
      default: true
    },
    externalImageWidth: {
      type: Number,
      default: 0
    },
    externalImageHeight: {
      type: Number,
      default: 0
    },
    brushSpacing: {
      type: Number,
      default: 2
    },
    manualStrokeClose: {
      type: Boolean,
      default: false
    },
    editorKey: {
      type: [String, Number],
      default: 0
    }
  },
  emits: ['polygon-complete', 'peer-pick'],
  methods: {
    /**
     * Polygon drawing finished; pass it to the parent to write into the mask.
     *
     * Parameters:
     *   payload: { polygon, bbox }
     */
    onPolygonComplete(payload) {
      this.$emit('polygon-complete', payload)
    },
    /**
     * Select an existing peer object.
     *
     * Parameters:
     *   payload: peer object or null
     */
    onPeerPick(payload) {
      this.$emit('peer-pick', payload)
    },
    /**
     * Clear the current hand-drawn contour (called by the side-panel button).
     *
     * Parameters:
     *   None
     */
    clearDrawing() {
      const editor = this.$refs.polygonEditorRef
      if (editor && typeof editor.clearDrawing === 'function') {
        editor.clearDrawing()
      }
    },
    /**
     * Save the current contour (called by the side-panel button).
     *
     * Parameters:
     *   None
     */
    triggerSave() {
      const editor = this.$refs.polygonEditorRef
      if (editor && typeof editor.onSave === 'function') {
        editor.onSave()
      }
    },
    /**
     * Close the open stroke into a savable polygon (manual finish mode).
     *
     * Parameters:
     *   None
     */
    closeCurrentStroke() {
      const editor = this.$refs.polygonEditorRef
      if (editor && typeof editor.closeCurrentStroke === 'function') {
        editor.closeCurrentStroke()
      }
    }
  }
}
</script>

<style scoped>
.sbfsem-contour-editor {
  position: absolute;
  z-index: 8;
  overflow: hidden;
}

.sbfsem-contour-editor :deep(.polygon-editor) {
  height: 100%;
  min-height: 0;
}

.sbfsem-contour-editor :deep(.editor-viewport) {
  height: 100%;
  min-height: 0;
}
</style>
