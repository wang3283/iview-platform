/**
 * List-page computed properties, split out of Annotation.vue.
 * Computed names unchanged.
 */
import { dictLabelWithCode } from '../../../utils/dictLabel.js'

export default {
  computed: {
    annoTypeOptions () {
      return ['polygon', 'classification'].map((value) => ({
        value,
        label: this.$t(`annotation.annoTypes.${value}`)
      }))
    },
    dictTargetOptions () {
      const locale = this.$i18n && this.$i18n.locale
      return (this.dictTarget || []).map((o) => ({
        code: o.code,
        // Chinese: Granum (granum); English: Granum only
        label: dictLabelWithCode(o, locale, { withCode: true }) || o.code
      }))
    },
    datasetLabelSourceOptions () {
      return (this.labelSourceOptions || []).filter((opt) => {
        if (opt.value === 'classification_task') {
          return !!this.ds.source_task_id
        }
        return true
      })
    },
    trainStatusOptions () {
      return ['pending_approval', 'pending', 'running', 'completed', 'failed', 'cancelled', 'rejected']
    },
    evalSourceLabel () {
      const s = (this.modelInfo && this.modelInfo.source) || ''
      if (s === 'test_eval') return this.$t('annotation.modelDrawer.testEval')
      if (s === 'none') return this.$t('annotation.modelDrawer.notEvaluated')
      return s ? s.toUpperCase() : '-'
    },
    xalModelsLine () {
      return this.$t('annotation.hints.xalModels', {
        models: this.xalServerModelText,
        url: (this.xalServerInfo && this.xalServerInfo.url_hint) || '—'
      })
    },
    trainDrawerTitle () {
      const id = (this.trainStatus && this.trainStatus.training_id) || ''
      return this.$t('annotation.trainDrawer.title', { id })
    },
    datasetDrawerTitle () {
      const id = (this.datasetDetail && this.datasetDetail.dataset_id) || ''
      return this.$t('annotation.dataset.drawerTitle', { id })
    },
    datasetStatusOptions () {
      return ['published', 'draft', 'archived']
    },
    modelDrawerTitle () {
      const id = (this.modelInfo && this.modelInfo.model_id) || ''
      return this.$t('annotation.modelDrawer.title', { id })
    },
    conflictDrawerTitle () {
      return this.$t('annotation.conflictDrawer.title', { id: this.conflictTaskId || '' })
    },
    evalSourceClass () {
      const s = (this.modelInfo && this.modelInfo.source) || ''
      if (s === 'test_eval') return 'success-sig'
      if (s === 'none') return 'warning-sig'
      return 'regular-sig'
    },
    importDialogTitle () {
      return this.importMode === 'coco'
        ? this.$t('annotation.importTitles.coco')
        : this.$t('annotation.importTitles.labelme')
    },
    xalServerReady () {
      const s = this.xalServerInfo
      if (!s || !s.enabled || !s.reachable) return false
      const n = s.models_loaded || (s.model_ids && s.model_ids.length) || 0
      return n > 0
    },
    xalServerModelText () {
      const s = this.xalServerInfo
      if (s && s.model_ids && s.model_ids.length) return s.model_ids.join(', ')
      return (s && s.default_model) || 'plant_organelle_seg'
    },
    fromImageJump () {
      const imageId = this.$route.query.image_id
      const imageIds = this.$route.query.image_ids
      const taskId = this.$route.query.task_id
      if (taskId) return false
      return Boolean(imageId || imageIds)
    },
    jumpHintText () {
      const idsParam = this.$route.query.image_ids
      if (idsParam) {
        const n = String(idsParam).split(',').map((s) => s.trim()).filter(Boolean).length
        if (n > 1) {
          return this.$t('annotation.jump.hintDetailMulti', { count: n })
        }
      }
      const id = this.$route.query.image_id || ''
      return this.$t('annotation.jump.hintDetail', { id })
    },
    selectedImageCount () {
      return this.form.image_ids_text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
        .length
    },
    selectedDatasetImageCount () {
      return this.ds.image_ids_text
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
        .length
    },
    filteredDatasetsForTrain () {
      return this.trainDatasetOptions.length
        ? this.trainDatasetOptions
        : this.datasets
    },
    taskListTitle () {
      return this.taskListScope === 'history'
        ? this.$t('annotation.taskList.historyTitle')
        : this.$t('annotation.taskList.title')
    },
    taskStatusFilterOptions () {
      if (this.taskListScope === 'history') {
        return ['done', 'in_training_set']
      }
      return ['unassigned', 'pending_label', 'labeling', 'pending_review', 'need_revision', 'in_progress']
    },
  }
}
