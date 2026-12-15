export default {
  methods: {
    viewerPanelRef() {
      return this.$refs.viewerPanel || null
    },
    meshViewerRef() {
      const panel = this.viewerPanelRef()
      return panel && panel.$refs.mainMeshViewer
    },
    segmentPainterRef() {
      const panel = this.viewerPanelRef()
      return panel && panel.$refs.segmentPainterRef
    },
    segmentContourEditorRef() {
      const panel = this.viewerPanelRef()
      return panel && panel.$refs.segmentContourEditorRef
    },
    sam2RoughPromptRef() {
      const panel = this.viewerPanelRef()
      return panel && panel.$refs.sam2RoughPromptRef
    },
    sidePanelComponentRef() {
      return this.$refs.sidePanelRef || this.$refs.mobileSidePanelRef || null
    },
    sliceTableRef() {
      const sidePanel = this.sidePanelComponentRef()
      const filesTab = sidePanel && sidePanel.$refs.filesTabRef
      return filesTab && filesTab.$refs.sliceTableRef
    }
  }
}
