<template>
  <div v-if="ws.stackWritable && ws.segment.labels.length" class="segment-viewer-edit-toolbar">
    <div class="toolbar-section toolbar-section--type">
      <span class="toolbar-label">{{ $t('sbfsem.tabs.toolbar.currentType') }}</span>
      <el-tag size="small" type="success" effect="plain">
        {{ ws.activeSegmentLabelName || $t('sbfsem.tabs.toolbar.notSelected') }}
      </el-tag>
      <el-color-picker
        v-if="ws.segment.activeLabelId"
        :model-value="ws.activeSegmentLabelColor"
        size="small"
        class="segment-toolbar-color-picker"
        :disabled="ws.segment.labelSaving"
        :title="$t('sbfsem.tabs.toolbar.changeColor')"
        @change="(color) => ws.updateSegmentLabelColor(ws.segment.activeLabelId, color)"
      />
    </div>

    <span class="toolbar-divider" aria-hidden="true" />

    <el-radio-group
      v-model="ws.segment.tool"
      class="toolbar-section toolbar-section--tools"
      size="small"
      :disabled="ws.segment.sam2Interactive"
      :title="toolStatusHint"
      @change="ws.handleSegmentToolChange"
    >
      <el-radio-button value="select" :title="$t('sbfsem.tabs.toolbar.selectDeleteTitle')">{{ $t('sbfsem.tabs.toolbar.selectDelete') }}</el-radio-button>
      <el-radio-button value="brush" :title="$t('sbfsem.tabs.toolbar.brushTitle')">{{ $t('sbfsem.tabs.common.brush') }}</el-radio-button>
      <el-radio-button value="contour" :title="$t('sbfsem.tabs.toolbar.contourTitle')">{{ $t('sbfsem.tabs.common.toolContour') }}</el-radio-button>
    </el-radio-group>

    <span class="toolbar-divider" aria-hidden="true" />

    <div class="toolbar-section toolbar-section--context" :title="toolStatusHint">
      <template v-if="ws.segment.sam2Interactive">
        <span class="toolbar-hint">{{ $t('sbfsem.tabs.toolbar.sam2Active') }}</span>
      </template>

      <template v-else-if="ws.segment.tool === 'select'">
        <el-tag v-if="ws.segment.pickedMaskCount" size="small" type="info" effect="plain">
          {{ $t('sbfsem.tabs.toolbar.selectedCount', { count: ws.segment.pickedMaskCount }) }}
        </el-tag>
        <el-button
          v-if="ws.segment.pickedMaskCount"
          size="small"
          type="danger"
          plain
          @click="ws.deletePickedMaskRegions"
        >
          {{ $t('sbfsem.tabs.common.delete') }}
        </el-button>
        <el-button
          v-if="ws.segment.pickedMaskCount"
          size="small"
          link
          @click="ws.clearPickedMaskRegions"
        >
          {{ $t('sbfsem.tabs.common.cancel') }}
        </el-button>
        <span v-else class="toolbar-hint">{{ $t('sbfsem.tabs.toolbar.clickToSelect') }}</span>
      </template>

      <template v-else-if="ws.segment.tool === 'brush'">
        <span class="toolbar-label">{{ $t('sbfsem.tabs.toolbar.brushSize') }}</span>
        <el-slider
          v-model="ws.segment.brushSize"
          class="segment-viewer-brush-slider"
          :min="4"
          :max="80"
          :step="2"
          :show-tooltip="false"
          :title="$t('sbfsem.tabs.toolbar.brushSizeTitle')"
        />
        <span class="segment-viewer-slider-value">{{ ws.segment.brushSize }}px</span>
      </template>

      <template v-else-if="ws.segment.tool === 'contour'">
        <el-switch
          v-model="ws.segment.contourManualClose"
          size="small"
          inline-prompt
          :active-text="$t('sbfsem.tabs.toolbar.notClosed')"
          :inactive-text="$t('sbfsem.tabs.toolbar.closed')"
          :title="$t('sbfsem.tabs.toolbar.contourCloseTitle')"
        />
        <span class="toolbar-label">{{ $t('sbfsem.tabs.toolbar.spacing') }}</span>
        <el-slider
          v-model="ws.segment.contourBrushSpacing"
          class="segment-viewer-spacing-slider"
          :min="1"
          :max="10"
          :step="1"
          :show-tooltip="false"
          :title="$t('sbfsem.tabs.toolbar.spacingTitle')"
        />
        <el-button size="small" :title="$t('sbfsem.tabs.toolbar.clearContourTitle')" @click="ws.clearContourDrawing">{{ $t('sbfsem.tabs.toolbar.clearContour') }}</el-button>
        <el-button
          v-if="ws.segment.contourManualClose"
          size="small"
          type="warning"
          plain
          :title="$t('sbfsem.tabs.toolbar.finishStrokeTitle')"
          @click="ws.closeContourStroke"
        >
          {{ $t('sbfsem.tabs.toolbar.finishStroke') }}
        </el-button>
        <el-button
          size="small"
          type="primary"
          :title="$t('sbfsem.tabs.toolbar.addContourTitle')"
          :loading="ws.segment.maskSaving"
          @click="ws.saveContourDrawing"
        >
          {{ $t('sbfsem.tabs.toolbar.addContour') }}
        </el-button>
      </template>
    </div>

    <div class="toolbar-section toolbar-section--actions">
      <el-button
        size="small"
        :disabled="!ws.canUndoMask"
        :title="$t('sbfsem.tabs.toolbar.undoTitle')"
        @click="ws.undoMaskEdit"
      >
        {{ $t('sbfsem.tabs.toolbar.undo') }}
      </el-button>
      <el-button
        size="small"
        :disabled="!ws.canRedoMask"
        :title="$t('sbfsem.tabs.toolbar.redoTitle')"
        @click="ws.redoMaskEdit"
      >
        {{ $t('sbfsem.tabs.toolbar.redo') }}
      </el-button>
      <el-button
        v-if="ws.segmentMaskSaveVisible"
        size="small"
        type="primary"
        plain
        :title="$t('sbfsem.tabs.toolbar.saveLayerTitle')"
        :loading="ws.segment.maskSaving"
        @click="ws.saveSegmentMaskNow"
      >
        {{ $t('sbfsem.tabs.toolbar.saveLayer') }}
      </el-button>
    </div>
  </div>
</template>

<script>
export default {
  name: 'SegmentViewerEditToolbar',
  inject: ['ws'],
  computed: {
    /**
     * Short hint for the current tool, used for the title attribute.
     */
    toolStatusHint () {
      if (this.ws.segment.sam2Interactive) {
        return this.$t('sbfsem.tabs.toolbar.hintSam2')
      }
      if (this.ws.segment.tool === 'select') {
        return this.$t('sbfsem.tabs.toolbar.hintSelect')
      }
      if (this.ws.segment.tool === 'brush') {
        return this.$t('sbfsem.tabs.toolbar.hintBrush')
      }
      if (this.ws.segment.tool === 'contour') {
        return this.$t('sbfsem.tabs.toolbar.hintContour')
      }
      return ''
    }
  }
}
</script>

<style scoped>
.segment-viewer-edit-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 0 8px;
  padding: 4px 10px;
  border-bottom: 1px solid var(--color-border);
  background: var(--em-bg-subtle, rgba(248, 250, 252, 0.92));
  overflow-x: auto;
}

.toolbar-section {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 6px;
}

.toolbar-section--type {
  gap: 4px;
}

.toolbar-section--tools {
  flex-shrink: 0;
}

.toolbar-section--context {
  flex: 1 1 auto;
  min-width: 0;
  gap: 6px;
}

.toolbar-section--actions {
  margin-left: auto;
  gap: 4px;
}

.toolbar-divider {
  flex-shrink: 0;
  width: 1px;
  height: 18px;
  background: var(--color-border, #dcdfe6);
}

.toolbar-label {
  font-size: 12px;
  color: var(--color-muted);
  white-space: nowrap;
}

.toolbar-hint {
  font-size: 12px;
  color: var(--color-muted);
  white-space: nowrap;
}

.segment-viewer-brush-slider,
.segment-viewer-spacing-slider {
  width: 80px;
  margin: 0;
}

.segment-viewer-brush-slider :deep(.el-slider__runway),
.segment-viewer-spacing-slider :deep(.el-slider__runway) {
  margin: 0;
}

.segment-viewer-slider-value {
  font-size: 12px;
  color: var(--color-muted);
  min-width: 32px;
  white-space: nowrap;
}

.segment-toolbar-color-picker :deep(.el-color-picker__trigger) {
  width: 20px;
  height: 20px;
  padding: 2px;
  border-radius: 4px;
}
</style>
