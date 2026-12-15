<template>
  <div class="segment-mask-objects-panel">
    <div class="segment-object-toolbar">
      <el-input
        v-model="ws.segment.maskObjectsQuery.keyword"
        size="small"
        clearable
        :placeholder="$t('sbfsem.panels.maskObjects.searchPlaceholder')"
        class="segment-object-keyword"
        @input="ws.handleSegmentMaskObjectFilterChange"
        @clear="ws.handleSegmentMaskObjectFilterChange"
      />
      <el-select
        v-model="ws.segment.maskObjectsQuery.labelId"
        size="small"
        clearable
        :placeholder="$t('sbfsem.panels.maskObjects.filterByType')"
        class="segment-object-label-filter"
        @change="ws.handleSegmentMaskObjectFilterChange"
      >
        <el-option
          v-for="label in ws.segment.labels"
          :key="`segment-object-label-${label.id}`"
          :label="label.name"
          :value="label.id"
        />
      </el-select>
      <el-button
        size="small"
        :loading="ws.segment.maskObjectsLoading"
        @click="ws.loadSegmentMaskObjects"
      >
        {{ $t('sbfsem.panels.maskObjects.refresh') }}
      </el-button>
      <el-button
        v-if="ws.stackWritable"
        size="small"
        type="danger"
        plain
        :disabled="!ws.segment.maskObjectsSelection.length"
        @click="ws.deleteSelectedSegmentMaskObjects"
      >
        {{ $t('sbfsem.panels.maskObjects.deleteSelected', { count: ws.segment.maskObjectsSelection.length }) }}
      </el-button>
    </div>

    <el-table
      ref="objectTableRef"
      v-loading="ws.segment.maskObjectsLoading"
      :data="tableRows"
      row-key="object_id"
      size="small"
      class="segment-object-table"
      :row-class-name="ws.segmentMaskObjectRowClassName"
      @selection-change="ws.handleSegmentMaskObjectSelectionChange"
      @row-click="handleRowClick"
      @sort-change="handleSortChange"
    >
      <el-table-column v-if="ws.stackWritable" type="selection" width="42" />
      <el-table-column
        prop="class_name"
        :label="$t('sbfsem.panels.maskObjects.colType')"
        min-width="100"
        sortable="custom"
        show-overflow-tooltip
      >
        <template #default="{ row }">
          <span class="segment-object-label-cell">
            <i
              class="segment-object-swatch"
              :style="{ backgroundColor: ws.segmentLabelColorMap[row.label_id] || '#64748b' }"
            />
            {{ row.class_name }}
          </span>
        </template>
      </el-table-column>
      <el-table-column
        prop="component_id"
        :label="$t('sbfsem.panels.maskObjects.colId')"
        width="72"
        sortable="custom"
        align="center"
      />
      <el-table-column
        prop="pixel_count"
        :label="$t('sbfsem.panels.maskObjects.colPixels')"
        width="96"
        sortable="custom"
        align="right"
      >
        <template #default="{ row }">
          {{ row.pixel_count != null ? Number(row.pixel_count).toLocaleString() : '—' }}
        </template>
      </el-table-column>
      <el-table-column
        prop="bbox_area"
        :label="$t('sbfsem.panels.maskObjects.colBboxArea')"
        width="88"
        sortable="custom"
        align="right"
      >
        <template #default="{ row }">
          {{ row.bbox_area != null ? Number(row.bbox_area).toLocaleString() : '—' }}
        </template>
      </el-table-column>
      <el-table-column :label="$t('sbfsem.panels.maskObjects.colRelabel')" width="120">
        <template #default="{ row }">
          <el-select
            :model-value="row.label_id"
            size="small"
            @change="(value) => ws.relabelSegmentMaskObject(row, value)"
            @click.stop
          >
            <el-option
              v-for="label in ws.segment.labels"
              :key="`segment-object-relabel-${label.id}`"
              :label="label.name"
              :value="label.id"
            />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column :label="$t('sbfsem.panels.maskObjects.colActions')" width="72" align="center">
        <template #default="{ row }">
          <el-button
            size="small"
            link
            type="danger"
            @click.stop="ws.deleteSegmentMaskObject(row)"
          >
            {{ $t('sbfsem.panels.maskObjects.delete') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="segment-object-pagination">
      <el-pagination
        v-model:current-page="ws.segment.maskObjectsQuery.page"
        v-model:page-size="ws.segment.maskObjectsQuery.pageSize"
        :total="filteredTotal"
        :page-sizes="[10, 20, 50, 100]"
        layout="total, sizes, prev, pager, next"
        size="small"
        @current-change="handlePageChange"
        @size-change="handlePageSizeChange"
      />
    </div>
  </div>
</template>

<script>
export default {
  name: 'SegmentMaskObjectsPanel',
  inject: ['ws'],
  computed: {
    /**
     * Filtered object rows.
     */
    filteredRows() {
      const query = this.ws.segment.maskObjectsQuery || {}
      const keyword = String(query.keyword || '').trim().toLowerCase()
      const labelFilter = query.labelId
      return (this.ws.segment.maskObjects || []).filter((row) => {
        if (labelFilter != null && row.label_id !== labelFilter) {
          return false
        }
        if (!keyword) {
          return true
        }
        const haystack = [
          row.class_name,
          String(row.component_id),
          String(row.object_id)
        ].join(' ').toLowerCase()
        return haystack.includes(keyword)
      })
    },
    /**
     * Total after filtering (for pagination).
     */
    filteredTotal() {
      return this.filteredRows.length
    },
    /**
     * Table data after sorting and pagination.
     */
    tableRows() {
      const query = this.ws.segment.maskObjectsQuery || {}
      const rows = this.filteredRows.slice()
      const prop = query.sortProp
      const order = query.sortOrder
      if (prop && order) {
        const factor = order === 'ascending' ? 1 : -1
        rows.sort((left, right) => {
          const a = left[prop]
          const b = right[prop]
          if (typeof a === 'string' || typeof b === 'string') {
            return String(a || '').localeCompare(String(b || ''), 'zh-CN') * factor
          }
          return ((Number(a) || 0) - (Number(b) || 0)) * factor
        })
      }
      const page = Math.max(Number(query.page) || 1, 1)
      const pageSize = Math.max(Number(query.pageSize) || 10, 1)
      const start = (page - 1) * pageSize
      return rows.slice(start, start + pageSize)
    }
  },
  methods: {
    /**
     * Clicking a row highlights the object in the main view.
     *
     * Params:
     *   row: table row
     */
    handleRowClick(row) {
      this.ws.selectSegmentMaskObject(row)
    },
    /**
     * Table sort changed.
     *
     * Params:
     *   payload: { prop, order }
     */
    handleSortChange({ prop, order }) {
      this.ws.segment.maskObjectsQuery.sortProp = prop || 'pixel_count'
      this.ws.segment.maskObjectsQuery.sortOrder = order || 'descending'
      this.ws.segment.maskObjectsQuery.page = 1
    },
    /**
     * Page change.
     *
     * Params:
     *   none
     */
    handlePageChange() {
      // v-model has already updated page
    },
    /**
     * Return to the first page when the page size changes.
     *
     * Params:
     *   none
     */
    handlePageSizeChange() {
      this.ws.segment.maskObjectsQuery.page = 1
    }
  }
}
</script>

<style scoped>
.segment-mask-objects-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.segment-object-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.segment-object-keyword {
  width: 140px;
}

.segment-object-label-filter {
  width: 120px;
}

.segment-object-table :deep(.segment-object-row-active > td) {
  background: var(--em-bg-hover, rgba(156, 211, 213, 0.08)) !important;
}

.segment-object-label-cell {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.segment-object-swatch {
  width: 10px;
  height: 10px;
  border-radius: 999px;
  flex-shrink: 0;
}

.segment-object-pagination {
  display: flex;
  justify-content: flex-end;
}
</style>
