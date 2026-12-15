<template>
  <div class="mask-version-panel">
    <div class="mask-version-summary">
      <div class="compact-meta">
        {{ $t('sbfsem.maskVersion.fingerprint') }}:
        <code>{{ ws.reconstruction3d.maskVersions.fingerprint || '—' }}</code>
      </div>
      <div class="compact-meta">
        {{ $t('sbfsem.maskVersion.activeVersion') }}:
        {{ ws.reconstruction3d.maskVersions.activeVersionId || $t('sbfsem.maskVersion.live') }}
      </div>
      <div class="compact-meta">
        {{ $t('sbfsem.maskVersion.maskedSlices') }}:
        {{ ws.reconstruction3d.maskVersions.maskedSliceCount }}
      </div>
    </div>
    <div class="mask-version-actions">
      <el-button
        type="primary"
        size="small"
        :loading="ws.reconstruction3d.maskVersions.creating"
        @click="ws.createMaskVersionSnapshot"
      >
        {{ $t('sbfsem.maskVersion.createSnapshot') }}
      </el-button>
      <el-button
        size="small"
        :loading="ws.reconstruction3d.maskVersions.loading"
        @click="ws.loadMaskVersions"
      >
        {{ $t('sbfsem.maskVersion.refresh') }}
      </el-button>
    </div>
    <el-form label-position="top" class="sbfsem-side-form mask-version-select-form">
      <el-form-item :label="$t('sbfsem.maskVersion.reconSource')">
        <el-select
          v-model="ws.reconstruction3d.maskVersions.selectedVersionId"
          size="small"
          clearable
          class="form-input-full"
          :placeholder="$t('sbfsem.maskVersion.liveDefault')"
          @change="ws.handleMaskVersionSelectChange"
        >
          <el-option
            :label="$t('sbfsem.maskVersion.liveDefault')"
            :value="null"
          />
          <el-option
            v-for="item in ws.reconstruction3d.maskVersions.versions"
            :key="`mask-version-${item.versionId}`"
            :label="maskVersionOptionLabel(item)"
            :value="item.versionId"
          />
        </el-select>
      </el-form-item>
    </el-form>
    <el-table
      v-loading="ws.reconstruction3d.maskVersions.loading"
      :data="ws.reconstruction3d.maskVersions.versions"
      size="small"
      class="mask-version-table"
      empty-text="—"
    >
      <el-table-column
        prop="versionId"
        :label="$t('sbfsem.maskVersion.colId')"
        min-width="150"
        show-overflow-tooltip
      />
      <el-table-column
        prop="name"
        :label="$t('sbfsem.maskVersion.colName')"
        min-width="100"
        show-overflow-tooltip
      >
        <template #default="{ row }">
          {{ versionDisplayName(row) }}
        </template>
      </el-table-column>
      <el-table-column
        prop="createdAt"
        :label="$t('sbfsem.maskVersion.colTime')"
        width="150"
      >
        <template #default="{ row }">
          {{ ws.formatReconstructionJobTime(row.createdAt) }}
        </template>
      </el-table-column>
      <el-table-column
        :label="$t('sbfsem.maskVersion.colSlices')"
        width="72"
        align="center"
      >
        <template #default="{ row }">
          {{ (row.maskedSlices || []).length }}
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script>
export default {
  name: 'MaskVersionPanel',
  inject: ['ws'],
  methods: {
    /**
     * Version display name: the backend auto-snapshot name may be in another language; show it in the current language.
     *
     * Parameters:
     *   item: version catalog item
     */
    versionDisplayName (item) {
      const name = item && item.name ? String(item.name) : (item && item.versionId) || ''
      const m = name.match(/^Auto snapshot before reconstruction\s*(.*)$/)
      if (m) return this.$t('sbfsem.maskVersion.autoSnapshot', { time: m[1] }).trim()
      return name
    },
    /**
     * Format the mask version dropdown option text.
     *
     * Parameters:
     *   item: version catalog item
     */
    maskVersionOptionLabel (item) {
      const name = this.versionDisplayName(item)
      const sliceCount = (item && item.maskedSlices) ? item.maskedSlices.length : 0
      return `${name} (${sliceCount})`
    }
  }
}
</script>

<style scoped>
.mask-version-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mask-version-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.mask-version-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.mask-version-table {
  width: 100%;
}
</style>
