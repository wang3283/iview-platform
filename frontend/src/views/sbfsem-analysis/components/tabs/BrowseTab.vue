<template>
  <div class="sbfsem-tab-panel">
    <SbfsemTabSection
      :title="$t('sbfsem.tabs.browse.navTitle')"
      :subtitle="browseNavSubtitle"
    >
      <el-slider
        v-model="ws.sliceIndexDisplay"
        :min="1"
        :max="ws.maxSliceIndex + 1"
        :step="1"
        :disabled="!ws.stackInfo"
        :marks="ws.alignmentBreakMarks"
        show-input
      />
      <p v-if="ws.alignmentBreakText" class="field-hint alignment-break-hint">{{ ws.alignmentBreakText }}</p>
      <div class="cine-controls">
        <el-button-group class="cine-button-group">
          <el-button :disabled="!ws.stackInfo" @click="ws.stepSlice(-1)">{{ $t('sbfsem.tabs.browse.prevSlice') }}</el-button>
          <el-button :disabled="!ws.stackInfo" type="primary" @click="ws.togglePlayback">
            {{ ws.playing ? $t('sbfsem.tabs.browse.pause') : $t('sbfsem.tabs.browse.play') }}
          </el-button>
          <el-button :disabled="!ws.stackInfo" @click="ws.stepSlice(1)">{{ $t('sbfsem.tabs.browse.nextSlice') }}</el-button>
        </el-button-group>
      </div>
      <el-form label-position="top" class="sbfsem-side-form">
        <el-form-item :label="$t('sbfsem.tabs.browse.playbackFps')">
          <el-slider
            v-model="ws.playbackFps"
            :min="1"
            :max="12"
            :step="1"
            :disabled="!ws.stackInfo"
            show-input
            @change="ws.handlePlaybackSpeedChange"
          />
        </el-form-item>
      </el-form>
    </SbfsemTabSection>

    <SbfsemTabSection :title="$t('sbfsem.tabs.browse.stackInfo')" compact collapsible>
      <SbfsemStackMetadataPanel />
    </SbfsemTabSection>

    <SbfsemTabSection
      v-if="ws.segment.initialized"
      :title="$t('sbfsem.tabs.browse.overlayTitle')"
      compact
      collapsible
    >
      <el-switch
        v-model="ws.segment.browseShowOverlay"
        :disabled="ws.playing"
        :active-text="$t('sbfsem.tabs.common.show')"
        :inactive-text="$t('sbfsem.tabs.common.hide')"
      />
      <p class="browse-overlay-hint">
        {{ $t('sbfsem.tabs.browse.overlayHint') }}
      </p>
    </SbfsemTabSection>

    <SbfsemTabSection :title="$t('sbfsem.tabs.browse.displayTitle')" compact plain collapsible default-collapsed>
      <el-form label-position="top" class="sbfsem-side-form">
        <el-form-item :label="$t('sbfsem.tabs.browse.enhanceMode')">
          <el-radio-group v-model="ws.displayParams.mode" class="sbfsem-radio-row">
            <el-radio-button value="local">{{ $t('sbfsem.tabs.browse.enhanceLocal') }}</el-radio-button>
            <el-radio-button value="linear">{{ $t('sbfsem.tabs.browse.enhanceLinear') }}</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.browse.mainWidth')">
          <el-slider
            v-model="ws.displayParams.maxWidth"
            :min="400"
            :max="1400"
            :step="100"
            show-input
            :disabled="ws.playing"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.browse.lowPercentile')">
          <el-slider v-model="ws.displayParams.low" :min="0" :max="20" :step="0.5" show-input />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.browse.highPercentile')">
          <el-slider v-model="ws.displayParams.high" :min="80" :max="100" :step="0.5" show-input />
        </el-form-item>
        <el-form-item label="Gamma">
          <el-slider v-model="ws.displayParams.gamma" :min="0.3" :max="2" :step="0.05" show-input />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.tabs.browse.sharpen')">
          <el-slider v-model="ws.displayParams.sharpen" :min="0" :max="2" :step="0.1" show-input />
        </el-form-item>
        <el-form-item v-if="ws.hasAlignmentTransforms" :label="$t('sbfsem.tabs.browse.alignedDisplay')">
          <el-switch
            v-model="ws.displayParams.aligned"
            :active-text="$t('sbfsem.tabs.common.switchOn')"
            :inactive-text="$t('sbfsem.tabs.common.switchOff')"
            :disabled="!ws.stackWritable"
            @change="ws.handleAlignedChange"
          />
          <p class="browse-aligned-hint">
            {{ $t('sbfsem.tabs.browse.alignedHint') }}
          </p>
        </el-form-item>
      </el-form>
      <div class="tab-action-row">
        <el-button :disabled="!ws.stackInfo" @click="ws.resetDisplayParams">{{ $t('sbfsem.tabs.browse.resetParams') }}</el-button>
      </div>
    </SbfsemTabSection>
  </div>
</template>

<script>
import SbfsemTabSection from '../SbfsemTabSection.vue'
import SbfsemStackMetadataPanel from '../SbfsemStackMetadataPanel.vue'

export default {
  name: 'BrowseTab',
  components: { SbfsemTabSection, SbfsemStackMetadataPanel },
  inject: ['ws'],
  computed: {
    /**
     * Slice navigation subtitle.
     */
    browseNavSubtitle () {
      if (!this.ws.stackInfo) {
        return this.$t('sbfsem.tabs.browse.navEmpty')
      }
      return this.$t('sbfsem.tabs.browse.navSubtitle', {
        current: this.ws.sliceIndex + 1,
        total: this.ws.stackInfo.sliceCount
      })
    }
  }
}
</script>

<style scoped>
.browse-overlay-hint,
.browse-aligned-hint {
  margin: 8px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
