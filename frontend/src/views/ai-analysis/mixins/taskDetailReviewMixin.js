export default {
  methods: {

    onRowClick (row, switchTab) {
      if (!row || !row.image_id) return
      this.selectedImage = row.image_id
      this.selectedRow = row
      this.highlightObjectId = ''
      if (switchTab !== false) {
        this.pageTab = 'review'
        this.$nextTick(() => this.focusReviewViewer())
      }
      this.loadRawImage(row.image_id)
      this.$api.analysis.objects(this.taskId, { image_id: row.image_id, page_size: 500 })
        .then((r) => { this.objects = (r && r.data && r.data.items) || [] })
    },
    isRejected (row) {
      return row.included === false || row.review_status === 'rejected'
    },
    isKept (row) {
      return !this.isRejected(row)
    },
    onReviewImageEdit (objectId) {
      const row = (this.objects || []).find((o) => o.object_id === objectId)
      if (row) {
        this.goEditObject(row)
      }
    },
    toggleObject (objectId) {
      const item = this.objects.find((o) => o.object_id === objectId)
      if (!item) return
      const keep = this.isRejected(item)
      this.onReview(objectId, keep ? 'accepted' : 'rejected', keep)
    },
    onQuickRowClick (row) {
      if (!row) return
      this.selectObject(row.object_id)
    },
    onDetailRowClick (row) {
      if (!row) return
      if (row.image_id && row.image_id !== this.selectedImage) {
        const imgRow = (this.results || []).find((r) => r.image_id === row.image_id)
        this.onRowClick(imgRow || { image_id: row.image_id }, false)
      }
      this.selectObject(row.object_id)
      this.pageTab = 'review'
    },
    quickRowClass ({ row }) {
      if (row.object_id === this.highlightObjectId) return 'row-highlight'
      if (this.isRejected(row)) return 'row-rejected'
      return ''
    },
    detailRowClass ({ row }) {
      return this.quickRowClass({ row })
    },
    onReviewKeydown (e) {
      if (this.pageTab !== 'review') return
      const tag = (e.target && e.target.tagName) || ''
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) return
      if (e.key === 'ArrowRight' && this.canGoNextImage) {
        e.preventDefault()
        this.goNextImage()
        return
      }
      if (e.key === 'ArrowLeft' && this.canGoPrevImage) {
        e.preventDefault()
        this.goPrevImage()
        return
      }
      if (e.key !== 'Delete' && e.key !== 'Backspace') return
      if (!this.highlightObjectId) return
      e.preventDefault()
      this.discardHighlightedObject()
    },
    discardHighlightedObject () {
      const item = (this.objects || []).find((o) => o.object_id === this.highlightObjectId)
      if (!item) return
      if (this.isRejected(item)) {
        this.$message.info(this.$t('aiAnalysis.taskDetail.alreadyDiscarded'))
        return
      }
      this.onReview(item.object_id, 'rejected', false)
      const idx = this.numberedObjects.find((o) => o.object_id === item.object_id)?.displayIndex || ''
      this.$message.success(this.$t('aiAnalysis.taskDetail.objectDiscarded', { idx }))
    },
    onGeometrySaved (data) {
      const patch = {
        polygon: data.polygon,
        bbox: data.bbox,
        area_pixel: data.area_pixel,
        area_real_um2: data.area_real_um2,
        roundness: data.roundness,
        circularity: data.circularity,
        aspect_ratio: data.aspect_ratio,
        holes: data.holes,
        source: data.source || 'corrected',
        review_status: 'accepted',
        included: true
      }
      const item = this.objects.find((o) => o.object_id === (data && data.object_id))
      if (item && data) Object.assign(item, patch)
      if (data && data.object_id) this.syncTaskObject(data.object_id, patch)
    },
    onReview (objectId, status, included) {
      const payload = { review_status: status }
      if (included !== null) payload.included = included
      this.$api.analysis.reviewObject(objectId, payload).then((r) => {
        const d = (r && r.data) || {}
        const patch = { review_status: d.review_status || status }
        if (typeof d.included === 'boolean') patch.included = d.included
        else if (included !== null) patch.included = included
        const item = this.objects.find((o) => o.object_id === objectId)
        if (item) Object.assign(item, patch)
        this.syncTaskObject(objectId, patch)
      })
    },
  }
}
