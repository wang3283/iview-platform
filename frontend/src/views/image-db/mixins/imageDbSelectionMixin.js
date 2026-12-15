/**
 * Multi-select and select-all of query results, split out of ImageDb.vue.
 * Method names unchanged; aggregated by imageDbMethodsMixin.
 */
export default {
  methods: {
    isSelected (id) {
      return this.selected.indexOf(id) >= 0
    },
    /** Whether the image is highlighted for metadata completion */
    isMetadataHighlight (id) {
      return this.highlightImageIds.indexOf(id) >= 0
    },
    toggleSelect (id) {
      const i = this.selected.indexOf(id)
      if (i >= 0) this.selected.splice(i, 1)
      else this.selected.push(id)
    },
    clearSelection () {
      this.selected = []
    },
    /** Select all selectable items on the current page */
    selectCurrentPage () {
      const ids = this.selectablePageIds
      if (!ids.length) {
        this.$message.warning(this.$t('imageDb.message.noSelectableOnPage'))
        return
      }
      const set = new Set(this.selected)
      ids.forEach((id) => set.add(id))
      this.selected = Array.from(set)
      this.$message.success(this.$t('imageDb.message.selectedPageCount', { count: ids.length }))
    },
    /** Header checkbox: toggle select-all / clear for this page */
    toggleSelectPage (checked) {
      if (checked) {
        this.selectCurrentPage()
        return
      }
      const pageSet = new Set(this.selectablePageIds)
      this.selected = this.selected.filter((id) => !pageSet.has(id))
    },
    /** Select all by the current query (across pages) */
    selectAllQueryResults () {
      if (!this.total) {
        this.$message.warning(this.$t('imageDb.message.noQueryResults'))
        return
      }
      if (this.total > 2000) {
        this.$confirm(
          this.$t('imageDb.message.selectAllConfirm', { total: this.total }),
          this.$t('imageDb.message.confirmTitle'),
          { type: 'warning' }
        ).then(() => {
          this.fetchAllQueryIds()
        }).catch(() => {})
        return
      }
      this.fetchAllQueryIds()
    },
    /** Fetch all image_id values under the current filter page by page and merge them into selected */
    fetchAllQueryIds () {
      this.selectingAll = true
      const pageSize = 200
      const pages = Math.ceil(this.total / pageSize)
      const base = this.buildFilterParams()
      const reqs = []
      for (let p = 1; p <= pages; p++) {
        reqs.push(this.$api.image.list({ ...base, page: p, page_size: pageSize }))
      }
      Promise.all(reqs)
        .then((responses) => {
          const ids = []
          responses.forEach((resp) => {
            const data = (resp && resp.data) || {}
            ;(data.items || []).forEach((item) => {
              if (item && item.image_id) {
                ids.push(item.image_id)
                if (item.image_name) this.seenImageNames[item.image_id] = item.image_name
              }
            })
          })
          const set = new Set(this.selected)
          ids.forEach((id) => set.add(id))
          this.selected = Array.from(set)
          this.$message.success(this.$t('imageDb.message.selectedQueryCount', { count: ids.length }))
        })
        .catch(() => {
          this.$message.error(this.$t('imageDb.message.selectAllFailed'))
        })
        .finally(() => {
          this.selectingAll = false
        })
    },
  }
}
