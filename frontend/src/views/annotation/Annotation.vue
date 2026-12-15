<template>
  <div class="annotation-container">
    <div class="em-page-title">
      {{ $t('annotation.title') }}
    </div>

    <el-tabs v-model="pageTab" class="em-page-tabs">
      <el-tab-pane :label="$t('annotation.tabs.tasks')" name="tasks">
        <AnnotationTabTasks ref="annotationTabTasks" :vm="annotationListVm" />
      </el-tab-pane>
      <el-tab-pane :label="$t('annotation.tabs.dataset')" name="dataset">
        <AnnotationTabDataset ref="annotationTabDataset" :vm="annotationListVm" />
      </el-tab-pane>
      <el-tab-pane :label="$t('annotation.tabs.training')" name="training">
        <AnnotationTabTraining ref="annotationTabTraining" :vm="annotationListVm" />
      </el-tab-pane>
    </el-tabs>
    <AnnotationExtras ref="annotationExtras" :vm="annotationListVm" />
  </div>
</template>

<script>
/**
 */
import { getCurrentUser } from '../../utils/auth.js'

import annotationListMethodsMixin from './mixins/annotationListMethodsMixin.js'
import annotationListRefsMixin from './mixins/annotationListRefsMixin.js'
import AnnotationTabTasks from './components/AnnotationTabTasks.vue'
import AnnotationTabDataset from './components/AnnotationTabDataset.vue'
import AnnotationTabTraining from './components/AnnotationTabTraining.vue'
import AnnotationExtras from './components/AnnotationExtras.vue'
import './Annotation.css'
import annotationListComputedMixin from './mixins/annotationListComputedMixin.js'

export default {
  name: 'Annotation',
  components: {
    AnnotationTabTasks,
    AnnotationTabDataset,
    AnnotationTabTraining,
    AnnotationExtras
  },
  mixins: [annotationListComputedMixin, annotationListRefsMixin, annotationListMethodsMixin],
  computed: {
    annotationListVm () {
      return this
    }
  },
  data () {
    return {
      pageTab: 'tasks',
      hintsCollapseActive: [],
      listAllTasks: false,
      selectedTaskIds: [],
      taskDeleteLoading: false,
      createLoading: false,
      form: {
        task_name: 'Annotation task',
        target_codes_arr: [],
        annotation_type: 'polygon',
        image_ids_text: '',
        run_prelabel_after_create: false,
        prelabel_model_id: null
      },
      ds: {
        dataset_name: 'Dataset v1',
        target_code: null,
        image_ids_text: '',
        version: 'v1.0',
        source_task_id: '',
        label_source: 'segmentation',
        labelPreview: null,
        split_by: 'image',
        split_seed: ''
      },
      labelSourceOptions: [],
      dictTarget: [],
      models: [],
      tasks: [],
      taskListScope: 'active',
      taskPage: 1,
      taskPageSize: 20,
      taskTotal: 0,
      taskFilter: {
        keyword: '',
        status: ''
      },
      taskSort: {
        prop: 'created_at',
        order: 'descending'
      },
      datasets: [],
      trainDatasetOptions: [],
      datasetPage: 1,
      datasetPageSize: 20,
      datasetTotal: 0,
      datasetFilter: {
        keyword: '',
        target_code: '',
        status: ''
      },
      datasetSort: {
        prop: 'created_at',
        order: 'descending'
      },
      selectedDatasetIds: [],
      datasetDeleteLoading: false,
      datasetCreateCollapse: [],
      datasetDetailDrawer: false,
      datasetDetail: null,
      // Training
      trainings: [],
      trainPage: 1,
      trainPageSize: 20,
      trainTotal: 0,
      trainFilter: {
        keyword: '',
        status: '',
        model_type: ''
      },
      trainSort: {
        prop: 'created_at',
        order: 'descending'
      },
      selectedTrainingIds: [],
      trainingSelectionRestoring: false,
      trainDeleteLoading: false,
      trainPollTimer: null,
      trainDetailPollTimer: null,
      trainDialog: false,
      trainFrameworkPicker: false,
      trainFramework: 'yolo26',
      trainLoading: false,
      trainCancelLoading: '',
      trainForm: {
        dataset_id: '',
        model_name: '',
        model_type: 'yolo_seg',
        base_model: '',
        target_code: null,
        epochs: 10,
        batch_size: 8,
        lr: 0.001
      },
      trainStatusDrawer: false,
      trainStatus: null,
      // Model evaluation / publish
      modelDrawer: false,
      modelInfo: null,
      modelPublishDescription: '',
      evalLoading: false,
      publishLoading: false,
      isOperator: false,
      xalImportDialog: false,
      xalImportTaskId: '',
      xalImportLoading: false,
      xalServerInfo: null,
      // Import mode: 'xal' = LabelMe JSON, 'coco' = COCO JSON
      importMode: 'xal',
      taskProgressMap: {},
      conflictDrawer: false,
      conflictTaskId: '',
      conflictItems: [],
      conflictTotal: 0,
      conflictIouThreshold: 0.5,
      conflictLoading: false,
      conflictMergeStrategy: 'keep_latest',
      conflictMergeLoading: false
    }
  },
  watch: {
    trainStatusDrawer (open) {
      if (open) {
        this.startTrainDetailPoll()
      } else {
        this.stopTrainDetailPoll()
      }
    }
  },
  mounted () {
    const u = getCurrentUser()
    this.isOperator = !!(u && (u.role === 'admin' || u.role === 'engineer' || u.role === 'tech'))
    this.form.task_name = this.$t('annotation.defaults.taskName')
    this.ds.dataset_name = this.$t('annotation.defaults.datasetName')
    this.$api.system.listTargetType().then((r) => { this.dictTarget = r.data || [] })
    this.loadDatasetLabelSources()
    this.$api.analysis.listModels({ published: true }).then((r) => { this.models = (r && r.data) || [] })
    this.$api.annotation.xalStatus()
      .then((r) => {
        const d = (r && r.data) || {}
        this.xalServerInfo = d.xal_server || null
      })
      .catch(() => { this.xalServerInfo = null })
    this.fetchTasks()
    this.fetchDatasets()
    this.loadTrainDatasetOptions()
    this.fetchTrainings()
    this.refreshAllTaskProgress()
    this.trainPollTimer = setInterval(() => {
      if (this.pageTab !== 'training') return
      if (this.selectedTrainingIds.length) return
      const active = (this.trainings || []).some((t) =>
        ['pending', 'running'].includes(t.status))
      if (active) {
        this.fetchTrainings()
      }
    }, 4000)
    const routeTaskId = this.$route.query.task_id
    const routeImageId = this.$route.query.image_id
    const routeTab = this.$route.query.tab
    const routeImageIds = this.$route.query.image_ids
    if (routeImageId && !routeTaskId) {
      this.form.image_ids_text = String(routeImageId)
      this.pageTab = 'tasks'
    } else if (routeImageIds && routeTab !== 'dataset' && !routeTaskId) {
      const ids = String(routeImageIds).split(',').map((s) => s.trim()).filter(Boolean)
      if (ids.length) {
        this.applyPickedImageIds(ids)
        this.pageTab = 'tasks'
      }
    }
    if (routeTaskId) {
      const tab = this.$route.query.tab
      if (tab === 'dataset') {
        this.applyDatasetPrefillFromTask(routeTaskId)
      } else {
        this.pageTab = 'tasks'
      }
    }
    if (routeTab === 'dataset' && routeImageIds && !routeTaskId) {
      this.applyDatasetPrefillFromImageIds(routeImageIds)
    } else if (routeTab === 'dataset') {
      this.pageTab = 'dataset'
    } else if (routeTab === 'training') {
      this.pageTab = 'training'
    }
  },
  beforeUnmount () {
    if (this.trainPollTimer) clearInterval(this.trainPollTimer)
    this.stopTrainDetailPoll()
  }
}</script>

