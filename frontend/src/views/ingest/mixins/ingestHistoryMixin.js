/**
 * Split out of Ingest.vue: upload history filter / selection / paging / details.
 * Moved without behavior change; method names unchanged, aggregated by ingestMethodsMixin.
 */
export default {
  methods: {
    loadUploadHistory () {
      this.historyLoading = true
      const f = this.historyFilter || {}
      const sort = this.historySort || {}
      const sortProp = sort.prop || 'created_at'
      const sortMap = {
        uploader: 'uploader',
        image_count: 'image_count',
        label_status: 'label_status'
      }
      const sortBy = sortMap[sortProp] || sortProp || 'created_at'
      const sortOrder = sort.order === 'ascending' ? 'asc' : 'desc'
      this.$api.ingest.listHistory({
        page: this.historyPage,
        page_size: this.historyPageSize,
        scope: this.historyScope,
        keyword: (f.keyword || '').trim() || undefined,
        label_status: f.label_status || undefined,
        source_mode: f.source_mode || undefined,
        microscope: f.microscope || undefined,
        sort_by: sortBy,
        sort_order: sortOrder
      })
        .then((resp) => {
          const data = (resp && resp.data) || {}
          this.historyItems = data.items || []
          this.historyTotal = data.total || 0
        })
        .catch(() => {
          this.historyItems = []
          this.historyTotal = 0
        })
        .finally(() => { this.historyLoading = false })
    },
    applyHistoryFilters () {
      this.historyPage = 1
      this.loadUploadHistory()
    },
    resetHistoryFilters () {
      this.historyFilter = {
        keyword: '',
        label_status: '',
        source_mode: '',
        microscope: ''
      }
      this.historySort = { prop: 'created_at', order: 'descending' }
      this.historyPage = 1
      if (this.$refs.historyTable) {
        this.$refs.historyTable.sort('created_at', 'descending')
      }
      this.loadUploadHistory()
    },
    onHistorySortChange ({ prop, order }) {
      if (!order) {
        this.historySort = { prop: 'created_at', order: 'descending' }
      } else {
        this.historySort = { prop: prop || 'created_at', order }
      }
      this.historyPage = 1
      this.loadUploadHistory()
    },
    onHistorySelectionChange (rows) {
      this.historySelectedRows = rows || []
      this.standaloneBatchIds = this.historySelectedRows.map((r) => r.batch_id)
    },
    clearHistorySelection () {
      this.historySelectedRows = []
      this.standaloneBatchIds = []
      if (this.$refs.historyTable) {
        this.$refs.historyTable.clearSelection()
      }
    },
    selectUnlabeledOnPage () {
      const table = this.$refs.historyTable
      if (!table) return
      table.clearSelection()
      ;(this.historyItems || []).forEach((row) => {
        if (row.label_status !== 'full') {
          table.toggleRowSelection(row, true)
        }
      })
    },
    selectAdjacentGroupOnPage () {
      const table = this.$refs.historyTable
      if (!table) return
      const unlabeled = (this.historyItems || []).filter((b) => b.label_status !== 'full')
      const groups = this.buildAdjacentBatchGroups(unlabeled)
      if (!groups.length) {
        this.$message.info(this.$t('ingest.history.noAdjacentGroup'))
        return
      }
      let target = groups[0]
      if (this.historySelectedRows.length) {
        const firstId = this.historySelectedRows[0].batch_id
        target = groups.find((g) => g.some((b) => b.batch_id === firstId)) || target
      } else {
        target = groups.slice().sort((a, b) => {
          const ca = a.reduce((s, x) => s + (x.image_count || 0), 0)
          const cb = b.reduce((s, x) => s + (x.image_count || 0), 0)
          return cb - ca
        })[0]
      }
      table.clearSelection()
      target.forEach((item) => {
        const row = (this.historyItems || []).find((b) => b.batch_id === item.batch_id) || item
        table.toggleRowSelection(row, true)
      })
      if (target.length > 1) {
        this.$message.success(this.$t('ingest.history.adjacentGroupSelected', {
          count: target.length,
          images: target.reduce((s, x) => s + (x.image_count || 0), 0)
        }))
      }
    },
    scrollToStandaloneImport () {
      this.pageTab = 'label'
      this.$nextTick(() => {
        const el = this.$el.querySelector('.standalone-label-panel')
        if (el && el.scrollIntoView) {
          el.scrollIntoView({ behavior: 'smooth', block: 'start' })
        }
      })
    },
    deleteHistorySelected () {
      const ids = (this.historySelectedRows || []).map((r) => r.batch_id).filter(Boolean)
      if (!ids.length) return
      this.$confirm(
        this.$t('ingest.history.deleteConfirm', { count: ids.length }),
        this.$t('ingest.history.deleteTitle'),
        { type: 'warning', confirmButtonText: this.$t('ingest.history.deleteConfirmBtn'), cancelButtonText: this.$t('imageDb.cancel') }
      )
        .then(() => {
          this.historyDeleting = true
          return this.$api.ingest.deleteHistory(ids)
        })
        .then((resp) => {
          const data = (resp && resp.data) || {}
          const n = data.removed_count || (data.removed && data.removed.length) || 0
          this.$message.success(this.$t('ingest.history.deleteSuccess', { count: n }))
          this.clearHistorySelection()
          this.loadUploadHistory()
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          this.$message.error(this.$t('ingest.history.deleteFailed'))
        })
        .finally(() => { this.historyDeleting = false })
    },
    onHistoryPageChange (page) {
      this.historyPage = page
      this.loadUploadHistory()
    },
    onHistoryPageSizeChange (size) {
      this.historyPageSize = size
      this.historyPage = 1
      this.loadUploadHistory()
    },
    openHistoryDetail (row) {
      if (!row || !row.batch_id) return
      this.$api.ingest.historyDetail(row.batch_id)
        .then((resp) => {
          this.historyDetail = (resp && resp.data) || null
          this.historyDetailVisible = true
        })
    },
    goHistoryImages () {
      if (!this.historyDetail) return
      this.historyDetailVisible = false
      this.$router.push({ path: '/image-db', query: { upload_user: this.historyDetail.creator_id || '' } })
    },
    buildAdjacentBatchGroups (items) {
      const sorted = [...(items || [])].sort((a, b) => {
        return String(b.created_at || '').localeCompare(String(a.created_at || ''))
      })
      const groups = []
      let current = []
      sorted.forEach((row) => {
        if (!current.length) {
          current = [row]
          return
        }
        const prev = current[current.length - 1]
        const sameUser = prev.creator_id === row.creator_id
        const t1 = new Date(prev.created_at || 0).getTime()
        const t2 = new Date(row.created_at || 0).getTime()
        const near = Math.abs(t1 - t2) <= 3 * 60 * 1000
        if (sameUser && near) {
          current.push(row)
        } else {
          if (current.length > 1) groups.push(current)
          current = [row]
        }
      })
      if (current.length > 1) groups.push(current)
      return groups
    },
  }
}
