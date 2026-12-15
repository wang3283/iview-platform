<template>
    <el-card class="em-card image-card" shadow="never">
      <div class="image-wrap">
        <img
          v-if="vm.displayImageUrl"
          :src="vm.displayImageUrl"
          alt=""
          class="specimen-img"
          :style="vm.imageAdjustStyle"
        />
        <div v-else class="no-image em-muted">{{ $t('imageDb.noPreview') }}</div>
      </div>
      <p v-if="vm.imageCaption" class="image-caption em-muted">{{ vm.imageCaption }}</p>
      <ImageAdjustPanel
        v-if="vm.imageAdjustOpen && vm.displayImageUrl"
        :image-url="vm.displayImageUrl"
        :image-name="vm.detail && vm.detail.image_name"
        @update:filter="vm.imageAdjustFilter = $event"
      />
      <div class="actions">
        <el-tag size="small">{{ vm.statusLabel(vm.detail.status) }}</el-tag>
        <el-select v-model="vm.newStatus" :placeholder="$t('imageDb.detailPage.changeStatus')" size="small" style="width: 130px">
          <el-option v-for="s in vm.statusOptions" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button size="small" @click="vm.onChangeStatus">{{ $t('imageDb.detailPage.updateStatus') }}</el-button>
        <el-button size="small" type="primary" plain @click="vm.goAnalysis">{{ $t('imageDb.detailPage.aiAnalysis') }}</el-button>
        <el-button size="small" plain @click="vm.goAnnotation">{{ $t('imageDb.detailPage.annotate') }}</el-button>
        <el-button
          size="small"
          :type="vm.imageAdjustOpen ? 'primary' : 'default'"
          :plain="!vm.imageAdjustOpen"
          :disabled="!vm.displayImageUrl"
          @click="vm.imageAdjustOpen = !vm.imageAdjustOpen"
        >
          {{ $t('imageDb.detailPage.adjustToggle') }}
        </el-button>
        <div class="detail-scale-inline">
          <span class="detail-scale-label">{{ $t('imageDb.detailPage.scale') }}</span>
          <template v-if="vm.isSbfsemImage">
            <el-tag
              size="small"
              :type="vm.scaleCalibrated ? 'success' : 'warning'"
              effect="plain"
            >
              {{ vm.scaleCalibrated ? $t('imageDb.detailPage.calibrated') : $t('imageDb.detailPage.notCalibrated') }}
            </el-tag>
            <span v-if="vm.scaleCalibrated" class="detail-scale-brief em-muted">{{ vm.formatScaleBrief() }}</span>
            <span v-else class="detail-scale-brief em-muted">{{ $t('imageDb.detailPage.sbfsemScalePending') }}</span>
            <el-tooltip
              v-if="vm.detail.scale && vm.detail.scale.needs_review"
              :content="vm.detail.scale.review_reason || ''"
              placement="top"
            >
              <el-tag size="small" type="warning" effect="plain">{{ $t('scaleBarPicker.needsReview') }}</el-tag>
            </el-tooltip>
            <el-button
              v-if="vm.detail && vm.detail.project_id"
              size="small"
              link
              type="primary"
              @click="vm.goSbfsemAnalysis"
            >
              {{ vm.scaleCalibrated ? $t('imageDb.detailPage.sbfsemScaleEditInStack') : $t('imageDb.detailPage.sbfsemScaleGoStack') }}
            </el-button>
          </template>
          <template v-else>
            <ScaleLabelPanel
              :image-id="vm.imageId"
              :scale="vm.detail.scale"
              :image-url="vm.previewUrl"
              inline
              compact
              @updated="vm.onScaleLabelUpdated"
            />
            <el-tag
              size="small"
              :type="vm.scaleCalibrated ? 'success' : 'warning'"
              effect="plain"
            >
              {{ vm.scaleCalibrated ? $t('imageDb.detailPage.calibrated') : $t('imageDb.detailPage.notCalibrated') }}
            </el-tag>
            <span v-if="vm.scaleCalibrated" class="detail-scale-brief em-muted">{{ vm.formatScaleBrief() }}</span>
            <el-tooltip
              v-if="vm.detail.scale && vm.detail.scale.needs_review"
              :content="vm.detail.scale.review_reason || ''"
              placement="top"
            >
              <el-tag size="small" type="warning" effect="plain">{{ $t('scaleBarPicker.needsReview') }}</el-tag>
            </el-tooltip>
          </template>
        </div>
        <el-button
          v-if="vm.isSbfsemStack"
          size="small"
          type="primary"
          @click="vm.goSbfsemAnalysis"
        >
          {{ $t('sbfsem.openStackAnalysis') }}
        </el-button>
        <el-button
          v-if="vm.isSbfsemStack"
          size="small"
          type="primary"
          plain
          @click="vm.goSbfsem3dWorkspace"
        >
          {{ $t('sbfsem.sbfsem3d.openWorkspace') }}
        </el-button>
      </div>
    </el-card>
</template>

<script>
import ScaleLabelPanel from '../../../components/image/ScaleLabelPanel.vue'
import ImageAdjustPanel from '../../../components/image/ImageAdjustPanel.vue'

export default {
  name: 'ImageDetailImageCard',
  components: {
    ScaleLabelPanel,
    ImageAdjustPanel
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
