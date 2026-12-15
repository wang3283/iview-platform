/**
 * Quick annotation, pick-mode return, training sets, highlight completion; split out of ImageDb.vue.
 * Method names unchanged; aggregated by imageDbMethodsMixin.
 */
import { mergeTargetCodeHints } from '../../../utils/quickAnnotation.js'
import { saveImageDbNavContext } from '../../../utils/imageDbNav.js'

export default {
  methods: {
    /** Batch quick annotation: create a task and open the editor */
    onQuickAnnotate () {
      if (!this.selected.length) {
        this.$message.warning(this.$t('imageDb.message.selectFirst'))
        return
      }
      const idSet = new Set(this.selected)
      const rows = (this.items || []).filter((row) => idSet.has(row.image_id))
      const hints = mergeTargetCodeHints(rows.map((row) => row.target_codes))
      const first = rows[0] || {}
      const firstId = first.image_id || this.selected[0]
      // Save the list browsing context for previous/next in the annotation page
      if (firstId) {
        saveImageDbNavContext(this, firstId)
      }
      const ref = this.$refs.quickAnnotateRef
      if (!ref || !ref.start) return
      ref.start({
        imageIds: [...this.selected],
        targetCodesHint: hints,
        imageName: first.image_name || first.image_id || ''
      })
    },
    /** Enter quick annotation automatically from the route query (back-fill from the annotation page) */
    applyQuickAnnotateFromRoute () {
      const qa = this.$route.query.quick_annotate
      if (!qa) return
      const ids = String(qa).split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) return
      this.selected = ids
      this.$nextTick(() => {
        this.onQuickAnnotate()
      })
    },
    /** Go to the annotation page to create a task (with the selected image IDs) */
    openCreateAnnotationTask () {
      if (!this.selected.length) {
        this.$message.warning(this.$t('imageDb.message.selectFirst'))
        return
      }
      const ids = [...this.selected].join(',')
      this.$router.push({ path: '/annotation', query: { image_ids: ids } })
    },
    /** Pick mode: confirm and return to the annotation page (task or dataset) */
    confirmPickReturn () {
      if (!this.selected.length) {
        this.$message.warning(this.$t('imageDb.message.selectFirst'))
        return
      }
      const ids = [...this.selected].join(',')
      if (this.pickMode === 'dataset') {
        this.$router.push({ path: '/annotation', query: { tab: 'dataset', image_ids: ids } })
        return
      }
      this.$router.push({ path: '/annotation', query: { image_ids: ids } })
    },
    /** Pick mode: return to the source page without images */
    returnFromPickMode () {
      const query = this.pickMode === 'dataset' ? { tab: 'dataset' } : {}
      this.$router.push({ path: '/annotation', query })
    },
    /** @deprecated use returnFromPickMode */
    returnToAnnotationSkip () {
      this.returnFromPickMode()
    },
    /** Open the create-training-set dialog */
    openCreateTrainingDataset () {
      if (!this.selected.length) {
        this.$message.warning(this.$t('imageDb.message.selectFirst'))
        return
      }
      const stamp = new Date().toISOString().slice(0, 10)
      this.trainDatasetForm = {
        dataset_name: `train-dataset-${stamp}`,
        version: 'v1.0',
        label_source: 'segmentation'
      }
      this.trainDatasetLabelPreview = null
      this.loadDatasetLabelSources()
      this.trainDatasetDialog = true
    },
    loadDatasetLabelSources () {
      this.$api.annotation.listDatasetLabelSources()
        .then((r) => {
          this.labelSourceOptions = (r && r.data) || []
        })
        .catch(() => {
          this.labelSourceOptions = [
            { value: 'segmentation', mode: 'segmentation' },
            { value: 'metadata:microscope_code', mode: 'classification' }
          ]
        })
    },
    onTrainLabelSourceChange () {
      this.trainDatasetLabelPreview = null
      if (this.isMetadataLabelSource(this.trainDatasetForm.label_source)) {
        this.onPreviewTrainMetadataLabels()
      }
    },
    onPreviewTrainMetadataLabels () {
      const ids = [...this.selected]
      if (!ids.length) return
      const src = this.trainDatasetForm.label_source
      if (!this.isMetadataLabelSource(src)) return
      this.$api.annotation.previewMetadataLabels(ids, src)
        .then((r) => {
          this.trainDatasetLabelPreview = (r && r.data) || null
        })
        .catch(() => {
          this.trainDatasetLabelPreview = null
        })
    },
    /** Remove one image with missing metadata from the selection */
    onRemoveOneMissingFromTrainSelection (imageId) {
      this.onRemoveMissingFromTrainSelection([imageId])
    },
    /** Remove images with missing metadata from the selection in bulk */
    onRemoveMissingFromTrainSelection (imageIds) {
      const removeSet = new Set((imageIds || []).map((id) => String(id).trim()).filter(Boolean))
      if (!removeSet.size) return
      this.selected = this.selected.filter((id) => !removeSet.has(id))
      this.$message.success(this.$t('imageDb.batch.metadataRemovedFromSelection', { count: removeSet.size }))
      if (!this.selected.length) {
        this.trainDatasetLabelPreview = null
        return
      }
      this.onPreviewTrainMetadataLabels()
    },
    /** Close the missing-highlight bar and clear route parameters */
    clearHighlightBanner () {
      this.highlightImageIds = []
      const q = { ...this.$route.query }
      if (q.highlight) {
        delete q.highlight
        this.$router.replace({ path: this.$route.path, query: q })
      }
    },
    /** Locate images with missing metadata from route query.highlight */
    applyHighlightFromRoute () {
      const hl = this.$route.query.highlight
      if (!hl) {
        this.highlightImageIds = []
        return
      }
      const ids = String(hl).split(',').map((s) => s.trim()).filter(Boolean)
      this.highlightImageIds = ids
      if (ids.length) {
        this.selected = [...new Set([...this.selected, ...ids])]
      }
    },
    /** Go to the image library and highlight missing metadata (completion inside the training-set dialog) */
    onGoSupplementTrainMetadata (imageIds) {
      const missing = (imageIds && imageIds.length)
        ? imageIds.join(',')
        : ((this.trainDatasetLabelPreview && this.trainDatasetLabelPreview.unlabeled_image_ids) || []).join(',')
      this.trainDatasetDialog = false
      this.$router.push({
        path: '/image-db',
        query: missing ? { highlight: missing } : {}
      })
    },
    /** Submit training-set creation (validate annotation completeness first) */
    onSubmitTrainingDataset () {
      const ids = [...this.selected]
      if (!ids.length) return
      this.trainDatasetLoading = true
      const labelSrc = this.trainDatasetForm.label_source || 'segmentation'
      this.$api.annotation.validateImagesForTraining(ids, null, labelSrc)
        .then((r) => {
          const check = (r && r.data) || {}
          if (!check.ready) {
            this.promptIncompleteAndAnnotate(check)
            return null
          }
          return this.$api.annotation.createDataset({
            dataset_name: this.trainDatasetForm.dataset_name,
            image_ids: ids,
            version: this.trainDatasetForm.version,
            label_source: labelSrc
          })
        })
        .then((r) => {
          if (!r) return
          const did = (r.data && r.data.dataset_id) || ''
          this.$message.success(this.$t('imageDb.batch.createTrainingDatasetDone', { id: did }))
          const warns = (r.data && r.data.warnings) || []
          if (warns.length) {
            this.$message.warning({ message: warns.join('; '), duration: 8000 })
          }
          this.trainDatasetDialog = false
          this.$router.push({ path: '/annotation', query: { tab: 'dataset' } })
        })
        .catch((err) => {
          const detail = err && err.response && err.response.data && err.response.data.detail
          if (detail && detail.ready === false) {
            this.promptIncompleteAndAnnotate(detail)
          }
        })
        .finally(() => { this.trainDatasetLoading = false })
    },
    /** When annotation is incomplete, prompt and go to quick annotation */
    promptIncompleteAndAnnotate (check) {
      const isMetadata = this.isMetadataLabelSource(check.label_source)
      if (isMetadata) {
        this.trainDatasetLabelPreview = check
        this.$message.warning(this.$t('imageDb.batch.metadataIncompleteShort', {
          count: check.unlabeled_count || 0
        }))
        return Promise.resolve()
      }
      const count = check.unlabeled_count || 0
      const sampleIds = (check.unlabeled_image_ids || []).slice(0, 8).join(', ')
      const suffix = check.unlabeled_truncated ? '...' : ''
      const titleKey = 'imageDb.batch.annotationIncompleteTitle'
      const bodyKey = 'imageDb.batch.annotationIncompleteBody'
      const confirmKey = 'imageDb.batch.goAnnotate'
      return this.$confirm(
        this.$t(bodyKey, {
          count,
          ids: sampleIds + suffix
        }),
        this.$t(titleKey),
        {
          confirmButtonText: this.$t(confirmKey),
          cancelButtonText: this.$t('imageDb.cancel'),
          type: 'warning'
        }
      ).then(() => {
        const unlabeled = (check.unlabeled_image_ids && check.unlabeled_image_ids.length)
          ? check.unlabeled_image_ids
          : [...this.selected]
        const ref = this.$refs.quickAnnotateRef
        if (!ref || !ref.start) return
        ref.start({
          imageIds: unlabeled,
          targetCodesHint: [],
          imageName: unlabeled[0] || ''
        })
      }).catch(() => {})
    },
  }
}
