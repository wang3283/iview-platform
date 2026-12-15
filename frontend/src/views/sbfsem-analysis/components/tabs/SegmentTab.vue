<template>
  <div class="sbfsem-tab-panel segment-tab">
    <el-alert
      v-if="!ws.stackWritable"
      type="warning"
      :closable="false"
      show-icon
      class="demo-readonly-alert"
      :title="$t('common.demoReadonly.tip')"
    />
    <SbfsemTabSection :title="$t('sbfsem.tabs.segment.sectionTitle')" :subtitle="segmentSectionSubtitle">
      <div v-if="ws.stackWritable" class="tab-action-row">
        <el-button
          v-if="ws.segmentMaskSaveVisible"
          type="primary"
          :loading="ws.segment.maskSaving"
          @click="ws.saveSegmentMaskNow"
        >
          {{ $t('sbfsem.tabs.segment.saveLayer') }}
        </el-button>
        <el-tag
          v-if="ws.segment.maskDirty"
          size="small"
          type="warning"
          effect="plain"
        >
          {{ $t('sbfsem.tabs.segment.unsavedHint') }}
        </el-tag>
        <el-popconfirm
          :title="$t('sbfsem.tabs.segment.clearLayerConfirm')"
          :confirm-button-text="$t('sbfsem.tabs.common.clear')"
          :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
          :disabled="!ws.canClearCurrentSliceMask"
          @confirm="() => ws.clearCurrentSegmentMask()"
        >
          <template #reference>
            <el-button
              type="danger"
              plain
              :disabled="!ws.canClearCurrentSliceMask"
            >
              {{ $t('sbfsem.tabs.segment.clearLayerAll') }}
            </el-button>
          </template>
        </el-popconfirm>
      </div>
      <div v-if="ws.stackWritable && ws.segment.initialized && ws.segment.labels.length" class="segment-batch-panel">
        <div class="segment-batch-label">{{ $t('sbfsem.tabs.segment.batchClear') }}</div>
        <div class="segment-batch-grid">
          <el-input-number
            v-model="ws.segmentClearRangeStartDisplay"
            :min="1"
            :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
            controls-position="right"
            size="small"
          />
          <span class="segment-batch-sep">{{ $t('sbfsem.tabs.common.to') }}</span>
          <el-input-number
            v-model="ws.segmentClearRangeEndDisplay"
            :min="1"
            :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
            controls-position="right"
            size="small"
          />
          <el-select
            v-model="ws.segment.clearRangeLabelId"
            size="small"
            class="segment-batch-type"
            :disabled="ws.segmentClearMaskLoading || ws.segment.sam2BatchRunning"
          >
            <el-option
              v-for="label in ws.segment.labels"
              :key="label.id"
              :label="label.name"
              :value="label.id"
            />
            <el-option :label="$t('sbfsem.tabs.segment.allTypes')" :value="0" />
          </el-select>
          <el-popconfirm
            :title="ws.segmentClearRangeConfirmTitle"
            :confirm-button-text="$t('sbfsem.tabs.common.clear')"
            :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
            :disabled="ws.segmentClearMaskLoading || ws.segment.sam2BatchRunning"
            @confirm="() => ws.clearSegmentMasksInRange()"
          >
            <template #reference>
              <el-button
                type="danger"
                plain
                size="small"
                class="segment-batch-btn"
                :loading="ws.segmentClearMaskLoading"
                :disabled="ws.segment.sam2BatchRunning"
              >
                {{ ws.segmentClearRangeButtonLabel }}
              </el-button>
            </template>
          </el-popconfirm>
        </div>
      </div>
    </SbfsemTabSection>
    <template v-if="ws.segment.initialized">
      <SbfsemTabSection v-if="ws.stackWritable" :title="$t('sbfsem.tabs.segment.labelTypes')" compact>
              <div v-if="!ws.segment.labels.length" class="segment-label-create">
                <el-input
                  v-model="ws.segment.newLabelName"
                  :placeholder="$t('sbfsem.tabs.segment.labelNamePlaceholder')"
                  maxlength="80"
                  @keyup.enter="ws.createSegmentLabel"
                />
                <el-button
                  type="primary"
                  class="segment-label-create-btn"
                  :loading="ws.segment.labelSaving"
                  @click="ws.createSegmentLabel"
                >
                  {{ $t('sbfsem.tabs.segment.createAndAnnotate') }}
                </el-button>
              </div>
              <template v-else>
                <el-radio-group
                  v-model="ws.segment.activeLabelId"
                  class="segment-label-group"
                  @change="ws.handleActiveLabelChange"
                >
                  <div
                    v-for="label in ws.segment.labels"
                    :key="label.id"
                    class="segment-label-row"
                  >
                    <el-color-picker
                      :model-value="label.color"
                      size="small"
                      class="segment-label-color-picker"
                      :disabled="ws.segment.labelSaving"
                      @mousedown.stop
                      @click.stop
                      @change="(color) => ws.updateSegmentLabelColor(label.id, color)"
                    />
                    <el-radio
                      :value="label.id"
                      class="segment-label-option"
                    >
                      <template v-if="ws.segment.editingLabelId === label.id">
                        <el-input
                          v-model="ws.segment.editingLabelName"
                          size="small"
                          maxlength="80"
                          class="segment-label-edit-input"
                          @click.stop
                          @keyup.enter="ws.saveSegmentLabelEdit(label.id)"
                        />
                      </template>
                      <template v-else>
                        {{ label.name }}
                      </template>
                    </el-radio>
                    <div class="segment-label-row-actions" @click.stop>
                      <el-select
                        :model-value="label.displayMode || 'contour'"
                        size="small"
                        class="segment-label-display-select"
                        :disabled="ws.segment.labelSaving"
                        @change="ws.updateSegmentLabelDisplayMode(label.id, $event)"
                      >
                        <el-option :label="$t('sbfsem.tabs.common.displayContour')" value="contour" />
                        <el-option :label="$t('sbfsem.tabs.common.displayFill')" value="fill" />
                        <el-option :label="$t('sbfsem.tabs.common.displayBoth')" value="both" />
                      </el-select>
                      <template v-if="ws.segment.editingLabelId === label.id">
                        <el-button
                          size="small"
                          link
                          type="primary"
                          :loading="ws.segment.labelSaving"
                          @click="ws.saveSegmentLabelEdit(label.id)"
                        >
                          {{ $t('sbfsem.tabs.common.save') }}
                        </el-button>
                        <el-button
                          size="small"
                          link
                          @click="ws.cancelSegmentLabelEdit"
                        >
                          {{ $t('sbfsem.tabs.common.cancel') }}
                        </el-button>
                      </template>
                      <template v-else>
                        <el-button
                          size="small"
                          link
                          @click="ws.startSegmentLabelEdit(label)"
                        >
                          {{ $t('sbfsem.tabs.common.edit') }}
                        </el-button>
                        <el-popconfirm
                          :title="$t('sbfsem.tabs.segment.deleteLabelConfirm', { name: label.name })"
                          :confirm-button-text="$t('sbfsem.tabs.common.delete')"
                          :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
                          @confirm="() => ws.deleteSegmentLabel(label.id)"
                        >
                          <template #reference>
                            <el-button
                              size="small"
                              link
                              type="danger"
                              :loading="ws.segment.labelDeletingId === label.id"
                            >
                              {{ $t('sbfsem.tabs.common.delete') }}
                            </el-button>
                          </template>
                        </el-popconfirm>
                      </template>
                    </div>
                  </div>
                </el-radio-group>
                <div class="segment-label-actions">
                  <el-input
                    v-model="ws.segment.newLabelName"
                    size="small"
                    :placeholder="$t('sbfsem.tabs.segment.newTypePlaceholder')"
                    maxlength="80"
                    class="segment-label-add-input"
                    @keyup.enter="ws.createSegmentLabel"
                  />
                  <el-button size="small" :loading="ws.segment.labelSaving" @click="ws.createSegmentLabel">
                    {{ $t('sbfsem.tabs.segment.addType') }}
                  </el-button>
                </div>
              </template>
      </SbfsemTabSection>
      <SbfsemTabSection
                v-if="ws.stackWritable && ws.segment.labels.length"
                :title="$t('sbfsem.tabs.segment.toolsTitle')"
                compact
                plain
              >
              <el-form label-position="top" class="sbfsem-side-form segment-tools-form">
                <template v-if="ws.segment.sam2.available">
                  <div class="segment-interaction-actions">
                    <el-button
                      v-if="!ws.segment.sam2Interactive"
                      type="primary"
                      :disabled="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.enterSam2Interaction"
                    >
                      {{ $t('sbfsem.tabs.segment.sam2Enter') }}
                    </el-button>
                    <el-button
                      v-else
                      type="warning"
                      :disabled="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.exitSam2Interaction"
                    >
                      {{ $t('sbfsem.tabs.segment.sam2Exit') }}
                    </el-button>
                  </div>
                  <template v-if="ws.segment.sam2Interactive">
                  <el-form-item :label="$t('sbfsem.tabs.segment.promptMode')">
                    <el-radio-group
                      v-model="ws.segment.sam2PromptMode"
                      :disabled="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @change="ws.handleSam2PromptModeChange"
                    >
                      <el-radio-button value="point">{{ $t('sbfsem.tabs.segment.promptPoint') }}</el-radio-button>
                      <el-radio-button value="rough">{{ $t('sbfsem.tabs.segment.promptRough') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <template v-if="ws.segment.sam2PromptMode === 'point'">
                  <el-form-item :label="$t('sbfsem.tabs.segment.pointType')">
                    <el-radio-group
                      v-model="ws.segment.sam2PointMode"
                      :disabled="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                    >
                      <el-radio-button :value="1">{{ $t('sbfsem.tabs.segment.foregroundPoint') }}</el-radio-button>
                      <el-radio-button :value="0">{{ $t('sbfsem.tabs.segment.backgroundPoint') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.instantSegment')">
                    <el-switch
                      v-model="ws.segment.sam2AutoRun"
                      :active-text="$t('sbfsem.tabs.common.switchOn')"
                      :inactive-text="$t('sbfsem.tabs.common.switchOff')"
                      :disabled="ws.segment.sam2BatchRunning"
                      @change="ws.handleSam2AutoRunChange"
                    />
                    <div
                      v-if="ws.segment.sam2AutoRun && ws.sam2InstantPendingCount > 0"
                      class="field-hint sam2-instant-queue-hint"
                    >
                      {{ $t('sbfsem.tabs.segment.instantQueue', { count: ws.sam2InstantPendingCount }) }}
                    </div>
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.propagateScope')">
                    <el-radio-group
                      v-model="ws.segment.sam2Scope"
                      :disabled="ws.segment.sam2BatchRunning"
                    >
                      <el-radio-button value="current">{{ $t('sbfsem.tabs.common.scopeCurrent') }}</el-radio-button>
                      <el-radio-button value="all">{{ $t('sbfsem.tabs.common.scopeAll') }}</el-radio-button>
                      <el-radio-button value="range">{{ $t('sbfsem.tabs.common.scopeRange') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item v-if="ws.segment.sam2Scope === 'range'" :label="$t('sbfsem.tabs.common.sliceRangeLabel')">
                    <div class="segment-range-inputs">
                      <el-input-number
                        v-model="ws.segmentSam2RangeStartDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                      <span>{{ $t('sbfsem.tabs.common.to') }}</span>
                      <el-input-number
                        v-model="ws.segmentSam2RangeEndDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                    </div>
                  </el-form-item>
                  <el-form-item v-if="ws.sam2PropagationMode" :label="$t('sbfsem.tabs.segment.continueLabel')">
                    <el-checkbox v-model="ws.segment.sam2SkipMasked" :disabled="ws.segment.sam2BatchRunning">
                      {{ $t('sbfsem.tabs.segment.skipMasked') }}
                    </el-checkbox>
                  </el-form-item>
                  <div v-if="ws.sam2PropagationMode && ws.segment.sam2LastBatchRange" class="field-hint">
                    {{ $t('sbfsem.tabs.segment.lastPropagate', {
                      start: ws.segment.sam2LastBatchRange.start + 1,
                      end: ws.segment.sam2LastBatchRange.end + 1
                    }) }}
                  </div>
                  <div v-if="ws.sam2PropagationMode" class="segment-continue-actions">
                    <el-button
                      size="small"
                      :disabled="ws.segment.sam2BatchRunning || !ws.hasSam2PromptPoints"
                      @click="ws.prepareContinueSam2BatchRange"
                    >
                      {{ $t('sbfsem.tabs.segment.continueFromLast') }}
                    </el-button>
                  </div>
                  <div class="segment-actions">
                    <el-button
                      type="primary"
                      :disabled="ws.sam2PrimaryButtonDisabled"
                      :loading="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.runSam2Segmentation()"
                    >
                      {{ ws.sam2PrimaryButtonLabel }}
                    </el-button>
                    <el-button
                      :disabled="!ws.hasSam2PromptPoints || ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.clearSam2Points"
                    >
                      {{ $t('sbfsem.tabs.segment.clearPoints', { count: ws.segment.sam2Points.length }) }}
                    </el-button>
                  </div>
                  <el-progress
                    v-if="ws.segment.sam2BatchRunning"
                    :percentage="ws.segmentSam2BatchPercent"
                    :stroke-width="10"
                    :format="ws.sam2BatchProgressFormat"
                    style="margin-top: 8px"
                  />
                  <div
                    v-if="ws.segment.sam2BatchRunning"
                    class="field-hint sam2-batch-sidebar-hint"
                  >
                    {{ $t('sbfsem.tabs.segment.batchProgress', {
                      current: ws.segment.sam2BatchProgress.current,
                      total: ws.segment.sam2BatchProgress.total
                    }) }}
                  </div>
                  </template>
                  <template v-else>
                  <el-form-item :label="$t('sbfsem.tabs.segment.roughTool')">
                    <el-radio-group
                      v-model="ws.segment.sam2RoughTool"
                      :disabled="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @change="ws.handleSam2RoughToolChange"
                    >
                      <el-radio-button value="brush">{{ $t('sbfsem.tabs.common.brush') }}</el-radio-button>
                      <el-radio-button value="rectangle">{{ $t('sbfsem.tabs.common.toolRectangle') }}</el-radio-button>
                      <el-radio-button value="circle">{{ $t('sbfsem.tabs.common.toolCircle') }}</el-radio-button>
                      <el-radio-button value="contour">{{ $t('sbfsem.tabs.common.toolContour') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.brushSize')">
                    <el-slider
                      v-model="ws.segment.brushSize"
                      :min="6"
                      :max="120"
                      :step="2"
                      :disabled="ws.segment.sam2RoughTool !== 'brush'"
                    />
                  </el-form-item>
                  <template v-if="ws.segment.sam2RoughTool === 'contour'">
                    <el-form-item :label="$t('sbfsem.tabs.segment.lassoSpacing')">
                      <el-slider
                        v-model="ws.segment.contourBrushSpacing"
                        :min="1"
                        :max="12"
                        :step="1"
                      />
                    </el-form-item>
                    <el-form-item :label="$t('sbfsem.tabs.segment.manualClose')">
                      <el-switch
                        v-model="ws.segment.contourManualClose"
                        :active-text="$t('sbfsem.tabs.common.switchOn')"
                        :inactive-text="$t('sbfsem.tabs.common.switchOff')"
                      />
                    </el-form-item>
                    <div class="segment-contour-actions">
                      <el-button
                        v-if="ws.segment.contourManualClose"
                        size="small"
                        @click="ws.closeContourStroke"
                      >
                        {{ $t('sbfsem.tabs.segment.finishContour') }}
                      </el-button>
                      <el-button
                        size="small"
                        type="primary"
                        @click="ws.saveContourDrawing"
                      >
                        {{ $t('sbfsem.tabs.segment.finishAndSegment') }}
                      </el-button>
                      <el-button
                        size="small"
                        @click="ws.clearContourDrawing"
                      >
                        {{ $t('sbfsem.tabs.segment.clearCurrentContour') }}
                      </el-button>
                    </div>
                    <p class="field-hint">
                      {{ $t('sbfsem.tabs.segment.contourHint') }}
                    </p>
                  </template>
                  <el-form-item :label="$t('sbfsem.tabs.segment.drawInstantSegment')">
                    <el-switch
                      v-model="ws.segment.sam2AutoRun"
                      :active-text="$t('sbfsem.tabs.common.switchOn')"
                      :inactive-text="$t('sbfsem.tabs.common.switchOff')"
                      :disabled="ws.segment.sam2BatchRunning"
                      @change="ws.handleSam2AutoRunChange"
                    />
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.propagateScope')">
                    <el-radio-group
                      v-model="ws.segment.sam2Scope"
                      :disabled="ws.segment.sam2BatchRunning"
                    >
                      <el-radio-button value="current">{{ $t('sbfsem.tabs.common.scopeCurrent') }}</el-radio-button>
                      <el-radio-button value="all">{{ $t('sbfsem.tabs.common.scopeAll') }}</el-radio-button>
                      <el-radio-button value="range">{{ $t('sbfsem.tabs.common.scopeRange') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item v-if="ws.segment.sam2Scope === 'range'" :label="$t('sbfsem.tabs.common.sliceRangeLabel')">
                    <div class="segment-range-inputs">
                      <el-input-number
                        v-model="ws.segmentSam2RangeStartDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                      <span>{{ $t('sbfsem.tabs.common.to') }}</span>
                      <el-input-number
                        v-model="ws.segmentSam2RangeEndDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                    </div>
                  </el-form-item>
                  <div v-if="ws.segment.sam2RoughPrompt || ws.segment.sam2RoughLayerHasPixels" class="field-hint">
                    {{ $t('sbfsem.tabs.segment.roughPromptSet') }}
                  </div>
                  <div class="segment-actions">
                    <el-button
                      type="primary"
                      :disabled="ws.sam2PrimaryButtonDisabled"
                      :loading="ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.runSam2Segmentation()"
                    >
                      {{ ws.sam2PrimaryButtonLabel }}
                    </el-button>
                    <el-button
                      :disabled="!ws.hasSam2Prompt || ws.segment.sam2Loading || ws.segment.sam2BatchRunning"
                      @click="ws.clearSam2RoughPrompt"
                    >
                      {{ $t('sbfsem.tabs.segment.clearRough') }}
                    </el-button>
                  </div>
                  </template>
                  </template>
                </template>
                <template v-else>
                  <div class="field-hint">{{ ws.segmentSam2ReasonDisplay || $t('sbfsem.tabs.segment.sam2Unavailable') }}</div>
                </template>
                <template v-if="ws.segment.sam3.available">
                  <div class="subsection-divider">{{ $t('sbfsem.tabs.segment.sam3Section') }}</div>
                  <el-form-item :label="$t('sbfsem.tabs.segment.sam3Roi')">
                    <el-radio-group
                      v-model="ws.segment.sam3RoiTool"
                      size="small"
                      class="sam3-roi-tool-group"
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                      @change="ws.handleSam3RoiToolChange"
                    >
                      <el-radio-button value="rectangle">{{ $t('sbfsem.tabs.common.toolRectangle') }}</el-radio-button>
                      <el-radio-button value="ellipse">{{ $t('sbfsem.tabs.common.toolEllipse') }}</el-radio-button>
                      <el-radio-button value="polygon">{{ $t('sbfsem.tabs.common.toolPolygon') }}</el-radio-button>
                    </el-radio-group>
                    <el-button
                      size="small"
                      style="width: 100%; margin-top: 8px"
                      :type="ws.segment.sam3RoiPick ? 'primary' : 'default'"
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                      @click="ws.toggleSam3RoiPick"
                    >
                      {{ ws.segment.sam3RoiPick ? $t('sbfsem.tabs.segment.sam3ExitRoi') : $t('sbfsem.tabs.segment.sam3DrawRoi') }}
                    </el-button>
                    <p class="field-hint compact-hint">
                      {{ ws.segment.sam3RoiPick
                        ? ws.sam3RoiPickHintText
                        : (ws.segment.sam3Roi
                          ? ws.sam3RoiSummaryText
                          : $t('sbfsem.tabs.segment.sam3NoRoiHint')) }}
                    </p>
                    <el-button
                      v-if="ws.segment.sam3RoiPick && ws.segment.sam3RoiTool === 'polygon' && ws.segment.sam3RoiPolygonDraft.length >= 3"
                      size="small"
                      style="width: 100%; margin-top: 4px"
                      type="success"
                      @click="ws.finishSam3RoiPolygon"
                    >
                      {{ $t('sbfsem.tabs.segment.sam3FinishPolygon', { count: ws.segment.sam3RoiPolygonDraft.length }) }}
                    </el-button>
                    <el-button
                      v-if="ws.segment.sam3RoiPick && ws.segment.sam3RoiTool === 'polygon' && ws.segment.sam3RoiPolygonDraft.length"
                      size="small"
                      link
                      type="primary"
                      @click="ws.undoSam3RoiPolygonPoint"
                    >
                      {{ $t('sbfsem.tabs.segment.sam3UndoVertex') }}
                    </el-button>
                    <el-button
                      v-if="ws.segment.sam3Roi"
                      size="small"
                      link
                      type="primary"
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                      @click="ws.clearSam3Roi"
                    >
                      {{ $t('sbfsem.tabs.segment.sam3ClearRoi') }}
                    </el-button>
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.sam3Exemplar')">
                    <el-button
                      size="small"
                      style="width: 100%"
                      :type="ws.segment.sam3ExemplarPick ? 'warning' : 'default'"
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                      @click="ws.toggleSam3ExemplarPick"
                    >
                      {{ ws.segment.sam3ExemplarPick ? $t('sbfsem.tabs.segment.sam3ExitExemplar') : $t('sbfsem.tabs.segment.sam3PickExemplar') }}
                    </el-button>
                    <p class="field-hint compact-hint">
                      {{ ws.segment.sam3ExemplarPick
                        ? $t('sbfsem.tabs.segment.sam3ExemplarPickHint')
                        : $t('sbfsem.tabs.segment.sam3ExemplarIdleHint') }}
                    </p>
                    <div v-if="ws.segment.sam3Exemplars.length" class="sam3-exemplar-chip-row">
                      <el-tag
                        v-for="(item, itemIndex) in ws.segment.sam3Exemplars"
                        :key="`ws.sam3-chip-${item.regionKey || itemIndex}`"
                        class="sam3-exemplar-chip"
                        size="small"
                        closable
                        @close="ws.removeSam3Exemplar(itemIndex)"
                      >
                        {{ $t('sbfsem.tabs.segment.sam3ExemplarChip', {
                          index: itemIndex + 1,
                          name: item.labelName || $t('sbfsem.tabs.common.annotation')
                        }) }}
                      </el-tag>
                      <el-button
                        class="sam3-exemplar-clear-btn"
                        size="small"
                        link
                        @click="ws.clearSam3Exemplars"
                      >
                        {{ $t('sbfsem.tabs.segment.sam3ClearExemplars') }}
                      </el-button>
                    </div>
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.sam3Confidence')">
                    <el-slider
                      v-model="ws.segment.sam3Conf"
                      :min="0.05"
                      :max="0.95"
                      :step="0.05"
                      show-input
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                    />
                  </el-form-item>
                  <el-form-item :label="$t('sbfsem.tabs.segment.sam3ExpandScope')">
                    <el-radio-group
                      v-model="ws.segment.sam3Scope"
                      :disabled="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                    >
                      <el-radio-button value="current">{{ $t('sbfsem.tabs.common.scopeCurrent') }}</el-radio-button>
                      <el-radio-button value="range">{{ $t('sbfsem.tabs.common.scopeRangeSlices') }}</el-radio-button>
                    </el-radio-group>
                  </el-form-item>
                  <el-form-item v-if="ws.segment.sam3Scope === 'range'" :label="$t('sbfsem.tabs.common.sliceRangeLabel')">
                    <div class="segment-range-inputs">
                      <el-input-number
                        v-model="ws.segmentSam3RangeStartDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                      <span>{{ $t('sbfsem.tabs.common.to') }}</span>
                      <el-input-number
                        v-model="ws.segmentSam3RangeEndDisplay"
                        :min="1"
                        :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                        controls-position="right"
                      />
                    </div>
                  </el-form-item>
                  <div class="segment-actions">
                    <el-button
                      type="primary"
                      :disabled="ws.sam3ExemplarButtonDisabled"
                      :loading="ws.segment.sam3Loading || ws.segment.sam3BatchRunning"
                      @click="ws.runSam3ExemplarSegmentation"
                    >
                      {{ ws.sam3PrimaryButtonLabel }}
                    </el-button>
                  </div>
                  <p
                    v-if="!ws.sam3ExemplarButtonDisabled && !ws.segment.sam3Exemplars.length"
                    class="field-hint compact-hint"
                  >
                    {{ $t('sbfsem.tabs.segment.sam3RunHint') }}
                  </p>
                  <el-progress
                    v-if="ws.segmentSam3ProgressVisible"
                    :percentage="ws.segmentSam3ProgressPercent"
                    :stroke-width="10"
                    :format="ws.sam3BatchProgressFormat"
                    style="margin-top: 8px"
                  />
                  <div
                    v-if="ws.segmentSam3ProgressVisible"
                    class="field-hint sam2-batch-sidebar-hint"
                  >
                    {{ ws.segmentSam3ProgressText }}
                  </div>
                </template>
                <div
                  v-else-if="ws.segment.sam3.reason && !ws.isSam3StatusChecking"
                  class="field-hint"
                >
                  {{ ws.segmentSam3ReasonDisplay }}
                </div>
                <el-form-item :label="$t('sbfsem.tabs.segment.showOverlay')">
                  <el-switch
                    v-model="ws.segment.showOverlay"
                    :active-text="$t('sbfsem.tabs.common.switchOn')"
                    :inactive-text="$t('sbfsem.tabs.common.switchOff')"
                    @change="ws.refreshPreview"
                  />
                </el-form-item>
                <el-form-item
                  v-if="ws.segment.showOverlay && ws.segment.labels.length"
                  :label="$t('sbfsem.tabs.segment.allTypesStyle')"
                >
                  <el-radio-group
                    v-model="ws.segment.batchDisplayMode"
                    size="small"
                    @change="ws.applyBatchLabelDisplayMode"
                  >
                    <el-radio-button value="contour">
                      {{ $t('sbfsem.tabs.common.displayContour') }}
                    </el-radio-button>
                    <el-radio-button value="fill">
                      {{ $t('sbfsem.tabs.common.displayFill') }}
                    </el-radio-button>
                    <el-radio-button value="both">
                      {{ $t('sbfsem.tabs.common.displayBoth') }}
                    </el-radio-button>
                  </el-radio-group>
                </el-form-item>
                <el-form-item :label="$t('sbfsem.tabs.segment.useAligned')">
                  <el-switch
                    v-model="ws.displayParams.aligned"
                    :active-text="$t('sbfsem.tabs.common.switchOn')"
                    :inactive-text="$t('sbfsem.tabs.common.switchOff')"
                    :disabled="!ws.hasAlignmentTransforms || !ws.stackWritable"
                    @change="ws.handleAlignedChange"
                  />
                </el-form-item>
                <div
                  v-if="ws.segment.sam2LastResult || (ws.segment.maskStats && ws.segment.maskStats.hasMask) || ws.segment.sam2Loading || ws.showSegmentEditToolbar"
                  class="segment-result-panel"
                >
                  <div class="segment-preview-header">
                    <div class="section-title">{{ $t('sbfsem.tabs.segment.previewTitle') }}</div>
                    <div v-if="ws.showSegmentEditToolbar" class="segment-preview-edit-actions">
                      <el-popconfirm
                        :title="$t('sbfsem.tabs.segment.clearLayerConfirm')"
                        :confirm-button-text="$t('sbfsem.tabs.common.clear')"
                        :cancel-button-text="$t('sbfsem.tabs.common.cancel')"
                        :disabled="!ws.canClearCurrentSliceMask"
                        @confirm="() => ws.clearCurrentSegmentMask()"
                      >
                        <template #reference>
                          <el-button
                            size="small"
                            type="danger"
                            plain
                            :disabled="!ws.canClearCurrentSliceMask"
                          >
                            {{ $t('sbfsem.tabs.segment.clearLayerShort') }}
                          </el-button>
                        </template>
                      </el-popconfirm>
                    </div>
                  </div>
                  <div v-if="ws.segment.sam2LastResult" class="field-hint segment-last-result">
                    {{ $t('sbfsem.tabs.segment.lastResult', {
                      slice: ws.segment.sam2LastResult.sliceIndex + 1,
                      coverage: ws.segment.sam2LastResult.coveragePercent
                    }) }}
                    <span v-if="ws.segment.sam2LastResult.batchCount">
                      {{ $t('sbfsem.tabs.segment.lastResultBatch', { count: ws.segment.sam2LastResult.batchCount }) }}
                    </span>
                  </div>
                  <div v-if="ws.segment.maskStats && ws.segment.maskStats.hasMask" class="field-hint">
                    {{ $t('sbfsem.tabs.segment.maskStats', {
                      name: ws.activeSegmentLabelName || $t('sbfsem.tabs.common.unnamed'),
                      coverage: ws.segment.maskStats.coveragePercent,
                      fg: ws.segment.maskStats.foregroundPixels.toLocaleString(),
                      total: ws.segment.maskStats.totalPixels.toLocaleString()
                    }) }}
                  </div>
                  <div v-else-if="!ws.segment.sam2Loading && !ws.sam2InstantPendingCount" class="field-hint">
                    {{ $t('sbfsem.tabs.segment.noMask') }}
                  </div>
                  <div class="segment-mask-preview">
                    <img
                      v-if="ws.segmentMaskPreviewUrl"
                      :src="ws.segmentMaskPreviewUrl"
                      :alt="$t('sbfsem.tabs.segment.previewAlt')"
                      @load="ws.handleMaskPreviewLoad"
                    >
                    <div v-else class="preview-placeholder">{{ $t('sbfsem.tabs.segment.previewLoading') }}</div>
                  </div>
                </div>
        </el-form>
      </SbfsemTabSection>
      <SbfsemTabSection
        v-if="ws.segment.labels.length"
        :title="$t('sbfsem.tabs.segment.objectsTitle')"
        :subtitle="objectPanelSubtitle"
        compact
        plain
      >
        <SegmentMaskObjectsPanel />
      </SbfsemTabSection>
    </template>
  </div>
</template>

<script>
import SbfsemTabSection from '../SbfsemTabSection.vue'
import SegmentMaskObjectsPanel from '../SegmentMaskObjectsPanel.vue'

export default {
  name: 'SegmentTab',
  components: { SbfsemTabSection, SegmentMaskObjectsPanel },
  inject: ['ws'],
  computed: {
    /**
     * Subtitle of the structure segmentation section.
     */
    segmentSectionSubtitle () {
      if (this.ws.activeSegmentLabelName) {
        return this.$t('sbfsem.tabs.segment.currentType', { name: this.ws.activeSegmentLabelName })
      }
      return this.ws.segmentStatusText
    },
    /**
     * Subtitle of the current-slice objects panel.
     */
    objectPanelSubtitle () {
      const total = this.ws.segment.maskObjectsTotal || 0
      if (total > 0) {
        return this.$t('sbfsem.tabs.segment.objectsSubtitleWithCount', { total })
      }
      return this.$t('sbfsem.tabs.segment.objectsSubtitleEmpty')
    }
  }
}
</script>
