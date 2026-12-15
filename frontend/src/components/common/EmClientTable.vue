<!--
  Generic client-side table shell (filter / sort / pagination / multi-select / batch delete)
-->
<template>
  <div class="em-client-table">
    <div v-if="showToolbar" class="toolbar-row">
      <el-input
        v-if="filterable"
        v-model="keyword"
        size="small"
        clearable
        class="keyword-input"
        :placeholder="keywordPlaceholder || $t('system.table.keywordPlaceholder')"
        @clear="onKeywordChange"
        @keyup.enter="onKeywordChange"
      />
      <slot name="toolbar-extra" :selected="selectedRows" :total="filteredTotal" />
      <el-button
        v-if="deletable && selectedRows.length"
        size="small"
        type="danger"
        plain
        :loading="deleteLoading"
        @click="emitBatchDelete"
      >
        {{ deleteButtonLabel }}
      </el-button>
      <span class="em-muted total-hint">{{ $t('system.table.total', { total: filteredTotal }) }}</span>
    </div>

    <div class="em-table-scroll-wrap">
      <el-table
        ref="tableRef"
        v-loading="loading"
        :data="pageRows"
        :row-key="rowKey"
        stripe
        size="small"
        :style="tableStyle"
        @selection-change="onSelectionChange"
        @sort-change="onSortChange"
      >
        <el-table-column
          v-if="selectable"
          type="selection"
          width="42"
          :selectable="resolvedSelectable"
        />
        <slot />
      </el-table>
    </div>

    <el-pagination
      v-if="filteredTotal > 0"
      class="pager"
      background
      small
      layout="total, sizes, prev, pager, next"
      :total="filteredTotal"
      :page-size="pageSize"
      :current-page="page"
      :page-sizes="pageSizes"
      @size-change="onSizeChange"
      @current-change="onPageChange"
    />
  </div>
</template>

<script>
import { applyClientTable } from '../../utils/clientTable.js'

export default {
  name: 'EmClientTable',
  props: {
    /** Source data rows */
    rows: { type: Array, default: () => [] },
    /** Row key field name */
    rowKey: { type: String, required: true },
    /** Fields used for keyword search */
    filterKeys: { type: Array, default: () => [] },
    /** Custom search text (row) => string */
    getFilterText: { type: Function, default: null },
    /** Show checkboxes */
    selectable: { type: Boolean, default: true },
    /** Whether a row is selectable (row) => boolean */
    rowSelectable: { type: Function, default: null },
    /** Provide a batch delete button */
    deletable: { type: Boolean, default: true },
    /** Loading */
    loading: { type: Boolean, default: false },
    /** Delete button loading */
    deleteLoading: { type: Boolean, default: false },
    /** Default page size */
    defaultPageSize: { type: Number, default: 20 },
    /** Available page sizes */
    pageSizes: { type: Array, default: () => [10, 20, 50, 100] },
    /** Search box placeholder */
    keywordPlaceholder: { type: String, default: '' },
    /** Custom delete button text; if empty, use system.table.batchDelete */
    deleteLabel: { type: String, default: '' },
    /** Show the toolbar */
    showToolbar: { type: Boolean, default: true },
    /** Enable keyword filtering */
    filterable: { type: Boolean, default: true },
    /** Extra table style */
    tableStyle: { type: [String, Object], default: '' }
  },
  emits: ['batch-delete', 'selection-change', 'update:selected'],
  data () {
    return {
      keyword: '',
      page: 1,
      pageSize: this.defaultPageSize,
      sortProp: '',
      sortOrder: null,
      selectedRows: []
    }
  },
  computed: {
    /**
     * Full filtered and sorted result, and the current page
     */
    tableResult () {
      return applyClientTable(this.rows, {
        keyword: this.keyword,
        filterKeys: this.filterKeys,
        getFilterText: this.getFilterText,
        sortProp: this.sortProp,
        sortOrder: this.sortOrder,
        page: this.page,
        pageSize: this.pageSize
      })
    },
    pageRows () {
      return this.tableResult.rows
    },
    filteredTotal () {
      return this.tableResult.total
    },
    deleteButtonLabel () {
      if (this.deleteLabel) {
        return this.deleteLabel.replace('{n}', String(this.selectedRows.length))
      }
      return this.$t('system.table.batchDelete', { n: this.selectedRows.length })
    },
    resolvedSelectable () {
      return this.rowSelectable || undefined
    }
  },
  watch: {
    rows () {
      this.clearSelection()
      this.clampPage()
    },
    keyword () {
      this.page = 1
      this.clearSelection()
    },
    'tableResult.page' (safePage) {
      if (safePage !== this.page) {
        this.page = safePage
      }
    }
  },
  methods: {
    /**
     * Back to the first page on keyword Enter / clear
     */
    onKeywordChange () {
      this.page = 1
    },
    /**
     * Header sort change (columns need sortable="custom")
     * @param {{ prop: string, order: string|null }} payload Sort parameters
     */
    onSortChange ({ prop, order }) {
      this.sortProp = order ? prop : ''
      this.sortOrder = order || null
      this.page = 1
      this.clearSelection()
    },
    /**
     * Selection change
     * @param {Array} rows Selected rows on the current page
     */
    onSelectionChange (rows) {
      this.selectedRows = rows || []
      this.$emit('selection-change', this.selectedRows)
      this.$emit('update:selected', this.selectedRows)
    },
    /**
     * Trigger batch delete (confirmed and executed by the parent)
     */
    emitBatchDelete () {
      if (!this.selectedRows.length) return
      this.$emit('batch-delete', this.selectedRows.slice())
    },
    /**
     * Page change
     * @param {number} p Page number
     */
    onPageChange (p) {
      this.page = p
      this.clearSelection()
    },
    /**
     * Page size change
     * @param {number} size Page size
     */
    onSizeChange (size) {
      this.pageSize = size
      this.page = 1
      this.clearSelection()
    },
    /**
     * Correct the page number when the source data shrinks
     */
    clampPage () {
      const maxPage = Math.max(1, Math.ceil(this.filteredTotal / this.pageSize) || 1)
      if (this.page > maxPage) this.page = maxPage
    },
    /**
     * Clear the table selection
     */
    clearSelection () {
      this.selectedRows = []
      const table = this.$refs.tableRef
      if (table && table.clearSelection) {
        table.clearSelection()
      }
      this.$emit('selection-change', [])
      this.$emit('update:selected', [])
    }
  }
}
</script>

<style scoped>
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}

.keyword-input {
  width: 220px;
  max-width: 100%;
}

.total-hint {
  font-size: 12px;
}

.pager {
  margin-top: 12px;
  justify-content: flex-end;
}
</style>
