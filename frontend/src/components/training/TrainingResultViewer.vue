<template>
  <div v-if="status" class="training-result">
    <el-alert
      v-if="status.status === 'pending_approval'"
      type="info"
      :title="$t('annotation.trainStatus.pendingApprovalHint')"
      show-icon
      :closable="false"
      class="review-alert"
    />
    <el-alert
      v-if="status.status === 'rejected'"
      type="error"
      :title="$t('annotation.trainStatus.rejectedHint')"
      show-icon
      :closable="false"
      class="review-alert"
    >
      <template v-if="rejectReason">{{ rejectReason }}</template>
    </el-alert>

    <el-descriptions :column="2" border size="small">
      <el-descriptions-item :label="$t('annotation.trainDrawer.status')">
        <span :class="'sig-badge ' + statusClass + '-sig'">{{ statusLabel }}</span>
      </el-descriptions-item>
      <el-descriptions-item :label="$t('annotation.trainDrawer.progress')">
        <el-progress :percentage="progressPct" />
      </el-descriptions-item>
      <el-descriptions-item :label="$t('annotation.trainDrawer.epoch')">
        {{ status.current_epoch || 0 }} / {{ status.total_epochs || '-' }}
      </el-descriptions-item>
      <el-descriptions-item :label="$t('annotation.trainDrawer.loss')">
        {{ formatLoss(status.loss) }}
        <span v-if="trainingSummary.last_val_loss != null" class="em-muted">
          · val {{ formatLoss(trainingSummary.last_val_loss) }}
        </span>
      </el-descriptions-item>
      <el-descriptions-item :label="$t('annotation.trainDrawer.modelArch')">
        {{ modelArchLabel }}
      </el-descriptions-item>
      <el-descriptions-item :label="$t('annotation.trainDrawer.outputModel')">
        <code>{{ status.model_id || status.output_model_id || '-' }}</code>
      </el-descriptions-item>
    </el-descriptions>

    <div v-if="canCancel" class="cancel-block">
      <el-button type="danger" plain :loading="cancelLoading" @click="$emit('cancel')">
        {{ $t('annotation.training.cancel') }}
      </el-button>
    </div>

    <div v-if="showLogBlock" class="log-block">
      <div class="em-section-title">{{ $t('annotation.trainDrawer.logTitle') }}</div>
      <pre ref="logPre" class="train-log-pre">{{ logText }}</pre>
    </div>

    <div v-if="metricsRows.length" class="metrics-block">
      <div class="em-section-title">{{ metricsTitle }}</div>
      <p v-if="isNnunet" class="metrics-hint em-muted">{{ $t('annotation.nnunetv2.metricsHint') }}</p>
      <el-table :data="metricsRows" size="small" stripe>
        <el-table-column prop="key" :label="$t('annotation.yolo26.metricName')" width="180" />
        <el-table-column prop="value" :label="$t('annotation.yolo26.metricValue')" />
      </el-table>
    </div>

    <div v-if="chartItems.length" class="artifact-block">
      <div class="em-section-title">{{ chartsTitle }}</div>
      <div class="artifact-grid">
        <div v-for="(c, ci) in chartItems" :key="c.name" class="artifact-card">
          <div class="artifact-name">
            <span>{{ c.name }}</span>
            <div class="artifact-actions">
              <el-button size="small" link type="primary" @click.stop="previewArtifact(c, 'chart', ci)">
                {{ $t('annotation.yolo26.zoom') }}
              </el-button>
              <el-button size="small" link type="primary" @click.stop="downloadImage(c)">
                {{ $t('annotation.yolo26.download') }}
              </el-button>
            </div>
          </div>
          <el-image
            :ref="'chartImg_' + ci"
            :src="mediaUrl(c.url)"
            :preview-src-list="artifactPreviewUrls"
            :initial-index="artifactPreviewIndex(c.url)"
            fit="contain"
            class="artifact-img clickable"
            preview-teleported
            :preview-z-index="5000"
            lazy
          />
        </div>
      </div>
    </div>

    <div v-if="valImages.length" class="artifact-block">
      <div class="em-section-title">{{ $t('annotation.yolo26.valImagesTitle') }}</div>
      <div class="artifact-grid val-grid">
        <div v-for="(v, vi) in valImages" :key="v.name" class="artifact-card">
          <div class="artifact-name">
            <span>{{ v.name }}</span>
            <div class="artifact-actions">
              <el-button size="small" link type="primary" @click.stop="previewArtifact(v, 'val', vi)">
                {{ $t('annotation.yolo26.zoom') }}
              </el-button>
              <el-button size="small" link type="primary" @click.stop="downloadImage(v)">
                {{ $t('annotation.yolo26.download') }}
              </el-button>
            </div>
          </div>
          <el-image
            :ref="'valImg_' + vi"
            :src="mediaUrl(v.url)"
            :preview-src-list="artifactPreviewUrls"
            :initial-index="artifactPreviewIndex(v.url)"
            fit="contain"
            class="artifact-img clickable"
            preview-teleported
            :preview-z-index="5000"
            lazy
          />
        </div>
      </div>
    </div>

    <div v-if="canPublishBlock" class="publish-block">
      <el-divider />
      <p class="em-muted publish-hint">{{ $t('annotation.yolo26.publishHint') }}</p>
      <el-input
        v-model="publishDescription"
        type="textarea"
        :rows="3"
        :placeholder="$t('annotation.yolo26.descriptionPlaceholder')"
      />
      <div class="publish-actions">
        <el-button @click="$emit('evaluate')">{{ $t('annotation.modelDrawer.reEvaluate') }}</el-button>
        <el-button type="primary" :loading="publishLoading" @click="onPublish">
          {{ $t('annotation.modelDrawer.publishModel') }}
        </el-button>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'TrainingResultViewer',
  props: {
    status: { type: Object, default: null },
    publishLoading: { type: Boolean, default: false },
    cancelLoading: { type: Boolean, default: false },
    canPublish: { type: Boolean, default: false }
  },
  emits: ['publish', 'evaluate', 'cancel'],
  data () {
    return {
      publishDescription: ''
    }
  },
  computed: {
    isNnunet () {
      const mt = (this.status && this.status.model_type) || ''
      return mt.startsWith('nnunetv2')
        || (this.status && this.status.parameter_config
          && this.status.parameter_config.framework === 'nnunetv2')
    },
    isYoloCls () {
      const mt = (this.status && this.status.model_type) || ''
      const tc = (this.status && this.status.parameter_config
        && this.status.parameter_config.task_code) || ''
      return mt === 'yolo_cls' || tc === 'yolo26_cls'
    },
    modelArchLabel () {
      const mt = (this.status && this.status.model_type) || '-'
      if (this.isNnunet) {
        const cfg = (this.status && this.status.parameter_config
          && this.status.parameter_config.configuration) || '2d'
        return `nnUNet v2 · ${mt} · ${cfg}`
      }
      return mt
    },
    metricsTitle () {
      if (this.isYoloCls) return this.$t('annotation.yolo26.clsMetricsTitle')
      return this.isNnunet
        ? this.$t('annotation.nnunetv2.metricsTitle')
        : this.$t('annotation.yolo26.metricsTitle')
    },
    chartsTitle () {
      return this.isNnunet
        ? this.$t('annotation.nnunetv2.chartsTitle')
        : this.$t('annotation.yolo26.chartsTitle')
    },
    statusClass () {
      const s = (this.status && this.status.status) || ''
      if (s === 'completed') return 'success'
      if (s === 'failed' || s === 'rejected') return 'danger'
      if (s === 'running') return 'warning'
      if (s === 'pending_approval') return 'info'
      if (s === 'cancelled') return 'regular'
      return 'regular'
    },
    statusLabel () {
      const s = (this.status && this.status.status) || ''
      const key = `annotation.trainStatus.${s}`
      const t = this.$t(key)
      return t !== key ? t : s
    },
    rejectReason () {
      const r = (this.status && this.status.reject_reason)
        || (this.status && this.status.review && this.status.review.reason)
        || (this.status && this.status.parameter_config
          && this.status.parameter_config.review
          && this.status.parameter_config.review.reason)
      return (r || '').trim()
    },
    canCancel () {
      const s = (this.status && this.status.status) || ''
      return ['pending_approval', 'pending', 'running'].includes(s)
    },
    showLogBlock () {
      const s = (this.status && this.status.status) || ''
      return ['pending', 'running'].includes(s) || this.logLines.length
    },
    canPublishBlock () {
      if (!this.canPublish) return false
      const s = (this.status && this.status.status) || ''
      if (s !== 'completed') return false
      if (!(this.status.model_id || this.status.output_model_id)) return false
      return this.status.model_published !== true
    },
    progressPct () {
      const cur = Number(this.status && this.status.current_epoch)
      const tot = Number(this.status && this.status.total_epochs)
      if (Number.isFinite(cur) && Number.isFinite(tot) && tot > 0) {
        return Math.round(Math.min(100, Math.max(0, (cur / tot) * 100)))
      }
      const p = Number(this.status && this.status.progress)
      if (!Number.isFinite(p)) return 0
      const pct = p <= 1 ? p * 100 : p
      return Math.round(Math.min(100, Math.max(0, pct)))
    },
    metricsRows () {
      const m = this.finalMetrics
      const rows = []
      if (this.isYoloCls) {
        const clsDefs = [
          { field: 'accuracy_top1', label: this.$t('annotation.yolo26.accuracyTop1') },
          { field: 'accuracy_top5', label: this.$t('annotation.yolo26.accuracyTop5') }
        ]
        clsDefs.forEach((def) => {
          if (m[def.field] != null && m[def.field] !== '') {
            rows.push({ key: def.label, value: this.formatMetric(m[def.field]) })
          }
        })
      } else {
        const qcDefs = [
          { field: 'precision', label: this.$t('aiAnalysis.modelTable.valPrecision') },
          { field: 'recall', label: this.$t('aiAnalysis.modelTable.valRecall') },
          { field: 'f1', label: 'F1' },
          { field: 'dice', label: 'Dice' },
          { field: 'iou', label: 'IoU' },
          { field: 'mask_ap50', label: 'mask AP50 (COCO)' },
          { field: 'mask_ap50_95', label: 'mask AP50:95 (COCO)' },
          { field: 'mask_map50', label: 'mask mAP50 (metrics/mAP50(M), val)' },
          { field: 'mask_map50_95', label: 'mask mAP50-95 (metrics/mAP50-95(M), val)' },
          { field: 'mask_precision', label: 'mask P (metrics/precision(M), val)' },
          { field: 'mask_recall', label: 'mask R (metrics/recall(M), val)' },
          { field: 'box_map50', label: 'box mAP50 (metrics/mAP50(B), val)' }
        ]
        qcDefs.forEach((def) => {
          if (m[def.field] != null && m[def.field] !== '') {
            rows.push({ key: def.label, value: this.formatMetric(m[def.field]) })
          }
        })
      }
      if (this.isNnunet && m.nnunet_val_dice != null) {
        rows.push({
          key: this.$t('annotation.nnunetv2.valDice'),
          value: this.formatMetric(m.nnunet_val_dice)
        })
      }
      if (m.eval_sample_count != null) {
        rows.push({
          key: this.$t('annotation.modelDrawer.valSamples'),
          value: `${m.eval_sample_count}${m.eval_total_samples != null ? ` / ${m.eval_total_samples}` : ''}`
        })
      }
      const extraKeys = ['train_count', 'label_count', 'framework', 'configuration', 'trainer']
      extraKeys.forEach((k) => {
        if (m[k] != null && m[k] !== '') {
          rows.push({ key: k, value: m[k] })
        }
      })
      if (!rows.length) {
        return Object.keys(m).map((k) => ({
          key: k,
          value: typeof m[k] === 'number' ? m[k].toFixed(4) : m[k]
        }))
      }
      return rows
    },
    finalMetrics () {
      return (this.status && this.status.final_metrics)
        || (this.status && this.status.parameter_config && this.status.parameter_config.final_metrics)
        || {}
    },
    trainingSummary () {
      return (this.status && this.status.parameter_config && this.status.parameter_config.training_summary)
        || {}
    },
    artifacts () {
      const a = (this.status && this.status.artifacts)
        || (this.status && this.status.parameter_config && this.status.parameter_config.artifacts)
        || {}
      return a || {}
    },
    chartItems () {
      return this.artifacts.charts || []
    },
    valImages () {
      return (this.artifacts.val_images || []).slice(0, 2)
    },
    artifactPreviewUrls () {
      return [...this.chartItems, ...this.valImages]
        .map((item) => this.mediaUrl(item.url))
        .filter(Boolean)
    },
    logLines () {
      const logs = (this.status && this.status.logs) || []
      return logs.map((item) => {
        const ts = item.ts ? `[${item.ts}] ` : ''
        const lvl = item.level && item.level !== 'info' ? `[${item.level}] ` : ''
        return `${ts}${lvl}${item.message || ''}`
      })
    },
    logText () {
      if (this.logLines.length) {
        return this.logLines.join('\n')
      }
      const st = (this.status && this.status.status) || ''
      if (['pending', 'running'].includes(st)) {
        return this.$t('annotation.trainDrawer.logWaiting')
      }
      return ''
    }
  },
  watch: {
    logLines () {
      this.$nextTick(() => this.scrollLogToBottom())
    },
    logText () {
      this.$nextTick(() => this.scrollLogToBottom())
    },
    status: {
      handler (val) {
        if (val && val.parameter_config && val.parameter_config.description) {
          this.publishDescription = val.parameter_config.description
        }
      },
      deep: true,
      immediate: true
    }
  },
  methods: {
    scrollLogToBottom () {
      const el = this.$refs.logPre
      if (el) el.scrollTop = el.scrollHeight
    },
    mediaUrl (rel) {
      return this.$mediaUrl ? this.$mediaUrl(rel) : rel
    },
    formatLoss (v) {
      if (v == null || v === '') return '-'
      const n = Number(v)
      return Number.isFinite(n) ? n.toFixed(4) : v
    },
    formatMetric (v) {
      if (v == null || v === '') return '-'
      const n = Number(v)
      return Number.isFinite(n) ? n.toFixed(4) : v
    },
    artifactPreviewIndex (url) {
      const full = this.mediaUrl(url)
      const idx = this.artifactPreviewUrls.indexOf(full)
      return idx >= 0 ? idx : 0
    },
    previewArtifact (item, kind, index) {
      if (!item || !item.url) return
      const refKey = `${kind === 'val' ? 'valImg' : 'chartImg'}_${index}`
      const ref = this.$refs[refKey]
      const comp = Array.isArray(ref) ? ref[0] : ref
      if (comp && typeof comp.showPreview === 'function') {
        comp.showPreview()
        return
      }
      window.open(this.mediaUrl(item.url), '_blank', 'noopener')
    },
    downloadImage (item) {
      if (!item || !item.url) return
      const url = this.mediaUrl(item.url)
      const a = document.createElement('a')
      a.href = url
      a.download = item.name || 'artifact.png'
      a.target = '_blank'
      a.rel = 'noopener'
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
    },
    onPublish () {
      const desc = (this.publishDescription || '').trim()
      if (desc.length < 8) {
        this.$message.warning(this.$t('annotation.yolo26.descriptionRequired'))
        return
      }
      const mid = (this.status && (this.status.model_id || this.status.output_model_id)) || ''
      this.$emit('publish', { model_id: mid, description: desc })
    }
  }
}
</script>

<style scoped>
.training-result {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.review-alert {
  margin-bottom: 4px;
}

.metrics-block,
.artifact-block {
  margin-top: 4px;
}

.artifact-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
  margin-top: 8px;
}

.val-grid {
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
}

.artifact-card {
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  overflow: hidden;
  background: var(--em-bg-subtle);
}

.artifact-name {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  font-size: var(--em-font-xs);
  color: var(--em-text-muted);
  border-bottom: 1px solid var(--em-border-base);
}

.artifact-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
}

.artifact-card :deep(.el-image) {
  display: block;
  width: 100%;
}

.artifact-card :deep(.el-image__inner) {
  width: 100%;
  display: block;
}

.artifact-img {
  display: block;
  width: 100%;
  min-height: 120px;
}

.artifact-img.clickable {
  cursor: zoom-in;
}

.artifact-img.clickable:hover {
  opacity: 0.92;
}

.metrics-block {
  margin-top: 16px;
}

.metrics-hint {
  margin: 0 0 8px;
  font-size: var(--em-font-xs);
  line-height: 1.5;
}

.publish-hint {
  margin: 0 0 8px;
  font-size: var(--em-font-sm);
}

.publish-actions {
  display: flex;
  gap: 10px;
  margin-top: 12px;
}

.log-block {
  margin-top: 4px;
}

.train-log-pre {
  margin: 0;
  max-height: 220px;
  overflow: auto;
  padding: 10px 12px;
  background: var(--em-bg-subtle);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm);
  font-size: 12px;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
