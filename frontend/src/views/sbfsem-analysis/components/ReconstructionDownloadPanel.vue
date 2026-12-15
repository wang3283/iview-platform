<template>
  <div v-if="panelVisible" class="reconstruction-download-panel">
    <p v-if="currentJobLabel" class="field-hint reconstruction-download-job">
      {{ $t('sbfsem.reconstructionDownload.currentJob', { jobName: currentJobLabel }) }}
    </p>
    <ul v-if="manifestFileLinks.length" class="reconstruction-download-files">
      <li
        v-for="item in manifestFileLinks"
        :key="item.key"
        class="reconstruction-download-file-row"
      >
        <span class="reconstruction-download-file-label">{{ item.label }}</span>
        <el-button
          link
          type="primary"
          size="small"
          @click="openFileLink(item.url)"
        >
          {{ $t('sbfsem.reconstructionDownload.openFile') }}
        </el-button>
      </li>
    </ul>
    <p v-else class="field-hint">
      {{ $t('sbfsem.reconstructionDownload.noFiles') }}
    </p>
    <div class="reconstruction-download-actions">
      <el-button
        type="primary"
        size="small"
        :loading="ws.reconstruction3d.jobExporting"
        @click="ws.exportCurrentReconstructionJob()"
      >
        {{ $t('sbfsem.reconstructionDownload.exportCurrentZip') }}
      </el-button>
      <el-button
        size="small"
        :loading="ws.reconstruction3d.historyExporting"
        :disabled="!ws.reconstruction3d.historySelected.length"
        @click="ws.exportSelectedHistoryJobs()"
      >
        {{ $t('sbfsem.reconstructionDownload.exportSelectedZip') }}
      </el-button>
      <el-button
        size="small"
        :loading="ws.reconstruction3d.labelExporting"
        @click="ws.exportCurrentLabelFormats()"
      >
        {{ $t('sbfsem.reconstructionDownload.exportLabelFormats') }}
      </el-button>
      <el-button
        size="small"
        :loading="ws.reconstruction3d.napariExporting"
        @click="ws.exportCurrentNapariPackage()"
      >
        {{ $t('sbfsem.reconstructionDownload.exportNapariZip') }}
      </el-button>
      <el-button
        size="small"
        :loading="ws.reconstruction3d.externalExporting"
        @click="ws.exportCurrentExternalToolsPackage()"
      >
        {{ $t('sbfsem.reconstructionDownload.exportExternalZip') }}
      </el-button>
    </div>
    <p class="field-hint reconstruction-download-history-hint">
      {{ $t('sbfsem.reconstructionDownload.historyHint') }}
    </p>
  </div>
</template>

<script>
export default {
  name: 'ReconstructionDownloadPanel',
  inject: ['ws'],
  computed: {
    /**
     * Whether to show the download panel.
     */
    panelVisible () {
      return Boolean(
        this.ws.reconstruction3d.lastResult ||
        String(this.ws.reconstruction3d.activeJobName || '').trim()
      )
    },
    /**
     * Display name of the current job.
     */
    currentJobLabel () {
      const active = String(this.ws.reconstruction3d.activeJobName || '').trim()
      if (active) {
        return active
      }
      const result = this.ws.reconstruction3d.lastResult || {}
      const jobName = String(result.jobName || result.job_name || '').trim()
      if (jobName) {
        return jobName
      }
      if (result.preview || this.ws.reconstruction3d.lastResult) {
        return '_preview'
      }
      return ''
    },
    /**
     * List of downloadable file links from the manifest.
     */
    manifestFileLinks () {
      const result = this.ws.reconstruction3d.lastResult
      if (!result) {
        return []
      }
      const links = []
      const seen = new Set()
      const pushLink = (key, label, url) => {
        const cleanUrl = String(url || '').trim()
        if (!cleanUrl || seen.has(cleanUrl)) {
          return
        }
        seen.add(cleanUrl)
        links.push({ key, label, url: cleanUrl })
      }
      const rootFiles = result.files || {}
      const rootFileMap = [
        ['previewGlb', this.$t('sbfsem.reconstructionDownload.filePreviewGlb')],
        ['statisticsCsv', this.$t('sbfsem.reconstructionDownload.fileStatisticsCsv')],
        ['statisticsJson', this.$t('sbfsem.reconstructionDownload.fileStatisticsJson')],
        ['labelTif', this.$t('sbfsem.reconstructionDownload.fileLabelTif')],
        ['labelsOmeZarr', this.$t('sbfsem.reconstructionDownload.fileLabelsOmeZarr')],
        ['openInNapari', this.$t('sbfsem.reconstructionDownload.fileOpenInNapari')],
        ['meshPly', this.$t('sbfsem.reconstructionDownload.fileMeshPly')],
        ['meshStl', this.$t('sbfsem.reconstructionDownload.fileMeshStl')],
        ['meshGlb', this.$t('sbfsem.reconstructionDownload.fileMeshGlb')],
        ['labelVolumeNpz', this.$t('sbfsem.reconstructionDownload.fileLabelVolume')],
        ['manifest', this.$t('sbfsem.reconstructionDownload.fileManifest')]
      ]
      rootFileMap.forEach(([field, label]) => {
        pushLink(`root-${field}`, label, rootFiles[field])
      })
      const meshes = Array.isArray(result.meshes) ? result.meshes : []
      meshes.forEach((meshItem, index) => {
        const files = meshItem.files || {}
        const labelName = meshItem.labelName || `label_${meshItem.labelId || index + 1}`
        const meshFields = [
          ['meshPly', this.$t('sbfsem.reconstructionDownload.fileMeshPly')],
          ['meshStl', this.$t('sbfsem.reconstructionDownload.fileMeshStl')],
          ['meshGlb', this.$t('sbfsem.reconstructionDownload.fileMeshGlb')]
        ]
        meshFields.forEach(([field, baseLabel]) => {
          pushLink(
            `mesh-${index}-${field}`,
            `${labelName} · ${baseLabel}`,
            files[field]
          )
        })
      })
      return links
    }
  },
  methods: {
    /**
     * Open a manifest file link in a new window.
     *
     * Parameters:
     *   url: media URL
     */
    openFileLink (url) {
      const cleanUrl = String(url || '').trim()
      if (!cleanUrl) {
        return
      }
      window.open(cleanUrl, '_blank')
    }
  }
}
</script>

<style scoped>
.reconstruction-download-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reconstruction-download-job {
  margin: 0;
}

.reconstruction-download-files {
  list-style: none;
  margin: 0;
  padding: 0;
}

.reconstruction-download-file-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 4px 0;
  border-bottom: 1px solid var(--em-border-subtle, #e2e8f0);
  font-size: 13px;
}

.reconstruction-download-file-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reconstruction-download-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.reconstruction-download-history-hint {
  margin: 0;
}
</style>
