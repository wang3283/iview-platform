<template>
  <el-dialog
    :model-value="visible"
    :title="$t('annotation.nnunetv2.trainTitle')"
    width="680px"
    destroy-on-close
    @update:model-value="$emit('update:visible', $event)"
  >
    <el-alert
      v-if="cliStatus && !cliStatus.available"
      type="warning"
      :closable="false"
      show-icon
      class="nnunet-tip"
      :title="$t('annotation.nnunetv2.cliMissing')"
      :description="cliHint"
    />
    <el-alert
      v-else
      type="info"
      :closable="false"
      show-icon
      class="nnunet-tip"
      :title="$t('annotation.nnunetv2.trainTipTitle')"
      :description="$t('annotation.nnunetv2.trainTipDesc')"
    />

    <el-form :model="form" :label-width="String($i18n.locale || '').toLowerCase().startsWith('en') ? '150px' : '120px'" class="nnunet-form">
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

      <el-form-item :label="$t('annotation.nnunetv2.configuration')" required>
        <el-select v-model="form.configuration" style="width: 100%">
          <el-option
            v-for="c in enabledConfigurations"
            :key="c.code"
            :label="configLabel(c)"
            :value="c.code"
          />
        </el-select>
        <p v-if="currentConfiguration" class="field-hint em-muted">{{ configDesc(currentConfiguration) }}</p>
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
        <p class="field-hint em-muted">{{ $t('annotation.nnunetv2.foldHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('annotation.nnunetv2.description')">
        <el-input
          v-model="form.description"
          type="textarea"
          :rows="2"
          :placeholder="$t('annotation.yolo26.descriptionPlaceholder')"
        />
      </el-form-item>

      <el-divider content-position="left">{{ $t('annotation.nnunetv2.hyperParams') }}</el-divider>

      <el-row :gutter="12">
        <el-col :span="12">
          <el-form-item :label="$t('annotation.nnunetv2.numEpochs')">
            <el-input-number
              v-model="form.num_epochs"
              :min="1"
              :max="2000"
              :placeholder="$t('annotation.nnunetv2.numEpochsAuto')"
              style="width: 100%"
            />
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
          </el-form-item>
        </el-col>
      </el-row>

      <el-form-item :label="$t('annotation.nnunetv2.options')">
        <el-checkbox v-model="form.verify_dataset_integrity">
          {{ $t('annotation.nnunetv2.verifyIntegrity') }}
        </el-checkbox>
        <el-checkbox v-model="form.continue_training">
          {{ $t('annotation.nnunetv2.continueTraining') }}
        </el-checkbox>
      </el-form-item>

      <p class="auto-class-hint em-muted">{{ $t('annotation.yolo26.weightAutoHint') }}</p>

      <el-collapse v-if="currentConfiguration && currentConfiguration.cli_example">
        <el-collapse-item :title="$t('annotation.yolo26.cliExample')" name="cli">
          <pre class="cli-pre">{{ currentConfiguration.cli_example }}</pre>
        </el-collapse-item>
        <el-collapse-item v-if="catalog && catalog.python_example" :title="$t('annotation.yolo26.pythonExample')" name="py">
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
  name: 'NnunetV2TrainDialog',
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
      cliStatus: null,
      form: {
        dataset_id: '',
        model_name: '',
        task_code: 'nnunetv2_seg',
        configuration: '2d',
        fold: 0,
        description: '',
        num_epochs: null,
        device: 'cuda',
        verify_dataset_integrity: true,
        continue_training: false
      }
    }
  },
  computed: {
    enabledConfigurations () {
      const task = ((this.catalog && this.catalog.tasks) || [])[0]
      return ((task && task.configurations) || []).filter((c) => c.enabled)
    },
    currentConfiguration () {
      return this.enabledConfigurations.find((c) => c.code === this.form.configuration) || null
    },
    foldOptions () {
      return (this.catalog && this.catalog.folds) || [
        { value: 0, label_zh: 'Fold 0', label_en: 'Fold 0' }
      ]
    },
    localeKey () {
      return (this.$i18n && this.$i18n.locale === 'en-US') ? 'en' : 'zh'
    },
    cliHint () {
      if (!this.cliStatus) return ''
      return this.localeKey === 'en'
        ? (this.cliStatus.hint_en || '')
        : (this.cliStatus.hint_zh || '')
    },
    deviceOptions () {
      const list = (this.catalog && this.catalog.devices) || []
      if (list.length) return list
      return [
        { value: 'cpu', label_zh: 'CPU', label_en: 'CPU' },
        { value: 'cuda', label_zh: 'GPU', label_en: 'GPU' }
      ]
    }
  },
  watch: {
    visible (val) {
      if (val) {
        this.loadCatalog()
        this.loadCliStatus()
        if (this.initialDatasetId) {
          this.form.dataset_id = this.initialDatasetId
        }
      }
    }
  },
  methods: {
    loadCatalog () {
      this.$api.annotation.nnunetv2Catalog()
        .then((r) => {
          this.catalog = (r && r.data) || null
          if (this.catalog) {
            this.form.configuration = this.catalog.default_configuration || '2d'
            this.form.device = this.catalog.default_device || 'cuda'
            this.form.fold = this.catalog.default_fold != null
              ? this.catalog.default_fold
              : 0
          }
        })
        .catch(() => {})
    },
    loadCliStatus () {
      this.$api.annotation.nnunetv2Status()
        .then((r) => {
          this.cliStatus = (r && r.data) || null
        })
        .catch(() => {
          this.cliStatus = { available: false }
        })
    },
    configLabel (c) {
      return this.localeKey === 'en' ? (c.label_en || c.code) : (c.label_zh || c.code)
    },
    configDesc (c) {
      return this.localeKey === 'en' ? c.desc_en : c.desc_zh
    },
    foldLabel (f) {
      return this.localeKey === 'en' ? (f.label_en || f.value) : (f.label_zh || f.value)
    },
    deviceOptionLabel (opt) {
      if (!opt) return ''
      return this.localeKey === 'en' ? (opt.label_en || opt.value) : (opt.label_zh || opt.value)
    },
    datasetLabel (d) {
      const tc = d.target_code ? ` · ${d.target_code}` : ''
      return `${d.dataset_id}${tc} (${d.train_count || 0}+${d.val_count || 0})`
    },
    submit () {
      if (!this.form.dataset_id || !this.form.model_name) {
        this.$message.warning(this.$t('annotation.messages.trainFieldsRequired'))
        return
      }
      const parameterConfig = {
        configuration: this.form.configuration,
        fold: this.form.fold,
        device: this.form.device,
        description: this.form.description || '',
        verify_dataset_integrity: this.form.verify_dataset_integrity,
        continue_training: this.form.continue_training,
        framework: 'nnunetv2'
      }
      if (this.form.num_epochs != null && this.form.num_epochs > 0) {
        parameterConfig.num_epochs = this.form.num_epochs
      }
      this.$emit('submit', {
        dataset_id: this.form.dataset_id,
        model_name: this.form.model_name,
        model_type: this.form.task_code,
        base_model: 'nnunetv2_pretrained',
        parameter_config: parameterConfig
      })
    }
  }
}
</script>

<style scoped>
.nnunet-tip {
  margin-bottom: 14px;
}

.nnunet-form {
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
