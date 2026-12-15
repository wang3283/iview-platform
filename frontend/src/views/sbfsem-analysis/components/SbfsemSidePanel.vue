<template>
  <section class="tool-card control-panel tabbed-panel">
    <el-tabs v-model="activeControlTab" stretch>
      <el-tab-pane :label="$t('sbfsem.tabBrowse')" name="browse" lazy>
        <BrowseTab />
      </el-tab-pane>
      <el-tab-pane :label="$t('sbfsem.tabAlignment')" name="alignment" lazy>
        <AlignmentTab />
      </el-tab-pane>
      <el-tab-pane :label="$t('sbfsem.tabSegment')" name="segment" lazy>
        <SegmentTab />
      </el-tab-pane>
      <el-tab-pane :label="$t('sbfsem.tabReconstruction')" name="reconstruction" lazy>
        <ReconstructionTab />
      </el-tab-pane>
      <el-tab-pane :label="$t('sbfsem.tabFiles')" name="files" lazy>
        <FilesTab ref="filesTabRef" />
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<script>
import BrowseTab from './tabs/BrowseTab.vue'
import AlignmentTab from './tabs/AlignmentTab.vue'
import SegmentTab from './tabs/SegmentTab.vue'
import ReconstructionTab from './tabs/ReconstructionTab.vue'
import FilesTab from './tabs/FilesTab.vue'

export default {
  name: 'SbfsemSidePanel',
  components: {
    BrowseTab,
    AlignmentTab,
    SegmentTab,
    ReconstructionTab,
    FilesTab
  },
  inject: ['ws'],
  computed: {
    /**
     * Two-way bound to ws.activeControlTab.
     */
    activeControlTab: {
      get() {
        return this.ws.activeControlTab
      },
      set(value) {
        this.ws.activeControlTab = value
      }
    }
  }
}
</script>
