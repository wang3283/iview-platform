import { openBlobDownload } from '../../../utils/download.js'

export default {
  methods: {
    /**
     * Build the unique key for the connected-component browser.
     *
     * Params:
     *   labelId: label ID
     *   componentId: component ID
     */
    buildComponentExplorerKey(labelId, componentId) {
      return `${labelId}:${componentId}`
    },
    /**
     * Refresh connected-component browser analysis data.
     *
     * Params:
     *   none
     */
    refreshComponentExplorer() {
      if (!this.canRunReconstruction3d) {
        this.$message.warning(this.$t('sbfsem.messages.minLayersForComponentAnalysis'))
        return Promise.resolve(null)
      }
      this.reconstruction3d.componentExplorerLoading = true
      return this.loadReconstructionComponentAnalysis(true)
        .then((data) => {
          if (data) {
            this.$message.success(this.$t('sbfsem.messages.componentAnalysisUpdated'))
          }
          return data
        })
        .finally(() => {
          this.reconstruction3d.componentExplorerLoading = false
        })
    },
    /**
     * Select/toggle a connected-component row.
     *
     * Params:
     *   key: component key
     *   additive: whether to add to the selection
     */
    selectComponent(key, additive = false) {
      if (!key) {
        return
      }
      const current = (this.reconstruction3d.componentExplorerSelection || []).slice()
      const index = current.indexOf(key)
      if (additive) {
        if (index >= 0) {
          current.splice(index, 1)
        } else {
          current.push(key)
        }
      } else if (index >= 0 && current.length === 1) {
        this.reconstruction3d.componentExplorerSelection = []
        this.refreshMainMeshViewer()
        return
      } else {
        this.reconstruction3d.componentExplorerSelection = [key]
        this.focusComponentInViewer(key)
        this.refreshMainMeshViewer()
        return
      }
      this.reconstruction3d.componentExplorerSelection = current
      this.focusComponentInViewer(current.length === 1 ? current[0] : null)
      this.refreshMainMeshViewer()
    },
    /**
     * Open the slice containing the connected component on the segmentation page.
     *
     * Params:
     *   key: component key
     */
    openComponentInSegmentation(key) {
      const row = (this.componentExplorerAllRows || []).find((item) => item.key === key)
      const sliceIndex = row && row.zMin != null ? Number(row.zMin) : null
      const stackId = String(this.stackId || '').trim()
      if (!stackId) {
        return
      }
      const query = { tab: 'segment' }
      if (sliceIndex != null && !Number.isNaN(sliceIndex)) {
        query.slice = String(sliceIndex)
      }
      this.$router.push({
        path: `/sbfsem-analysis/${encodeURIComponent(stackId)}`,
        query
      })
    },
    /**
     * Connected-component table selection changed.
     *
     * Params:
     *   selection: selected rows
     */
    handleComponentExplorerSelectionChange(selection) {
      const keys = (selection || []).map((row) => row.key)
      this.reconstruction3d.componentExplorerSelection = keys
      this.refreshMainMeshViewer()
    },
    /**
     * Toggle connected-component visibility.
     *
     * Params:
     *   keys: component key list
     *   hidden: whether to hide
     */
    toggleComponentVisibility(keys, hidden = null) {
      const targetKeys = (keys || []).filter(Boolean)
      if (!targetKeys.length) {
        return
      }
      const hiddenSet = new Set(this.reconstruction3d.hiddenComponentKeys || [])
      targetKeys.forEach((key) => {
        const shouldHide = hidden == null ? !hiddenSet.has(key) : Boolean(hidden)
        if (shouldHide) {
          hiddenSet.add(key)
        } else {
          hiddenSet.delete(key)
        }
      })
      this.reconstruction3d.hiddenComponentKeys = [...hiddenSet]
    },
    /**
     * Mark connected components as deleted on the client (false positives).
     *
     * Params:
     *   keys: component key list
     */
    removeComponents(keys) {
      const targetKeys = (keys || []).filter(Boolean)
      if (!targetKeys.length) {
        return
      }
      const removedSet = new Set(this.reconstruction3d.removedComponentKeys || [])
      targetKeys.forEach((key) => {
        removedSet.add(key)
      })
      this.reconstruction3d.removedComponentKeys = [...removedSet]
      const selection = (this.reconstruction3d.componentExplorerSelection || [])
        .filter((key) => !removedSet.has(key))
      this.reconstruction3d.componentExplorerSelection = selection
      this.refreshMainMeshViewer()
    },
    /**
     * Restore connected components marked as deleted.
     *
     * Params:
     *   keys: component key list
     */
    restoreComponents(keys) {
      const targetKeys = (keys || []).filter(Boolean)
      if (!targetKeys.length) {
        return
      }
      const removedSet = new Set(this.reconstruction3d.removedComponentKeys || [])
      targetKeys.forEach((key) => {
        removedSet.delete(key)
      })
      this.reconstruction3d.removedComponentKeys = [...removedSet]
    },
    /**
     * Rename the connected-component display name (client only).
     *
     * Params:
     *   key: component key
     *   name: custom name
     */
    renameComponent(key, name) {
      if (!key) {
        return
      }
      const trimmed = String(name || '').trim()
      const customNames = { ...(this.reconstruction3d.componentCustomNames || {}) }
      if (!trimmed) {
        delete customNames[key]
      } else {
        customNames[key] = trimmed
      }
      this.reconstruction3d.componentCustomNames = customNames
    },
    /**
     * Hide the selected connected components in batch.
     */
    hideSelectedComponents() {
      const keys = this.reconstruction3d.componentExplorerSelection || []
      if (!keys.length) {
        this.$message.warning(this.$t('sbfsem.messages.selectComponentFirst'))
        return
      }
      this.toggleComponentVisibility(keys, true)
    },
    /**
     * Show the selected connected components in batch.
     */
    showSelectedComponents() {
      const keys = this.reconstruction3d.componentExplorerSelection || []
      if (!keys.length) {
        this.$message.warning(this.$t('sbfsem.messages.selectComponentFirst'))
        return
      }
      this.toggleComponentVisibility(keys, false)
    },
    /**
     * Delete the selected connected components in batch (client-side mark).
     */
    removeSelectedComponents() {
      const keys = this.reconstruction3d.componentExplorerSelection || []
      if (!keys.length) {
        this.$message.warning(this.$t('sbfsem.messages.selectComponentFirst'))
        return
      }
      this.$confirm(this.$t('sbfsem.messages.confirmDeleteComponents', { count: keys.length }), this.$t('sbfsem.messages.confirmDeleteComponentsTitle'), {
        confirmButtonText: this.$t('sbfsem.messages.markDeletedButton'),
        cancelButtonText: this.$t('common.actions.cancel'),
        type: 'warning'
      }).then(() => {
        this.removeComponents(keys)
        this.$message.success(this.$t('sbfsem.messages.componentsMarkedDeleted'))
      }).catch(() => {})
    },
    /**
     * Connected-component browser filter changed.
     */
    handleComponentExplorerFilterChange() {
      this.reconstruction3d.componentExplorerQuery.page = 1
    },
    /**
     * Connected-component browser page changed.
     *
     * Params:
     *   page: page number
     */
    handleComponentExplorerPageChange(page) {
      this.reconstruction3d.componentExplorerQuery.page = page
    },
    /**
     * Connected-component browser page size changed.
     *
     * Params:
     *   size: page size
     */
    handleComponentExplorerPageSizeChange(size) {
      this.reconstruction3d.componentExplorerQuery.pageSize = size
      this.reconstruction3d.componentExplorerQuery.page = 1
    },
    /**
     * Connected-component table row style (highlight selected).
     *
     * Params:
     *   payload: el-table row params
     */
    componentExplorerRowClass({ row }) {
      const selected = new Set(this.reconstruction3d.componentExplorerSelection || [])
      if (row && selected.has(row.key)) {
        return 'is-active-row'
      }
      if (row && row.removed) {
        return 'is-removed-row'
      }
      if (row && row.hidden) {
        return 'is-hidden-row'
      }
      return ''
    },
    /**
     * Export connected-component statistics CSV (including client-side deleted/hidden state).
     */
    exportComponentStatisticsCsv() {
      const rows = this.componentExplorerAllRows.filter((row) => !row.removed)
      if (!rows.length) {
        this.$message.warning(this.$t('sbfsem.messages.noComponentDataToExport'))
        return
      }
      const spacing = (this.reconstruction3d.componentAnalysis && this.reconstruction3d.componentAnalysis.spacingUm) ||
        this.reconstruction3d.spacing ||
        {}
      const headers = [
        'label_id', 'label_name', 'component_id', 'rank', 'display_name',
        'voxel_count', 'volume_fraction', 'volume_percent', 'volume_um3',
        'z_min', 'z_max', 'z_span',
        'bbox_z_min', 'bbox_z_max', 'bbox_y_min', 'bbox_y_max', 'bbox_x_min', 'bbox_x_max',
        'centroid_z', 'centroid_y', 'centroid_x',
        'hidden', 'removed',
        'spacing_z_um', 'spacing_y_um', 'spacing_x_um'
      ]
      const escapeCsv = (value) => {
        const text = value == null ? '' : String(value)
        if (/[",\n]/.test(text)) {
          return `"${text.replace(/"/g, '""')}"`
        }
        return text
      }
      const lines = [headers.join(',')]
      rows.forEach((row) => {
        const bbox = row.bbox || {}
        const centroid = row.centroid || {}
        lines.push([
          row.labelId,
          escapeCsv(row.labelName),
          row.componentId,
          row.rank,
          escapeCsv(row.displayName),
          row.voxelCount,
          row.volumeFraction,
          row.volumePercent,
          row.volumeUm3 != null ? row.volumeUm3 : '',
          row.zMin,
          row.zMax,
          row.zSpan,
          bbox.zMin, bbox.zMax, bbox.yMin, bbox.yMax, bbox.xMin, bbox.xMax,
          centroid.z, centroid.y, centroid.x,
          row.hidden ? 1 : 0,
          row.removed ? 1 : 0,
          spacing.z, spacing.y, spacing.x
        ].join(','))
      })
      const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
      const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, '')
      openBlobDownload(blob, `${this.stackId}_components_${stamp}.csv`)
      this.$message.success(this.$t('sbfsem.messages.componentStatsCsvExported'))
    }
  }
}
