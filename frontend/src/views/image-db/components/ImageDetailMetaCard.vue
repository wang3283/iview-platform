<template>
    <el-card class="em-card meta-card" shadow="never">
      <el-tabs v-model="vm.activeTab" @tab-change="vm.onMetaTabChange">
        <el-tab-pane :label="$t('imageDb.detailPage.tabBasic')" name="basic">
          <div class="tab-toolbar">
            <el-button size="small" type="primary" plain @click="vm.openEditMeta">{{ $t('imageDb.detailPage.editInfo') }}</el-button>
          </div>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item :label="$t('imageDb.detailPage.imageName')">{{ vm.detail.image_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="ID">
              <code class="em-code">{{ vm.detail.image_id }}</code>
            </el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.speciesCategory')">
              {{ vm.formatSampleTypeDisplay(vm.detail) }}
            </el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.speciesName')">{{ vm.detail.species || '-' }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.organ')">{{ vm.formatOrganDisplay(vm.detail) }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.tissue')">{{ vm.detail.tissue || '-' }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.cellLevel')">{{ vm.formatCellLevelDisplay(vm.detail) }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.microscope')">
              {{ vm.formatMicroscopeDisplay(vm.detail) }}
            </el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.treatment')">{{ vm.detail.treatment || '-' }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.replicateId')">{{ vm.detail.replicate_id || '-' }}</el-descriptions-item>
            <el-descriptions-item v-if="vm.parsedSampleTags.time_point" :label="$t('ingest.lm.timePointPh')">
              {{ vm.parsedSampleTags.time_point }}
            </el-descriptions-item>
            <el-descriptions-item v-if="vm.parsedSampleTags.batch_tag" :label="$t('ingest.lm.batchTagPh')">
              {{ vm.parsedSampleTags.batch_tag }}
            </el-descriptions-item>
            <el-descriptions-item
              v-if="vm.parsedSampleTags.custom_groups.length"
              :label="$t('ingest.lm.sampleGroups')"
            >
              <span
                v-for="(g, gi) in vm.parsedSampleTags.custom_groups"
                :key="'sg-' + gi"
                class="sample-group-chip"
              >
                {{ g.label }}: {{ g.value }}
              </span>
            </el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.scaleReading')">{{ vm.formatScaleBrief() }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.uploader')">{{ vm.detail.operator || '-' }}</el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.group')">
              {{ vm.detail.research_group_name || vm.detail.research_group_id || '-' }}
            </el-descriptions-item>
            <el-descriptions-item :label="$t('ingest.field.project')">
              {{ vm.detail.project_name || vm.detail.project_id || '-' }}
            </el-descriptions-item>
            <el-descriptions-item :label="$t('imageDb.detailPage.uploadTime')">{{ vm.formatUploadTime(vm.detail.upload_time) }}</el-descriptions-item>
          </el-descriptions>
        </el-tab-pane>

        <el-tab-pane :label="$t('imageDb.detailPage.tabClassification')" name="classification">
          <div v-loading="vm.classificationLoading" class="classification-tab">
            <el-alert
              type="info"
              :closable="false"
              show-icon
              :title="$t('imageDb.detailPage.classificationAlertTitle')"
              :description="$t('imageDb.detailPage.classificationAlertDesc')"
            />
            <div class="em-section-title">{{ $t('imageDb.detailPage.classificationMetadataTitle') }}</div>
            <el-table
              :data="vm.classificationMetadataRows"
              size="small"
              stripe
              class="classification-table"
              :empty-text="$t('imageDb.detailPage.classificationMetadataEmpty')"
            >
              <el-table-column
                prop="dimensionLabel"
                :label="$t('imageDb.detailPage.classificationDimension')"
                min-width="120"
              />
              <el-table-column :label="$t('imageDb.detailPage.classificationValue')" min-width="160">
                <template #default="{ row }">
                  <template v-if="row.derived_from && row.missing">
                    <span class="em-muted">{{ $t('imageDb.detailPage.sampleGroupNeedsSampleType') }}</span>
                  </template>
                  <template v-else-if="!row.missing">
                    <span>{{ vm.classificationValueLabel(row) }}</span>
                  </template>
                  <el-tag v-else size="small" type="info" effect="plain">
                    {{ $t('imageDb.detailPage.classificationMissing') }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column :label="$t('imageDb.detailPage.classificationSource')" width="120">
                <template #default="{ row }">
                  <el-tag
                    v-if="row.derived_from"
                    size="small"
                    type="info"
                    effect="plain"
                  >
                    {{ $t('imageDb.detailPage.classificationSourceDerived') }}
                  </el-tag>
                  <el-tag v-else size="small" type="success" effect="plain">
                    {{ $t('imageDb.detailPage.classificationSourceMetadata') }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column :label="$t('imageDb.table.actions')" width="100">
                <template #default="{ row }">
                  <el-button
                    v-if="row.editable !== false"
                    size="small"
                    link
                    type="primary"
                    @click="vm.openEditMeta"
                  >
                    {{ $t('imageDb.detailPage.editInfo') }}
                  </el-button>
                  <el-button
                    v-else-if="row.derived_from"
                    size="small"
                    link
                    type="primary"
                    @click="vm.openEditMeta('sample_type_code')"
                  >
                    {{ $t('imageDb.detailPage.editSampleType') }}
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
            <div class="tab-toolbar classification-toolbar">
              <el-button size="small" type="primary" plain @click="vm.openEditMeta">
                {{ $t('imageDb.detailPage.editMetadataForClassification') }}
              </el-button>
            </div>

            <div class="em-section-title classification-task-title">
              {{ $t('imageDb.detailPage.classificationTaskTitle') }}
            </div>
            <el-table
              :data="vm.classificationTaskRows"
              size="small"
              stripe
              class="classification-table"
              :empty-text="$t('imageDb.detailPage.classificationTaskEmpty')"
            >
              <el-table-column
                prop="task_name"
                :label="$t('imageDb.detailPage.classificationTaskName')"
                min-width="140"
                show-overflow-tooltip
              />
              <el-table-column
                prop="class_name"
                :label="$t('imageDb.detailPage.classificationClass')"
                min-width="100"
              />
              <el-table-column
                prop="target_codes"
                :label="$t('imageDb.detailPage.classificationTargetCodes')"
                min-width="120"
                show-overflow-tooltip
              />
              <el-table-column
                prop="updated_at"
                :label="$t('imageDb.detailPage.classificationUpdatedAt')"
                width="160"
              />
              <el-table-column :label="$t('imageDb.table.actions')" width="100" fixed="right">
                <template #default="{ row }">
                  <el-button size="small" link type="primary" @click="vm.goClassificationTask(row.task_id)">
                    {{ $t('imageDb.detailPage.classificationOpenTask') }}
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </el-tab-pane>

        <el-tab-pane
          v-if="vm.detail.has_annotation"
          :label="$t('imageDb.detailPage.tabAnnotation')"
          name="annotations"
        >
          <div v-loading="vm.annotationLoading" class="annotation-tab">
            <el-alert
              type="info"
              :closable="false"
              show-icon
              :title="$t('imageDb.detailPage.annotationAlertTitle')"
              :description="$t('imageDb.detailPage.annotationAlertDesc')"
            />
            <div v-if="vm.annotationStageImage && vm.activeTab === 'annotations'" class="overlay-wrap"
                 @contextmenu.prevent>
              <StructureRecognitionOverlay
                :key="vm.annotationOverlayKey"
                :image-url="vm.annotationStageImage"
                :objects="vm.annotationOverlayObjects"
                :class-list="vm.annotationClassList"
                :selected-class="vm.selectedClass || ''"
                :image-width="vm.annotationImageWidth"
                :image-height="vm.annotationImageHeight"
              />
              <div class="overlay-watermark em-muted">{{ $t('imageDb.detailPage.watermark') }}</div>
            </div>
            <el-empty v-else-if="vm.annotation" :description="$t('imageDb.detailPage.annotationNoImage')" />

            <div v-if="vm.annotation && vm.annotation.classes && vm.annotation.classes.length"
                 class="legend-list">
              <div class="em-section-title">
                {{ $t('imageDb.detailPage.structuresFound', {
                  objects: vm.annotation.total_objects,
                  classes: vm.annotation.classes.length,
                  objectWord: Number(vm.annotation.total_objects) === 1
                    ? $t('imageDb.detailPage.structureObjectOne')
                    : $t('imageDb.detailPage.structureObjectMany'),
                  classWord: Number(vm.annotation.classes.length) === 1
                    ? $t('imageDb.detailPage.structureClassOne')
                    : $t('imageDb.detailPage.structureClassMany')
                }) }}
                <span class="legend-hint em-muted">{{ $t('imageDb.detailPage.clickClassHint') }}</span>
              </div>
              <div class="legend-grid">
                <div
                  class="legend-card all-card"
                  :class="{ active: !vm.selectedClass }"
                  @click="vm.selectClass(null)"
                >
                  <div class="legend-head">
                    <span class="color-dot all-dot" />
                    <span class="legend-name">{{ $t('imageDb.detailPage.allStructures') }}</span>
                    <span class="legend-count">×{{ vm.annotation.total_objects }}</span>
                  </div>
                  <div class="legend-meta em-muted">
                    {{ vm.annotation.overlay_url ? $t('imageDb.detailPage.overlayComposite') : $t('imageDb.detailPage.showAllShapes') }}
                  </div>
                </div>
                <div
                  v-for="c in vm.annotation.classes"
                  :key="c.code"
                  class="legend-card"
                  :class="{ active: vm.selectedClass === c.code }"
                  @click="vm.selectClass(c.code)"
                >
                  <div class="legend-head">
                    <span class="color-dot" :style="{ background: c.color }" />
                    <span class="legend-name">{{ vm.structureClassLabel(c) }}</span>
                    <span class="legend-count">×{{ c.count }}</span>
                  </div>
                  <div v-if="c.avg_confidence != null" class="legend-meta em-muted">
                    {{ $t('imageDb.detailPage.avgConfidence', { pct: (c.avg_confidence * 100).toFixed(1) }) }}
                  </div>
                  <div
                    v-if="c.description && vm.structureDescriptionVisible(c)"
                    class="legend-desc em-muted"
                  >{{ c.description }}</div>
                </div>
              </div>
            </div>
            <p v-if="vm.annotation && vm.annotation.generated_at" class="em-muted annotation-time">
              {{ $t('imageDb.detailPage.recognizedAt', { time: vm.annotation.generated_at }) }}
            </p>
          </div>
        </el-tab-pane>

        <el-tab-pane :label="$t('imageDb.detailPage.tabVersions')" name="versions">
          <el-table :data="vm.detail.versions || []" size="small" stripe>
            <el-table-column prop="version_type" :label="$t('imageDb.detailPage.versionType')" width="120" />
            <el-table-column prop="processing_method" :label="$t('imageDb.detailPage.versionMethod')" />
            <el-table-column :label="$t('imageDb.detailPage.versionFile')">
              <template #default="scope">
                <a v-if="scope.row.url" :href="$mediaUrl(scope.row.url)" target="_blank" rel="noopener">{{ $t('imageDb.open') }}</a>
                <span v-else class="em-muted">-</span>
              </template>
            </el-table-column>
          </el-table>
          <p v-if="!(vm.detail.versions && vm.detail.versions.length)" class="em-muted empty-tip">
            {{ $t('imageDb.detailPage.versionEmpty') }}
          </p>
        </el-tab-pane>
      </el-tabs>
    </el-card>
</template>

<script>
// Register the structure recognition component explicitly
import StructureRecognitionOverlay from '../../../components/image/StructureRecognitionOverlay.vue'

export default {
  name: 'ImageDetailMetaCard',
  components: {
    StructureRecognitionOverlay
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
