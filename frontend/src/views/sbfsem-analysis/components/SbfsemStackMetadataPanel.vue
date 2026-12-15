<template>
  <div class="sbfsem-stack-metadata">
    <el-alert
      v-if="pendingSlices.length"
      type="warning"
      :closable="false"
      show-icon
      class="pending-slices-alert"
      :title="$t('sbfsem.metaPendingSlices', { count: pendingSlices.length, names: pendingSlicesPreview })"
    />
    <el-descriptions :column="1" border size="small" class="sbfsem-descriptions">
      <el-descriptions-item :label="$t('sbfsem.metaUploadedSliceCount')">
        {{ uploadedSliceCountText }}
      </el-descriptions-item>
      <el-descriptions-item :label="$t('sbfsem.metaImageSize')">
        {{ ws.imageSizeText }}
      </el-descriptions-item>
      <el-descriptions-item :label="$t('sbfsem.metaXyScale')">
        <span>{{ ws.calibrationText.xy }}</span>
        <el-tag
          v-if="ws.stackMetadata && ws.stackMetadata.isXyCalibrated"
          size="small"
          type="success"
          class="meta-tag"
        >
          {{ $t('sbfsem.metaCalibrated') }}
        </el-tag>
        <el-tag
          v-else-if="ws.stackMetadata && ws.stackMetadata.xySource === 'default'"
          size="small"
          type="info"
          class="meta-tag"
        >
          {{ $t('sbfsem.metaDefault') }}
        </el-tag>
        <p v-if="scaleResolutionHint" class="meta-hint meta-hint-inline">{{ scaleResolutionHint }}</p>
      </el-descriptions-item>
      <el-descriptions-item :label="$t('sbfsem.metaZSpacing')">
        {{ ws.calibrationText.z }}
        <el-tag
          v-if="ws.stackMetadata && ws.stackMetadata.zSource === 'z_extent'"
          size="small"
          type="success"
          class="meta-tag"
        >
          {{ $t('sbfsem.metaAutoCalc') }}
        </el-tag>
        <el-tag
          v-else-if="ws.stackMetadata && ws.stackMetadata.zSource === 'default'"
          size="small"
          type="info"
          class="meta-tag"
        >
          {{ $t('sbfsem.metaDefault') }}
        </el-tag>
      </el-descriptions-item>
    </el-descriptions>

    <el-divider content-position="left">{{ $t('sbfsem.metaEditTitle') }}</el-divider>

    <el-form label-position="top" class="sbfsem-side-form" @submit.prevent>
      <el-form-item :label="$t('sbfsem.metaScaleImage')">
        <div class="scale-image-row">
          <el-upload
            :show-file-list="false"
            accept=".png,.jpg,.jpeg,.tif,.tiff,.bmp"
            :disabled="!ws.stackInfo || ws.stackMetadataUploading"
            :http-request="handleScaleImageUpload"
          >
            <el-button size="small" :loading="ws.stackMetadataUploading">
              {{ $t('sbfsem.metaUploadScale') }}
            </el-button>
          </el-upload>
          <el-button
            size="small"
            :disabled="!scaleImageUrl"
            @click="openCalibrationDialog"
          >
            {{ $t('sbfsem.metaTwoPoint') }}
          </el-button>
        </div>
        <div v-if="scaleImageUrl" class="scale-thumb-wrap" @click="openCalibrationDialog">
          <img :src="scaleImageUrl" alt="" class="scale-thumb" />
        </div>
        <p v-else class="meta-hint">{{ $t('sbfsem.metaScaleHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('sbfsem.metaVoxelXy')">
        <el-input-number
          v-model="ws.stackMetadataForm.pixelUm"
          :min="0"
          :step="0.001"
          :precision="6"
          controls-position="right"
          :disabled="!ws.stackInfo"
          class="full-width-input"
        />
        <p class="meta-hint">{{ $t('sbfsem.metaVoxelXyHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('sbfsem.metaVoxelZ')">
        <el-input-number
          v-model="ws.stackMetadataForm.sliceZUm"
          :min="0"
          :step="0.001"
          :precision="6"
          controls-position="right"
          :disabled="!ws.stackInfo"
          class="full-width-input"
        />
        <p class="meta-hint">{{ $t('sbfsem.metaVoxelZHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('sbfsem.metaCalibrationSliceCount')">
        <el-input-number
          v-model="ws.stackMetadataForm.calibrationSliceCount"
          :min="1"
          :step="1"
          :precision="0"
          controls-position="right"
          :disabled="!ws.stackInfo"
          class="full-width-input"
        />
        <p class="meta-hint">{{ $t('sbfsem.metaCalibrationSliceCountHint') }}</p>
      </el-form-item>

      <el-form-item :label="$t('sbfsem.metaZExtent')">
        <el-input-number
          v-model="ws.stackMetadataForm.zExtentUm"
          :min="0"
          :step="0.1"
          :precision="4"
          controls-position="right"
          :disabled="!ws.stackInfo"
          class="full-width-input"
        />
        <p class="meta-hint">{{ $t('sbfsem.metaZExtentHint') }}</p>
      </el-form-item>

      <div class="tab-action-row">
        <el-button
          type="primary"
          size="small"
          :disabled="!ws.stackInfo"
          :loading="ws.stackMetadataSaving"
          @click="ws.saveStackMetadata"
        >
          {{ $t('sbfsem.metaSave') }}
        </el-button>
        <el-button
          size="small"
          :disabled="!ws.stackInfo"
          @click="ws.resetStackMetadataForm"
        >
          {{ $t('sbfsem.metaReset') }}
        </el-button>
      </div>
    </el-form>

    <el-dialog
      v-model="calibrationDialogVisible"
      :title="$t('sbfsem.metaCalibDialogTitle')"
      width="min(92vw, 960px)"
      destroy-on-close
      append-to-body
      class="scale-calib-dialog"
    >
      <ScaleBarPicker
        v-if="calibrationDialogVisible && scaleImageUrl"
        :image-url="calibrationImageUrl"
        @change="onEndpointChange"
      />
      <el-alert
        v-else
        type="warning"
        :closable="false"
        :title="$t('sbfsem.metaCalibNoImage')"
      />
      <el-form label-width="100px" class="endpoint-form">
        <el-form-item :label="$t('scaleBarPicker.realLengthLabel')">
          <el-input-number
            v-model="endpointRealUm"
            :min="0.001"
            :step="1"
            controls-position="right"
          />
          <span class="unit-suffix">μm</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="calibrationDialogVisible = false">
          {{ $t('common.actions.cancel') }}
        </el-button>
        <el-button
          type="primary"
          :loading="ws.stackMetadataSaving"
          @click="applyCalibration"
        >
          {{ $t('scaleBarPicker.applyWithEndpoint') }}
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import ScaleBarPicker from '../../../components/image/ScaleBarPicker.vue'

export default {
  name: 'SbfsemStackMetadataPanel',
  components: { ScaleBarPicker },
  inject: ['ws'],
  data () {
    return {
      calibrationDialogVisible: false,
      endpointPixelLength: null,
      endpointPreviewWidth: null,
      endpointRealUm: 10
    }
  },
  computed: {
    /**
     * File names of uploaded slices not merged into the stack because their slice numbers are referenced by masks or alignment
     */
    pendingSlices () {
      return (this.ws.stackInfo && this.ws.stackInfo.pendingSlices) || []
    },
    /**
     * Preview of pending slice names (up to 3)
     */
    pendingSlicesPreview () {
      const names = this.pendingSlices.slice(0, 3).join(', ')
      return this.pendingSlices.length > 3 ? `${names}…` : names
    },
    /**
     * Current stack metadata (local patch first, falling back to stackInfo.metadata)
     */
    resolvedMetadata () {
      return this.ws.stackMetadata
        || (this.ws.stackInfo && this.ws.stackInfo.metadata)
        || null
    },
    /**
     * Display text for the number of uploaded slices
     */
    uploadedSliceCountText () {
      const meta = this.resolvedMetadata
      const uploaded = meta && meta.uploadedSliceCount != null
        ? meta.uploadedSliceCount
        : (this.ws.stackInfo && this.ws.stackInfo.sliceCount)
      return uploaded != null ? String(uploaded) : '—'
    },
    /**
     * Side panel thumbnail preview URL (moderate width, shown in full)
     */
    scaleImageUrl () {
      return this.buildScalePreviewUrl(640)
    },
    /**
     * Large preview for the calibration dialog so the scale bar is clearly visible
     */
    calibrationImageUrl () {
      return this.buildScalePreviewUrl(1800)
    },
    /**
     * Conversion note when the reference image and slice resolutions differ
     */
    scaleResolutionHint () {
      const meta = this.resolvedMetadata
      if (!meta) {
        return ''
      }
      const refW = Number(meta.scaleImageWidth || 0)
      const sliceW = Number(meta.sliceNativeWidth || 0)
      if (!refW || !sliceW || refW === sliceW) {
        return ''
      }
      return this.$t('sbfsem.metaScaleResolutionHint', { refW, sliceW })
    }
  },
  methods: {
    /**
     * Build the dynamic preview URL of the scale bar reference image
     * @param {number} maxWidth - maximum preview width
     */
    buildScalePreviewUrl (maxWidth) {
      const meta = this.resolvedMetadata
      const hasScale = meta && (
        meta.scaleImagePath
        || meta.scaleImagePreviewUrl
        || meta.scaleImageUrl
        || meta.scale_image_path
      )
      if (!hasScale) {
        return ''
      }
      const stackId = this.ws.stackId
      const display = this.ws.displayParams || {}
      if (stackId && this.$api && this.$api.sbfsem) {
        return this.$api.sbfsem.forStack(stackId).stack.buildScalePreviewUrl({
          maxWidth,
          low: display.low,
          high: display.high,
          gamma: display.gamma,
          sharpen: display.sharpen,
          mode: display.mode
        })
      }
      const raw = meta.scaleImagePreviewUrl || meta.scaleImageUrl || meta.scale_image_url || ''
      if (!raw) {
        return ''
      }
      let url = raw
      if (this.$mediaUrl && !String(raw).startsWith('blob:')) {
        url = this.$mediaUrl(raw)
      }
      const bust = meta._cacheBust || ''
      if (!bust || String(url).startsWith('blob:')) {
        return url
      }
      const join = url.includes('?') ? '&' : '?'
      return `${url}${join}t=${bust}`
    },
    /**
     * Custom upload of the scale bar reference image
     * @param {Object} options - el-upload http-request options
     */
    handleScaleImageUpload (options) {
      this.ws.uploadStackScaleImage(options.file)
        .then(() => {
          if (options.onSuccess) {
            options.onSuccess()
          }
        })
        .catch((err) => {
          if (options.onError) {
            options.onError(err)
          }
        })
    },
    openCalibrationDialog () {
      if (!this.scaleImageUrl) {
        this.$message.warning(this.$t('sbfsem.metaCalibNoImage'))
        return
      }
      const meta = this.ws.stackMetadata || {}
      if (meta.scaleBarRealLength != null) {
        this.endpointRealUm = Number(meta.scaleBarRealLength)
      }
      this.calibrationDialogVisible = true
    },
    onEndpointChange ({ pixel_length: px, natural_width: nw }) {
      if (px && px > 0) {
        this.endpointPixelLength = px
      } else if (!px) {
        this.endpointPixelLength = null
      }
      if (nw && nw > 0) {
        this.endpointPreviewWidth = nw
      }
    },
    applyCalibration () {
      const um = this.endpointRealUm
      if (um == null || um <= 0) {
        this.$message.warning(this.$t('scaleBarPicker.realLengthRequired'))
        return
      }
      if (!this.endpointPixelLength || this.endpointPixelLength <= 0) {
        this.$message.warning(this.$t('scaleBarPicker.needTwoPoints'))
        return
      }
      this.ws.applyStackScaleCalibration({
        scale_bar_pixel_length: this.endpointPixelLength,
        scale_bar_real_length: um,
        scale_bar_unit: 'μm',
        display_preview_width: this.endpointPreviewWidth
      })
        .then((ok) => {
          if (ok) {
            this.calibrationDialogVisible = false
          }
        })
    }
  }
}
</script>

<style scoped>
.sbfsem-stack-metadata {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.meta-tag {
  margin-left: 8px;
  vertical-align: middle;
}

.scale-image-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.scale-thumb-wrap {
  margin-top: 4px;
  width: 100%;
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 6px;
  background: var(--em-bg-field, rgba(3, 8, 13, 0.72));
  border: 1px solid var(--em-border, #e2e8f0);
  border-radius: 6px;
  cursor: pointer;
  box-sizing: border-box;
}

.scale-thumb {
  display: block;
  max-width: 100%;
  width: auto;
  height: auto;
  max-height: 280px;
  object-fit: contain;
}

.pending-slices-alert {
  margin-bottom: 10px;
}

.meta-hint {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--em-text-muted);
  line-height: 1.45;
}

.meta-hint-inline {
  margin-top: 6px;
}

.full-width-input {
  width: 100%;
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
