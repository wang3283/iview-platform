<template>
  <div class="download-page">
    <div class="em-page-title">{{ $t('download.title') }}</div>
    <el-alert type="info" show-icon :closable="false" class="hint">
      {{ $t('download.hint') }}
    </el-alert>

    <el-row :gutter="16" class="download-layout">
      <!-- Left: project + upload batches -->
      <el-col :xs="24" :lg="16">
        <el-card shadow="never" class="em-card panel-card batch-card">
          <template #header>
            <div class="batch-head">
              <span>{{ $t('download.batchSection') }}</span>
              <div v-if="selectedProjectId && batchTotal" class="batch-actions">
                <el-button size="small" link @click="selectPageBatches">
                  {{ $t('download.batchSelectPage') }}
                </el-button>
                <el-button size="small" link @click="selectAllFilteredBatches">
                  {{ $t('download.batchSelectFiltered') }}
                </el-button>
                <el-button size="small" link @click="clearBatchSelection">
                  {{ $t('download.batchClear') }}
                </el-button>
              </div>
            </div>
          </template>

          <div class="project-bar">
            <label class="project-bar-label">{{ $t('download.selectProject') }}</label>
            <el-select
              v-model="selectedProjectId"
              filterable
              remote
              clearable
              :remote-method="searchProjects"
              :loading="projectLoading"
              :placeholder="$t('download.projectPlaceholder')"
              class="project-select"
              @change="onProjectChange"
            >
              <el-option
                v-for="item in projectOptions"
                :key="item.project_id"
                :label="projectOptionLabel(item)"
                :value="item.project_id"
              />
            </el-select>
            <p v-if="batchInfo" class="project-summary">
              {{ $t('download.projectSummary', {
                images: batchInfo.total_images || 0,
                batches: batchInfo.batch_total != null ? batchInfo.batch_total : (batchInfo.batches || []).length
              }) }}
            </p>
          </div>

          <el-empty
            v-if="!selectedProjectId"
            :description="$t('download.emptyProject')"
          />
          <template v-else>
            <div class="batch-filters">
              <el-input
                v-model="batchKeyword"
                clearable
                size="small"
                :placeholder="$t('download.filterKeyword')"
                class="filter-item filter-keyword"
                @keyup.enter="onBatchFilterChange"
                @clear="onBatchFilterChange"
              />
              <el-select
                v-model="batchLegacy"
                size="small"
                clearable
                :placeholder="$t('download.filterLegacy')"
                class="filter-item"
                @change="onBatchFilterChange"
              >
                <el-option :label="$t('download.legacyAll')" value="all" />
                <el-option :label="$t('download.legacyNo')" value="formal" />
                <el-option :label="$t('download.legacyYes')" value="legacy" />
              </el-select>
              <el-select
                v-model="batchHasLabels"
                size="small"
                clearable
                :placeholder="$t('download.filterLabels')"
                class="filter-item"
                @change="onBatchFilterChange"
              >
                <el-option :label="$t('download.labelsAll')" :value="null" />
                <el-option :label="$t('download.labelsYes')" :value="true" />
                <el-option :label="$t('download.labelsNo')" :value="false" />
              </el-select>
              <el-select
                v-model="batchSource"
                size="small"
                clearable
                :placeholder="$t('download.filterSource')"
                class="filter-item"
                @change="onBatchFilterChange"
              >
                <el-option :label="$t('download.sourceFiles')" value="files" />
                <el-option :label="$t('download.sourceZip')" value="zip" />
                <el-option :label="$t('download.sourceMixed')" value="mixed" />
              </el-select>
              <el-button size="small" @click="onBatchFilterChange">
                {{ $t('download.filterApply') }}
              </el-button>
            </div>

            <el-empty
              v-if="!batchLoading && !batches.length"
              :description="$t('download.emptyBatch')"
            />
            <el-table
              v-else
              ref="batchTable"
              v-loading="batchLoading"
              :data="batches"
              stripe
              size="small"
              row-key="batch_id"
              :default-sort="{ prop: batchSortBy, order: batchSortOrder }"
              @selection-change="onBatchSelectionChange"
              @sort-change="onBatchSortChange"
            >
              <el-table-column type="selection" width="42" reserve-selection />
              <el-table-column
                prop="batch_label"
                :label="$t('download.colBatch')"
                min-width="160"
                show-overflow-tooltip
                sortable="custom"
              />
              <el-table-column
                prop="created_at"
                :label="$t('download.colTime')"
                width="158"
                sortable="custom"
              >
                <template #default="scope">
                  {{ formatDt(scope.row.created_at) }}
                </template>
              </el-table-column>
              <el-table-column
                prop="image_count"
                :label="$t('download.colCount')"
                width="88"
                align="right"
                sortable="custom"
              />
              <el-table-column
                prop="labeled_count"
                :label="$t('download.colLabeled')"
                width="88"
                align="right"
                sortable="custom"
              />
              <el-table-column :label="$t('download.colUploader')" min-width="110" show-overflow-tooltip>
                <template #default="scope">
                  {{ scope.row.creator_full_name || scope.row.creator_username || scope.row.creator_id || '-' }}
                </template>
              </el-table-column>
              <el-table-column :label="$t('download.colSource')" width="80">
                <template #default="scope">
                  {{ sourceLabel(scope.row.source_mode) }}
                </template>
              </el-table-column>
              <el-table-column :label="$t('download.colLegacy')" width="96">
                <template #default="scope">
                  {{ scope.row.is_legacy ? $t('download.legacyYes') : $t('download.legacyNo') }}
                </template>
              </el-table-column>
              <el-table-column :label="$t('download.colActions')" width="88" fixed="right">
                <template #default="scope">
                  <el-button
                    size="small"
                    link
                    type="primary"
                    :disabled="!scope.row.image_count || exporting"
                    @click="onDownload([scope.row.batch_id])"
                  >
                    {{ $t('download.batchDownloadOne') }}
                  </el-button>
                </template>
              </el-table-column>
            </el-table>

            <div v-if="batchTotal > 0" class="batch-pager">
              <span class="em-muted pager-summary">
                {{ $t('download.batchSelected', { count: selectedBatchIds.length }) }}
              </span>
              <el-pagination
                v-model:current-page="batchPage"
                v-model:page-size="batchPageSize"
                :page-sizes="[10, 20, 50, 100]"
                :total="batchTotal"
                layout="total, sizes, prev, pager, next"
                size="small"
                @current-change="loadBatches"
                @size-change="onBatchPageSizeChange"
              />
            </div>
          </template>
        </el-card>
      </el-col>

      <!-- Right: download options -->
      <el-col :xs="24" :lg="8">
        <el-card shadow="never" class="em-card panel-card options-card">
          <template #header>
            <span>{{ $t('download.optionsTitle') }}</span>
          </template>
          <el-radio-group v-model="mode" class="mode-group">
            <el-radio value="unified">
              <span class="mode-title">{{ $t('download.modeUnified') }}</span>
              <span class="mode-desc">{{ $t('download.modeUnifiedDesc') }}</span>
            </el-radio>
            <el-radio value="by_batch">
              <span class="mode-title">{{ $t('download.modeByBatch') }}</span>
              <span class="mode-desc">{{ $t('download.modeByBatchDesc') }}</span>
            </el-radio>
          </el-radio-group>
          <el-checkbox v-model="includeMetadata" class="meta-check">
            {{ $t('download.includeMetadata') }}
          </el-checkbox>
          <el-checkbox v-model="includeAnnotations" class="meta-check">
            {{ $t('download.includeAnnotations') }}
          </el-checkbox>
          <el-select
            v-if="includeAnnotations"
            v-model="annotationFormat"
            size="small"
            class="format-select"
          >
            <el-option label="LabelMe JSON" value="labelme" />
            <el-option label="COCO JSON" value="coco" />
            <el-option label="YOLO-seg TXT" value="yolo" />
          </el-select>
          <el-button
            type="primary"
            class="download-btn"
            :loading="exporting"
            :disabled="!canBulkDownload"
            @click="onDownload()"
          >
            {{ exporting ? $t('download.downloading') : downloadBtnLabel }}
          </el-button>
          <p class="em-muted tip-text">{{ $t('download.downloadAllBatches') }}</p>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script>
import { openBlobDownload } from '../../utils/download.js'

export default {
  name: 'DownloadPage',
  data () {
    return {
      projectLoading: false,
      projectOptions: [],
      selectedProjectId: '',
      batchLoading: false,
      batchInfo: null,
      selectedBatchIds: [],
      mode: 'unified',
      includeMetadata: true,
      includeAnnotations: false,
      annotationFormat: 'labelme',
      exporting: false,
      batchKeyword: '',
      batchLegacy: '',
      batchHasLabels: null,
      batchSource: '',
      batchPage: 1,
      batchPageSize: 20,
      batchTotal: 0,
      batchSortBy: 'created_at',
      batchSortOrder: 'descending'
    }
  },
  computed: {
    batches () {
      return (this.batchInfo && this.batchInfo.batches) || []
    },
    canBulkDownload () {
      return this.selectedProjectId
        && this.batchInfo
        && (this.batchInfo.total_images || 0) > 0
        && !this.exporting
    },
    downloadBtnLabel () {
      if (this.selectedBatchIds.length) {
        return this.$t('download.downloadSelected', { count: this.selectedBatchIds.length })
      }
      return this.$t('download.downloadBtn')
    }
  },
  mounted () {
    this.searchProjects('')
  },
  methods: {
    projectOptionLabel (item) {
      const name = item.project_name || item.project_id
      const count = item.image_count != null ? ` (${item.image_count})` : ''
      return `${name}${count}`
    },
    formatDt (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').slice(0, 16)
    },
    sourceLabel (mode) {
      const key = {
        files: 'download.sourceFiles',
        zip: 'download.sourceZip',
        mixed: 'download.sourceMixed'
      }[(mode || 'files').toLowerCase()]
      return key ? this.$t(key) : mode
    },
    batchQueryParams (overrides) {
      const params = {
        page: this.batchPage,
        page_size: this.batchPageSize,
        sort_by: this.batchSortBy,
        sort_order: this.batchSortOrder === 'ascending' ? 'asc' : 'desc',
        keyword: this.batchKeyword || undefined,
        legacy: this.batchLegacy || undefined,
        source_mode: this.batchSource || undefined
      }
      if (this.batchHasLabels === true || this.batchHasLabels === false) {
        params.has_labels = this.batchHasLabels
      }
      return Object.assign(params, overrides || {})
    },
    searchProjects (query) {
      this.projectLoading = true
      this.$api.download.listProjects({
        keyword: query || undefined,
        page: 1,
        page_size: 50
      }).then((resp) => {
        const data = resp && resp.data
        this.projectOptions = (data && data.items) || []
      }).finally(() => {
        this.projectLoading = false
      })
    },
    onProjectChange (projectId) {
      this.batchInfo = null
      this.batchTotal = 0
      this.batchPage = 1
      this.selectedBatchIds = []
      if (this.$refs.batchTable) {
        this.$refs.batchTable.clearSelection()
      }
      if (!projectId) return
      this.loadBatches()
    },
    loadBatches () {
      if (!this.selectedProjectId) return
      this.batchLoading = true
      this.$api.download.listBatches(this.selectedProjectId, this.batchQueryParams())
        .then((resp) => {
          const data = (resp && resp.data) || {}
          this.batchInfo = data
          this.batchTotal = data.batch_total != null ? data.batch_total : (data.batches || []).length
        })
        .finally(() => {
          this.batchLoading = false
        })
    },
    onBatchFilterChange () {
      this.batchPage = 1
      this.loadBatches()
    },
    onBatchPageSizeChange () {
      this.batchPage = 1
      this.loadBatches()
    },
    onBatchSortChange ({ prop, order }) {
      if (!prop || !order) {
        this.batchSortBy = 'created_at'
        this.batchSortOrder = 'descending'
      } else {
        this.batchSortBy = prop
        this.batchSortOrder = order
      }
      this.batchPage = 1
      this.loadBatches()
    },
    onBatchSelectionChange (rows) {
      this.selectedBatchIds = (rows || []).map((r) => r.batch_id).filter(Boolean)
    },
    selectPageBatches () {
      const table = this.$refs.batchTable
      if (!table) return
      this.batches.forEach((row) => {
        table.toggleRowSelection(row, true)
      })
    },
    selectAllFilteredBatches () {
      if (!this.selectedProjectId) return
      const total = this.batchTotal || 0
      if (total > 200) {
        this.$message.warning(this.$t('download.message.selectTooMany'))
        return
      }
      this.batchLoading = true
      this.$api.download.listBatches(
        this.selectedProjectId,
        this.batchQueryParams({ page: 1, page_size: Math.max(total, 1) })
      ).then((resp) => {
        const items = ((resp && resp.data && resp.data.batches) || [])
        const table = this.$refs.batchTable
        if (!table) return
        items.forEach((row) => {
          table.toggleRowSelection(row, true)
        })
        this.$message.success(this.$t('download.message.selectedFiltered', { count: items.length }))
      }).finally(() => {
        this.batchLoading = false
      })
    },
    clearBatchSelection () {
      const table = this.$refs.batchTable
      if (table) table.clearSelection()
      this.selectedBatchIds = []
    },
    onDownload (batchIdsOverride) {
      if (!this.selectedProjectId) {
        this.$message.warning(this.$t('download.message.selectProjectFirst'))
        return
      }
      const batchIds = Array.isArray(batchIdsOverride)
        ? batchIdsOverride
        : (this.selectedBatchIds.length ? [...this.selectedBatchIds] : undefined)
      this.exporting = true
      const payload = {
        project_id: this.selectedProjectId,
        mode: this.mode,
        include_metadata: this.includeMetadata,
        include_annotations: this.includeAnnotations,
        annotation_format: this.annotationFormat
      }
      if (batchIds && batchIds.length) {
        payload.batch_ids = batchIds
      }
      const stamp = new Date().toISOString().replace(/[:T]/g, '-').slice(0, 19)
      const filename = `emview-download-${stamp}.zip`
      this.$api.download.exportImages(payload)
        .then((resp) => {
          const blob = resp && resp.data
          const headers = (resp && resp.headers) || {}
          const count = headers['x-emview-download-images'] || '?'
          const skipped = headers['x-emview-download-skipped'] || '0'
          if (openBlobDownload(blob, filename)) {
            this.$message.success(this.$t('download.message.success', {
              count,
              skipped
            }))
          }
        })
        .catch((err) => {
          const detail = err && err.response && err.response.data
          let msg = this.$t('download.message.failed')
          if (detail instanceof Blob) {
            detail.text().then((text) => {
              try {
                const parsed = JSON.parse(text)
                if (parsed && parsed.message) msg = parsed.message
              } catch (e) { /* ignore */ }
              this.$message.error(msg)
            })
            return
          }
          if (detail && detail.message) msg = detail.message
          this.$message.error(msg)
        })
        .finally(() => {
          this.exporting = false
        })
    }
  }
}
</script>

<style scoped>
.download-page {
  padding-bottom: 48px;
}

.hint {
  margin-bottom: 16px;
}

.download-layout {
  align-items: flex-start;
}

.panel-card {
  margin-bottom: 16px;
}

.batch-card {
  min-height: 420px;
}

.options-card {
  margin-bottom: 16px;
}

@media (min-width: 992px) {
  .options-card {
    position: sticky;
    top: 16px;
  }
}

.project-bar {
  margin-bottom: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--em-border-base);
}

.project-bar-label {
  display: block;
  margin-bottom: 8px;
  font-size: var(--em-font-sm);
  font-weight: 600;
  color: var(--em-text-secondary);
}

.project-select {
  width: 100%;
}

.project-summary {
  margin: 8px 0 0;
  font-size: var(--em-font-sm);
  color: var(--em-text-secondary);
}

.mode-group {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 12px;
}

.mode-group :deep(.el-radio) {
  align-items: flex-start;
  height: auto;
  white-space: normal;
}

.mode-title {
  display: block;
  font-weight: 600;
  color: var(--em-text-primary);
}

.mode-desc {
  display: block;
  margin-top: 2px;
  font-size: var(--em-font-sm);
  color: var(--em-text-secondary);
}

.meta-check {
  display: block;
  margin: 16px 0 8px;
}

.format-select {
  width: 100%;
  margin-bottom: 12px;
}

.download-btn {
  width: 100%;
}

.tip-text {
  margin: 10px 0 0;
  font-size: var(--em-font-sm);
  line-height: 1.5;
}

.batch-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.batch-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  justify-content: flex-end;
}

.batch-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
  align-items: center;
}

.filter-item {
  width: 132px;
}

.filter-keyword {
  width: 180px;
  flex: 1;
  min-width: 160px;
}

.batch-pager {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 12px;
  flex-wrap: wrap;
}

.pager-summary {
  font-size: var(--em-font-sm);
}

@media (max-width: 767px) {
  .project-select {
    width: 100%;
  }

  .filter-item,
  .filter-keyword {
    width: 100%;
    max-width: none;
    min-width: 0;
    flex: 1 1 100%;
  }

  .batch-head {
    flex-direction: column;
    align-items: stretch;
    gap: 8px;
  }

  .batch-actions {
    justify-content: flex-start;
  }

  .batch-pager {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
