<template>
  <div class="sbfsem-tab-panel">
    <el-alert
      v-if="!ws.stackWritable"
      type="warning"
      :closable="false"
      show-icon
      class="demo-readonly-alert"
      :title="$t('common.demoReadonly.tip')"
    />
    <SbfsemTabSection
      :title="$t('sbfsem.tabs.alignment.sectionTitle')"
      :subtitle="$t('sbfsem.tabs.alignment.subtitle')"
    >
      <el-form v-if="ws.stackWritable" label-position="top" class="sbfsem-side-form">
        <el-form-item :label="$t('sbfsem.tabs.alignment.strategy')">
          <el-radio-group v-model="ws.alignmentComputeMethod" class="alignment-strategy-group">
            <el-radio value="smart">{{ $t('sbfsem.tabs.alignment.strategySmart') }}</el-radio>
            <el-radio value="pairwise-gradient">{{ $t('sbfsem.tabs.alignment.strategyPairwise') }}</el-radio>
            <el-radio value="reference-gradient">{{ $t('sbfsem.tabs.alignment.strategyReference') }}</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.alignment.targetWidth')">
          <el-radio-group v-model="ws.alignmentTargetWidth" size="small">
            <el-radio-button :value="512">512</el-radio-button>
            <el-radio-button :value="1024">1024</el-radio-button>
            <el-radio-button :value="1600">1600</el-radio-button>
          </el-radio-group>
          <p class="field-hint">{{ $t('sbfsem.tabs.alignment.targetWidthHint') }}</p>
        </el-form-item>
      </el-form>
      <div v-if="ws.stackWritable" class="tab-action-row tab-action-row--2col">
        <el-button
          type="primary"
          :loading="ws.isAlignmentJobRunning"
          :disabled="!ws.stackInfo || ws.isAlignmentJobRunning"
          @click="ws.runSelectedAlignmentCompute"
        >
          {{ $t('sbfsem.tabs.alignment.startCompute') }}
        </el-button>
        <el-button :disabled="!ws.alignmentInfo || ws.isAlignmentJobRunning" @click="ws.resetAlignment">
          {{ $t('sbfsem.tabs.alignment.reset') }}
        </el-button>
      </div>
      <div v-if="ws.alignmentJob.active" class="alignment-progress">
        <div class="alignment-progress-title">{{ ws.alignmentJobTypeLabel }}</div>
        <el-progress :percentage="ws.alignmentJob.percent" :status="ws.alignmentProgressStatus" />
        <p class="field-hint">
          {{ ws.alignmentJob.message }}, {{ ws.alignmentJob.current }} / {{ ws.alignmentJob.total }}
        </p>
      </div>
      <el-alert
        v-if="ws.isAlignmentJobRunning"
        type="info"
        :closable="false"
        show-icon
        class="alignment-alert alignment-background-alert"
        :title="$t('sbfsem.alignmentJob.backgroundHint')"
      />
      <el-alert
        v-if="ws.alignmentQualityText"
        class="alignment-alert"
        :type="ws.alignmentQualityType"
        :closable="false"
        :title="ws.alignmentQualityText"
        show-icon
      />
    </SbfsemTabSection>

    <SbfsemTabSection v-if="ws.alignmentInfo" :title="$t('sbfsem.tabs.alignment.resultTitle')" compact>
      <el-descriptions :column="1" border size="small" class="sbfsem-descriptions">
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.status')">
          {{ ws.alignmentInfo.enabled ? $t('sbfsem.tabs.alignment.statusEnabled') : $t('sbfsem.tabs.alignment.statusDisabled') }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.method')">{{ ws.alignmentMethodText }}</el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.sliceCount')">
          {{ ws.alignmentInfo.transforms ? ws.alignmentInfo.transforms.length : 0 }}
        </el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.currentShift')">{{ ws.currentAlignmentShiftText }}</el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.meanConfidence')">{{ ws.alignmentMeanScoreText }}</el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.largeJumps')">{{ ws.alignmentJumpStatsText }}</el-descriptions-item>
        <el-descriptions-item :label="$t('sbfsem.tabs.alignment.breaksLabel')">
          {{ ws.alignmentBreakText || $t('sbfsem.tabs.alignment.breaksNone') }}
        </el-descriptions-item>
      </el-descriptions>
      <el-form v-if="ws.hasAlignmentTransforms" label-position="top" class="sbfsem-side-form alignment-display-switch">
        <el-form-item :label="$t('sbfsem.tabs.alignment.alignedDisplay')">
          <el-switch
            v-model="ws.displayParams.aligned"
            :active-text="$t('sbfsem.tabs.common.switchOn')"
            :inactive-text="$t('sbfsem.tabs.common.switchOff')"
            :disabled="!ws.stackWritable"
            @change="ws.handleAlignedChange"
          />
        </el-form-item>
      </el-form>
      <div
        v-if="ws.hasAlignmentTransforms && !ws.alignedPreviewCache.complete"
        class="aligned-preview-cache-block"
      >
        <div class="aligned-preview-cache-title">{{ $t('sbfsem.alignedPreviewCache.title') }}</div>
        <el-progress
          :percentage="alignedPreviewPercent"
          :status="ws.alignedPreviewCache.building ? undefined : 'warning'"
          :stroke-width="8"
        />
        <p class="field-hint">{{ alignedPreviewHint }}</p>
        <el-button
          v-if="!ws.alignedPreviewCache.building"
          size="small"
          type="primary"
          plain
          @click="ws.refreshAlignedPreviewCacheStatus"
        >
          {{ $t('sbfsem.alignedPreviewCache.rebuild') }}
        </el-button>
      </div>
      <p
        v-else-if="ws.hasAlignmentTransforms && ws.alignedPreviewCache.complete"
        class="field-hint aligned-preview-cache-ready"
      >
        {{ $t('sbfsem.alignedPreviewCache.ready', {
          count: ws.alignedPreviewCache.cachedSlices
        }) }}
      </p>
    </SbfsemTabSection>

    <SbfsemTabSection
      v-if="ws.stackWritable && ws.hasAlignmentTransforms"
      :title="$t('sbfsem.tabs.alignment.manualTune')"
      compact
      plain
      collapsible
      default-collapsed
    >
      <div class="compact-meta">{{ $t('sbfsem.tabs.alignment.currentSlice', { slice: ws.sliceIndex + 1 }) }}</div>
      <el-form label-position="top" class="sbfsem-side-form">
        <div class="form-grid-2">
          <el-form-item :label="$t('sbfsem.tabs.alignment.shiftX')">
            <el-input-number
              v-model="ws.alignmentManualShift.shiftX"
              :step="1"
              :disabled="ws.alignmentSaving"
              controls-position="right"
              class="form-input-full"
            />
          </el-form-item>
          <el-form-item :label="$t('sbfsem.tabs.alignment.shiftY')">
            <el-input-number
              v-model="ws.alignmentManualShift.shiftY"
              :step="1"
              :disabled="ws.alignmentSaving"
              controls-position="right"
              class="form-input-full"
            />
          </el-form-item>
        </div>
      </el-form>
      <div class="alignment-nudge-grid">
        <el-button size="small" :disabled="ws.alignmentSaving" @click="ws.nudgeCurrentSliceAlignment(-10, 0)">X −10</el-button>
        <el-button size="small" :disabled="ws.alignmentSaving" @click="ws.nudgeCurrentSliceAlignment(10, 0)">X +10</el-button>
        <el-button size="small" :disabled="ws.alignmentSaving" @click="ws.nudgeCurrentSliceAlignment(0, -10)">Y −10</el-button>
        <el-button size="small" :disabled="ws.alignmentSaving" @click="ws.nudgeCurrentSliceAlignment(0, 10)">Y +10</el-button>
      </div>
      <div class="tab-action-row">
        <el-button
          type="primary"
          :loading="ws.alignmentSaving"
          @click="ws.saveCurrentSliceAlignmentShift"
        >
          {{ $t('sbfsem.tabs.alignment.saveSliceShift') }}
        </el-button>
      </div>
      <div class="subsection-divider">{{ $t('sbfsem.tabs.alignment.globalOffset') }}</div>
      <el-form label-position="top" class="sbfsem-side-form">
        <div class="form-grid-2">
          <el-form-item label="ΔX (px)">
            <el-input-number v-model="ws.alignmentGlobalOffset.offsetX" :step="1" controls-position="right" class="form-input-full" />
          </el-form-item>
          <el-form-item label="ΔY (px)">
            <el-input-number v-model="ws.alignmentGlobalOffset.offsetY" :step="1" controls-position="right" class="form-input-full" />
          </el-form-item>
        </div>
      </el-form>
      <div class="tab-action-row">
        <el-button :loading="ws.alignmentSaving" @click="ws.applyAlignmentGlobalOffset">
          {{ $t('sbfsem.tabs.alignment.applyGlobal') }}
        </el-button>
      </div>
    </SbfsemTabSection>

    <SbfsemTabSection
      :title="$t('sbfsem.tabs.alignment.orthogonalTitle')"
      :subtitle="$t('sbfsem.tabs.alignment.orthogonalSubtitle')"
      compact
      plain
      collapsible
      default-collapsed
    >
      <el-form label-position="top" class="sbfsem-side-form">
        <el-form-item :label="$t('sbfsem.tabs.alignment.compareAxis')">
          <el-radio-group v-model="ws.orthogonal.axis" class="sbfsem-radio-row" @change="ws.refreshAlignmentCompare">
            <el-radio-button value="xz">XZ</el-radio-button>
            <el-radio-button value="yz">YZ</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="ws.orthogonalPositionLabel">
          <el-slider
            v-model="ws.orthogonal.position"
            :min="0"
            :max="ws.orthogonalPositionMax"
            :step="1"
            show-input
            :disabled="!ws.stackInfo"
            @change="ws.refreshAlignmentCompare"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.alignment.sampleSlices')">
          <el-slider
            v-model="ws.displayParams.orthogonalMaxSlices"
            :min="12"
            :max="120"
            :step="4"
            show-input
            :disabled="!ws.stackInfo"
            @change="ws.refreshAlignmentCompare"
          />
        </el-form-item>
      </el-form>
      <div class="tab-action-row">
        <el-button
          type="primary"
          :disabled="!ws.stackInfo"
          :loading="ws.alignmentCompareLoading"
          @click="ws.refreshAlignmentCompare"
        >
          {{ $t('sbfsem.tabs.alignment.refreshCompare') }}
        </el-button>
      </div>
      <div
        v-if="ws.alignmentCompare.rawUrl || ws.alignmentCompare.alignedUrl || ws.alignmentCompareLoading"
        class="alignment-compare-grid"
        v-loading="ws.alignmentCompareLoading"
      >
        <div class="compare-item">
          <div class="compare-label">{{ $t('sbfsem.tabs.alignment.beforeAlign') }}</div>
          <div class="mini-preview compare-preview">
            <img
              v-if="ws.alignmentCompare.rawUrl"
              :src="ws.alignmentCompare.rawUrl"
              :alt="$t('sbfsem.tabs.alignment.compareRawAlt')"
              @load="ws.handleCompareRawLoad"
              @error="ws.handleCompareError"
            >
          </div>
        </div>
        <div class="compare-item">
          <div class="compare-label">{{ $t('sbfsem.tabs.alignment.afterAlign') }}</div>
          <div class="mini-preview compare-preview">
            <img
              v-if="ws.alignmentCompare.alignedUrl"
              :src="ws.alignmentCompare.alignedUrl"
              :alt="$t('sbfsem.tabs.alignment.compareAlignedAlt')"
              @load="ws.handleCompareAlignedLoad"
              @error="ws.handleCompareError"
            >
          </div>
        </div>
      </div>
      <p
        v-if="ws.alignmentCompare.rawUrl || ws.alignmentCompare.alignedUrl"
        class="field-hint"
      >
        {{ orthogonalZScaleNote }}
      </p>
    </SbfsemTabSection>
  </div>
</template>

<script>
import SbfsemTabSection from '../SbfsemTabSection.vue'

export default {
  name: 'AlignmentTab',
  components: { SbfsemTabSection },
  inject: ['ws'],
  computed: {
    /**
     * Orthogonal view Z scale note: physical Z/XY ratio when calibrated, illustrative stretch otherwise.
     */
    orthogonalZScaleNote () {
      const meta = this.ws.stackMetadata || (this.ws.stackInfo && this.ws.stackInfo.metadata) || {}
      const status = meta.calibrationStatus || {}
      if (status.calibrated && meta.resolvedPixelUm > 0) {
        const ratio = Number(meta.resolvedSliceZUm) / Number(meta.resolvedPixelUm)
        return this.$t('sbfsem.tabs.alignment.orthogonalToScale', { ratio: ratio.toFixed(1) })
      }
      return this.$t('sbfsem.tabs.alignment.orthogonalNotToScale')
    },
    /**
     * Alignment preview cache progress percentage.
     */
    alignedPreviewPercent () {
      const cache = this.ws.alignedPreviewCache || {}
      if (cache.complete) {
        return 100
      }
      if (cache.percent > 0) {
        return cache.percent
      }
      const total = Number(cache.sliceCount) || 0
      const done = Number(cache.cachedSlices) || 0
      if (total <= 0) {
        return 0
      }
      return Math.min(99, Math.round(done / total * 100))
    },
    /**
     * Alignment preview cache status text.
     */
    alignedPreviewHint () {
      const cache = this.ws.alignedPreviewCache || {}
      if (cache.message) {
        return cache.message
      }
      if (cache.building) {
        return this.$t('sbfsem.alignedPreviewCache.building', {
          done: cache.cachedSlices || 0,
          total: cache.sliceCount || 0
        })
      }
      return this.$t('sbfsem.alignedPreviewCache.pending', {
        done: cache.cachedSlices || 0,
        total: cache.sliceCount || 0
      })
    }
  }
}
</script>

<style scoped>
.alignment-background-alert {
  margin-top: 8px;
}

.aligned-preview-cache-title {
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 600;
}

.aligned-preview-cache-ready {
  margin-top: 8px;
}
</style>
