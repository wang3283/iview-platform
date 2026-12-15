<template>
  <el-dialog
    :model-value="visible"
    :title="$t('annotation.yolo26.trainTitle')"
    width="680px"
    destroy-on-close
    @update:model-value="$emit('update:visible', $event)"
  >
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="yolo26-tip"
      :title="$t('annotation.yolo26.trainTipTitle')"
      :description="$t('annotation.yolo26.trainTipDesc')"
    />

    <el-form :model="form" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '150px' : '120px'" class="yolo26-form">
      <el-form-item :label="$t('annotation.trainDialog.datasetId')" required>
        <el-select
          v-model="form.dataset_id"
          filterable
          clearable
          style="width: 100%"
          class="em-mono-input"
        >
          <el-option
            v-for="d in datasets"
            :key="d.dataset_id"
            :label="datasetLabel(d)"
            :value="d.dataset_id"
          />
        </el-select>
      </el-form-item>

      <el-form-item :label="$t('annotation.trainDialog.modelName')" required>
        <el-input
          v-model="form.model_name"
          :placeholder="$t('annotation.trainDialog.modelNamePlaceholder')"
          class="em-mono-input"
        />
      </el-form-item>

      <el-form-item :label="$t('annotation.yolo26.taskType')" required>
        <el-select v-model="form.task_code" style="width: 100%" @change="onTaskChange">
          <el-option
            v-for="t in enabledTasks"
            :key="t.code"
            :label="taskLabel(t)"
            :value="t.code"
          />
        </el-select>
        <p v-if="currentTask" class="field-hint em-muted">{{ taskDesc(currentTask) }}</p>
      </el-form-item>

      <el-form-item :label="$t('annotation.yolo26.modelSize')" required>
        <el-select v-model="form.size" style="width: 100%" @change="onSizeChange">
          <el-option
            v-for="s in currentSizes"
            :key="s.size"
            :label="sizeOptionLabel(s)"
            :value="s.size"
          />
        </el-select>
        <p v-if="currentSizeMeta" class="field-hint em-muted">{{ sizeHint(currentSizeMeta) }}</p>
      </el-form-item>

      <el-form-item :label="$t('annotation.yolo26.baseWeight')">
        <div class="weight-block">
          <div class="weight-row">
            <el-input v-model="form.base_weights" readonly class="em-mono-input weight-input" />
            <el-tag
              :type="weightStatus === 'ready' ? 'success' : 'warning'"
              size="small"
              class="weight-tag"
            >
              {{ weightStatusLabel }}
            </el-tag>
            <el-button
              v-if="weightStatus !== 'ready'"
              type="primary"
              plain
              :loading="weightLoading"
              :disabled="weightLoading"
              @click="ensureWeight"
            >
              {{ $t('annotation.yolo26.downloadWeight') }}
            </el-button>
          </div>
          <el-progress
            v-if="weightLoading"
            :percentage="weightProgress"
            :stroke-width="8"
            striped
            striped-flow
            class="weight-progress"
          />
          <p v-if="weightLoading" class="field-hint em-muted">
            {{ $t('annotation.yolo26.weightDownloading') }}
          </p>
        </div>
      </el-form-item>

      <p class="auto-class-hint em-muted">{{ $t('annotation.yolo26.weightAutoHint') }}</p>

      <el-form-item :label="$t('annotation.yolo26.description')">
        <el-input
          v-model="form.description"
          type="textarea"
          :rows="2"
          :placeholder="$t('annotation.yolo26.descriptionPlaceholder')"
        />
      </el-form-item>

      <el-divider content-position="left">{{ $t('annotation.yolo26.hyperParams') }}</el-divider>

      <el-row :gutter="12">
        <el-col :span="12">
          <el-form-item :label="$t('annotation.yolo26.imgsz')">
            <el-input-number v-model="form.imgsz" :min="320" :max="2048" :step="32" style="width: 100%" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item :label="$t('annotation.trainForm.epochs')">
            <el-input-number v-model="form.epochs" :min="1" :max="500" style="width: 100%" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item :label="$t('annotation.trainForm.batchSize')">
            <el-input-number v-model="form.batch_size" :min="1" :max="128" style="width: 100%" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item :label="$t('annotation.trainForm.lr')">
            <el-input-number
              v-model="form.lr"
              :min="0.00001"
              :max="1"
              :step="0.001"
              :precision="5"
              style="width: 100%"
              class="em-mono-input"
            />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item :label="$t('annotation.yolo26.patience')">
            <el-input-number v-model="form.patience" :min="0" :max="200" style="width: 100%" />
          </el-form-item>
        </el-col>
        <el-col :span="12">
          <el-form-item :label="$t('annotation.yolo26.device')">
            <el-select v-model="form.device" style="width: 100%">
              <el-option
                v-for="opt in deviceOptions"
                :key="opt.value"
                :label="deviceOptionLabel(opt)"
                :value="opt.value"
              />
            </el-select>
            <p class="field-hint em-muted">{{ $t('annotation.yolo26.deviceHint') }}</p>
          </el-form-item>
        </el-col>
      </el-row>

      <el-collapse v-if="catalog && catalog.cli_example">
        <el-collapse-item :title="$t('annotation.yolo26.cliExample')" name="cli">
          <pre class="cli-pre">{{ currentTask ? currentTask.cli_example : '' }}</pre>
        </el-collapse-item>
        <el-collapse-item :title="$t('annotation.yolo26.pythonExample')" name="py">
          <pre class="cli-pre">{{ catalog.python_example }}</pre>
        </el-collapse-item>
      </el-collapse>
    </el-form>

    <template #footer>
      <el-button @click="$emit('update:visible', false)">{{ $t('common.actions.cancel') }}</el-button>
      <el-button type="primary" :loading="loading" @click="submit">
        {{ $t('annotation.trainForm.startTrain') }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script>
export default {
  name: 'Yolo26TrainDialog',
  props: {
    visible: { type: Boolean, default: false },
    datasets: { type: Array, default: () => [] },
    loading: { type: Boolean, default: false },
    initialDatasetId: { type: String, default: '' }
  },
  emits: ['update:visible', 'submit'],
  data () {
    return {
      catalog: null,
      weightLoading: false,
      weightStatus: 'missing',
      weightProgress: 0,
      weightProgressTimer: null,
      form: {
        dataset_id: '',
        model_name: '',
        task_code: 'yolo26_seg',
        size: 'm',
        base_weights: 'yolo26m-seg.pt',
        description: '',
        imgsz: 1280,
        epochs: 200,
        batch_size: 8,
        lr: 0.01,
        patience: 50,
        device: '0,1'
      }
    }
  },
  computed: {
    enabledTasks () {
      return ((this.catalog && this.catalog.tasks) || []).filter((t) => t.enabled)
    },
    currentTask () {
      return this.enabledTasks.find((t) => t.code === this.form.task_code) || null
    },
    currentSizes () {
      return (this.currentTask && this.currentTask.sizes) || []
    },
    currentSizeMeta () {
      return this.currentSizes.find((s) => s.size === this.form.size) || null
    },
    localeKey () {
      return (this.$i18n && this.$i18n.locale === 'en-US') ? 'en' : 'zh'
    },
    weightStatusLabel () {
      if (this.weightStatus === 'ready') {
        return this.$t('annotation.yolo26.weightStatusReady')
      }
      return this.$t('annotation.yolo26.weightStatusMissing')
    },
    deviceOptions () {
      const list = (this.catalog && this.catalog.devices) || []
      if (list.length) return list
      return [
        { value: 'cpu', label_zh: 'CPU', label_en: 'CPU' },
        { value: '0', label_zh: 'GPU 0', label_en: 'GPU 0' }
      ]
    }
  },
  watch: {
    visible (val) {
      if (val) {
        this.loadCatalog()
        if (this.initialDatasetId) {
          this.form.dataset_id = this.initialDatasetId
        }
      } else {
        this.stopWeightProgress()
      }
    }
  },
  beforeUnmount () {
    this.stopWeightProgress()
  },
  methods: {
    loadCatalog () {
      this.$api.annotation.trainingCatalog()
        .then((r) => {
          this.catalog = (r && r.data) || null
          this.applyDefaults()
          this.refreshWeightStatus()
        })
        .catch(() => {})
    },
    applyDefaults () {
      if (!this.catalog) return
      this.form.task_code = this.catalog.default_task || 'yolo26_seg'
      this.form.size = this.catalog.default_size || 'm'
      this.form.imgsz = this.catalog.default_imgsz || 1280
      this.form.epochs = this.catalog.default_epochs || 200
      this.form.batch_size = this.catalog.default_batch || 8
      this.form.patience = this.catalog.default_patience != null
        ? this.catalog.default_patience
        : 50
      this.form.lr = this.catalog.default_lr != null ? this.catalog.default_lr : 0.01
      this.form.device = this.catalog.default_device || '0,1'
      this.syncWeightName()
      const task = this.currentTask
      if (task && task.default_imgsz) {
        this.form.imgsz = task.default_imgsz
      }
    },
    onTaskChange () {
      const task = this.currentTask
      if (task && task.default_imgsz) {
        this.form.imgsz = task.default_imgsz
      }
      this.syncWeightName()
      this.refreshWeightStatus()
    },
    onSizeChange () {
      this.syncWeightName()
      this.refreshWeightStatus()
    },
    syncWeightName () {
      const s = this.currentSizes.find((x) => x.size === this.form.size)
      this.form.base_weights = (s && s.weight) || ''
    },
    refreshWeightStatus () {
      if (!this.form.task_code) return
      this.$api.annotation.trainingWeightStatus(this.form.task_code, this.form.size)
        .then((r) => {
          const d = (r && r.data) || {}
          this.weightStatus = d.status === 'ready' ? 'ready' : 'missing'
        })
        .catch(() => {
          this.weightStatus = 'missing'
        })
    },
    startWeightProgress () {
      this.stopWeightProgress()
      this.weightProgress = 5
      this.weightProgressTimer = setInterval(() => {
        if (this.weightProgress < 92) {
          this.weightProgress = Math.min(92, this.weightProgress + Math.random() * 8)
        }
      }, 400)
    },
    stopWeightProgress () {
      if (this.weightProgressTimer) {
        clearInterval(this.weightProgressTimer)
        this.weightProgressTimer = null
      }
    },
    taskLabel (t) {
      return this.localeKey === 'en' ? (t.label_en || t.code) : (t.label_zh || t.code)
    },
    taskDesc (t) {
      return this.localeKey === 'en' ? t.desc_en : t.desc_zh
    },
    sizeOptionLabel (s) {
      const hint = this.localeKey === 'en' ? s.hint_en : s.hint_zh
      return `${s.size.toUpperCase()} · ${s.label} — ${s.weight}`
    },
    sizeHint (s) {
      return this.localeKey === 'en' ? s.hint_en : s.hint_zh
    },
    deviceOptionLabel (opt) {
      if (!opt) return ''
      return this.localeKey === 'en' ? (opt.label_en || opt.value) : (opt.label_zh || opt.value)
    },
    datasetLabel (d) {
      const tc = d.target_code ? ` · ${d.target_code}` : ''
      return `${d.dataset_id}${tc} (${d.train_count || 0}+${d.val_count || 0})`
    },
    ensureWeight () {
      if (this.weightLoading || this.weightStatus === 'ready') return
      this.weightLoading = true
      this.startWeightProgress()
      this.$api.annotation.ensureTrainingWeights(this.form.task_code, this.form.size)
        .then((r) => {
          const items = (r && r.data && r.data.items) || []
          const ok = items.length && items.every((x) => x.status === 'ready')
          return this.$api.annotation.trainingWeightStatus(this.form.task_code, this.form.size)
            .then((statusRes) => ({ items, statusRes, ok }))
        })
        .then(({ items, statusRes, ok }) => {
          const d = (statusRes && statusRes.data) || {}
          const ready = d.status === 'ready' || ok
          this.weightProgress = 100
          if (ready) {
            this.weightStatus = 'ready'
            this.$message.success(this.$t('annotation.yolo26.weightReady'))
          } else {
            this.weightStatus = 'missing'
            this.$message.warning(this.$t('annotation.yolo26.weightPartial'))
          }
        })
        .catch(() => {
          this.weightStatus = 'missing'
        })
        .finally(() => {
          this.stopWeightProgress()
          this.weightLoading = false
        })
    },
    submit () {
      if (!this.form.dataset_id || !this.form.model_name) {
        this.$message.warning(this.$t('annotation.messages.trainFieldsRequired'))
        return
      }
      this.$emit('submit', {
        dataset_id: this.form.dataset_id,
        model_name: this.form.model_name,
        model_type: this.form.task_code,
        base_model: this.form.base_weights,
        parameter_config: {
          size: this.form.size,
          imgsz: this.form.imgsz,
          epochs: this.form.epochs,
          batch_size: this.form.batch_size,
          lr: this.form.lr,
          patience: this.form.patience,
          device: this.form.device,
          description: this.form.description || ''
        }
      })
    }
  }
}
</script>

<style scoped>
.yolo26-tip {
  margin-bottom: 14px;
}

.yolo26-form {
  margin-top: 8px;
}

.field-hint {
  margin: 6px 0 0;
  font-size: var(--em-font-xs);
  line-height: 1.45;
}

.auto-class-hint {
  margin: -4px 0 12px 120px;
  font-size: var(--em-font-xs);
  line-height: 1.45;
}

.weight-block {
  width: 100%;
}

.weight-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.weight-input {
  flex: 1;
  min-width: 180px;
}

.weight-tag {
  flex-shrink: 0;
}

.weight-progress {
  margin-top: 10px;
}

.cli-pre {
  margin: 0;
  padding: 10px 12px;
  background: var(--em-bg-subtle);
  border-radius: var(--em-radius-sm);
  font-size: 12px;
  line-height: 1.5;
  overflow-x: auto;
  white-space: pre-wrap;
}
</style>
