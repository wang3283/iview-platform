<template>
  <div
    class="stack-layout"
    :class="{
      'is-mobile': isMobileViewport,
      'is-tablet': isTabletViewport
    }"
  >
    <SbfsemViewerPanel ref="viewerPanel" />

    <aside v-if="!isMobileViewport" class="side-panel">
      <SbfsemSidePanel ref="sidePanelRef" />
    </aside>

    <el-drawer
      v-if="isMobileViewport"
      v-model="mobilePanelOpen"
      direction="btt"
      size="82%"
      class="sbfsem-mobile-panel-drawer"
      :title="$t('sbfsem.mobileControlPanel')"
    >
      <SbfsemSidePanel ref="mobileSidePanelRef" />
    </el-drawer>

    <el-button
      v-if="isMobileViewport"
      class="sbfsem-mobile-panel-fab"
      type="primary"
      round
      @click="mobilePanelOpen = true"
    >
      {{ $t('sbfsem.mobileOpenPanel') }}
    </el-button>
  </div>
</template>

<script>
import SbfsemViewerPanel from './SbfsemViewerPanel.vue'
import SbfsemSidePanel from './SbfsemSidePanel.vue'
import { viewportMixin } from '../../../utils/viewport.js'

import sbfsemDataMixin from '../mixins/sbfsemDataMixin.js'
import sbfsemComputedMixin from '../mixins/sbfsemComputedMixin.js'
import sbfsemLifecycleMixin from '../mixins/sbfsemLifecycleMixin.js'
import sbfsemWatchMixin from '../mixins/sbfsemWatchMixin.js'
import sbfsemReconstructionWatchMixin from '../mixins/sbfsemReconstructionWatchMixin.js'
import sbfsemCoreMethodsMixin from '../mixins/sbfsemCoreMethodsMixin.js'
import sbfsemSegmentMethodsMixin from '../mixins/sbfsemSegmentMethodsMixin.js'
import sbfsemReconstructionMethodsMixin from '../mixins/sbfsemReconstructionMethodsMixin.js'
import sbfsemMetadataMethodsMixin from '../mixins/sbfsemMetadataMethodsMixin.js'
import sbfsemRefsMixin from '../mixins/sbfsemRefsMixin.js'

export default {
  name: 'SbfsemWorkspace',
  components: {
    SbfsemViewerPanel,
    SbfsemSidePanel
  },
  mixins: [
    viewportMixin,
    sbfsemDataMixin,
    sbfsemComputedMixin,
    sbfsemLifecycleMixin,
    sbfsemWatchMixin,
    sbfsemReconstructionWatchMixin,
    sbfsemCoreMethodsMixin,
    sbfsemSegmentMethodsMixin,
    sbfsemReconstructionMethodsMixin,
    sbfsemMetadataMethodsMixin,
    sbfsemRefsMixin
  ],
  props: {
    stackId: {
      type: String,
      required: true
    },
    stackSwitcherOptions: {
      type: Array,
      default: () => []
    }
  },
  data() {
    return {
      mobilePanelOpen: false
    }
  },
  provide() {
    return { ws: this }
  },
  watch: {
    activeControlTab() {
      if (this.isMobileViewport) {
        this.mobilePanelOpen = true
      }
    }
  },
  methods: {
    /**
     * Switch to another slice stack project.
     * @param {string} projectId - target project ID
     */
    switchStack(projectId) {
      const pid = String(projectId || '').trim()
      if (!pid || pid === this.stackId) {
        return
      }
      this.$router.push({ path: `/sbfsem-analysis/${encodeURIComponent(pid)}` })
    }
  }
}
</script>

<!-- Workspace styles must be global: the preview area and sidebar tabs are child components, so scoped styles cannot reach .sam3-roi-shape etc. -->
<style>
@import '../styles/sbfsemWorkspace.css';
</style>
