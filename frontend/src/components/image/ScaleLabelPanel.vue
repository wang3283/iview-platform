<template>
  <div class="scale-label-panel" :class="{ compact: compact, inline: inline }">
    <div v-if="statusText && !inline" class="scale-status">
      <el-tag v-if="localCalibrated" size="small" type="success">
        {{ $t('scaleBarPicker.calibrated') }}
      </el-tag>
      <el-tag v-else-if="ocrPartial" size="small" type="warning">
        {{ $t('scaleBarPicker.ocrPartial') }}
      </el-tag>
      <el-tag v-else size="small" type="info">{{ $t('scaleBarPicker.uncalibrated') }}</el-tag>
      <el-tooltip v-if="needsReview" :content="mergedScale.review_reason || ''" placement="top">
        <el-tag size="small" type="warning" effect="plain">{{ $t('scaleBarPicker.needsReview') }}</el-tag>
      </el-tooltip>
      <span class="status-detail">{{ statusText }}</span>
    </div>

    <div class="action-row">
      <el-button
        type="primary"
        size="small"
        :loading="ocrLoading"
        @click="runOcr(true)"
      >
        {{ $t('scaleBarPicker.autoOcr') }}
      </el-button>
      <el-button
        size="small"
        :disabled="!imageUrl"
        @click="openEndpointDialog"
      >
        {{ $t('scaleBarPicker.openPicker') }}
      </el-button>
    </div>

    <p v-if="ocrHint" class="scale-hint">{{ ocrHint }}</p>
    <p v-else-if="hint" class="scale-hint">{{ hint }}</p>

    <el-dialog
      v-model="endpointDialogVisible"
      :title="$t('scaleBarPicker.dialogTitle')"
      width="720px"
      destroy-on-close
      append-to-body
      @closed="onEndpointDialogClosed"
    >
      <ScaleBarPicker
        v-if="endpointDialogVisible && imageUrl"
        :image-url="imageUrl"
        @change="onEndpointChange"
      />
      <el-alert
        v-else
        type="warning"
        :closable="false"
        :title="$t('scaleBarPicker.noPreview')"
      />
      <el-form label-width="100px" class="endpoint-form">
        <el-form-item :label="$t('scaleBarPicker.realLengthLabel')">
          <el-input-number
            v-model="endpointRealUm"
            :min="0.001"
            :step="1"
            controls-position="right"
            :placeholder="$t('scaleBarPicker.realLengthPh')"
          />
          <span class="unit-suffix">μm</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="endpointDialogVisible = false">{{ $t('common.actions.cancel') }}</el-button>
        <el-button type="primary" :loading="loading" @click="applyEndpointCalibration">
          {{ $t('scaleBarPicker.applyWithEndpoint') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
/**
 * Scale bar panel: OCR auto-recognition (also runs once after upload) + two-point calibration fallback
 */
import ScaleBarPicker from './ScaleBarPicker.vue'

export default {
  name: 'ScaleLabelPanel',
  components: { ScaleBarPicker },
  props: {
    imageId: { type: String, required: true },
    scale: { type: Object, default: null },
    imageUrl: { type: String, default: '' },
    taskId: { type: String, default: '' },
    compact: { type: Boolean, default: false },
    /** Inline in the toolbar: keep only the action buttons; status is shown by an external label */
    inline: { type: Boolean, default: false },
    /** Run OCR once on open if not calibrated */
    autoOcrOnMount: { type: Boolean, default: true },
    hint: {
      type: String,
      default: ''
    }
  },
  emits: ['updated'],
  data () {
    return {
      loading: false,
      ocrLoading: false,
      localScale: null,
      ocrRan: false,
      endpointDialogVisible: false,
      endpointPixelLength: null,
      endpointBaseWidth: null,
      endpointPoints: null,
      endpointRealUm: 10
    }
  },
  computed: {
    mergedScale () {
      return this.localScale || this.scale || {}
    },
    localCalibrated () {
      const s = this.mergedScale
      return !!(s.is_calibrated || (s.pixel_size_um && s.pixel_size_um > 0))
    },
    needsReview () {
      return !!(this.mergedScale && this.mergedScale.needs_review)
    },
    ocrPartial () {
      const s = this.mergedScale
      return !this.localCalibrated && !!(s.scale_bar_pixel_length && s.scale_bar_pixel_length > 0)
    },
    statusText () {
      const s = this.mergedScale
      if (this.localCalibrated && s.pixel_size_um) {
        const px = Number(s.pixel_size_um).toFixed(4)
        const unit = s.scale_bar_unit || 'μm'
        let line = this.$t('scaleBarPicker.pixelSizeLine', { px })
        if (s.scale_bar_real_length != null) {
          line += ` · ${this.$t('scaleBarPicker.reading', {
            length: s.scale_bar_real_length,
            unit
          })}`
        }
        if (s.scale_bar_pixel_length) {
          line += ` · ${this.$t('scaleBarPicker.pixelCount', {
            px: Math.round(s.scale_bar_pixel_length)
          })}`
        }
        if (s.calibration_method) {
          line += this.$t('scaleBarPicker.methodWrap', {
            method: methodLabel(s.calibration_method, this.$t)
          })
        }
        return line
      }
      if (this.ocrPartial) {
        return this.$t('scaleBarPicker.partialHint', {
          px: Math.round(s.scale_bar_pixel_length)
        })
      }
      return this.$t('scaleBarPicker.statusIdle')
    },
    ocrHint () {
      if (this.localCalibrated) return ''
      if (this.ocrPartial) return this.$t('scaleBarPicker.partialActionHint')
      if (this.ocrRan && !this.ocrLoading) {
        return this.$t('scaleBarPicker.ocrFailedHint')
      }
      return ''
    }
  },
  watch: {
    scale: {
      handler (v) {
        if (!v) return
        if (v.scale_bar_real_length != null) {
          this.endpointRealUm = Number(v.scale_bar_real_length)
        }
        if (v.scale_bar_pixel_length && v.calibration_method === 'endpoint') {
          this.endpointPixelLength = Number(v.scale_bar_pixel_length)
        }
      },
      immediate: true,
      deep: true
    },
    imageId (val, oldVal) {
      if (val && val !== oldVal) {
        this.endpointPixelLength = null
        this.ocrRan = false
        this.localScale = null
        this.tryAutoOcr()
      }
    }
  },
  mounted () {
    this.tryAutoOcr()
  },
  methods: {
    tryAutoOcr () {
      if (!this.autoOcrOnMount || !this.imageId || this.localCalibrated) return
      this.runOcr(false)
    },
    runOcr (showToast) {
      if (!this.imageId) return Promise.resolve()
      this.ocrLoading = true
      return this.$api.ingest.autoScale(this.imageId, !!showToast)
        .then((r) => {
          const data = (r && r.data) || {}
          this.ocrRan = true
          this.mergeOcrResult(data)
          if (showToast) {
            if (data.is_calibrated) {
              this.$message.success(this.$t('scaleBarPicker.ocrSuccess', {
                length: data.scale_bar_real_length,
                unit: data.scale_bar_unit || 'μm'
              }))
            } else if (data.pixel_detected) {
              this.$message.warning(this.$t('scaleBarPicker.ocrPartialToast'))
            } else {
              this.$message.warning(this.$t('scaleBarPicker.ocrFailedToast'))
            }
          }
          return data
        })
        .catch(() => {
          this.ocrRan = true
          if (showToast) {
            this.$message.error(this.$t('scaleBarPicker.ocrError'))
          }
        })
        .finally(() => { this.ocrLoading = false })
    },
    mergeOcrResult (data) {
      if (!data || typeof data !== 'object') return
      const next = {
        ...this.mergedScale,
        scale_bar_pixel_length: data.scale_bar_pixel_length ?? this.mergedScale.scale_bar_pixel_length,
        scale_bar_real_length: data.scale_bar_real_length ?? this.mergedScale.scale_bar_real_length,
        scale_bar_unit: data.scale_bar_unit ?? this.mergedScale.scale_bar_unit,
        pixel_size_um: data.pixel_size_um ?? this.mergedScale.pixel_size_um,
        calibration_method: data.calibration_method ?? this.mergedScale.calibration_method,
        is_calibrated: !!data.is_calibrated,
        is_scale_ready: !!data.is_calibrated,
        reading_source: data.reading_source ?? this.mergedScale.reading_source,
        review_status: data.review_status ?? this.mergedScale.review_status,
        review_reason: data.review_reason ?? this.mergedScale.review_reason,
        needs_review: data.needs_review ?? this.mergedScale.needs_review
      }
      this.localScale = next
      if (data.is_calibrated) {
        this.emitUpdated(next)
      }
    },
    openEndpointDialog () {
      if (!this.imageUrl) {
        this.$message.warning(this.$t('scaleBarPicker.noPreview'))
        return
      }
      const s = this.mergedScale
      if (s.scale_bar_real_length != null) {
        this.endpointRealUm = Number(s.scale_bar_real_length)
      }
      this.endpointDialogVisible = true
    },
    onEndpointChange ({ pixel_length: px, natural_width: nw, p1, p2 }) {
      if (px && px > 0) {
        this.endpointPixelLength = px
        this.endpointBaseWidth = nw || null
        this.endpointPoints = p1 && p2 ? { p1, p2 } : null
      } else if (!px) {
        this.endpointPixelLength = null
        this.endpointBaseWidth = null
        this.endpointPoints = null
      }
    },
    onEndpointDialogClosed () {
      // Keep endpointPixelLength
    },
    applyEndpointCalibration () {
      const um = this.endpointRealUm
      if (um == null || um <= 0) {
        this.$message.warning(this.$t('scaleBarPicker.realLengthRequired'))
        return
      }
      if (!this.endpointPixelLength || this.endpointPixelLength <= 0) {
        this.$message.warning(this.$t('scaleBarPicker.needTwoPoints'))
        return
      }
      this.saveLabel(um, this.endpointPixelLength)
        .then((ok) => {
          if (ok) {
            this.endpointDialogVisible = false
          }
        })
    },
    saveLabel (um, pixelLength) {
      if (!this.imageId) return Promise.resolve(false)
      this.loading = true
      const payload = {
        scale_label_um: um,
        scale_bar_unit: 'μm',
        scale_bar_pixel_length: pixelLength,
        base_image_width: this.endpointBaseWidth || undefined,
        bar_points: this.endpointPoints || undefined
      }
      return this.$api.image.setScaleLabel(this.imageId, payload)
        .then((r) => {
          const data = (r && r.data) || {}
          this.localScale = { ...this.mergedScale, ...data }
          if (data.is_calibrated) {
            this.$message.success(this.$t('scaleBarPicker.endpointSuccess', { um }))
            const recalcReq = this.taskId
              ? this.$api.analysis.recalcImageMetrics(this.taskId, this.imageId)
              : Promise.resolve(null)
            return recalcReq.then((recalc) => {
              this.emitUpdated(this.localScale, recalc)
              return true
            })
          }
          this.$message.warning(this.$t('scaleBarPicker.endpointIncomplete'))
          return false
        })
        .catch((err) => {
          const status = err && err.response && err.response.status
          let msg = (err && err.message) || this.$t('scaleBarPicker.saveFailed')
          if (status === 401 || status === 403) {
            msg = this.$t('scaleBarPicker.authFailed')
          }
          this.$message.error(msg)
          return false
        })
        .finally(() => { this.loading = false })
    },
    emitUpdated (scale, recalc) {
      this.$emit('updated', {
        scale: scale || this.localScale,
        recalc: (recalc && recalc.data) || null
      })
    }
  }
}

function methodLabel (m, t) {
  const key = `scaleBarPicker.method.${m}`
  const text = t(key)
  if (text !== key) return text
  return m || ''
}
</script>

<style scoped>
.scale-label-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.scale-label-panel.compact .scale-hint {
  display: none;
}

.scale-label-panel.inline {
  flex-direction: row;
  align-items: center;
  gap: 6px;
}

.scale-label-panel.inline .action-row {
  flex-wrap: nowrap;
  gap: 6px;
}

.scale-status {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.status-detail {
  font-size: 12px;
  color: var(--em-text-secondary);
}

.action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.scale-hint {
  margin: 0;
  font-size: 12px;
  color: var(--em-text-muted);
  line-height: 1.45;
}

.endpoint-form {
  margin-top: 12px;
}

.unit-suffix {
  margin-left: 8px;
  font-size: 13px;
  color: var(--em-text-secondary);
}
</style>
