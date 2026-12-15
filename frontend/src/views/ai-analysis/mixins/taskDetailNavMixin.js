/**
 * Split out of TaskDetail.vue.
 * Moved without behavior changes; method names unchanged; aggregated by taskDetailMethodsMixin.
 */
export default {
  methods: {

    onImageSelectChange (imageId) {
      const row = (this.results || []).find((r) => r.image_id === imageId)
      if (row) {
        this.onRowClick(row, false)
      }
    },
    goNextImage () {
      const i = this.selectedImageIndex
      if (i < 0 || i >= this.results.length - 1) return
      this.onImageSelectChange(this.results[i + 1].image_id)
    },
    goPrevImage () {
      const i = this.selectedImageIndex
      if (i <= 0) return
      this.onImageSelectChange(this.results[i - 1].image_id)
    },
    onClassTagClick (code) {
      this.objectsClassFilter = code || ''
      this.objectsPage = 1
      this.pageTab = 'objects'
    },
    onObjectsPageChange (page) {
      this.objectsPage = page
    },
    onObjectsPageSizeChange (size) {
      this.objectsPageSize = size
      this.objectsPage = 1
    },
    selectObject (objectId) {
      this.highlightObjectId = objectId
    },
    goEditObject (row) {
      if (!row || !row.object_id) return
      this.editMode = 'edit'
      this.editObjectId = row.object_id
      this.highlightObjectId = row.object_id
      if (row.image_id && row.image_id !== this.selectedImage) {
        const imgRow = (this.results || []).find((r) => r.image_id === row.image_id)
        this.onRowClick(imgRow || { image_id: row.image_id }, false)
      } else if (!this.rawImageUrl && row.image_id) {
        this.loadRawImage(row.image_id)
      }
      this.pageTab = 'edit'
    },
    goContinueInAnnotation () {
      if (!this.selectedImage) {
        this.$message.warning(this.$t('aiAnalysis.taskDetail.selectImageFirst'))
        return
      }
      this.continueAnnotLoading = true
      this.$api.analysis.importImageToAnnotation(this.taskId, this.selectedImage)
        .then((r) => {
          const d = (r && r.data) || {}
          this.annotationLink = d
          const annId = d.annotation_task_id
          if (!annId) {
            this.$message.error(this.$t('aiAnalysis.taskDetail.continueInAnnotationFailed'))
            return
          }
          const map = d.object_map || {}
          let objectId = ''
          if (this.editObjectId && map[this.editObjectId]) {
            objectId = map[this.editObjectId]
          } else if (this.highlightObjectId && map[this.highlightObjectId]) {
            objectId = map[this.highlightObjectId]
          }
          const query = { image_id: this.selectedImage }
          if (objectId) query.object_id = objectId
          this.$router.push({ path: `/annotation/${annId}`, query })
        })
        .catch(() => {
          this.$message.error(this.$t('aiAnalysis.taskDetail.continueInAnnotationFailed'))
        })
        .finally(() => { this.continueAnnotLoading = false })
    },
    goAddObject () {
      if (!this.selectedImage) {
        this.$message.warning(this.$t('aiAnalysis.taskDetail.selectImageFirst'))
        return
      }
      this.editMode = 'create'
      this.editObjectId = ''
      this.highlightObjectId = ''
      this.manualClassPickMode = 'dict'
      if (!this.newObjectClassName || NON_OBJECT_CLASS_CODES.has(this.newObjectClassName)) {
        this.newObjectClassName = this.defaultClassName
      }
      this.loadRawImage(this.selectedImage)
      this.pageTab = 'edit'
    },
    focusReviewViewer () {
      const el = this.$refs.reviewViewerRef
      if (el && el.$el && typeof el.$el.focus === 'function') {
        el.$el.focus()
      }
    },
    goStats () {
      const codes = (this.classSummary || [])
        .map((c) => c.dict_code || c.class_name)
        .filter(Boolean)
      const q = { tab: 'setup', analysis_task_id: this.taskId, ensure_summary: '1' }
      if (codes.length) {
        q.target_codes = codes.join(',')
      }
      this.$router.push({ path: '/compare', query: q })
    },
    goCompareAnalysis () {
      if (!this.taskId) return
      this.$router.push({
        path: '/compare',
        query: { tab: 'setup', analysis_task_id: this.taskId, ensure_summary: '1' }
      })
    },
  }
}
