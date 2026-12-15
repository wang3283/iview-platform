<template>
  <el-dialog v-model="vm.xalImportDialog" :title="vm.importDialogTitle" width="520px">
    <div class="em-muted" style="margin-bottom: 12px">
      <template v-if="vm.importMode === 'coco'">
        {{ $t('annotation.importDialog.cocoHint') }}
      </template>
      <template v-else>
        {{ $t('annotation.importDialog.labelmeHint') }}
      </template>
    </div>
    <el-upload drag :auto-upload="false" :show-file-list="false"
               :accept="vm.importMode === 'coco' ? '.json,.zip,application/json,application/zip' : '.zip,.json,application/json,application/zip'"
               :on-change="vm.onImportFileChange">
      <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
      <div class="el-upload__text">{{ $t('annotation.importDialog.uploadText') }}</div>
    </el-upload>
    <template #footer>
      <el-button @click="vm.xalImportDialog = false">{{ $t('annotation.importDialog.close') }}</el-button>
    </template>
  </el-dialog>

  <!-- New training: architecture picker -->
  <TrainFrameworkPicker
    :visible="vm.trainFrameworkPicker"
    @update:visible="vm.trainFrameworkPicker = $event"
    @pick="vm.onTrainFrameworkPick"
  />

  <!-- New training: YOLO26 -->
  <Yolo26TrainDialog
    :visible="vm.trainDialog && vm.trainFramework === 'yolo26'"
    :datasets="vm.trainDatasetOptions.length ? vm.trainDatasetOptions : vm.datasets"
    :loading="vm.trainLoading"
    :initial-dataset-id="vm.trainForm.dataset_id"
    @update:visible="vm.onTrainDialogVisible"
    @submit="vm.onTrainSubmit"
  />

  <!-- New training: nnUNet v2 -->
  <NnunetV2TrainDialog
    :visible="vm.trainDialog && vm.trainFramework === 'nnunetv2'"
    :datasets="vm.trainDatasetOptions.length ? vm.trainDatasetOptions : vm.datasets"
    :loading="vm.trainLoading"
    :initial-dataset-id="vm.trainForm.dataset_id"
    @update:visible="vm.onTrainDialogVisible"
    @submit="vm.onTrainSubmit"
  />

  <!-- Dataset details drawer -->
  <el-drawer v-model="vm.datasetDetailDrawer" :title="vm.datasetDrawerTitle" size="42%">
    <div v-if="vm.datasetDetail" class="drawer-content">
      <el-descriptions :column="1" border size="small">
        <el-descriptions-item :label="$t('annotation.dataset.colId')">
          <code>{{ vm.datasetDetail.dataset_id }}</code>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colName')">
          {{ vm.datasetDetail.dataset_name }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colTarget')">
          {{ vm.targetLabel(vm.datasetDetail.target_code) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colMode')">
          {{ vm.datasetModeLabel(vm.datasetDetail.annotation_mode) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colLabelSource')">
          {{ vm.labelSourceLabel(vm.datasetDetail.label_source) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colVersion')">
          {{ vm.datasetDetail.version }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colStatus')">
          <span :class="'sig-badge ' + vm.datasetStatusClass(vm.datasetDetail.status) + '-sig'">
            {{ vm.datasetStatusLabel(vm.datasetDetail.status) }}
          </span>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colCreator')">
          {{ vm.formatDatasetCreator(vm.datasetDetail) }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colCreated')">
          <code>{{ vm.formatDatetime(vm.datasetDetail.created_at) }}</code>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colImages')">
          {{ vm.datasetDetail.image_count || 0 }}
          ({{ $t('annotation.dataset.splitShort', {
            train: vm.datasetDetail.train_count || 0,
            val: vm.datasetDetail.val_count || 0,
            test: vm.datasetDetail.test_count || 0
          }) }})
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.dataset.colRefs')">
          {{ $t('annotation.dataset.refCounts', {
            train: vm.datasetDetail.training_count || 0,
            model: vm.datasetDetail.model_count || 0
          }) }}
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.datasetDetail.description" :label="$t('annotation.dataset.colDesc')">
          {{ vm.datasetDetail.description }}
        </el-descriptions-item>
      </el-descriptions>
      <div
        v-if="vm.datasetDetail.class_distribution && Object.keys(vm.datasetDetail.class_distribution).length"
        class="cls-distribution-block"
      >
        <div class="em-section-title">{{ $t('annotation.dataset.classDistribution') }}</div>
        <div class="cls-distribution-bars">
          <div
            v-for="(cnt, cls) in vm.datasetDetail.class_distribution"
            :key="cls"
            class="cls-distribution-row"
          >
            <span class="cls-distribution-label">{{ vm.targetLabel(cls) }}</span>
            <el-progress
              :percentage="vm.classDistributionPct(cnt)"
              :stroke-width="12"
              :show-text="false"
              style="flex: 1"
            />
            <span class="cls-distribution-count">{{ cnt }}</span>
          </div>
        </div>
      </div>
      <div class="drawer-actions-row" style="margin-top: 16px">
        <el-button type="primary" @click="vm.useDatasetForTrain(vm.datasetDetail)">
          {{ $t('annotation.dataset.useForTrain') }}
        </el-button>
      </div>
    </div>
  </el-drawer>

  <!-- Training details drawer -->
  <el-drawer v-model="vm.trainStatusDrawer" :title="vm.trainDrawerTitle" size="52%">
    <TrainingResultViewer
      v-if="vm.trainStatus"
      :status="vm.trainStatus"
      :publish-loading="vm.publishLoading"
      :cancel-loading="vm.trainCancelLoading === vm.trainStatus.training_id"
      :can-publish="vm.isOperator"
      @publish="vm.onPublishFromTraining"
      @evaluate="vm.onEvaluateFromTraining"
      @cancel="vm.onCancelTraining(vm.trainStatus.training_id)"
    />
  </el-drawer>

  <!-- Model evaluation / publish drawer -->
  <el-drawer v-model="vm.modelDrawer" :title="vm.modelDrawerTitle"
             size="42%">
    <div v-if="vm.modelInfo" class="drawer-content">
      <el-descriptions :column="1" border>
        <el-descriptions-item :label="$t('annotation.modelDrawer.modelName')">{{ vm.modelInfo.model_name }}</el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.modelDrawer.version')">{{ vm.modelInfo.version }}</el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.modelDrawer.publishStatus')">
          <span v-if="vm.modelInfo.published" class="sig-badge success-sig">{{ $t('annotation.modelDrawer.published') }}</span>
          <span v-else class="sig-badge regular-sig">{{ $t('annotation.modelDrawer.draft') }}</span>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('annotation.modelDrawer.evalSource')">
          <span :class="'sig-badge ' + vm.evalSourceClass">{{ vm.evalSourceLabel }}</span>
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.eval_set" :label="$t('annotation.modelDrawer.evalSet')">
          <span class="em-mono-input">{{ vm.modelInfo.eval_set }}</span>
          <span v-if="vm.modelInfo.evaluated_at" class="em-muted"> · {{ vm.modelInfo.evaluated_at }}</span>
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.sample_count != null" :label="$t('annotation.modelDrawer.valSamples')">
          {{ $t('annotation.modelDrawer.evaluatedOf', { evaluated: vm.modelInfo.evaluated_count || 0, total: vm.modelInfo.sample_count }) }}
          <span v-if="vm.modelInfo.object_count != null" class="em-muted">
            · {{ $t('annotation.modelDrawer.objectsPreds', { gt: vm.modelInfo.object_count, pred: vm.modelInfo.pred_count || 0 }) }}
          </span>
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.iou_threshold != null" :label="$t('annotation.modelDrawer.thresholds')">
          IoU ≥ {{ vm.modelInfo.iou_threshold }} · conf ≥ {{ vm.modelInfo.conf_threshold }}
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.metrics" :label="$t('annotation.modelDrawer.metrics')">
          <pre class="metrics-pre">{{ JSON.stringify(vm.modelInfo.metrics || {}, null, 2) }}</pre>
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.per_class && vm.modelInfo.per_class.length" :label="$t('annotation.modelDrawer.perClass')">
          <el-table :data="vm.modelInfo.per_class" size="small" border>
            <el-table-column prop="class_name" :label="$t('annotation.modelDrawer.colClass')" min-width="90" />
            <el-table-column prop="gt" label="GT" width="56" />
            <el-table-column prop="pred" label="Pred" width="60" />
            <el-table-column prop="precision" label="P" width="62" />
            <el-table-column prop="recall" label="R" width="62" />
            <el-table-column prop="f1" label="F1" width="62" />
            <el-table-column prop="pixel_dice" label="Dice" width="62" />
            <el-table-column prop="pixel_iou" label="IoU" width="62" />
            <el-table-column prop="ap50" label="AP50" width="62" />
            <el-table-column prop="ap50_95" label="AP50:95" width="72" />
          </el-table>
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.failed && vm.modelInfo.failed.length" :label="$t('annotation.modelDrawer.failedImages')">
          <span class="em-muted">{{ vm.modelInfo.failed.map((f) => f.image_id).join(', ') }}</span>
        </el-descriptions-item>
        <el-descriptions-item v-if="!vm.modelInfo.published" :label="$t('annotation.yolo26.description')">
          <el-input
            v-model="vm.modelPublishDescription"
            type="textarea"
            :rows="3"
            :placeholder="$t('annotation.yolo26.descriptionPlaceholder')"
          />
        </el-descriptions-item>
        <el-descriptions-item v-if="vm.modelInfo.message" :label="$t('annotation.modelDrawer.evalNote')">
          <span class="em-muted">{{ vm.modelInfo.message }}</span>
        </el-descriptions-item>
      </el-descriptions>
      <div class="drawer-actions-row">
        <el-button :loading="vm.evalLoading" class="flex-btn" @click="vm.onRunEvaluate">
          <el-icon><Aim /></el-icon> {{ $t('annotation.modelDrawer.reEvaluate') }}
        </el-button>
        <el-button type="primary" :loading="vm.publishLoading" class="flex-btn"
                   v-if="vm.isOperator && !vm.modelInfo.published" @click="vm.onPublish(true)">
          {{ $t('annotation.modelDrawer.publishModel') }}
        </el-button>
        <el-button type="warning" :loading="vm.publishLoading" class="warning-glow-btn flex-btn"
                   v-if="vm.isOperator && vm.modelInfo.published" @click="vm.onPublish(false)">
          {{ $t('annotation.modelDrawer.cancelEval') }}
        </el-button>
      </div>
    </div>
  </el-drawer>

  <!-- Multi-annotator conflict merge drawer -->
  <el-drawer v-model="vm.conflictDrawer" :title="vm.conflictDrawerTitle"
             size="48%">
    <div v-if="vm.conflictLoading" class="em-muted">{{ $t('annotation.conflictDrawer.loading') }}</div>
    <div v-else class="drawer-content">
      <div class="em-muted" style="margin-bottom: 12px">
        {{ $t('annotation.conflictDrawer.summary', { total: vm.conflictTotal, iou: vm.conflictIouThreshold }) }}
      </div>
      <div v-if="vm.conflictItems.length" style="margin-bottom: 12px">
        <el-select v-model="vm.conflictMergeStrategy" size="small" style="width: 180px; margin-right: 8px">
          <el-option :label="$t('annotation.conflictDrawer.strategyLatest')" value="keep_latest" />
          <el-option :label="$t('annotation.conflictDrawer.strategyFirst')" value="keep_first" />
          <el-option :label="$t('annotation.conflictDrawer.strategyHigherConf')" value="keep_higher_conf" />
        </el-select>
        <el-button size="small" type="primary"
                   :loading="vm.conflictMergeLoading" @click="vm.onMergeAllConflicts">
          {{ $t('annotation.conflictDrawer.mergeAll') }}
        </el-button>
        <el-button size="small" @click="vm.refreshConflicts">
          {{ $t('annotation.conflictDrawer.refresh') }}
        </el-button>
      </div>
      <el-table v-if="vm.conflictItems.length" :data="vm.conflictItems" stripe size="small">
        <el-table-column prop="image_id" :label="$t('annotation.conflictDrawer.colImageId')" width="160">
          <template #default="s"><code>{{ s.row.image_id }}</code></template>
        </el-table-column>
        <el-table-column prop="class_name" :label="$t('annotation.conflictDrawer.colClass')" width="100" />
        <el-table-column prop="iou" label="IoU" width="70" />
        <el-table-column :label="$t('annotation.conflictDrawer.colAnnotators')">
          <template #default="s">
            <span v-for="(o, idx) in s.row.objects" :key="o.object_id">
              <span :title="o.annotator">{{ o.annotator_display || o.annotator }}</span>
              <span v-if="idx < s.row.objects.length - 1"> vs </span>
            </span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('annotation.conflictDrawer.colActions')" width="200">
          <template #default="s">
            <el-button v-for="o in s.row.objects" :key="o.object_id"
                       size="small" text
                       @click="vm.onMergeConflictPick(s.row, o.object_id)">
              {{ $t('annotation.conflictDrawer.keepAnnotator', { name: o.annotator_display || o.annotator }) }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-else class="em-muted">{{ $t('annotation.conflictDrawer.empty') }}</div>
    </div>
  </el-drawer>

  <!-- The image picker dialog must sit outside the tab, otherwise its ref is unavailable on the "Datasets" page -->
  <ImagePickForTaskDialog ref="imagePickDialog" />
</template>

<script>
/**
 * Extra dialogs and drawers for the annotation page
 */
import TrainFrameworkPicker from '../../../components/training/TrainFrameworkPicker.vue'
import Yolo26TrainDialog from '../../../components/training/Yolo26TrainDialog.vue'
import NnunetV2TrainDialog from '../../../components/training/NnunetV2TrainDialog.vue'
import TrainingResultViewer from '../../../components/training/TrainingResultViewer.vue'
import ImagePickForTaskDialog from '../../../components/annotation/ImagePickForTaskDialog.vue'

export default {
  name: 'AnnotationExtras',
  components: {
    TrainFrameworkPicker,
    Yolo26TrainDialog,
    NnunetV2TrainDialog,
    TrainingResultViewer,
    ImagePickForTaskDialog
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
