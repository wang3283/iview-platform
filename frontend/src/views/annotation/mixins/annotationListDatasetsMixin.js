/**
 * Dataset creation / list / metadata label source.
 */
import { dictLabel } from '../../../utils/dictLabel.js'
import { formatUserWithName } from '../../../utils/userDisplay.js'

export default {
  methods: {
    applyPickedDatasetImageIds (ids) {
      const unique = [...new Set((ids || []).map((s) => String(s || '').trim()).filter(Boolean))]
      this.ds.image_ids_text = unique.join(', ')
      this.ds.labelPreview = null
    },
    openDatasetImagePicker () {
      const ref = this.resolveShellRef('imagePickDialog')
      if (!ref || !ref.start) {
        this.$message.error(this.$t('annotation.messages.imagePickerUnavailable'))
        return
      }
      const current = this.ds.image_ids_text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
      ref.start({ initialIds: current })
        .then((ids) => {
          if (ids && ids.length) {
            this.applyPickedDatasetImageIds(ids)
          }
        })
    },
    goImageDbForDatasetPick () {
      this.$router.push({ path: '/image-db', query: { pick_for: 'dataset' } })
    },
    applyDatasetPrefillFromTask (taskId, cached) {
      const fill = (d) => {
        const imageIds = d.image_ids || []
        if (!imageIds.length) {
          this.$message.warning(this.$t('annotation.messages.noImagesForDataset'))
          return
        }
        this.ds.source_task_id = taskId
        this.ds.image_ids_text = imageIds.join(', ')
        const annType = (d.annotation_type || '').toLowerCase()
        this.ds.label_source = annType === 'classification'
          ? 'classification_task'
          : 'segmentation'
        this.ds.labelPreview = null
        const baseName = (d.task_name || taskId).replace(/\s+/g, '-')
        this.ds.dataset_name = `${baseName}-dataset`
        this.pageTab = 'dataset'
        this.datasetCreateCollapse = ['create']
        this.$message.info(this.$t('annotation.messages.datasetFormFilled'))
      }
      if (cached && cached.image_ids && cached.image_ids.length) {
        fill(cached)
        return
      }
      this.$api.annotation.taskDetail(taskId)
        .then((r) => fill((r && r.data) || {}))
        .catch(() => { this.$message.error(this.$t('annotation.messages.taskDetailFailed')) })
    },
    onFillDatasetFromTask (taskId) {
      this.applyDatasetPrefillFromTask(taskId)
    },
    /** Prefill the create-dataset form from a list of image IDs */
    applyDatasetPrefillFromImageIds (imageIdsStr) {
      const ids = String(imageIdsStr).split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) return
      this.ds.image_ids_text = ids.join(', ')
      const stamp = new Date().toISOString().slice(0, 10)
      this.ds.dataset_name = `dataset-${stamp}`
      this.pageTab = 'dataset'
      this.datasetCreateCollapse = ['create']
      this.$message.info(this.$t('annotation.messages.datasetFormFilled'))
    },
    /** Prompt the user to finish labeling when annotation is incomplete */
    showAnnotationIncompletePrompt (check) {
      if (!check || check.ready) {
        return Promise.resolve(true)
      }
      const isMetadata = this.isMetadataLabelSource(check.label_source)
      if (isMetadata) {
        this.ds.labelPreview = check
        this.$nextTick(() => {
          const ref = this.resolveShellRef('datasetMetadataGapRef')
          if (ref && ref.$el && ref.$el.scrollIntoView) {
            ref.$el.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
          }
        })
        this.$message.warning(this.$t('annotation.messages.metadataIncomplete', {
          count: check.unlabeled_count || 0
        }))
        return Promise.resolve(false)
      }
      const count = check.unlabeled_count || 0
      const isCls = check.mode === 'classification'
      const sampleIds = (check.unlabeled_image_ids || []).slice(0, 8).join(', ')
      const suffix = check.unlabeled_truncated ? '...' : ''
      let hintKey = 'annotation.messages.annotationIncompleteHint'
      let bodyKey = 'annotation.messages.annotationIncomplete'
      let actionKey = 'annotation.messages.annotationIncompleteAction'
      let confirmKey = 'annotation.messages.goAnnotate'
      if (isCls) {
        hintKey = 'annotation.messages.classificationIncompleteHint'
        bodyKey = 'annotation.messages.classificationIncomplete'
      }
      const hint = this.$t(hintKey, { ids: sampleIds + suffix })
      const body = [
        this.$t(bodyKey, { count }),
        hint,
        this.$t(actionKey)
      ].join('\n')
      const taskId = this.ds.source_task_id || ''
      return this.$confirm(
        body,
        this.$t(confirmKey),
        {
          confirmButtonText: this.$t(confirmKey),
          cancelButtonText: this.$t('common.actions.cancel'),
          type: 'warning'
        }
      ).then(() => {
        if (isCls && taskId) {
          this.$router.push(`/annotation/${taskId}`)
          return false
        }
        const unlabeled = (check.unlabeled_image_ids || []).join(',')
        this.$router.push({
          path: '/image-db',
          query: unlabeled ? { quick_annotate: unlabeled } : {}
        })
        return false
      }).catch(() => false)
    },
    loadDatasetLabelSources () {
      this.$api.annotation.listDatasetLabelSources()
        .then((r) => {
          this.labelSourceOptions = (r && r.data) || []
        })
        .catch(() => {
          this.labelSourceOptions = [
            { value: 'segmentation', mode: 'segmentation' },
            { value: 'classification_task', mode: 'classification' },
            { value: 'metadata:microscope_code', mode: 'classification' }
          ]
        })
    },
    isMetadataLabelSource (src) {
      return String(src || '').startsWith('metadata:')
    },
    labelSourceLabel (value) {
      const map = {
        segmentation: 'annotation.dataset.labelSourceSegmentation',
        classification_task: 'annotation.dataset.labelSourceClassificationTask',
        'metadata:microscope_code': 'annotation.dataset.labelSourceMetadataMicroscope',
        'metadata:sample_type_code': 'annotation.dataset.labelSourceMetadataSampleType',
        'metadata:sample_group': 'annotation.dataset.labelSourceMetadataSampleGroup',
        'metadata:tissue': 'annotation.dataset.labelSourceMetadataTissue',
        'metadata:organ': 'annotation.dataset.labelSourceMetadataOrgan'
      }
      const key = map[value]
      return key ? this.$t(key) : (value || '—')
    },
    onDatasetLabelSourceChange () {
      this.ds.labelPreview = null
      if (this.isMetadataLabelSource(this.ds.label_source)) {
        this.onPreviewDatasetMetadataLabels()
      }
    },
    onPreviewDatasetMetadataLabels () {
      const ids = this.ds.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) {
        if (arguments.length === 0) return
        this.$message.warning(this.$t('annotation.messages.imageIdsRequired'))
        return
      }
      if (!this.isMetadataLabelSource(this.ds.label_source)) return
      this.$api.annotation.previewMetadataLabels(ids, this.ds.label_source)
        .then((r) => {
          this.ds.labelPreview = (r && r.data) || null
        })
        .catch(() => {
          this.ds.labelPreview = null
        })
    },
    /** Remove a single image with missing metadata from the dataset image list */
    onRemoveOneMissingFromDataset (imageId) {
      this.onRemoveMissingFromDataset([imageId])
    },
    /** Remove images with missing metadata from the dataset image list in bulk */
    onRemoveMissingFromDataset (imageIds) {
      const removeSet = new Set((imageIds || []).map((id) => String(id).trim()).filter(Boolean))
      if (!removeSet.size) return
      const ids = this.ds.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
      const next = ids.filter((id) => !removeSet.has(id))
      this.ds.image_ids_text = next.join(', ')
      this.$message.success(this.$t('annotation.messages.metadataRemovedFromSet', { count: removeSet.size }))
      this.onPreviewDatasetMetadataLabels()
    },
    /** Go to the image library to fill in missing metadata */
    onGoSupplementDatasetMetadata (imageIds) {
      const missing = (imageIds && imageIds.length)
        ? imageIds.join(',')
        : ((this.ds.labelPreview && this.ds.labelPreview.unlabeled_image_ids) || []).join(',')
      this.$router.push({
        path: '/image-db',
        query: missing ? { highlight: missing } : {}
      })
    },
    onCreateDataset () {
      const ids = this.ds.image_ids_text.split(',').map((s) => s.trim()).filter(Boolean)
      if (!ids.length) {
        this.$message.warning(this.$t('annotation.messages.imageIdsRequired'))
        return
      }
      const payload = {
        dataset_name: this.ds.dataset_name,
        image_ids: ids,
        version: this.ds.version,
        split_by: this.ds.split_by || 'image'
      }
      const seedText = String(this.ds.split_seed == null ? '' : this.ds.split_seed).trim()
      if (/^\d+$/.test(seedText)) {
        payload.split_seed = Number(seedText)
      }
      if (this.ds.source_task_id) {
        payload.annotation_task_id = this.ds.source_task_id
      }
      payload.label_source = this.ds.label_source || 'segmentation'
      const labelSrc = payload.label_source
      const taskId = this.ds.source_task_id || null
      this.$api.annotation.validateImagesForTraining(ids, taskId, labelSrc)
        .then((r) => {
          const check = (r && r.data) || {}
          if (!check.ready) {
            return this.showAnnotationIncompletePrompt(check)
          }
          return true
        })
        .then((proceed) => {
          if (!proceed) return null
          return this.$api.annotation.createDataset(payload)
        })
        .then((r) => {
          if (!r) return
          const did = (r && r.data && r.data.dataset_id) || ''
          this.$message.success(this.$t('annotation.messages.datasetCreated', { id: did }))
          const warns = (r && r.data && r.data.warnings) || []
          if (warns.length) {
            this.$message.warning({ message: warns.join('; '), duration: 8000 })
          }
          this.fetchDatasets()
          this.loadTrainDatasetOptions()
          if (this.ds.source_task_id) {
            this.fetchTasks()
            this.ds.source_task_id = ''
            this.ds.label_source = 'segmentation'
            this.ds.labelPreview = null
          }
        })
        .catch((err) => {
          const detail = err && err.response && err.response.data && err.response.data.detail
          if (detail && detail.ready === false) {
            this.showAnnotationIncompletePrompt(detail)
          }
        })
    },
    fetchDatasets (page) {
      if (page) this.datasetPage = page
      const sortMap = {
        dataset_id: 'created_at'
      }
      const params = {
        page: this.datasetPage,
        page_size: this.datasetPageSize,
        sort_by: sortMap[this.datasetSort.prop] || this.datasetSort.prop || 'created_at',
        sort_order: this.datasetSort.order === 'ascending' ? 'asc' : 'desc'
      }
      const kw = (this.datasetFilter.keyword || '').trim()
      if (kw) params.keyword = kw
      if (this.datasetFilter.target_code) params.target_code = this.datasetFilter.target_code
      if (this.datasetFilter.status) params.status = this.datasetFilter.status
      this.$api.annotation.listDatasets(params)
        .then((r) => {
          const d = (r && r.data) || {}
          this.datasets = d.items || []
          this.datasetTotal = d.total || 0
        })
        .catch(() => {})
    },
    loadTrainDatasetOptions () {
      this.$api.annotation.listDatasets({
        page: 1,
        page_size: 200,
        sort_by: 'created_at',
        sort_order: 'desc'
      })
        .then((r) => {
          this.trainDatasetOptions = ((r && r.data) || {}).items || []
        })
        .catch(() => {})
    },
    onDatasetSortChange ({ prop, order }) {
      this.datasetSort.prop = prop || 'created_at'
      this.datasetSort.order = order || 'descending'
      this.fetchDatasets(1)
    },
    onDatasetSelectionChange (rows) {
      this.selectedDatasetIds = (rows || []).map((r) => r.dataset_id).filter(Boolean)
    },
    clearDatasetSelection () {
      this.selectedDatasetIds = []
      const ref = this.resolveShellRef('datasetTableRef')
      if (ref && ref.clearSelection) ref.clearSelection()
    },
    onBatchDeleteDatasets () {
      if (!this.selectedDatasetIds.length) return
      this.$confirm(
        this.$t('annotation.confirm.deleteDatasets', { count: this.selectedDatasetIds.length }),
        this.$t('annotation.confirm.deleteDatasetsTitle'),
        { type: 'warning' }
      ).then(() => {
        this.datasetDeleteLoading = true
        return this.$api.annotation.batchDeleteDatasets({
          dataset_ids: this.selectedDatasetIds
        })
      }).then((r) => {
        const d = (r && r.data) || {}
        const n = d.affected || 0
        const skipped = d.skipped || []
        if (skipped.length) {
          const reasons = skipped.map((s) => `${s.dataset_id}: ${s.reason}`).join('; ')
          this.$message.warning(this.$t('annotation.messages.datasetsDeletedPartial', {
            n,
            skipped: skipped.length,
            reasons
          }))
        } else {
          this.$message.success(this.$t('annotation.messages.datasetsDeleted', { n }))
        }
        this.clearDatasetSelection()
        this.fetchDatasets()
      }).catch((err) => {
        if (err !== 'cancel') this.fetchDatasets()
      }).finally(() => { this.datasetDeleteLoading = false })
    },
    openDatasetDetail (datasetId) {
      if (!datasetId) return
      this.datasetDetailDrawer = true
      this.$api.annotation.datasetDetail(datasetId)
        .then((r) => { this.datasetDetail = (r && r.data) || null })
        .catch(() => { this.datasetDetail = null })
    },
    formatDatasetCreator (row) {
      if (!row) return '—'
      return formatUserWithName(
        row.creator_username,
        row.creator_full_name,
        row.created_by,
        this.$i18n && this.$i18n.locale
      )
    },
    targetLabel (code) {
      if (!code) return '—'
      const hit = (this.dictTarget || []).find((o) => o.code === code)
      if (!hit) return code
      return dictLabel(hit, this.$i18n && this.$i18n.locale) || code
    },
    datasetModeLabel (mode) {
      const m = (mode || 'segmentation').toLowerCase()
      if (m === 'classification') return this.$t('annotation.dataset.modeClassification')
      return this.$t('annotation.dataset.modeSegmentation')
    },
    classDistributionPct (count) {
      const total = (this.datasetDetail && this.datasetDetail.image_count) || 0
      if (!total) return 0
      return Math.round((Number(count) / total) * 100)
    },
    datasetStatusClass (s) {
      if (s === 'published') return 'success'
      if (s === 'archived') return 'regular'
      return 'warning'
    },
    datasetStatusLabel (s) {
      const map = {
        published: this.$t('annotation.datasetStatus.published'),
        draft: this.$t('annotation.datasetStatus.draft'),
        archived: this.$t('annotation.datasetStatus.archived')
      }
      return map[s] || s || '—'
    },
    datasetOptionLabel (d) {
      if (!d) return ''
      const name = d.dataset_name || d.dataset_id
      const n = d.image_count != null ? d.image_count : '-'
      return `${name} · ${d.dataset_id} · ${n} images`
    },
  }
}
