import config from '../../../api/config.js'
import {
  resolveMeshAssetFormat,
  resolveMeshAssetUrl,
  resolveMeshFallbackUrl
} from '../../../utils/sbfsemReconstructionMesh.js'

export default {
  computed: {
canRunReconstruction3d() {
      return Boolean(
        this.segment.initialized &&
        this.segment.labels.length &&
        this.reconstruction3d.labelIds &&
        this.reconstruction3d.labelIds.length &&
        (this.segment.maskedSlices || []).length >= 3
      )
    },
canBrowseSbfsemBlock() {
      return Boolean(
        this.stackInfo &&
        Number(this.stackInfo.sliceCount || 0) > 0
      )
    },
hasReconstructionMesh() {
      return this.reconstructionMeshLayers.length > 0
    },
hasSbfsemBlockPreview() {
      return Boolean(
        this.reconstruction3d.volumeBrick &&
        this.reconstruction3d.volumeBrick.rawUrl
      )
    },
sbfsemBlockTf() {
      const b = this.reconstruction3d.blockBrowse || {}
      return {
        windowMin: Number.isFinite(Number(b.windowMin)) ? Number(b.windowMin) : 0,
        windowMax: Number.isFinite(Number(b.windowMax)) ? Number(b.windowMax) : 255,
        opacity: Number.isFinite(Number(b.opacity)) ? Number(b.opacity) : 1
      }
    },
hasReconstructionPreview() {
      if (this.reconstruction3d.sbfsemDisplayMode === 'block') {
        return this.hasSbfsemBlockPreview || this.hasReconstructionMesh
      }
      return this.hasReconstructionMesh
    },
reconstructionMeshLayers() {
      const result = this.reconstruction3d.lastResult
      if (!result) {
        return []
      }
      const selected = new Set((this.reconstruction3d.labelIds || []).map((item) => String(item)))
      const matchLabel = (labelId) => selected.size === 0 || selected.has(String(labelId))
      const resolveDisplayStyle = (item) => this.getLabelDisplayStyle(item && item.labelId)
      if (result.meshes && result.meshes.length) {
        const cacheKey = this.reconstruction3d.activeJobName ||
          result.jobName ||
          result.createdAt ||
          ''
        return result.meshes
          .filter((item) => item.files && resolveMeshAssetUrl(item.files))
          .filter((item) => matchLabel(item.labelId))
          .map((item) => {
            const url = resolveMeshAssetUrl(item.files)
            return {
              url,
              fallbackUrl: resolveMeshFallbackUrl(item.files),
              format: resolveMeshAssetFormat(url),
              cacheKey,
              labelId: item.labelId,
              color: item.color || this.segmentLabelColorMap[item.labelId] || '#22c55e',
              opacity: item.opacity,
              labelName: item.labelName || `label_${item.labelId}`,
              displayStyle: resolveDisplayStyle(item)
            }
          })
      }
      if (result.files && resolveMeshAssetUrl(result.files) && matchLabel(result.labelId)) {
        const cacheKey = this.reconstruction3d.activeJobName ||
          result.jobName ||
          result.createdAt ||
          ''
        const url = resolveMeshAssetUrl(result.files)
        return [{
          url,
          fallbackUrl: resolveMeshFallbackUrl(result.files),
          format: resolveMeshAssetFormat(url),
          cacheKey,
          labelId: result.labelId,
          color: this.segmentLabelColorMap[result.labelId] || '#22c55e',
          labelName: result.labelName || '',
          displayStyle: resolveDisplayStyle(result)
        }]
      }
      return []
    },
reconstructionResultMeshes() {
      const result = this.reconstruction3d.lastResult
      if (!result) {
        return []
      }
      const selected = new Set((this.reconstruction3d.labelIds || []).map((item) => String(item)))
      const matchLabel = (labelId) => selected.size === 0 ||
        selected.has(String(labelId))
      if (result.meshes && result.meshes.length) {
        return result.meshes.filter((item) => matchLabel(item.labelId))
      }
      if (result.files && resolveMeshAssetUrl(result.files) && result.measurements && matchLabel(result.labelId)) {
        return [{
          labelId: result.labelId,
          labelName: result.labelName,
          color: this.segmentLabelColorMap[result.labelId] || '#22c55e',
          sliceCount: result.sliceCount,
          measurements: result.measurements,
          files: result.files
        }]
      }
      return []
    },
reconstructionLabelNames() {
      const selected = this.reconstruction3d.labelIds || []
      if (!selected.length) {
        return this.$t('sbfsem.ws.reconstructionNoneSelected')
      }
      const names = this.segment.labels
        .filter((item) => selected.includes(item.id))
        .map((item) => item.name)
      return names.length ? names.join(', ') : this.$t('sbfsem.ws.reconstructionNoneSelected')
    },
reconstructionMaskedSliceCount() {
      return (this.segment.maskedSlices || []).length
    },
reconstructionSliceRangeText() {
      const slices = this.segment.maskedSlices || []
      if (!slices.length) {
        return this.$t('sbfsem.ws.reconstructionNoAnnotatedSlices')
      }
      const sorted = slices.slice().sort((left, right) => left - right)
      const start = sorted[0] + 1
      const end = sorted[sorted.length - 1] + 1
      if (start === end) {
        return this.$t('sbfsem.ws.reconstructionSliceSingle', { n: start })
      }
      return this.$t('sbfsem.ws.reconstructionSliceRange', { start, end })
    },
reconstructionRoiImageWidth() {
      const size = this.getReconstructionRoiImageSize && this.getReconstructionRoiImageSize()
      return size ? size.width : 1
    },
reconstructionRoiImageHeight() {
      const size = this.getReconstructionRoiImageSize && this.getReconstructionRoiImageSize()
      return size ? size.height : 1
    },
reconstructionRoiActive() {
      return Boolean(this.reconstruction3d.reconstructionRoi)
    },
reconstructionRoiSummaryText() {
      const roi = this.reconstruction3d.reconstructionRoiDraftDirty
        ? this.reconstruction3d.reconstructionRoiDraft
        : this.reconstruction3d.reconstructionRoi
      if (!roi) {
        return ''
      }
      const shapeType = this.reconstructionRoiShapeType(roi)
      const zMin = roi.zMin != null ? Number(roi.zMin) + 1 : 1
      const zMax = roi.zMax != null ? Number(roi.zMax) + 1 : (this.stackInfo ? this.stackInfo.sliceCount : '?')
      const summary = this.$t('sbfsem.ws.reconstructionRoiSummary', {
        x: Math.round(roi.x),
        y: Math.round(roi.y),
        width: Math.round(roi.width),
        height: Math.round(roi.height),
        zMin,
        zMax
      })
      return shapeType === 'rectangle' ? summary : `${shapeType} · ${summary}`
    },
reconstructionRoiOverlayStyle() {
      if (!this.reconstructionRoiDrawMode || !this.stackInfo) {
        return { display: 'none' }
      }
      return this.buildRoiBoxStyle({
        x: this.roi.x,
        y: this.roi.y,
        width: this.roi.width,
        height: this.roi.height
      })
    },
reconstructionRoiDisplayShape() {
      const draft = this.reconstruction3d.reconstructionRoiDraft || this.reconstruction3d.reconstructionRoi
      if (!draft) {
        return null
      }
      if (this.reconstructionRoiDrawMode && this.reconstructionRoiTool === 'polygon' && this.reconstructionRoiPolygonDraft.length) {
        return null
      }
      return draft
    },
reconstructionRoiDragPreview() {
      if (this.reconstructionRoiTool === 'polygon') {
        return null
      }
      const drag = this.reconRoiDragState
      if (!this.reconstructionRoiDrawMode || !drag || !drag.active || drag.startX == null || drag.currentX == null) {
        return null
      }
      const box = this.normalizeSam3ExemplarBox(
        drag.startX,
        drag.startY,
        drag.currentX,
        drag.currentY
      )
      if (!box || box.width < 4 || box.height < 4) {
        return null
      }
      return box
    },
reconstructionRoiSvgVisible() {
      return Boolean(
        (this.reconstructionRoiDrawMode || (this.activeControlTab === 'browse' && this.reconstruction3d.reconstructionRoiDraftDirty)) &&
        (
          this.reconstructionRoiDisplayShape ||
          this.reconstructionRoiDragPreview ||
          (this.reconstructionRoiPolygonDraft && this.reconstructionRoiPolygonDraft.length)
        )
      )
    },
reconstructionRoiSvgStyle() {
      const size = this.getSegmentImageSize()
      const width = size.width || (this.stackInfo && this.stackInfo.firstSlice && this.stackInfo.firstSlice.width) || 1
      const height = size.height || (this.stackInfo && this.stackInfo.firstSlice && this.stackInfo.firstSlice.height) || 1
      const style = this.buildRoiBoxStyle({
        x: 0,
        y: 0,
        width,
        height
      })
      if (style && style.display !== 'none') {
        return {
          position: 'absolute',
          pointerEvents: 'none',
          ...style
        }
      }
      return {
        position: 'absolute',
        pointerEvents: 'none',
        left: 0,
        top: 0,
        width: '100%',
        height: '100%'
      }
    },
reconstructionRoiPolygonDraftPath() {
      const draft = this.reconstructionRoiPolygonDraft || []
      if (!draft.length) {
        return ''
      }
      return draft.map((point) => `${point.x},${point.y}`).join(' ')
    },
reconstructionRoiPolygonRubberBand() {
      const draft = this.reconstructionRoiPolygonDraft || []
      const cursor = this.reconstructionRoiPolygonCursor
      if (!this.reconstructionRoiDrawMode || this.reconstructionRoiTool !== 'polygon' || !draft.length || !cursor) {
        return null
      }
      const last = draft[draft.length - 1]
      return {
        x1: last.x,
        y1: last.y,
        x2: cursor.x,
        y2: cursor.y
      }
    },
reconstructionRoiPolygonCanClose() {
      const draft = this.reconstructionRoiPolygonDraft || []
      const cursor = this.reconstructionRoiPolygonCursor
      if (draft.length < 3 || !cursor) {
        return false
      }
      const first = draft[0]
      const dx = cursor.x - first.x
      const dy = cursor.y - first.y
      return dx * dx + dy * dy <= 144
    },
reconstructionRoiPolygonPointCount() {
      if (this.reconstructionRoiPolygonDraft && this.reconstructionRoiPolygonDraft.length) {
        return this.reconstructionRoiPolygonDraft.length
      }
      if (typeof this.getVisibleReconstructionRoiPolygonPoints === 'function') {
        return this.getVisibleReconstructionRoiPolygonPoints().length
      }
      return 0
    },
reconstructionComponentKeepOptions() {
      const maxCount = Math.max(
        Number(this.reconstruction3d.componentAnalysis && this.reconstruction3d.componentAnalysis.maxComponentCount) || 0,
        1
      )
      const limit = Math.min(maxCount, 20)
      const options = [{ label: this.$t('sbfsem.ws.reconstructionKeepAll'), value: 0 }]
      for (let index = 1; index <= limit; index += 1) {
        options.push({
          label: index === 1
            ? this.$t('sbfsem.ws.reconstructionKeepLargest')
            : this.$t('sbfsem.ws.reconstructionKeepTopN', { n: index }),
          value: index
        })
      }
      return options
    },
reconstructionComponentKeepMax() {
      const maxCount = Number(this.reconstruction3d.componentAnalysis && this.reconstruction3d.componentAnalysis.maxComponentCount) || 0
      return Math.max(1, Math.min(maxCount || 20, 200))
    },
reconstructionComponentMinSliceMax() {
      return Math.max(3, Number(this.reconstructionMaskedSliceCount) || 3)
    },
reconstructionComponentSummary() {
      const labels = (this.reconstruction3d.componentAnalysis && this.reconstruction3d.componentAnalysis.labels) || []
      return labels.map((item) => {
        const top = (item.components || [])[0]
        return {
          labelId: item.labelId,
          labelName: item.labelName,
          componentCount: item.componentCount || 0,
          topComponentText: top
            ? this.$t('sbfsem.ws.reconstructionTopComponent', {
              voxels: top.voxelCount,
              pct: Math.round(top.volumeFraction * 100)
            })
            : ''
        }
      })
    },
reconstructionComponentFilterHint() {
      const keep = Number(this.reconstruction3d.componentKeepCount) || 0
      const maxCount = Number(this.reconstruction3d.componentAnalysis && this.reconstruction3d.componentAnalysis.maxComponentCount) || 0
      if (!maxCount) {
        return this.$t('sbfsem.ws.reconstructionComponentFilterEmpty')
      }
      if (keep === 0) {
        return this.$t('sbfsem.ws.reconstructionComponentFilterAll', { maxCount })
      }
      if (keep === 1) {
        return this.$t('sbfsem.ws.reconstructionComponentFilterOne', { maxCount })
      }
      return this.$t('sbfsem.ws.reconstructionComponentFilterTopN', { maxCount, keep })
    },
componentExplorerAllRows() {
      const analysis = this.reconstruction3d.componentAnalysis
      const labels = (analysis && analysis.labels) || []
      const hidden = new Set(this.reconstruction3d.hiddenComponentKeys || [])
      const removed = new Set(this.reconstruction3d.removedComponentKeys || [])
      const customNames = this.reconstruction3d.componentCustomNames || {}
      const rows = []
      labels.forEach((labelItem) => {
        (labelItem.components || []).forEach((component) => {
          const componentId = component.componentId != null
            ? component.componentId
            : component.componentIndex
          const key = this.buildComponentExplorerKey(labelItem.labelId, componentId)
          const defaultName = `${labelItem.labelName || `label_${labelItem.labelId}`} #${component.rank || componentId}`
          rows.push({
            key,
            labelId: labelItem.labelId,
            labelName: labelItem.labelName,
            labelColor: labelItem.color,
            componentId,
            rank: component.rank,
            displayName: customNames[key] || defaultName,
            voxelCount: component.voxelCount,
            volumeFraction: component.volumeFraction,
            volumePercent: Math.round((component.volumeFraction || 0) * 10000) / 100,
            volumeUm3: component.volumeUm3,
            zMin: component.zMin,
            zMax: component.zMax,
            zSpan: component.zSpan,
            bbox: component.bbox,
            centroid: component.centroid,
            hidden: hidden.has(key),
            removed: removed.has(key)
          })
        })
      })
      return rows
    },
componentExplorerFilteredRows() {
      const query = this.reconstruction3d.componentExplorerQuery || {}
      const keyword = String(query.keyword || '').trim().toLowerCase()
      const labelFilter = query.labelId
      return this.componentExplorerAllRows.filter((row) => {
        if (!query.showRemoved && row.removed) {
          return false
        }
        if (!query.showHidden && row.hidden) {
          return false
        }
        if (labelFilter != null && row.labelId !== labelFilter) {
          return false
        }
        if (keyword) {
          const haystack = [
            row.displayName,
            row.labelName,
            String(row.componentId),
            String(row.rank)
          ].join(' ').toLowerCase()
          if (!haystack.includes(keyword)) {
            return false
          }
        }
        return true
      })
    },
componentExplorerTableRows() {
      const query = this.reconstruction3d.componentExplorerQuery || {}
      const page = Math.max(Number(query.page) || 1, 1)
      const pageSize = Math.max(Number(query.pageSize) || 20, 1)
      const start = (page - 1) * pageSize
      return this.componentExplorerFilteredRows.slice(start, start + pageSize)
    },
componentExplorerTotalCount() {
      return this.componentExplorerFilteredRows.length
    },
componentExplorerSelectedKeys() {
      return this.reconstruction3d.componentExplorerSelection || []
    },
componentExplorerHighlights() {
      const selection = this.reconstruction3d.componentExplorerSelection || []
      if (!selection.length) {
        return []
      }
      const rowMap = {}
      this.componentExplorerAllRows.forEach((row) => {
        rowMap[row.key] = row
      })
      return selection.map((key) => {
        const row = rowMap[key]
        if (!row || !row.bbox) {
          return null
        }
        return {
          key: row.key,
          labelId: row.labelId,
          componentId: row.componentId,
          color: row.labelColor || '#f59e0b',
          bbox: row.bbox,
          displayName: row.displayName,
          zMin: row.zMin,
          zMax: row.zMax
        }
      }).filter(Boolean)
    },
componentExplorerHighlightedLabelIds() {
      const selection = this.reconstruction3d.componentExplorerSelection || []
      if (!selection.length) {
        return []
      }
      const labelIds = selection.map((key) => Number(String(key).split(':')[0]))
      return [...new Set(labelIds.filter((id) => !Number.isNaN(id)))]
    },
componentExplorerDimmedLabelIds() {
      const highlighted = this.componentExplorerHighlightedLabelIds
      if (!highlighted.length) {
        return []
      }
      const selected = new Set(this.reconstruction3d.labelIds || [])
      return [...selected].filter((id) => !highlighted.includes(id))
    },
reconstructionZExaggerationHint() {
      const ratio = Number(this.reconstruction3d.anisotropyRatio) || 0
      if (ratio > 1) {
        return this.$t('sbfsem.ws.reconstructionZExaggerationAniso', {
          ratio,
          rounded: Math.round(ratio)
        })
      }
      return this.$t('sbfsem.ws.reconstructionZExaggerationDefault')
    },
reconstructionEmptyDescription() {
      if (!this.canRunReconstruction3d) {
        return this.$t('sbfsem.ws.reconstructionEmptyNeedLabels')
      }
      if (!this.reconstruction3d.generateMesh) {
        return this.$t('sbfsem.ws.reconstructionEmptyNoMesh')
      }
      return this.$t('sbfsem.ws.reconstructionEmptyAuto')
    },
isReconstructionTabActive() {
      return this.activeControlTab === 'reconstruction'
    },
showReconstructionViewer() {
      // Block-face browsing is usable in the 3D tab even before segmentation is initialized
      return this.isReconstructionTabActive && (
        this.segment.initialized ||
        this.canBrowseSbfsemBlock
      )
    },
keepReconstructionViewerMounted() {
      return (this.segment.initialized || this.canBrowseSbfsemBlock) &&
        (this.isReconstructionTabActive || this.reconstructionViewerMounted)
    },
reconstructionStackSliceCount() {
      const stack = this.reconstruction3d.layerStack
      return stack && stack.sliceIndices ? stack.sliceIndices.length : 0
    },
reconstructionStackConfig() {
      const stack = this.reconstruction3d.layerStack
      if (!stack || !stack.sliceIndices || !stack.sliceIndices.length) {
        return null
      }
      return {
        sliceIndices: stack.sliceIndices,
        maskWidth: stack.maskWidth,
        maskHeight: stack.maskHeight,
        spacingUm: stack.spacingUm,
        // Needed to place the annotation plane in the same coordinate system as the mesh (first slice index, full mask size, ROI origin)
        zStartIndex: stack.zStartIndex,
        fullMaskWidth: stack.fullMaskWidth,
        fullMaskHeight: stack.fullMaskHeight,
        maskRoi: stack.maskRoi || null,
        maskBaseUrl: `${config.API_BASE_URL}/sbfsem/stacks/${encodeURIComponent(this.stackId)}/segmentation/slices`,
        labels: this.reconstructionStackLabels
      }
    },
reconstructionStackLabels() {
      return (this.reconstruction3d.labelIds || []).map((labelId) => {
        const label = this.segment.labels.find((item) => item.id === labelId)
        return {
          labelId,
          labelName: label ? label.name : `label_${labelId}`,
          color: label ? label.color : '#22c55e',
          displayStyle: this.getLabelDisplayStyle(labelId)
        }
      })
    },
reconstructionSelectedLabelRows() {
      return this.segment.labels || []
    },
reconstructionProgressVisible() {
      return Boolean(
        this.reconstruction3d.loading ||
        this.reconstruction3d.previewLoading ||
        this.reconstruction3d.volumeLoading
      )
    },
reconstructionJobCancelable() {
      const progress = this.reconstruction3d.progress || {}
      return Boolean(
        (this.reconstruction3d.loading || this.reconstruction3d.previewLoading) &&
        progress.jobId &&
        progress.status === 'running'
      )
    },
reconstructionProgressPercent() {
      const percent = Number(this.reconstruction3d.progress.percent || 0)
      if (!Number.isFinite(percent)) {
        return 0
      }
      if (
        (this.reconstruction3d.loading || this.reconstruction3d.previewLoading) &&
        this.reconstruction3d.progress.status !== 'completed'
      ) {
        return Math.max(0, Math.min(98, Math.round(percent)))
      }
      return Math.max(0, Math.min(100, Math.round(percent)))
    },
reconstructionProgressStatus() {
      if (this.reconstruction3d.previewLoading || this.reconstruction3d.loading) {
        if (this.reconstruction3d.progress.status === 'failed') {
          return 'exception'
        }
        if (this.reconstruction3d.progress.status === 'canceled') {
          return 'warning'
        }
        return undefined
      }
      if (this.reconstruction3d.progress.status === 'failed') {
        return 'exception'
      }
      if (this.reconstruction3d.progress.status === 'completed' && this.reconstruction3d.loading) {
        return 'success'
      }
      return undefined
    },
reconstructionProgressText() {
      if (this.reconstruction3d.volumeLoading) {
        return 'Loading volume rendering data...'
      }
      if (this.reconstruction3d.loading || this.reconstruction3d.previewLoading) {
        const progress = this.reconstruction3d.progress
        const stageKey = progress.stageKey
        const stageLabel = stageKey
          ? this.$t(`sbfsem.reconstructionProgress.stages.${stageKey}`, progress.message || '')
          : ''
        const message = stageLabel || progress.message || (
          this.reconstruction3d.previewLoading
            ? this.$t('sbfsem.ws.reconstructionProgressPreview')
            : this.$t('sbfsem.ws.reconstructionProgressBuild')
        )
        const pct = this.reconstructionProgressPercent
        if (progress.total > 1 && !stageKey) {
          return `${message} (${progress.current}/${progress.total})`
        }
        if (pct > 0) {
          return `${message} (${pct}%)`
        }
        return message
      }
      return ''
    },
reconstructionBuildButtonLabel() {
      if (this.reconstruction3d.previewLoading) {
        return this.$t('sbfsem.ws.reconstructionPreviewUpdating')
      }
      if (this.reconstruction3d.lastResult) {
        return this.reconstruction3d.previewStale
          ? this.$t('sbfsem.ws.reconstructionPreviewUpdate')
          : this.$t('sbfsem.ws.reconstructionPreviewRebuild')
      }
      return this.$t('sbfsem.ws.reconstructionPreviewGenerate')
    },
reconstructionPreviewActionLabel() {
      if (this.reconstruction3d.lastResult) {
        return this.reconstruction3d.previewStale
          ? this.$t('sbfsem.ws.reconstructionPreviewUpdate')
          : this.$t('sbfsem.ws.reconstructionPreviewRegenerate')
      }
      return this.$t('sbfsem.ws.reconstructionPreviewGenerate')
    },
  }
}
