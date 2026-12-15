<template>
  <div class="component-explorer-panel">
    <div class="component-explorer-toolbar">
      <div class="component-explorer-toolbar-left">
        <el-button
          type="primary"
          size="small"
          :loading="ws.reconstruction3d.componentExplorerLoading"
          :disabled="!ws.canRunReconstruction3d"
          @click="ws.refreshComponentExplorer"
        >
          {{ $t('sbfsem.componentExplorer.refresh') }}
        </el-button>
        <el-button
          size="small"
          :disabled="!ws.componentExplorerAllRows.length"
          @click="ws.exportComponentStatisticsCsv"
        >
          {{ $t('sbfsem.componentExplorer.exportCsv') }}
        </el-button>
      </div>
      <div class="component-explorer-toolbar-right">
        <el-button
          size="small"
          :disabled="!ws.componentExplorerSelectedKeys.length"
          @click="ws.hideSelectedComponents"
        >
          {{ $t('sbfsem.componentExplorer.hideSelected') }}
        </el-button>
        <el-button
          size="small"
          :disabled="!ws.componentExplorerSelectedKeys.length"
          @click="ws.showSelectedComponents"
        >
          {{ $t('sbfsem.componentExplorer.showSelected') }}
        </el-button>
        <el-button
          size="small"
          type="danger"
          plain
          :disabled="!ws.componentExplorerSelectedKeys.length"
          @click="ws.removeSelectedComponents"
        >
          {{ $t('sbfsem.componentExplorer.deleteSelected') }}
        </el-button>
      </div>
    </div>

    <div class="component-explorer-filters">
      <el-input
        v-model="ws.reconstruction3d.componentExplorerQuery.keyword"
        size="small"
        clearable
        :placeholder="$t('sbfsem.componentExplorer.searchPlaceholder')"
        class="component-explorer-keyword"
        @input="ws.handleComponentExplorerFilterChange"
        @clear="ws.handleComponentExplorerFilterChange"
      />
      <el-select
        v-model="ws.reconstruction3d.componentExplorerQuery.labelId"
        size="small"
        clearable
        :placeholder="$t('sbfsem.componentExplorer.labelFilter')"
        class="component-explorer-label-filter"
        @change="ws.handleComponentExplorerFilterChange"
      >
        <el-option
          v-for="label in ws.segment.labels"
          :key="`component-explorer-label-${label.id}`"
          :label="label.name"
          :value="label.id"
        />
      </el-select>
      <el-checkbox
        v-model="ws.reconstruction3d.componentExplorerQuery.showHidden"
        @change="ws.handleComponentExplorerFilterChange"
      >
        {{ $t('sbfsem.componentExplorer.showHidden') }}
      </el-checkbox>
      <el-checkbox
        v-model="ws.reconstruction3d.componentExplorerQuery.showRemoved"
        @change="ws.handleComponentExplorerFilterChange"
      >
        {{ $t('sbfsem.componentExplorer.showRemoved') }}
      </el-checkbox>
    </div>

    <p v-if="ws.reconstruction3d.componentAnalysis" class="field-hint component-explorer-summary">
      {{ componentSummaryText }}
    </p>
    <p v-else class="field-hint component-explorer-summary">
      {{ $t('sbfsem.componentExplorer.emptyHint') }}
    </p>

    <el-table
      ref="componentExplorerTable"
      v-loading="ws.reconstruction3d.componentExplorerLoading"
      :data="ws.componentExplorerTableRows"
      row-key="key"
      size="small"
      class="component-explorer-table"
      :row-class-name="ws.componentExplorerRowClass"
      @selection-change="ws.handleComponentExplorerSelectionChange"
      @row-click="handleRowClick"
    >
      <el-table-column type="selection" width="42" />
      <el-table-column
        prop="labelName"
        :label="$t('sbfsem.componentExplorer.colLabel')"
        min-width="100"
        sortable
        show-overflow-tooltip
      >
        <template #default="{ row }">
          <span class="component-explorer-label-cell">
            <i
              class="reconstruction-label-swatch"
              :style="{ backgroundColor: row.labelColor }"
            />
            {{ row.labelName }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        prop="displayName"
        :label="$t('sbfsem.componentExplorer.colName')"
        min-width="130"
        sortable
        show-overflow-tooltip
      />
      <el-table-column
        prop="componentId"
        :label="$t('sbfsem.componentExplorer.colId')"
        width="72"
        sortable
        align="center"
      />
      <el-table-column
        prop="voxelCount"
        :label="$t('sbfsem.componentExplorer.colVoxels')"
        width="96"
        sortable
        align="right"
      />
      <el-table-column
        prop="volumePercent"
        :label="$t('sbfsem.componentExplorer.colVolumePct')"
        width="88"
        sortable
        align="right"
      >
        <template #default="{ row }">
          {{ row.volumePercent != null ? `${row.volumePercent}%` : '—' }}
        </template>
      </el-table-column>
      <el-table-column
        prop="zSpan"
        :label="$t('sbfsem.componentExplorer.colZSpan')"
        width="80"
        sortable
        align="center"
      >
        <template #default="{ row }">
          {{ row.zSpan != null ? row.zSpan : '—' }}
        </template>
      </el-table-column>
      <el-table-column
        prop="volumeUm3"
        :label="$t('sbfsem.componentExplorer.colVolumeUm3')"
        width="100"
        sortable
        align="right"
      >
        <template #default="{ row }">
          {{ row.volumeUm3 != null ? Number(row.volumeUm3).toFixed(2) : '—' }}
        </template>
      </el-table-column>
      <el-table-column
        :label="$t('sbfsem.componentExplorer.colStatus')"
        width="88"
        align="center"
      >
        <template #default="{ row }">
          <el-tag v-if="row.removed" size="small" type="danger">
            {{ $t('sbfsem.componentExplorer.statusRemoved') }}
          </el-tag>
          <el-tag v-else-if="row.hidden" size="small" type="info">
            {{ $t('sbfsem.componentExplorer.statusHidden') }}
          </el-tag>
          <span v-else class="component-explorer-status-active">
            {{ $t('sbfsem.componentExplorer.statusActive') }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        :label="$t('sbfsem.componentExplorer.colActions')"
        width="196"
        fixed="right"
      >
        <template #default="{ row }">
          <el-button
            link
            type="primary"
            size="small"
            @click.stop="toggleRowVisibility(row)"
          >
            {{ row.hidden ? $t('sbfsem.componentExplorer.show') : $t('sbfsem.componentExplorer.hide') }}
          </el-button>
          <el-button
            v-if="!row.removed"
            link
            type="danger"
            size="small"
            @click.stop="removeRow(row)"
          >
            {{ $t('sbfsem.componentExplorer.delete') }}
          </el-button>
          <el-button
            v-else
            link
            type="primary"
            size="small"
            @click.stop="restoreRow(row)"
          >
            {{ $t('sbfsem.componentExplorer.restore') }}
          </el-button>
          <el-button
            link
            size="small"
            @click.stop="ws.openComponentInSegmentation(row.key)"
          >
            {{ $t('sbfsem.componentExplorer.openSegmentTab') }}
          </el-button>
          <el-button
            link
            size="small"
            @click.stop="openRenameDialog(row)"
          >
            {{ $t('sbfsem.componentExplorer.rename') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="component-explorer-pagination">
      <el-pagination
        v-model:current-page="ws.reconstruction3d.componentExplorerQuery.page"
        v-model:page-size="ws.reconstruction3d.componentExplorerQuery.pageSize"
        :total="ws.componentExplorerTotalCount"
        :page-sizes="[10, 20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        size="small"
        @current-change="ws.handleComponentExplorerPageChange"
        @size-change="ws.handleComponentExplorerPageSizeChange"
      />
    </div>

    <el-dialog
      v-model="renameDialogVisible"
      :title="$t('sbfsem.componentExplorer.renameTitle')"
      width="400px"
      destroy-on-close
    >
      <el-input
        v-model="renameDraft"
        :placeholder="$t('sbfsem.componentExplorer.renamePlaceholder')"
        @keyup.enter="confirmRename"
      />
      <template #footer>
        <el-button @click="renameDialogVisible = false">
          {{ $t('sbfsem.componentExplorer.cancel') }}
        </el-button>
        <el-button type="primary" @click="confirmRename">
          {{ $t('sbfsem.componentExplorer.confirm') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
export default {
  name: 'ComponentExplorerPanel',
  inject: ['ws'],
  data() {
    return {
      renameDialogVisible: false,
      renameDraft: '',
      renameTargetKey: ''
    }
  },
  computed: {
    /**
     * Component analysis summary text.
     */
    componentSummaryText() {
      const analysis = this.ws.reconstruction3d.componentAnalysis
      if (!analysis) {
        return ''
      }
      const total = this.ws.componentExplorerAllRows.length
      const maxCount = Number(analysis.maxComponentCount) || 0
      const limit = Number(analysis.componentLimit) || 500
      let text = this.$t('sbfsem.componentExplorer.summary', { total, maxCount })
      const truncated = (analysis.labels || []).some((item) => item.componentsTruncated)
      if (truncated) {
        text += ` ${this.$t('sbfsem.componentExplorer.truncated', { limit })}`
      }
      const sparse = (analysis.labels || []).find((item) => item.volumeMethod === 'cavalieri')
      if (sparse) {
        const n = sparse.zSampling && sparse.zSampling.intervalLayers
        text += ` ${this.$t('sbfsem.componentExplorer.cavalieriNote', { n })}`
      }
      return text
    }
  },
  methods: {
    /**
     * Row click selection (supports Ctrl/Cmd multi-select).
     *
     * Parameters:
     *   row: table row
     *   _column: column definition
     *   event: mouse event
     */
    handleRowClick(row, _column, event) {
      const additive = Boolean(event && (event.metaKey || event.ctrlKey))
      this.ws.selectComponent(row.key, additive)
      this.syncTableSelection()
    },
    /**
     * Sync table selection with the workspace selection state.
     */
    syncTableSelection() {
      this.$nextTick(() => {
        const table = this.$refs.componentExplorerTable
        if (!table || typeof table.clearSelection !== 'function') {
          return
        }
        const selected = new Set(this.ws.componentExplorerSelectedKeys || [])
        table.clearSelection()
        this.ws.componentExplorerTableRows.forEach((row) => {
          if (selected.has(row.key)) {
            table.toggleRowSelection(row, true)
          }
        })
      })
    },
    /**
     * Toggle the hidden state of one row.
     *
     * Parameters:
     *   row: table row
     */
    toggleRowVisibility(row) {
      this.ws.toggleComponentVisibility([row.key], !row.hidden)
    },
    /**
     * Mark one row as deleted.
     *
     * Parameters:
     *   row: table row
     */
    removeRow(row) {
      this.ws.removeComponents([row.key])
    },
    /**
     * Restore one deleted row.
     *
     * Parameters:
     *   row: table row
     */
    restoreRow(row) {
      this.ws.restoreComponents([row.key])
    },
    /**
     * Open the rename dialog.
     *
     * Parameters:
     *   row: table row
     */
    openRenameDialog(row) {
      this.renameTargetKey = row.key
      this.renameDraft = row.displayName || ''
      this.renameDialogVisible = true
    },
    /**
     * Confirm rename.
     */
    confirmRename() {
      this.ws.renameComponent(this.renameTargetKey, this.renameDraft)
      this.renameDialogVisible = false
    }
  }
}
</script>
