<template>
  <el-dialog
    v-model="visibleInner"
    :title="$t('review.trainingJob.dialogTitle')"
    width="640px"
    destroy-on-close
    @closed="onClosed"
  >
    <div v-if="job" v-loading="loading" class="approval-body">
      <el-descriptions :column="2" border size="small">
        <el-descriptions-item :label="$t('review.trainingJob.colId')">
          <code>{{ job.training_id }}</code>
        </el-descriptions-item>
        <el-descriptions-item :label="$t('review.trainingJob.colModel')">
          {{ job.model_name }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('review.trainingJob.colDataset')">
          {{ job.dataset_name || job.dataset_id }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('review.trainingJob.colCreator')">
          {{ job.creator_full_name || job.creator_username || job.created_by || '-' }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('review.trainingJob.colTask')">
          {{ job.model_type }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('review.trainingJob.colGpu')">
          {{ form.device || job.gpu_id || '-' }}
        </el-descriptions-item>
      </el-descriptions>

      <div class="em-section-title section-gap">{{ $t('review.trainingJob.paramsTitle') }}</div>
      <el-form v-if="isNnunet" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '150px' : '120px'" size="small">
        <el-form-item :label="$t('annotation.nnunetv2.configuration')">
          <el-input v-model="form.configuration" readonly class="em-mono-input" />
        </el-form-item>
        <el-form-item :label="$t('annotation.nnunetv2.fold')">
          <el-select v-model="form.fold" style="width: 100%">
            <el-option
              v-for="f in foldOptions"
              :key="String(f.value)"
              :label="foldLabel(f)"
              :value="f.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('annotation.nnunetv2.numEpochs')">
          <el-input-number v-model="form.num_epochs" :min="1" :max="2000" />
          <span class="em-muted inline-hint">{{ $t('annotation.nnunetv2.numEpochsAuto') }}</span>
        </el-form-item>
        <el-form-item :label="$t('annotation.yolo26.device')">
          <el-select v-model="form.device" style="width: 100%">
            <el-option
              v-for="d in deviceOptions"
              :key="d.value"
              :label="deviceLabel(d)"
              :value="d.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('review.trainingJob.approveNote')">
          <el-input v-model="form.note" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <el-form v-else :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '150px' : '120px'" size="small">
        <el-form-item :label="$t('annotation.trainForm.epochs')">
          <el-input-number v-model="form.epochs" :min="1" :max="500" />
        </el-form-item>
        <el-form-item :label="$t('annotation.trainForm.batchSize')">
          <el-input-number v-model="form.batch_size" :min="1" :max="64" />
        </el-form-item>
        <el-form-item :label="$t('annotation.yolo26.imgsz')">
          <el-input-number v-model="form.imgsz" :min="320" :max="2048" :step="32" />
        </el-form-item>
        <el-form-item :label="$t('annotation.trainForm.lr')">
          <el-input-number v-model="form.lr" :min="0.00001" :max="1" :step="0.001" :precision="4" />
        </el-form-item>
        <el-form-item :label="$t('annotation.yolo26.patience')">
          <el-input-number v-model="form.patience" :min="1" :max="200" />
        </el-form-item>
        <el-form-item :label="$t('annotation.yolo26.device')">
          <el-select v-model="form.device" style="width: 100%">
            <el-option
              v-for="d in deviceOptions"
              :key="d.value"
              :label="deviceLabel(d)"
              :value="d.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('review.trainingJob.approveNote')">
          <el-input v-model="form.note" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>

      <el-collapse v-if="job.parameter_config && job.parameter_config.description">
        <el-collapse-item :title="$t('annotation.yolo26.description')" name="desc">
          <p class="em-muted desc-text">{{ job.parameter_config.description }}</p>
        </el-collapse-item>
      </el-collapse>
    </div>

    <template #footer>
      <el-button @click="visibleInner = false">{{ $t('common.actions.cancel') }}</el-button>
      <el-button type="danger" plain :loading="rejectLoading" @click="onReject">
        {{ $t('review.reject') }}
      </el-button>
      <el-button type="primary" :loading="approveLoading" @click="onApprove">
        {{ $t('review.trainingJob.approveAndRun') }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script>
export default {
  name: 'TrainingApprovalDialog',
  props: {
    visible: { type: Boolean, default: false },
    job: { type: Object, default: null },
    catalog: { type: Object, default: null }
  },
  emits: ['update:visible', 'done'],
  data () {
    return {
      loading: false,
      approveLoading: false,
      rejectLoading: false,
      form: {
        epochs: 200,
        batch_size: 8,
        imgsz: 1280,
        lr: 0.01,
        patience: 50,
        configuration: '2d',
        fold: 0,
        num_epochs: null,
        device: '0',
        note: ''
      }
    }
  },
  computed: {
    visibleInner: {
      get () { return this.visible },
      set (v) { this.$emit('update:visible', v) }
    },
    deviceOptions () {
      const list = (this.activeCatalog && this.activeCatalog.devices) || []
      if (list.length) return list
      return [
        { value: 'cpu', label_zh: 'CPU', label_en: 'CPU' },
        { value: '0', label_zh: 'GPU 0', label_en: 'GPU 0' }
      ]
    },
    isNnunet () {
      const mt = (this.job && this.job.model_type) || ''
      return mt.startsWith('nnunetv2')
    },
    activeCatalog () {
      if (!this.catalog) return null
      if (this.catalog.yolo26 || this.catalog.nnunetv2) {
        return this.isNnunet ? this.catalog.nnunetv2 : this.catalog.yolo26
      }
      return this.catalog
    },
    foldOptions () {
      return (this.activeCatalog && this.activeCatalog.folds) || [
        { value: 0, label_zh: 'Fold 0', label_en: 'Fold 0' }
      ]
    },
    localeKey () {
      return (this.$i18n && this.$i18n.locale === 'en-US') ? 'en' : 'zh'
    }
  },
  watch: {
    visible (val) {
      if (val && this.job) {
        this.fillFormFromJob()
      }
    },
    job () {
      if (this.visible && this.job) {
        this.fillFormFromJob()
      }
    }
  },
  methods: {
    deviceLabel (d) {
      if (!d) return ''
      const key = this.localeKey === 'en' ? 'label_en' : 'label_zh'
      return d[key] || d.label || d.value
    },
    fillFormFromJob () {
      const p = (this.job && this.job.parameter_config) || {}
      if (this.isNnunet) {
        this.form = {
          configuration: p.configuration || '2d',
          fold: p.fold != null ? p.fold : 0,
          num_epochs: p.num_epochs != null ? p.num_epochs : null,
          device: p.device || this.job.gpu_id || 'cuda',
          note: '',
          epochs: 200,
          batch_size: 8,
          imgsz: 1280,
          lr: 0.01,
          patience: 50
        }
        return
      }
      this.form = {
        epochs: p.epochs != null ? p.epochs : 200,
        batch_size: p.batch_size != null ? p.batch_size : 8,
        imgsz: p.imgsz != null ? p.imgsz : 1280,
        lr: p.lr != null ? p.lr : 0.01,
        patience: p.patience != null ? p.patience : 50,
        device: p.device || this.job.gpu_id || '0',
        note: '',
        configuration: '2d',
        fold: 0,
        num_epochs: null
      }
    },
    foldLabel (f) {
      const key = this.localeKey === 'en' ? 'label_en' : 'label_zh'
      return f[key] || f.value
    },
    buildPayload () {
      if (this.isNnunet) {
        const cfg = {
          configuration: this.form.configuration,
          fold: this.form.fold,
          device: this.form.device
        }
        if (this.form.num_epochs != null && this.form.num_epochs > 0) {
          cfg.num_epochs = this.form.num_epochs
        }
        return {
          parameter_config: cfg,
          gpu_id: this.form.device,
          note: (this.form.note || '').trim() || undefined
        }
      }
      return {
        parameter_config: {
          epochs: this.form.epochs,
          batch_size: this.form.batch_size,
          imgsz: this.form.imgsz,
          lr: this.form.lr,
          patience: this.form.patience,
          device: this.form.device
        },
        gpu_id: this.form.device,
        note: (this.form.note || '').trim() || undefined
      }
    },
    onApprove () {
      if (!this.job || !this.job.training_id) return
      this.approveLoading = true
      this.$api.annotation.approveTrainingJob(this.job.training_id, this.buildPayload())
        .then(() => {
          this.$message.success(this.$t('review.trainingJob.approveDone'))
          this.visibleInner = false
          this.$emit('done')
        })
        .finally(() => { this.approveLoading = false })
    },
    onReject () {
      if (!this.job || !this.job.training_id) return
      this.$prompt(
        this.$t('review.trainingJob.rejectPrompt'),
        this.$t('review.reject'),
        {
          confirmButtonText: this.$t('review.reject'),
          cancelButtonText: this.$t('common.actions.cancel'),
          inputPattern: /.{2,}/,
          inputErrorMessage: this.$t('review.trainingJob.rejectReasonRequired')
        }
      ).then(({ value }) => {
        this.rejectLoading = true
        return this.$api.annotation.rejectTrainingJob(this.job.training_id, value)
      }).then(() => {
        this.$message.success(this.$t('review.trainingJob.rejectDone'))
        this.visibleInner = false
        this.$emit('done')
      }).catch((err) => {
        if (err !== 'cancel') {
          /* Error is shown by the interceptor */
        }
      }).finally(() => { this.rejectLoading = false })
    },
    onClosed () {
      this.approveLoading = false
      this.rejectLoading = false
    }
  }
}
</script>

<style scoped>
.approval-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.section-gap {
  margin-top: 8px;
}

.desc-text {
  margin: 0;
  font-size: var(--em-font-sm);
  line-height: 1.5;
}

.inline-hint {
  margin-left: 8px;
  font-size: var(--em-font-xs);
}
</style>
