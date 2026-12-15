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
      :title="$t('sbfsem.tabs.files.stackTitle')"
      :subtitle="stackSubtitle"
    >
      <div v-if="ws.stackWritable" class="tab-action-row">
        <el-upload
          action="#"
          :auto-upload="false"
          :show-file-list="false"
          accept=".tif,.tiff"
          :on-change="ws.handleUploadChange"
        >
          <el-button type="primary" :loading="ws.uploadLoading">
            {{ $t('sbfsem.tabs.files.uploadTiff') }}
          </el-button>
        </el-upload>
      </div>
      <div v-if="ws.stackWritable && ws.selectedSliceRows.length" class="slice-batch-bar">
        <span class="slice-batch-count">{{ $t('sbfsem.tabs.files.selectedCount', { count: ws.selectedSliceRows.length }) }}</span>
        <el-popconfirm
          :title="$t('sbfsem.tabs.files.deleteSelectedConfirm')"
          :confirm-button-text="$t('sbfsem.tabs.common.delete')"
          :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
          @confirm="ws.deleteSelectedSlices"
        >
          <template #reference>
            <el-button type="danger" size="small" plain :loading="ws.batchDeleteLoading">
              {{ $t('sbfsem.tabs.files.batchDelete') }}
            </el-button>
          </template>
        </el-popconfirm>
      </div>
    </SbfsemTabSection>

    <SbfsemTabSection :title="$t('sbfsem.tabs.files.sliceList')" compact plain>
      <div v-if="ws.stackInfo" class="em-table-scroll-wrap">
        <el-table
          ref="sliceTableRef"
          class="slice-table"
          :data="ws.sliceTableData"
          size="small"
          max-height="420"
          highlight-current-row
          row-key="name"
          :row-class-name="ws.sliceRowClassName"
          @row-click="ws.handleSliceRowClick"
          @selection-change="ws.handleSliceSelectionChange"
        >
          <el-table-column v-if="ws.stackWritable" type="selection" width="42" />
          <el-table-column prop="index" label="#" width="52" align="center" />
          <el-table-column prop="name" :label="$t('sbfsem.tabs.files.colFilename')" show-overflow-tooltip min-width="120" />
          <el-table-column v-if="ws.stackWritable" :label="$t('sbfsem.tabs.files.colActions')" width="64" align="center">
            <template #default="scope">
              <el-popconfirm
                :title="$t('sbfsem.tabs.files.deleteSliceConfirm')"
                :confirm-button-text="$t('sbfsem.tabs.common.delete')"
                :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
                @confirm="ws.deleteSlice(scope.row.name)"
              >
                <template #reference>
                  <el-button link type="danger" size="small" @click.stop>
                    {{ $t('sbfsem.tabs.common.delete') }}
                  </el-button>
                </template>
              </el-popconfirm>
            </template>
          </el-table-column>
        </el-table>
      </div>
      <el-empty v-else :description="$t('sbfsem.tabs.files.emptySlices')" :image-size="72" />
    </SbfsemTabSection>
  </div>
</template>

<script>
import SbfsemTabSection from '../SbfsemTabSection.vue'

export default {
  name: 'FilesTab',
  components: { SbfsemTabSection },
  inject: ['ws'],
  computed: {
    /**
     * Subtitle for image stack management.
     */
    stackSubtitle () {
      if (!this.ws.stackInfo) {
        return this.$t('sbfsem.tabs.files.stackEmpty')
      }
      return this.$t('sbfsem.tabs.files.stackSubtitle', {
        count: this.ws.stackInfo.sliceCount,
        current: this.ws.sliceIndex + 1
      })
    }
  }
}
</script>
