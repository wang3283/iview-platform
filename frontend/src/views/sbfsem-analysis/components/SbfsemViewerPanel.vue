<template>
  <section class="tool-card viewer-panel">
      <div class="viewer-toolbar">
        <div class="viewer-toolbar-main">
          <div>
            <div class="section-title">
              {{ ws.isReconstructionTabActive ? $t('sbfsem.viewer.titleRecon') : $t('sbfsem.viewer.titleSlice') }}
            </div>
            <div class="section-meta">
              {{ ws.isReconstructionTabActive ? ws.reconstructionLabelNames : (ws.currentSliceName || $t('sbfsem.viewer.waitingLoad')) }}
            </div>
          </div>
          <div v-if="!ws.isReconstructionTabActive" class="viewer-slice-nav">
            <el-button-group>
              <el-button
                size="small"
                :disabled="!ws.stackInfo"
                @click="ws.stepSlice(-1)"
              >
                {{ $t('sbfsem.viewer.prevSlice') }}
              </el-button>
              <el-input-number
                v-model="ws.sliceIndexDisplay"
                class="viewer-slice-picker"
                size="small"
                :min="1"
                :max="ws.stackInfo ? ws.stackInfo.sliceCount : 1"
                :disabled="!ws.stackInfo"
                controls-position="right"
              />
              <el-button
                size="small"
                :disabled="!ws.stackInfo"
                @click="ws.stepSlice(1)"
              >
                {{ $t('sbfsem.viewer.nextSlice') }}
              </el-button>
            </el-button-group>
          </div>
        </div>
        <div class="viewer-toolbar-actions">
          <div v-if="!ws.isReconstructionTabActive" class="viewer-zoom-controls">
            <el-button size="small" :disabled="!ws.stackInfo" @click="ws.adjustViewerZoom(-0.25)">
              {{ $t('sbfsem.viewer.zoomOut') }}
            </el-button>
            <el-button size="small" :disabled="!ws.stackInfo" @click="ws.resetViewerZoom">
              {{ ws.viewerZoomLabel }}
            </el-button>
            <el-button size="small" :disabled="!ws.stackInfo" @click="ws.adjustViewerZoom(0.25)">
              {{ $t('sbfsem.viewer.zoomIn') }}
            </el-button>
          </div>
          <el-button
            v-if="ws.isReconstructionTabActive && ws.canRunReconstruction3d"
            type="primary"
            :loading="ws.reconstruction3d.previewLoading"
            :disabled="ws.reconstruction3d.loading"
            @click="ws.runReconstructionPreview"
          >
            {{ ws.reconstructionBuildButtonLabel }}
          </el-button>
          <el-button
            type="primary"
            :loading="ws.loading"
            @click="ws.loadStack"
          >
            {{ $t('sbfsem.viewer.reload') }}
          </el-button>
        </div>
      </div>

      <SegmentViewerEditToolbar
        v-if="!ws.isReconstructionTabActive && ws.showSegmentEditToolbar"
      />

      <div v-loading="ws.imageStageLoading && !ws.isReconstructionTabActive" class="image-stage">
        <div
          v-if="ws.keepReconstructionViewerMounted"
          v-show="ws.showReconstructionViewer"
          class="mesh-viewport"
        >
          <div class="mesh-viewport-canvas">
            <!-- SBFSEM block-face browsing -->
            <SbfsemBlockBrowser
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'block' && ws.hasSbfsemBlockPreview"
              ref="blockBrowser"
              :brick-meta="ws.reconstruction3d.volumeBrick"
              :transfer-function="ws.sbfsemBlockTf"
              :slab-min="ws.reconstruction3d.blockBrowse.slabMin"
              :slab-max="ws.reconstruction3d.blockBrowse.slabMax"
              :slab-axis="ws.reconstruction3d.blockBrowse.slabAxis"
              :auto-rotate="ws.reconstruction3d.blockBrowse.autoRotate"
              :active="ws.showReconstructionViewer"
              height="100%"
            />
            <ReconstructionMeshViewer
              v-show="ws.reconstruction3d.sbfsemDisplayMode === 'mesh'"
              ref="mainMeshViewer"
              :mesh-layers="ws.reconstructionMeshLayers"
              :stack-config="ws.reconstructionStackConfig"
              :show-mesh="ws.reconstruction3d.previewMode !== 'stack'"
              :show-stack="ws.reconstruction3d.previewMode !== 'mesh'"
              :visible-stack-count="ws.reconstruction3d.stackAnimation.visibleCount"
              :z-exaggeration="ws.reconstruction3d.zExaggeration"
              :clip-enabled="ws.reconstruction3d.clipEnabled"
              :clip-axis="ws.reconstruction3d.clipAxis"
              :clip-position="ws.reconstruction3d.clipPosition"
              :highlighted-label-ids="ws.componentExplorerHighlightedLabelIds"
              :dimmed-label-ids="ws.componentExplorerDimmedLabelIds"
              :component-highlights="ws.componentExplorerHighlights"
              :show-capture-controls="ws.isReconstructionTabActive"
              :active="ws.showReconstructionViewer && ws.reconstruction3d.sbfsemDisplayMode === 'mesh'"
              height="100%"
              @stack-animation-change="ws.handleStackAnimationChange"
              @capture-request="ws.handleReconstructionCaptureRequest"
            />
            <div
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'block' && !ws.hasSbfsemBlockPreview && !ws.reconstruction3d.volumeLoading && !ws.reconstructionProgressVisible"
              class="mesh-build-hint"
            >
              <div class="mesh-build-hint-title">{{ $t('sbfsem.viewer.blockBrowseTitle') }}</div>
              <div class="mesh-build-hint-text">
                {{ $t('sbfsem.viewer.blockBrowseHint') }}
              </div>
              <el-button
                type="primary"
                size="large"
                :loading="ws.reconstruction3d.volumeLoading"
                @click="ws.loadSbfsemBlockPreview"
              >
                {{ $t('sbfsem.viewer.loadBlockBrowse') }}
              </el-button>
            </div>
            <div
              v-else-if="ws.reconstruction3d.sbfsemDisplayMode === 'mesh' && !ws.hasReconstructionMesh && !ws.reconstructionProgressVisible && ws.canRunReconstruction3d"
              class="mesh-build-hint"
            >
              <div class="mesh-build-hint-title">{{ $t('sbfsem.viewer.meshHintTitle') }}</div>
              <div class="mesh-build-hint-text">
                {{ $t('sbfsem.viewer.meshHintText') }}
              </div>
              <el-button
                type="primary"
                size="large"
                :loading="ws.reconstruction3d.previewLoading"
                :disabled="ws.reconstruction3d.loading"
                @click="ws.runReconstructionPreview"
              >
                {{ ws.reconstructionBuildButtonLabel }}
              </el-button>
            </div>
            <div
              v-if="ws.reconstructionProgressVisible || ws.reconstruction3d.volumeLoading"
              class="reconstruction-progress-overlay"
            >
              <div class="sam2-batch-progress-card">
                <div class="sam2-batch-progress-title">
                  {{
                    ws.reconstruction3d.volumeLoading
                      ? $t('sbfsem.viewer.blockBrowseLoading')
                      : $t('sbfsem.viewer.reconTitle')
                  }}
                </div>
                <el-progress
                  v-if="ws.reconstruction3d.loading || ws.reconstruction3d.previewLoading || ws.reconstruction3d.volumeLoading"
                  :percentage="ws.reconstruction3d.volumeLoading
                    ? Number((ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.percent) || 30)
                    : ws.reconstructionProgressPercent"
                  :indeterminate="ws.reconstruction3d.volumeLoading && !Number(ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.percent)"
                  :stroke-width="12"
                  :status="ws.reconstructionProgressStatus"
                />
                <div class="sam2-batch-progress-text">
                  {{
                    ws.reconstruction3d.volumeLoading
                      ? ((ws.reconstruction3d.volumeBrickProgress && ws.reconstruction3d.volumeBrickProgress.message)
                        || $t('sbfsem.viewer.blockBrowseBuilding'))
                      : ws.reconstructionProgressText
                  }}
                </div>
                <el-button
                  v-if="ws.reconstructionJobCancelable"
                  size="small"
                  type="warning"
                  plain
                  class="reconstruction-cancel-btn"
                  @click="ws.cancelReconstructionJob"
                >
                  {{ $t('sbfsem.reconstructionProgress.cancel') }}
                </el-button>
              </div>
            </div>
          </div>
          <div class="mesh-viewport-controls">
            <!-- SBFSEM: block-face browsing / grid -->
            <div
              v-if="ws.isReconstructionTabActive"
              class="mesh-viewport-control-row block-browse-control-row"
            >
              <span class="mesh-viewport-label">{{ $t('sbfsem.viewer.display') }}</span>
              <el-radio-group
                :model-value="ws.reconstruction3d.sbfsemDisplayMode"
                size="small"
                @change="ws.setSbfsemDisplayMode"
              >
                <el-radio-button value="block">{{ $t('sbfsem.viewer.blockBrowse') }}</el-radio-button>
                <el-radio-button value="mesh">{{ $t('sbfsem.viewer.meshModel') }}</el-radio-button>
              </el-radio-group>
              <template v-if="ws.reconstruction3d.sbfsemDisplayMode === 'block'">
                <el-button
                  size="small"
                  :type="ws.reconstruction3d.blockBrowse.playing ? 'primary' : 'default'"
                  :disabled="!ws.hasSbfsemBlockPreview || ws.reconstruction3d.volumeLoading"
                  @click="ws.toggleSbfsemBlockTour"
                >
                  {{ ws.reconstruction3d.blockBrowse.playing
                    ? $t('sbfsem.viewer.stopPlayback')
                    : $t('sbfsem.viewer.autoBrowse') }}
                </el-button>
                <el-button
                  size="small"
                  :type="ws.reconstruction3d.blockBrowse.autoRotate ? 'primary' : 'default'"
                  :disabled="!ws.hasSbfsemBlockPreview"
                  @click="ws.reconstruction3d.blockBrowse.autoRotate = !ws.reconstruction3d.blockBrowse.autoRotate"
                >
                  {{ $t('sbfsem.viewer.autoRotate') }}
                </el-button>
                <el-button
                  size="small"
                  :disabled="ws.reconstruction3d.volumeLoading"
                  :loading="ws.reconstruction3d.volumeLoading"
                  :title="$t('sbfsem.viewer.reloadBlockTitle')"
                  @click="(evt) => ws.loadSbfsemBlockPreview({ forceRebuild: !!(evt && evt.shiftKey) })"
                >
                  {{ ws.reconstruction3d.volumeLoading
                    ? $t('sbfsem.viewer.reloading')
                    : $t('sbfsem.viewer.reload') }}
                </el-button>
                <el-button
                  size="small"
                  :disabled="!ws.hasSbfsemBlockPreview"
                  @click="ws.matchSbfsemBlockSliceContrast"
                >
                  {{ $t('sbfsem.viewer.matchSliceContrast') }}
                </el-button>
                <el-button
                  size="small"
                  type="primary"
                  plain
                  :disabled="!ws.hasSbfsemBlockPreview"
                  :title="$t('sbfsem.viewer.clearBackgroundTitle')"
                  @click="ws.applySbfsemBlockClearBackground"
                >
                  {{ $t('sbfsem.viewer.clearBackground') }}
                </el-button>
              </template>
            </div>
            <div
              v-if="ws.isReconstructionTabActive && ws.reconstruction3d.sbfsemDisplayMode === 'block' && ws.hasSbfsemBlockPreview"
              class="mesh-viewport-control-row block-browse-control-row"
            >
              <span class="mesh-viewport-label">{{ $t('sbfsem.viewer.slabAxis') }}</span>
              <el-radio-group
                v-model="ws.reconstruction3d.blockBrowse.slabAxis"
                size="small"
                :disabled="ws.reconstruction3d.blockBrowse.playing"
              >
                <el-radio-button value="z">{{ $t('sbfsem.viewer.slabAxisZ') }}</el-radio-button>
                <el-radio-button value="y">{{ $t('sbfsem.viewer.slabAxisY') }}</el-radio-button>
                <el-radio-button value="x">{{ $t('sbfsem.viewer.slabAxisX') }}</el-radio-button>
              </el-radio-group>
              <div class="block-browse-slider">
                <span>{{ $t('sbfsem.viewer.slabStart', { pct: Math.round(ws.reconstruction3d.blockBrowse.slabMin * 100) }) }}</span>
                <el-slider
                  v-model="ws.reconstruction3d.blockBrowse.slabMin"
                  :min="0"
                  :max="1"
                  :step="0.01"
                  size="small"
                  :disabled="ws.reconstruction3d.blockBrowse.playing"
                />
              </div>
              <div class="block-browse-slider">
                <span>{{ $t('sbfsem.viewer.slabEnd', { pct: Math.round(ws.reconstruction3d.blockBrowse.slabMax * 100) }) }}</span>
                <el-slider
                  v-model="ws.reconstruction3d.blockBrowse.slabMax"
                  :min="0"
                  :max="1"
                  :step="0.01"
                  size="small"
                  :disabled="ws.reconstruction3d.blockBrowse.playing"
                />
              </div>
              <div class="block-browse-slider">
                <span :title="$t('sbfsem.viewer.windowThresholdTip')">
                  {{ $t('sbfsem.viewer.windowThreshold', { min: Math.round(ws.reconstruction3d.blockBrowse.windowMin), max: Math.round(ws.reconstruction3d.blockBrowse.windowMax) }) }}
                </span>
                <el-slider
                  v-model="ws.reconstruction3d.blockBrowse.windowMin"
                  :min="0"
                  :max="254"
                  :step="1"
                  size="small"
                />
                <el-slider
                  v-model="ws.reconstruction3d.blockBrowse.windowMax"
                  :min="1"
                  :max="255"
                  :step="1"
                  size="small"
                />
              </div>
            </div>
            <!-- Grid: stacked layers / stack animation -->
            <div
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'mesh'"
              class="mesh-viewport-control-row"
            >
              <span class="mesh-viewport-label">{{ $t('sbfsem.viewer.viewContent') }}</span>
              <el-radio-group
                v-model="ws.reconstruction3d.previewMode"
                size="small"
                @change="ws.handleReconstructionPreviewModeChange"
              >
                <el-radio-button value="all">{{ $t('sbfsem.viewer.viewAll') }}</el-radio-button>
                <el-radio-button value="stack" :disabled="!ws.reconstructionStackSliceCount">{{ $t('sbfsem.viewer.viewStack') }}</el-radio-button>
                <el-radio-button value="mesh">{{ $t('sbfsem.viewer.viewMesh') }}</el-radio-button>
              </el-radio-group>
            </div>
            <div
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'mesh' && ws.reconstructionStackSliceCount > 0 && ws.reconstruction3d.previewMode !== 'mesh'"
              class="mesh-stack-controls"
            >
              <div class="mesh-stack-buttons">
                <el-button
                  size="small"
                  :disabled="ws.reconstruction3d.stackAnimation.playing"
                  @click="ws.playStackAnimation"
                >
                  {{ $t('sbfsem.viewer.playStack') }}
                </el-button>
                <el-button
                  size="small"
                  :disabled="!ws.reconstruction3d.stackAnimation.playing"
                  @click="ws.pauseStackAnimation"
                >
                  {{ $t('sbfsem.viewer.pause') }}
                </el-button>
                <el-button size="small" @click="ws.resetStackAnimation">
                  {{ $t('sbfsem.viewer.reset') }}
                </el-button>
              </div>
              <div class="mesh-slider-field">
                <span class="mesh-viewport-label">
                  {{ $t('sbfsem.viewer.visibleLayers', { current: ws.reconstruction3d.stackAnimation.visibleCount, total: ws.reconstructionStackSliceCount }) }}
                </span>
                <el-slider
                  v-model="ws.reconstruction3d.stackAnimation.visibleCount"
                  class="mesh-stack-layer-slider"
                  :min="0"
                  :max="ws.reconstructionStackSliceCount"
                  :step="1"
                  :format-tooltip="formatLayerTooltip"
                />
              </div>
              <div class="mesh-slider-field">
                <span class="mesh-viewport-label">
                  {{ $t('sbfsem.viewer.playbackSpeed', { ms: ws.reconstruction3d.stackAnimation.speedMs }) }}
                </span>
                <el-slider
                  v-model="ws.reconstruction3d.stackAnimation.speedMs"
                  class="mesh-stack-speed-slider"
                  :min="80"
                  :max="1200"
                  :step="20"
                  :format-tooltip="formatSpeedTooltip"
                />
              </div>
            </div>
            <div
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'mesh'"
              class="mesh-viewport-control-row mesh-z-controls"
            >
              <div class="mesh-slider-field">
                <span class="mesh-viewport-label">
                  {{ $t('sbfsem.viewer.zExaggeration', { n: formatScaleValue(ws.reconstruction3d.zExaggeration) }) }}
                </span>
              <el-slider
                v-model="ws.reconstruction3d.zExaggeration"
                class="mesh-z-slider"
                :min="0.01"
                :max="80"
                :step="0.01"
                :format-tooltip="formatZTooltip"
              />
              </div>
              <el-button size="small" @click="ws.resetMeshViewerCamera">
                {{ $t('sbfsem.viewer.resetCamera') }}
              </el-button>
            </div>
            <div
              v-if="ws.reconstruction3d.sbfsemDisplayMode === 'mesh'"
              class="mesh-viewport-control-row mesh-z-controls"
            >
              <el-switch
                v-model="ws.reconstruction3d.clipEnabled"
                active-text="Clip"
                inactive-text="Full"
              />
              <el-radio-group
                v-model="ws.reconstruction3d.clipAxis"
                size="small"
                :disabled="!ws.reconstruction3d.clipEnabled"
              >
                <el-radio-button value="x">X</el-radio-button>
                <el-radio-button value="y">Y</el-radio-button>
                <el-radio-button value="z">Z</el-radio-button>
              </el-radio-group>
              <div class="mesh-slider-field">
                <span class="mesh-viewport-label">Clip position {{ ws.reconstruction3d.clipPosition }}%</span>
                <el-slider
                  v-model="ws.reconstruction3d.clipPosition"
                  class="mesh-z-slider"
                  :min="0"
                  :max="100"
                  :step="1"
                  :disabled="!ws.reconstruction3d.clipEnabled"
                />
              </div>
            </div>
          </div>
        </div>
        <div v-show="!ws.showReconstructionViewer" class="image-viewport">
        <div
          v-if="ws.previewUrl"
          class="slice-interaction"
          :class="{
            'viewer-panning': ws.viewerPanState.active,
            'viewer-zoomed': ws.viewerZoom > 1.01,
            'segment-sam2-mode': ws.segmentSam2Active,
            'segment-sam3-mode': ws.segmentSam3ExemplarPickActive || ws.segmentSam3RoiPickActive,
            'segment-select-mode': ws.segmentSelectActive,
            'segment-contour-mode': ws.segmentContourEditorActive || ws.segmentSam2ContourEditorActive,
            'preview-loading': ws.previewRefreshing,
            'reconstruction-roi-drawing': ws.reconstructionRoiDrawMode
          }"
          :style="ws.viewerTransformStyle"
          @mousedown="ws.handleStageMouseDown"
          @mousemove="ws.handleStageMouseMove"
          @mouseup="ws.handleStageMouseUp"
          @mouseleave="ws.handleStageMouseUp"
          @dblclick="ws.handleStageDoubleClick"
          @contextmenu.prevent="ws.handleStageContextMenu"
          @wheel.prevent="ws.handleWheel"
        >
          <img
            class="slice-image"
            :src="ws.previewUrl"
            :data-preview-generation="ws.previewGeneration"
            :alt="ws.currentSliceName"
            draggable="false"
            @load="ws.handleImageLoad($event)"
            @error="ws.handleImageError($event)"
          >
          <svg
            v-if="ws.reconstructionRoiSvgVisible"
            class="sam3-roi-svg reconstruction-roi-svg"
            :style="ws.reconstructionRoiSvgStyle"
            :viewBox="ws.sam3RoiViewBox"
            preserveAspectRatio="none"
          >
            <template v-if="ws.reconstructionRoiDisplayShape">
              <rect
                v-if="ws.reconstructionRoiShapeType(ws.reconstructionRoiDisplayShape) === 'rectangle'"
                class="sam3-roi-shape reconstruction-roi-shape"
                :x="ws.reconstructionRoiDisplayShape.x"
                :y="ws.reconstructionRoiDisplayShape.y"
                :width="ws.reconstructionRoiDisplayShape.width"
                :height="ws.reconstructionRoiDisplayShape.height"
              />
              <ellipse
                v-else-if="ws.reconstructionRoiShapeType(ws.reconstructionRoiDisplayShape) === 'ellipse'"
                class="sam3-roi-shape reconstruction-roi-shape"
                :cx="ws.reconstructionRoiDisplayShape.x + ws.reconstructionRoiDisplayShape.width / 2"
                :cy="ws.reconstructionRoiDisplayShape.y + ws.reconstructionRoiDisplayShape.height / 2"
                :rx="ws.reconstructionRoiDisplayShape.width / 2"
                :ry="ws.reconstructionRoiDisplayShape.height / 2"
              />
              <polygon
                v-else-if="ws.reconstructionRoiShapeType(ws.reconstructionRoiDisplayShape) === 'polygon' && ws.reconstructionRoiDisplayShape.points"
                class="sam3-roi-shape reconstruction-roi-shape"
                :points="ws.formatSam3RoiPolygonPoints(ws.reconstructionRoiDisplayShape.points)"
              />
            </template>
            <rect
              v-if="ws.reconstructionRoiDragPreview && ws.reconstructionRoiTool === 'rectangle'"
              class="sam3-roi-shape sam3-roi-shape-preview reconstruction-roi-shape"
              :x="ws.reconstructionRoiDragPreview.x"
              :y="ws.reconstructionRoiDragPreview.y"
              :width="ws.reconstructionRoiDragPreview.width"
              :height="ws.reconstructionRoiDragPreview.height"
            />
            <ellipse
              v-if="ws.reconstructionRoiDragPreview && ws.reconstructionRoiTool === 'ellipse'"
              class="sam3-roi-shape sam3-roi-shape-preview reconstruction-roi-shape"
              :cx="ws.reconstructionRoiDragPreview.x + ws.reconstructionRoiDragPreview.width / 2"
              :cy="ws.reconstructionRoiDragPreview.y + ws.reconstructionRoiDragPreview.height / 2"
              :rx="ws.reconstructionRoiDragPreview.width / 2"
              :ry="ws.reconstructionRoiDragPreview.height / 2"
            />
            <polyline
              v-if="ws.reconstructionRoiPolygonDraftPath"
              class="sam3-roi-shape sam3-roi-shape-preview sam3-roi-polyline reconstruction-roi-shape"
              :points="ws.reconstructionRoiPolygonDraftPath"
            />
            <line
              v-if="ws.reconstructionRoiPolygonRubberBand"
              class="sam3-roi-shape sam3-roi-shape-preview sam3-roi-polyline reconstruction-roi-shape"
              :x1="ws.reconstructionRoiPolygonRubberBand.x1"
              :y1="ws.reconstructionRoiPolygonRubberBand.y1"
              :x2="ws.reconstructionRoiPolygonRubberBand.x2"
              :y2="ws.reconstructionRoiPolygonRubberBand.y2"
            />
            <circle
              v-for="(vertex, vertexIndex) in ws.reconstructionRoiPolygonDraft"
              :key="`reconstruction-roi-vertex-${vertexIndex}`"
              class="sam3-roi-vertex"
              :class="{ 'sam3-roi-vertex-close': vertexIndex === 0 && ws.reconstructionRoiPolygonCanClose }"
              :cx="vertex.x"
              :cy="vertex.y"
              r="6"
            />
          </svg>
          <div
            v-for="(point, pointIndex) in ws.segment.sam2Points"
            :key="`ws.sam2-point-${pointIndex}`"
            class="sam2-point"
            :class="point.label === 1 ? 'sam2-point-foreground' : 'sam2-point-background'"
            :style="ws.sam2PointStyle(point)"
          />
          <svg
            v-if="ws.isSegmentTabActive && ws.sam3RoiSvgVisible"
            class="sam3-roi-svg"
            :style="ws.sam3RoiSvgStyle"
            :viewBox="ws.sam3RoiViewBox"
            preserveAspectRatio="none"
          >
            <template v-if="ws.segment.sam3Roi">
              <rect
                v-if="ws.sam3RoiShapeType(ws.segment.sam3Roi) === 'rectangle'"
                class="sam3-roi-shape"
                :x="ws.segment.sam3Roi.x"
                :y="ws.segment.sam3Roi.y"
                :width="ws.segment.sam3Roi.width"
                :height="ws.segment.sam3Roi.height"
              />
              <ellipse
                v-else-if="ws.sam3RoiShapeType(ws.segment.sam3Roi) === 'ellipse'"
                class="sam3-roi-shape"
                :cx="ws.segment.sam3Roi.x + ws.segment.sam3Roi.width / 2"
                :cy="ws.segment.sam3Roi.y + ws.segment.sam3Roi.height / 2"
                :rx="ws.segment.sam3Roi.width / 2"
                :ry="ws.segment.sam3Roi.height / 2"
              />
              <polygon
                v-else-if="ws.sam3RoiShapeType(ws.segment.sam3Roi) === 'polygon' && ws.segment.sam3Roi.points"
                class="sam3-roi-shape"
                :points="ws.formatSam3RoiPolygonPoints(ws.segment.sam3Roi.points)"
              />
            </template>
            <rect
              v-if="ws.segmentSam3RoiDragPreview && ws.segment.sam3RoiTool === 'rectangle'"
              class="sam3-roi-shape sam3-roi-shape-preview"
              :x="ws.segmentSam3RoiDragPreview.x"
              :y="ws.segmentSam3RoiDragPreview.y"
              :width="ws.segmentSam3RoiDragPreview.width"
              :height="ws.segmentSam3RoiDragPreview.height"
            />
            <ellipse
              v-if="ws.segmentSam3RoiDragPreview && ws.segment.sam3RoiTool === 'ellipse'"
              class="sam3-roi-shape sam3-roi-shape-preview"
              :cx="ws.segmentSam3RoiDragPreview.x + ws.segmentSam3RoiDragPreview.width / 2"
              :cy="ws.segmentSam3RoiDragPreview.y + ws.segmentSam3RoiDragPreview.height / 2"
              :rx="ws.segmentSam3RoiDragPreview.width / 2"
              :ry="ws.segmentSam3RoiDragPreview.height / 2"
            />
            <polyline
              v-if="ws.sam3RoiPolygonDraftPath"
              class="sam3-roi-shape sam3-roi-shape-preview sam3-roi-polyline"
              :points="ws.sam3RoiPolygonDraftPath"
            />
            <line
              v-if="ws.sam3RoiPolygonRubberBand"
              class="sam3-roi-shape sam3-roi-shape-preview sam3-roi-polyline"
              :x1="ws.sam3RoiPolygonRubberBand.x1"
              :y1="ws.sam3RoiPolygonRubberBand.y1"
              :x2="ws.sam3RoiPolygonRubberBand.x2"
              :y2="ws.sam3RoiPolygonRubberBand.y2"
            />
            <circle
              v-for="(vertex, vertexIndex) in ws.segment.sam3RoiPolygonDraft"
              :key="`sam3-roi-vertex-${vertexIndex}`"
              class="sam3-roi-vertex"
              :class="{ 'sam3-roi-vertex-close': vertexIndex === 0 && ws.sam3RoiPolygonCanClose }"
              :cx="vertex.x"
              :cy="vertex.y"
              r="6"
            />
          </svg>
          <SegmentPainter
            v-if="ws.segmentPainterMounted"
            ref="segmentPainterRef"
            :active="ws.segmentPainterMounted"
            :interactive="ws.segmentPainterInteractionActive"
            :mask-width="ws.segment.maskWidth"
            :mask-height="ws.segment.maskHeight"
            :canvas-style="ws.segmentPainterCanvasStyle"
            :tool="ws.segment.tool"
            :brush-size="ws.segment.brushSize"
            :label-id="ws.segment.activeLabelId || 0"
            :label-colors="ws.segmentLabelColorMap"
            :label-display-modes="ws.segmentLabelDisplayModeMap"
            :pass-through-clicks="ws.segmentSam3ExemplarPickActive || ws.segmentSam3RoiPickActive || ws.segmentContourEditorActive || ws.segmentSam2ContourEditorActive"
            :show-preview-overlay="ws.segmentViewerOverlayVisible"
            :exemplar-anchors="ws.segmentSam3ExemplarAnchors"
            @edit-start="ws.pushMaskUndoSnapshot"
            @saved="ws.handleSegmentMaskSaved"
            @edited="ws.handleSegmentMaskEdited"
            @pick-change="ws.handleMaskPickChange"
            @select-pick="ws.handleSegmentSelectPick"
          />
          <SbfsemContourEditor
            v-if="(ws.segmentContourEditorActive || ws.segmentSam2ContourEditorActive) && ws.segmentContourImageSize.width"
            ref="segmentContourEditorRef"
            :key="`${ws.segment.contourEditorKey}-${ws.viewerImageLayoutKey}`"
            :image-url="ws.previewUrl"
            :class-name="ws.segmentContourClassName"
            :peer-objects="[]"
            :highlight-object-ids="ws.segment.highlightObjectIds"
            :external-image-width="ws.segmentContourImageSize.width"
            :external-image-height="ws.segmentContourImageSize.height"
            :brush-spacing="ws.segment.contourBrushSpacing"
            :manual-stroke-close="ws.segment.contourManualClose"
            :style="ws.segmentContourEditorStyle"
            @polygon-complete="ws.segmentSam2ContourEditorActive ? ws.handleSam2ContourPolygonComplete($event) : ws.handleContourPolygonComplete($event)"
          />
          <Sam2RoughPromptLayer
            v-if="ws.segmentSam2RoughLayerActive"
            ref="sam2RoughPromptRef"
            :active="ws.segmentSam2RoughLayerActive"
            :mask-width="ws.segment.maskWidth"
            :mask-height="ws.segment.maskHeight"
            :canvas-style="ws.sam2RoughCanvasStyle"
            :tool="ws.segment.sam2RoughTool"
            :brush-size="ws.segment.brushSize"
            :commit-on-stroke="ws.segment.sam2AutoRun"
            @prompt-ready="ws.handleSam2RoughPromptReady"
            @drawing-change="ws.handleSam2RoughDrawingChange"
          />
          <div
            v-if="ws.reconstructionRoiDrawMode && ws.reconstructionRoiTool === 'polygon'"
            class="segment-pick-float-bar reconstruction-roi-draw-toolbar"
            @mousedown.stop
            @click.stop
          >
            <span>Polygon points: {{ ws.reconstructionRoiPolygonPointCount }}</span>
            <el-button
              size="small"
              type="primary"
              :disabled="ws.reconstructionRoiPolygonPointCount < 3"
              @click="ws.finishReconstructionRoiPolygon"
            >
              Finish
            </el-button>
            <el-button
              size="small"
              :disabled="!ws.reconstructionRoiPolygonDraft.length"
              @click="ws.undoReconstructionRoiPolygonPoint"
            >
              Undo
            </el-button>
            <el-button size="small" @click="ws.cancelReconstructionRoiDraw">
              Cancel
            </el-button>
          </div>
          <div
            v-if="!ws.reconstructionRoiDrawMode && ws.activeControlTab === 'browse' && ws.reconstruction3d.reconstructionRoiDraftDirty"
            class="segment-pick-float-bar reconstruction-roi-draw-toolbar"
            @mousedown.stop
            @click.stop
          >
            <span>{{ $t('sbfsem.reconstructionRoi.drawDone') }}</span>
            <el-button
              size="small"
              type="primary"
              :loading="ws.reconstruction3d.reconstructionRoiLoading"
              @click="ws.saveReconstructionRoi"
            >
              {{ $t('sbfsem.reconstructionRoi.confirm') }}
            </el-button>
            <el-button size="small" @click="ws.goDrawReconstructionRoiOnMainView">
              {{ $t('sbfsem.reconstructionRoi.redraw') }}
            </el-button>
          </div>
          <div
            v-if="ws.segmentSelectActive && ws.segment.pickedMaskCount"
            class="segment-pick-float-bar"
            @mousedown.stop
            @click.stop
          >
            <span>{{ $t('sbfsem.viewer.selectedBlocks', { count: ws.segment.pickedMaskCount }) }}</span>
            <el-button size="small" type="danger" plain @click="ws.deletePickedMaskRegions">
              {{ $t('sbfsem.viewer.delete') }}
            </el-button>
            <el-button size="small" @click="ws.clearPickedMaskRegions">
              {{ $t('sbfsem.viewer.cancel') }}
            </el-button>
          </div>
          <div
            v-if="ws.segment.sam2BatchRunning"
            class="sam2-batch-overlay"
          >
            <div class="sam2-batch-progress-card">
              <div class="sam2-batch-progress-title">{{ $t('sbfsem.viewer.sam2BatchTitle') }}</div>
              <el-progress
                :percentage="ws.segmentSam2BatchPercent"
                :stroke-width="12"
                :format="ws.sam2BatchProgressFormat"
              />
              <div class="sam2-batch-progress-text">
                {{ $t('sbfsem.viewer.sam2BatchProgress', { current: ws.segment.sam2BatchProgress.current, total: ws.segment.sam2BatchProgress.total }) }}
                <span v-if="ws.segment.sam2BatchProgress.current < ws.segment.sam2BatchProgress.total">
                  {{ $t('sbfsem.viewer.sam2BatchProcessing', { layer: ws.segment.sam2BatchProgress.current + 1 }) }}
                </span>
              </div>
            </div>
          </div>
          <div
            v-if="ws.segmentSam3ProgressVisible"
            class="sam2-batch-overlay sam3-batch-overlay"
          >
            <div class="sam2-batch-progress-card">
              <div class="sam2-batch-progress-title">{{ ws.segmentSam3ProgressTitle }}</div>
              <el-progress
                :percentage="ws.segmentSam3ProgressPercent"
                :stroke-width="12"
                :format="ws.sam3BatchProgressFormat"
              />
              <div class="sam2-batch-progress-text">
                {{ ws.segmentSam3ProgressText }}
              </div>
            </div>
          </div>
          <svg
            v-if="ws.stackInfo && ws.brushPoints.length"
            class="brush-overlay"
            :viewBox="ws.brushViewBox"
            preserveAspectRatio="none"
          >
            <polyline :points="ws.brushPath" />
          </svg>
          <div
            v-if="ws.playing || ws.viewerZoom > 1.01"
            class="slice-overlay"
          >
            <span v-if="ws.playing" class="playback-badge">{{ $t('sbfsem.viewer.playbackBadge', { width: ws.playbackMaxWidth }) }}</span>
            <span v-if="ws.viewerZoom > 1.01" class="playback-badge">{{ $t('sbfsem.viewer.zoomBadge', { zoom: ws.viewerZoomLabel }) }}</span>
          </div>
        </div>
        <el-empty v-else :description="$t('sbfsem.viewer.noPreview')" />
        </div>
      </div>

    </section>
</template>

<script>
import SegmentPainter from './SegmentPainter.vue'
import SegmentViewerEditToolbar from './SegmentViewerEditToolbar.vue'
import SbfsemContourEditor from './SbfsemContourEditor.vue'
import Sam2RoughPromptLayer from './Sam2RoughPromptLayer.vue'
import ReconstructionMeshViewer from './ReconstructionMeshViewer.vue'
import SbfsemBlockBrowser from './SbfsemBlockBrowser.vue'

export default {
  name: 'SbfsemViewerPanel',
  components: {
    SegmentPainter,
    SegmentViewerEditToolbar,
    SbfsemContourEditor,
    Sam2RoughPromptLayer,
    ReconstructionMeshViewer,
    SbfsemBlockBrowser
  },
  inject: ['ws'],
  methods: {
    /**
     * Stack slider tooltip text.
     * @param {number} value - number of visible layers
     */
    formatLayerTooltip(value) {
      return this.$t('sbfsem.viewer.layerTooltip', { n: value })
    },
    /**
     * Stack playback speed slider tooltip.
     * @param {number} value - ms per layer
     */
    formatSpeedTooltip(value) {
      return this.$t('sbfsem.viewer.speedTooltip', { ms: value })
    },
    /**
     * Z scale slider tooltip.
     * @param {number} value - scale factor
     */
    formatZTooltip(value) {
      return this.$t('sbfsem.viewer.zTooltip', { n: this.formatScaleValue(value) })
    },
    /**
     * Format the scale factor, keeping compression ratios below 1.
     * @param {number} value - scale factor
     */
    formatScaleValue(value) {
      const n = Number(value) || 0
      if (n > 0 && n < 1) {
        return n.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')
      }
      return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/0+$/, '').replace(/\.$/, '')
    }
  }
}
</script>

<style scoped>
.block-browse-control-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.block-browse-control-row :deep(.el-button) {
  margin-left: 0;
}

.block-browse-slider {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 170px;
  font-size: 12px;
}

.block-browse-slider :deep(.el-slider) {
  flex: 1;
  margin: 0;
}
</style>
