<template>
  <div class="reconstruction-roi-panel">
    <p v-if="ws.reconstructionRoiActive || ws.reconstruction3d.reconstructionRoiDraftDirty" class="field-hint reconstruction-roi-summary">
      {{ ws.reconstructionRoiSummaryText }}
    </p>
    <p v-else class="field-hint">
      {{ $t('sbfsem.reconstructionRoi.fullStackHint') }}
    </p>
    <p v-if="ws.reconstruction3d.reconstructionRoiDraftDirty" class="field-hint reconstruction-roi-draft-hint">
      {{ $t('sbfsem.reconstructionRoi.draftHint') }}
    </p>
    <el-form
      v-if="ws.reconstruction3d.reconstructionRoiDraft"
      label-position="top"
      class="sbfsem-side-form reconstruction-roi-form"
    >
      <el-form-item label="ROI shape">
        <el-radio-group
          v-model="ws.reconstructionRoiTool"
          size="small"
          :disabled="ws.reconstruction3d.reconstructionRoiLoading"
          @change="ws.handleReconstructionRoiToolChange"
        >
          <el-radio-button value="rectangle">Rectangle</el-radio-button>
          <el-radio-button value="ellipse">Ellipse</el-radio-button>
          <el-radio-button value="polygon">Polygon</el-radio-button>
        </el-radio-group>
      </el-form-item>
      <div class="form-grid-2">
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldX')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.x"
            :min="0"
            :max="ws.reconstructionRoiImageWidth - 1"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldY')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.y"
            :min="0"
            :max="ws.reconstructionRoiImageHeight - 1"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldWidth')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.width"
            :min="1"
            :max="ws.reconstructionRoiImageWidth"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldHeight')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.height"
            :min="1"
            :max="ws.reconstructionRoiImageHeight"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldZMin')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.zMin"
            :min="0"
            :max="ws.maxSliceIndex"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
        <el-form-item :label="$t('sbfsem.reconstructionRoi.fieldZMax')">
          <el-input-number
            v-model="ws.reconstruction3d.reconstructionRoiDraft.zMax"
            :min="0"
            :max="ws.maxSliceIndex"
            :step="1"
            size="small"
            controls-position="right"
            class="form-input-full"
            :disabled="ws.reconstruction3d.reconstructionRoiLoading"
            @change="ws.handleReconstructionRoiDraftChange"
          />
        </el-form-item>
      </div>
    </el-form>
    <div class="reconstruction-roi-actions">
      <el-button
        type="primary"
        size="small"
        :loading="ws.reconstruction3d.reconstructionRoiLoading"
        @click="ws.saveReconstructionRoi"
      >
        {{ ws.reconstruction3d.reconstructionRoiDraftDirty ? $t('sbfsem.reconstructionRoi.confirm') : $t('sbfsem.reconstructionRoi.save') }}
      </el-button>
      <el-button
        size="small"
        :disabled="ws.reconstruction3d.reconstructionRoiLoading"
        @click="ws.clearReconstructionRoi"
      >
        {{ $t('sbfsem.reconstructionRoi.clear') }}
      </el-button>
      <el-button
        size="small"
        :disabled="ws.reconstruction3d.reconstructionRoiLoading"
        @click="ws.useFullStackReconstructionRoi"
      >
        {{ $t('sbfsem.reconstructionRoi.useFullStack') }}
      </el-button>
    </div>
    <div class="reconstruction-roi-secondary-actions">
      <el-button
        size="small"
        link
        type="primary"
        :disabled="!ws.stackInfo"
        @click="ws.applyCurrentSliceToReconstructionRoiZ"
      >
        {{ $t('sbfsem.reconstructionRoi.setZFromSlice') }}
      </el-button>
      <el-button
        size="small"
        link
        type="primary"
        :disabled="!ws.stackInfo"
        @click="ws.goDrawReconstructionRoiOnMainView"
      >
        {{ ws.reconstruction3d.reconstructionRoiDraftDirty ? $t('sbfsem.reconstructionRoi.redraw') : $t('sbfsem.reconstructionRoi.drawOnMain') }}
      </el-button>
      <el-button
        v-if="ws.reconstructionRoiDrawMode && ws.reconstructionRoiTool === 'polygon' && ws.reconstructionRoiPolygonDraft.length >= 3"
        size="small"
        link
        type="primary"
        @click="ws.finishReconstructionRoiPolygon"
      >
        Finish polygon
      </el-button>
      <el-button
        v-if="ws.reconstructionRoiDrawMode && ws.reconstructionRoiTool === 'polygon' && ws.reconstructionRoiPolygonDraft.length"
        size="small"
        link
        @click="ws.undoReconstructionRoiPolygonPoint"
      >
        Undo point
      </el-button>
    </div>
  </div>
</template>

<script>
export default {
  name: 'ReconstructionRoiPanel',
  inject: ['ws']
}
</script>

<style scoped>
.reconstruction-roi-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reconstruction-roi-summary {
  margin: 0;
}

.reconstruction-roi-draft-hint {
  margin: 0;
  color: var(--em-color-warning);
  font-weight: 600;
}

.reconstruction-roi-form {
  margin-bottom: 0;
}

.reconstruction-roi-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.reconstruction-roi-secondary-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
}
</style>
