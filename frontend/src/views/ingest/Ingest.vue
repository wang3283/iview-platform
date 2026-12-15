<template>
  <div class="ingest-page">
    <div class="em-page-title">{{ $t('ingest.title') }}</div>

    <el-tabs v-model="pageTab" class="page-tabs">
      <el-tab-pane :label="$t('ingest.tabImageUpload')" name="image">
        <el-card class="em-card" shadow="never">
          <div class="em-section-title">{{ $t('ingest.basicSection') }}</div>
          <p class="help-text field-hint">{{ $t('ingest.basicHint') }}</p>
          <el-form :model="meta" :label-width="formLabelWidth" class="meta-form-grid">
            <el-form-item :label="$t('ingest.field.speciesCategory')" required>
              <DictCreatableSelect
                v-model="meta.sample_type_code"
                dict-type="sample_type"
                :placeholder="$t('ingest.field.speciesCategoryPh')"
                width="100%"
              />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.speciesName')">
              <el-input v-model="meta.species" :placeholder="$t('ingest.field.speciesNamePh')" />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.organ')" required>
              <OrganSelect
                v-model="meta.organ"
                :placeholder="$t('ingest.field.organPh')"
                :custom-placeholder="$t('ingest.field.organOtherPh')"
                :other-label="$t('ingest.field.organOther')"
              />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.tissue')">
              <el-input v-model="meta.tissue" :placeholder="$t('ingest.field.tissuePh')" />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.cellLevel')">
              <el-select
                v-model="meta.cell_level"
                filterable
                allow-create
                default-first-option
                clearable
                :placeholder="$t('ingest.field.cellLevelPh')"
                style="width: 100%"
              >
                <el-option
                  v-for="c in cellLevelPresets"
                  :key="c.code || c"
                  :label="c.labelKey ? $t(c.labelKey) : c"
                  :value="c.code || c"
                />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('ingest.field.microscope')" required>
              <el-select
                v-model="meta.microscope_code"
                filterable
                allow-create
                default-first-option
                clearable
                :placeholder="$t('ingest.field.microscopePh')"
                style="width: 100%"
              >
                <el-option
                  v-for="o in dictMicroscope"
                  :key="o.code"
                  :label="microscopeDictLabel(o)"
                  :value="o.code"
                />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('ingest.field.treatment')">
              <el-input v-model="meta.treatment" :placeholder="$t('ingest.field.treatmentPh')" />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.replicateId')">
              <el-input v-model="meta.replicate_id" :placeholder="$t('ingest.field.replicateIdPh')" />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.scaleReading')">
              <el-select
                v-model="meta.scale_label_um"
                filterable
                allow-create
                default-first-option
                clearable
                :placeholder="$t('ingest.field.scaleReadingPh')"
                style="width: 100%"
              >
                <el-option
                  v-for="s in scalePresets"
                  :key="s"
                  :label="`${s} μm`"
                  :value="s"
                />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('ingest.field.uploader')">
              <el-input
                v-model="meta.operator"
                :placeholder="$t('ingest.field.uploaderPh')"
              />
            </el-form-item>
            <el-form-item :label="$t('ingest.field.group')">
              <el-select
                v-model="meta.research_group_id"
                filterable
                clearable
                :placeholder="$t('ingest.field.groupPh')"
                style="width: 100%"
                @change="onResearchGroupChange"
              >
                <el-option
                  v-for="g in researchGroups"
                  :key="g.group_id"
                  :label="g.group_name"
                  :value="g.group_id"
                />
              </el-select>
            </el-form-item>
            <el-form-item :label="$t('ingest.field.project')">
              <el-select
                v-model="meta.project_id"
                filterable
                clearable
                :placeholder="$t('ingest.field.projectPh')"
                style="width: 100%"
                @change="onProjectChange"
              >
                <el-option
                  v-for="p in projects"
                  :key="p.project_id"
                  :label="p.project_name"
                  :value="p.project_id"
                />
              </el-select>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card class="em-card upload-card" shadow="never">
          <div class="em-section-title">{{ $t('ingest.selectFiles') }}</div>
          <el-alert
            v-if="isStackMicroscope"
            type="info"
            :closable="false"
            show-icon
            class="sbfsem-upload-tip"
            :title="$t('ingest.sbfsemUploadHint')"
          />
          <p v-else class="help-text">{{ $t('ingest.selectFilesHint') }}</p>
          <el-upload
            class="file-uploader"
            drag
            multiple
            :auto-upload="false"
            :file-list="fileList"
            :on-change="onFileChange"
            :on-remove="onFileRemove"
            :accept="acceptExts"
          >
            <el-icon class="upload-icon"><UploadFilled /></el-icon>
            <div class="upload-tip">{{ $t('ingest.dragTip') }}</div>
          </el-upload>
          <div class="actions-row">
            <el-button
              type="primary"
              :loading="uploading"
              :disabled="!fileList.length || uploading"
              @click="onUpload"
            >
              {{ $t('ingest.startUpload') }}
            </el-button>
            <span v-if="fileList.length" class="em-muted file-count">
              {{ $t('ingest.filesSelected', { count: fileList.length }) }}
            </span>
          </div>
          <div v-if="uploadProgress.visible" class="upload-progress-panel">
            <div class="progress-head">
              <span>{{ uploadProgress.phase }}</span>
              <span class="em-muted">{{ uploadProgress.detail }}</span>
            </div>
            <el-progress
              :percentage="uploadProgress.percent"
              :status="uploadProgress.percent >= 100 ? 'success' : undefined"
              :stroke-width="10"
            />
            <p v-if="uploadProgress.percent < 100" class="em-muted progress-hint">
              {{ $t('ingest.uploadWait') }}
            </p>
          </div>
        </el-card>

        <el-card v-if="result.length" class="em-card" shadow="never">
          <div class="em-section-title result-head">
            <span>{{ $t('ingest.uploadResult') }}</span>
            <el-button size="small" link type="primary" @click="goImageDb">{{ $t('ingest.goImageDb') }}</el-button>
          </div>
          <el-table :data="result" stripe size="small">
            <el-table-column type="expand" width="40">
              <template #default="scope">
                <div class="expand-scale">
                  <ScaleLabelPanel
                    :image-id="scope.row.image_id"
                    :scale="scope.row.scaleInfo"
                    :image-url="scope.row.preview_url ? $mediaUrl(scope.row.preview_url) : ''"
                    @updated="(ev) => onRowScaleUpdated(scope.row, ev)"
                  />
                </div>
              </template>
            </el-table-column>
            <el-table-column prop="image_id" :label="$t('ingest.table.imageId')" width="180" />
            <el-table-column prop="image_name" :label="$t('ingest.table.fileName')" min-width="140" />
            <el-table-column :label="$t('ingest.table.organMicroscope')" min-width="120">
              <template #default="scope">
                <span>{{ formatOrganText(scope.row.organ) }} / {{ formatRowMicroscope(scope.row) }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.table.preview')" width="100">
              <template #default="scope">
                <img v-if="scope.row.preview_url" :src="$mediaUrl(scope.row.preview_url)" class="thumb" alt="" />
                <span v-else class="em-muted">{{ $t('ingest.table.generating') }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.table.scale')" width="100">
              <template #default="scope">
                <span v-if="scope.row.scale_calibrated" class="scale-ok">{{ $t('ingest.table.scaleOk') }}</span>
                <span v-else-if="scope.row.scale_detected" class="scale-partial">{{ $t('ingest.table.scalePartial') }}</span>
                <span v-else class="scale-none">{{ $t('ingest.table.scaleNone') }}</span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.table.actions')" width="240" fixed="right">
              <template #default="scope">
                <el-button size="small" link type="primary" @click="openEditMeta(scope.row)">
                  {{ $t('ingest.table.editInfo') }}
                </el-button>
                <el-button size="small" :loading="scope.row.scaleLoading" @click="onAutoScale(scope.row)">
                  OCR
                </el-button>
                <el-button size="small" link @click="goDetail(scope.row.image_id)">
                  {{ $t('ingest.table.detail') }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="$t('ingest.tabLabelUpload')" name="label">
        <el-card class="em-card standalone-label-card standalone-label-panel" shadow="never">
      <div class="em-section-title">{{ $t('ingest.standaloneLabelSection') }}</div>
      <p class="help-text">{{ $t('ingest.standaloneLabelHint') }}</p>
      <el-alert type="info" :closable="false" show-icon class="standalone-tip">
        {{ $t('ingest.standaloneLabelTip') }}
      </el-alert>
      <el-form :label-width="formLabelWidth" class="standalone-form">
        <el-form-item :label="$t('ingest.standaloneSelectBatch')">
          <el-select
            v-model="standaloneBatchIds"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            :placeholder="$t('ingest.standaloneSelectBatchPh')"
            style="width: 100%; max-width: 640px"
          >
            <el-option
              v-for="opt in standaloneBatchOptions"
              :key="opt.key"
              :label="opt.label"
              :value="opt.key"
            />
          </el-select>
          <p class="help-text batch-select-hint">{{ $t('ingest.standaloneMultiBatchHint') }}</p>
          <p v-if="standaloneBatchIds.length" class="help-text selected-batch-tags">
            {{ $t('ingest.history.currentSelection') }}
            <el-tag
              v-for="bid in resolvedStandaloneBatchIdList"
              :key="bid"
              size="small"
              class="batch-tag"
            >
              {{ formatHistoryBatchTag(bid) }}
            </el-tag>
          </p>
        </el-form-item>
        <el-form-item :label="$t('ingest.labelTaskName')">
          <el-input v-model="standaloneLabelTaskName" :placeholder="$t('ingest.labelTaskPlaceholder')" style="width: 280px" />
        </el-form-item>
        <el-form-item :label="$t('ingest.labelTargets')">
          <el-input v-model="standaloneLabelTargetCodes" :placeholder="$t('ingest.labelTargetsPlaceholder')" style="width: 280px" />
        </el-form-item>
        <el-form-item :label="$t('ingest.standaloneLabelFiles')">
          <el-upload
            class="file-uploader label-uploader"
            drag
            multiple
            :auto-upload="false"
            :file-list="standaloneLabelFileList"
            :limit="50"
            accept=".json,.txt,.zip"
            :on-change="onStandaloneLabelFileChange"
            :on-remove="onStandaloneLabelFileRemove"
          >
            <el-icon class="upload-icon"><UploadFilled /></el-icon>
            <div class="upload-tip">{{ $t('ingest.labelDragTip') }}</div>
          </el-upload>
          <p v-if="standaloneLabelFileList.length" class="em-muted csv-name">
            {{ $t('ingest.labelFilesSelected', { count: standaloneLabelFileList.length }) }}
          </p>
        </el-form-item>
      </el-form>
      <div class="actions-row">
        <el-button
          type="primary"
          :loading="standaloneLabelImporting"
          :disabled="!standaloneBatchIds.length || !standaloneLabelFileList.length || standaloneLabelImporting"
          @click="onStandaloneImportLabels"
        >
          {{ $t('ingest.standaloneImportBtn') }}
        </el-button>
        <span v-if="standaloneSelectedImageCount" class="em-muted file-count">
          {{ $t('ingest.standaloneSelectedImages', { count: standaloneSelectedImageCount }) }}
        </span>
      </div>
        </el-card>
      </el-tab-pane>

      <el-tab-pane :label="$t('ingest.tabHistory')" name="history">
        <el-card class="em-card history-card" shadow="never">
          <div class="em-section-title history-head">
            <span>{{ $t('ingest.historySection') }}</span>
            <el-radio-group v-model="historyScope" size="small" @change="loadUploadHistory">
              <el-radio-button value="all">{{ $t('ingest.historyScopeAll') }}</el-radio-button>
              <el-radio-button value="mine">{{ $t('ingest.historyScopeMine') }}</el-radio-button>
            </el-radio-group>
          </div>
          <p class="help-text">{{ $t('ingest.historyHint') }}</p>
          <div class="history-filter-row">
            <el-input
              v-model="historyFilter.keyword"
              :placeholder="$t('ingest.history.filterKeywordPh')"
              clearable
              size="small"
              class="history-filter-keyword"
              @keyup.enter="applyHistoryFilters"
              @clear="applyHistoryFilters"
            />
            <el-select
              v-model="historyFilter.label_status"
              :placeholder="$t('ingest.history.filterLabelStatus')"
              clearable
              size="small"
              class="history-filter-item"
              @change="applyHistoryFilters"
            >
              <el-option :label="$t('ingest.history.labelNone')" value="none" />
              <el-option :label="$t('ingest.history.filterPartial')" value="partial" />
              <el-option :label="$t('ingest.history.filterFull')" value="full" />
            </el-select>
            <el-select
              v-model="historyFilter.source_mode"
              :placeholder="$t('ingest.history.filterSource')"
              clearable
              size="small"
              class="history-filter-item"
              @change="applyHistoryFilters"
            >
              <el-option :label="$t('ingest.history.source_files')" value="files" />
              <el-option :label="$t('ingest.history.source_zip')" value="zip" />
              <el-option :label="$t('ingest.history.source_mixed')" value="mixed" />
            </el-select>
            <el-select
              v-model="historyFilter.microscope"
              :placeholder="$t('ingest.history.filterMicroscope')"
              clearable
              filterable
              size="small"
              class="history-filter-item"
              @change="applyHistoryFilters"
            >
              <el-option
                v-for="o in dictMicroscope"
                :key="o.code"
                :label="microscopeDictLabel(o)"
                :value="o.code"
              />
            </el-select>
            <el-button size="small" type="primary" @click="applyHistoryFilters">
              {{ $t('ingest.history.filterSearch') }}
            </el-button>
            <el-button size="small" link @click="resetHistoryFilters">
              {{ $t('ingest.history.filterReset') }}
            </el-button>
          </div>
          <div class="history-toolbar-row">
            <div v-if="historySelectedRows.length" class="history-selection-bar">
              <span class="selection-text">
                {{ $t('ingest.history.selectedSummary', {
                  batches: historySelectedRows.length,
                  images: historySelectedImageCount
                }) }}
              </span>
              <el-button size="small" type="primary" @click="scrollToStandaloneImport">
                {{ $t('ingest.history.useForLabelImport') }}
              </el-button>
              <el-button size="small" type="danger" plain :loading="historyDeleting" @click="deleteHistorySelected">
                {{ $t('ingest.history.deleteSelected') }}
              </el-button>
              <el-button size="small" link @click="clearHistorySelection">
                {{ $t('ingest.history.clearSelection') }}
              </el-button>
            </div>
            <div class="history-quick-actions">
              <el-button size="small" link @click="selectUnlabeledOnPage">
                {{ $t('ingest.history.selectUnlabeledPage') }}
              </el-button>
              <el-button size="small" link @click="selectAdjacentGroupOnPage">
                {{ $t('ingest.history.selectAdjacentGroup') }}
              </el-button>
              <span class="em-muted history-multi-tip">{{ $t('ingest.history.multiSelectTip') }}</span>
            </div>
          </div>
          <div class="em-table-scroll-wrap">
          <el-table
            ref="historyTable"
            v-loading="historyLoading"
            :data="historyItems"
            stripe
            size="small"
            class="history-table"
            row-key="batch_id"
            :default-sort="{ prop: historySort.prop, order: historySort.order }"
            @selection-change="onHistorySelectionChange"
            @sort-change="onHistorySortChange"
          >
            <el-table-column type="selection" width="42" reserve-selection />
            <el-table-column
              prop="created_at"
              sortable="custom"
              :label="$t('ingest.history.uploadTime')"
              min-width="150"
            >
              <template #default="scope">
                {{ formatHistoryTime(scope.row.created_at) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="uploader"
              sortable="custom"
              :label="$t('ingest.history.uploader')"
              min-width="120"
            >
              <template #default="scope">
                {{ scope.row.creator_full_name || scope.row.creator_username || scope.row.creator_id || '—' }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.history.microscopeSample')" min-width="130">
              <template #default="scope">
                {{ formatHistoryMicroscopeCodes(scope.row.microscope_codes) }} / {{ scope.row.sample_type_codes || '—' }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.history.formats')" width="90">
              <template #default="scope">
                {{ scope.row.file_extensions || '—' }}
              </template>
            </el-table-column>
            <el-table-column
              prop="image_count"
              sortable="custom"
              :label="$t('ingest.history.imageCount')"
              width="88"
              align="center"
            >
              <template #default="scope">
                {{ scope.row.image_count }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.history.source')" width="88">
              <template #default="scope">
                {{ historySourceLabel(scope.row.source_mode) }}
              </template>
            </el-table-column>
            <el-table-column
              prop="label_status"
              sortable="custom"
              :label="$t('ingest.history.labels')"
              width="100"
            >
              <template #default="scope">
                <span :class="historyLabelClass(scope.row.label_status)">
                  {{ historyLabelText(scope.row) }}
                </span>
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.history.organSpecies')" min-width="140" show-overflow-tooltip>
              <template #default="scope">
                {{ formatOrganText(scope.row.organ) }} / {{ scope.row.species || '—' }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('ingest.table.actions')" width="160" fixed="right">
              <template #default="scope">
                <el-button
                  v-if="scope.row.label_status !== 'full'"
                  size="small"
                  link
                  type="primary"
                  @click.stop="startStandaloneLabelImport(scope.row)"
                >
                  {{ $t('ingest.standaloneImportBtn') }}
                </el-button>
                <el-button size="small" link @click.stop="openHistoryDetail(scope.row)">
                  {{ $t('ingest.history.detail') }}
                </el-button>
              </template>
            </el-table-column>
          </el-table>
          </div>
          <div class="history-pager">
            <el-pagination
              layout="total, sizes, prev, pager, next, jumper"
              :page-sizes="[10, 20, 50, 100]"
              :total="historyTotal"
              :page-size="historyPageSize"
              :current-page="historyPage"
              @current-change="onHistoryPageChange"
              @size-change="onHistoryPageSizeChange"
            />
          </div>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="editDialog" :title="$t('ingest.dialog.editTitle')" width="560px">
      <el-form v-if="editForm" :model="editForm" :label-width="formLabelWidth">
        <el-form-item :label="$t('ingest.field.imageName')">
          <el-input v-model="editForm.image_name" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.speciesCategory')">
          <DictCreatableSelect
            v-model="editForm.sample_type_code"
            dict-type="sample_type"
            width="100%"
          />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.speciesName')">
          <el-input v-model="editForm.species" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.organ')">
          <OrganSelect
            v-model="editForm.organ"
            :placeholder="$t('ingest.field.organPh')"
            :custom-placeholder="$t('ingest.field.organOtherPh')"
            :other-label="$t('ingest.field.organOther')"
          />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.tissue')">
          <el-input v-model="editForm.tissue" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.cellLevel')">
          <el-select
            v-model="editForm.cell_level"
            filterable
            allow-create
            default-first-option
            clearable
            style="width: 100%"
          >
            <el-option
              v-for="c in cellLevelPresets"
              :key="c.code || c"
              :label="c.labelKey ? $t(c.labelKey) : c"
              :value="c.code || c"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('ingest.field.microscope')">
          <el-select v-model="editForm.microscope_code" filterable allow-create clearable style="width: 100%">
            <el-option v-for="o in dictMicroscope" :key="o.code" :label="microscopeDictLabel(o)" :value="o.code" />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('ingest.field.treatment')">
          <el-input v-model="editForm.treatment" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.replicateId')">
          <el-input v-model="editForm.replicate_id" :placeholder="$t('ingest.field.replicateIdPh')" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.uploader')">
          <el-input v-model="editForm.operator" />
        </el-form-item>
        <el-form-item :label="$t('ingest.field.group')">
          <el-select
            v-model="editForm.research_group_id"
            filterable
            clearable
            style="width: 100%"
          >
            <el-option
              v-for="g in researchGroups"
              :key="g.group_id"
              :label="g.group_name"
              :value="g.group_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item :label="$t('ingest.field.project')">
          <el-select v-model="editForm.project_id" filterable clearable style="width: 100%">
            <el-option
              v-for="p in projects"
              :key="p.project_id"
              :label="p.project_name"
              :value="p.project_id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editDialog = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" :loading="editSaving" @click="submitEditMeta">{{ $t('imageDb.save') }}</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="historyDetailVisible"
      :title="$t('ingest.history.detailTitle')"
      width="720px"
    >
      <div v-if="historyDetail" class="history-detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item :label="$t('ingest.history.uploadTime')">
            {{ formatHistoryTime(historyDetail.created_at) }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.uploader')">
            {{ historyDetail.creator_full_name || historyDetail.creator_username || historyDetail.creator_id }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.field.project')">
            {{ historyDetail.project_name || historyDetail.project_id || '—' }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.microscopeSample')">
            {{ formatHistoryMicroscopeCodes(historyDetail.microscope_codes) }} / {{ historyDetail.sample_type_codes || '—' }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.imageCount')">
            {{ historyDetail.image_count }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.formats')">
            {{ historyDetail.file_extensions || '—' }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.source')">
            {{ historySourceLabel(historyDetail.source_mode) }}
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.labels')" :span="2">
            {{ historyLabelText(historyDetail) }}
            <span v-if="historyDetail.label_task_id" class="em-muted task-link">
              ·
              <router-link :to="`/annotation/${historyDetail.label_task_id}`">
                {{ historyDetail.label_task_name || historyDetail.label_task_id }}
              </router-link>
            </span>
          </el-descriptions-item>
          <el-descriptions-item :label="$t('ingest.history.organSpecies')" :span="2">
            {{ formatOrganText(historyDetail.organ) }} / {{ historyDetail.species || '—' }}
          </el-descriptions-item>
        </el-descriptions>
        <div class="em-section-title detail-images-title">{{ $t('ingest.history.imageList') }}</div>
        <el-table :data="(historyDetail.images || []).slice(0, 50)" size="small" max-height="280">
          <el-table-column prop="image_name" :label="$t('ingest.table.fileName')" min-width="160" />
          <el-table-column prop="image_id" :label="$t('ingest.table.imageId')" min-width="160" />
          <el-table-column prop="status" :label="$t('ingest.history.status')" width="100" />
        </el-table>
        <p v-if="(historyDetail.images || []).length > 50" class="em-muted">
          {{ $t('ingest.history.moreImages', { count: historyDetail.images.length }) }}
        </p>
      </div>
      <template #footer>
        <el-button @click="historyDetailVisible = false">{{ $t('imageDb.cancel') }}</el-button>
        <el-button type="primary" @click="goHistoryImages">{{ $t('ingest.goImageDb') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
/**
 * Ingest methods are split into Format/History/Standalone/Upload/Context mixins; this file keeps template/style/data/computed/watch/lifecycle.
 */
import ScaleLabelPanel from '../../components/image/ScaleLabelPanel.vue'
import DictCreatableSelect from '../../components/form/DictCreatableSelect.vue'
import OrganSelect from '../../components/form/OrganSelect.vue'
import { CELL_LEVEL_PRESETS, SCALE_UM_PRESETS } from '../../constants/ingestMetaOptions.js'
import {
  isStackMicroscope
} from '../../utils/microscopeLabel.js'

import ingestMethodsMixin from './mixins/ingestMethodsMixin.js'

export default {
  name: 'Ingest',
  components: { ScaleLabelPanel, DictCreatableSelect, OrganSelect },
  mixins: [ingestMethodsMixin],
  data () {
    return {
      pageTab: 'image',
      cellLevelPresets: CELL_LEVEL_PRESETS,
      scalePresets: SCALE_UM_PRESETS,
      uploading: false,
      uploadProgress: {
        visible: false,
        percent: 0,
        phase: '',
        detail: ''
      },
      templateLoading: false,
      editSaving: false,
      fileList: [],
      acceptExts: '.tif,.tiff,.jpg,.jpeg,.png,.bmp,.zip',
      meta: {
        sample_type_code: null,
        species: '',
        organ: '',
        tissue: '',
        cell_level: '',
        microscope_code: null,
        magnification: null,
        treatment: '',
        replicate_id: '',
        scale_label_um: null,
        operator: '',
        research_group_id: null,
        project_id: null
      },
      lastUploadBatchId: '',
      historyScope: 'all',
      historyLoading: false,
      historyItems: [],
      historyTotal: 0,
      historyPage: 1,
      historyPageSize: 20,
      historyFilter: {
        keyword: '',
        label_status: '',
        source_mode: '',
        microscope: ''
      },
      historySort: {
        prop: 'created_at',
        order: 'descending'
      },
      historySelectedRows: [],
      historyDeleting: false,
      historyDetailVisible: false,
      historyDetail: null,
      standaloneBatchIds: [],
      standaloneLabelFileList: [],
      standaloneLabelTaskName: '',
      standaloneLabelTargetCodes: '',
      standaloneLabelImporting: false,
      researchGroups: [],
      projects: [],
      defaultPlatformGroupId: null,
      dictMicroscope: [],
      dictOrgan: [],
      result: [],
      editDialog: false,
      editForm: null
    }
  },
  computed: {
    // Form label width follows the language: English labels are longer (Species category etc.), 100px would wrap and misalign
    formLabelWidth () {
      const loc = String((this.$i18n && this.$i18n.locale) || '').toLowerCase()
      return loc.startsWith('en') ? '150px' : '100px'
    },
    isSbfsemMicroscope () {
      return String(this.meta.microscope_code || '').trim().toUpperCase() === 'SBFSEM'
    },
    /** Slice stack devices (SBFSEM): uploads follow the stack workflow (project required) */
    isStackMicroscope () {
      return isStackMicroscope(this.meta.microscope_code)
    },
    standaloneBatchOptions () {
      const items = (this.historyItems || []).filter((b) => b.label_status !== 'full')
      const opts = []
      const groups = this.buildAdjacentBatchGroups(items)
      groups.forEach((group) => {
        if (group.length > 1) {
          const total = group.reduce((sum, b) => sum + (b.image_count || 0), 0)
          opts.push({
            key: group.map((b) => b.batch_id).join('|'),
            label: this.$t('ingest.standaloneMergedOption', {
              time: this.formatHistoryTime(group[0].created_at),
              count: total,
              parts: group.length
            })
          })
        }
      })
      items.forEach((b) => {
        opts.push({
          key: b.batch_id,
          label: this.formatBatchOptionLabel(b)
        })
      })
      return opts
    },
    standaloneSelectedImageCount () {
      let total = 0
      const seen = new Set()
      this.standaloneBatchIds.forEach((key) => {
        String(key).split('|').forEach((bid) => {
          if (!bid || seen.has(bid)) return
          seen.add(bid)
          const row = (this.historyItems || []).find((b) => b.batch_id === bid)
          if (row) total += row.image_count || 0
        })
      })
      return total
    },
    resolvedStandaloneBatchIdList () {
      const ids = []
      this.standaloneBatchIds.forEach((key) => {
        String(key).split('|').forEach((bid) => {
          if (bid && !ids.includes(bid)) ids.push(bid)
        })
      })
      return ids
    },
    historySelectedImageCount () {
      return (this.historySelectedRows || []).reduce(
        (sum, row) => sum + (row.image_count || 0),
        0
      )
    }
  },
  mounted () {
    this.standaloneLabelTaskName = this.$t('ingest.defaultLabelTask')
    this.loadUploadHistory()
    this.$api.system.listMicroscope().then((r) => { this.dictMicroscope = r.data || [] })
    this.$api.system.listOrgan().then((r) => { this.dictOrgan = r.data || [] }).catch(() => {})
    this.initUploadContext()
  },
}
</script>

<style scoped>
.ingest-page {
  max-width: 1200px;
}

.page-intro {
  margin-bottom: 16px;
}

.intro-p {
  margin: 0 0 8px;
  line-height: 1.6;
}

.intro-list {
  margin: 0;
  padding-left: 1.2em;
  font-size: 13px;
  line-height: 1.7;
  color: var(--em-text-secondary);
}

.page-tabs {
  margin-top: 8px;
}

.page-tabs :deep(.el-tab-pane) {
  padding-top: 4px;
}

.meta-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 4px 24px;
  padding-top: 8px;
}

.meta-form-grid :deep(.el-form-item) {
  margin-bottom: 12px;
}

.upload-tabs {
  margin-bottom: 16px;
}

.help-text {
  margin: 0 0 12px;
  font-size: 13px;
  color: var(--em-text-secondary);
  line-height: 1.6;
}

.field-hint {
  margin-top: -4px;
}

.steps-list {
  margin: 0 0 12px;
  padding-left: 1.2em;
  font-size: 13px;
  color: var(--em-text-secondary);
  line-height: 1.7;
}

.meta-form {
  padding-top: 8px;
}

.meta-collapse {
  margin-top: 12px;
  border: none;
}

.meta-collapse :deep(.el-collapse-item__header) {
  font-size: 13px;
  color: var(--em-text-secondary);
  border-bottom: 1px solid var(--em-border-base);
}

.meta-collapse :deep(.el-collapse-item__wrap) {
  border: none;
}

.remark-item {
  display: flex;
  width: 100%;
}

.template-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.csv-name {
  margin-top: 8px;
  font-size: 13px;
}

.upload-card,
.optional-card {
  margin-bottom: 16px;
}

.label-import-panel {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--em-border-base);
}

.file-uploader {
  width: 100%;
}

.label-uploader {
  margin-top: 8px;
}

.history-card {
  margin-bottom: 16px;
}

.standalone-label-card {
  margin-bottom: 16px;
  border: 1px solid var(--el-color-primary-light-7);
}

.standalone-tip {
  margin: 8px 0 12px;
}

.standalone-form {
  margin-top: 8px;
}

.batch-select-hint {
  margin-top: 6px;
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.history-filter-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.history-filter-keyword {
  width: 200px;
}

.history-filter-item {
  width: 140px;
}

.history-toolbar-row {
  margin-bottom: 10px;
}

.history-selection-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  padding: 10px 12px;
  margin-bottom: 8px;
  border-radius: 8px;
  background: var(--em-bg-subtle);
  border: 1px solid var(--em-border-base);
}

.selection-text {
  font-size: 13px;
  color: var(--em-text-primary);
}

.history-quick-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.history-multi-tip {
  font-size: 12px;
}

.selected-batch-tags {
  margin-top: 8px;
}

.batch-tag {
  margin-right: 6px;
  margin-top: 4px;
}

.history-table {
  margin-top: 8px;
  cursor: default;
}

.history-pager {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}

.label-full {
  color: var(--em-color-success);
}

.label-partial {
  color: var(--em-color-warning);
}

.label-none {
  color: var(--em-text-secondary);
}

.detail-images-title {
  margin-top: 16px;
  margin-bottom: 8px;
}

.task-link {
  margin-left: 4px;
}

.upload-icon {
  font-size: 48px;
  color: var(--em-color-primary);
  margin-bottom: 8px;
}

.upload-tip {
  font-size: 14px;
  color: var(--em-text-secondary);
}

.actions-row {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-top: 16px;
}

.upload-progress-panel {
  margin-top: 20px;
  padding: 16px;
  border-radius: 8px;
  border: 1px solid var(--em-border-base);
  background: var(--em-bg-subtle);
}

.progress-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 10px;
  font-size: 13px;
}

.progress-hint {
  margin: 10px 0 0;
  font-size: 12px;
}

.file-count {
  font-size: 13px;
}

.result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.label-task-hint {
  margin-top: 12px;
  font-size: 13px;
}

.thumb {
  width: 72px;
  height: 54px;
  object-fit: cover;
  border-radius: 4px;
  border: 1px solid var(--em-border-base);
}

.scale-ok { color: var(--em-color-success); font-size: 12px; }
.scale-partial { color: var(--em-color-warning); font-size: 12px; }
.scale-none { color: var(--em-text-secondary); font-size: 12px; }

.expand-scale { padding: 8px 12px 12px; max-width: 720px; }
.unit-hint { margin-left: 8px; font-size: 12px; }

:deep(.el-upload-dragger) {
  padding: 28px 16px;
}

@media (max-width: 767px) {
  .meta-form-grid {
    grid-template-columns: 1fr;
  }

  .history-head {
    flex-direction: column;
    align-items: stretch;
  }

  .history-filter-row {
    flex-direction: column;
    align-items: stretch;
  }

  .history-filter-keyword,
  .history-filter-item {
    width: 100%;
    max-width: none;
  }

  .history-selection-bar {
    flex-direction: column;
    align-items: stretch;
  }

  .history-pager {
    justify-content: center;
  }

  .template-actions {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
