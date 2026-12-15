<template>
  <div class="xal-predict-panel" :class="{ embedded }">
    <div v-if="!embedded" class="panel-title">
      <span class="status-dot" :class="{ ready: autoPanelReady }"></span>
      {{ $t('annotation.xalPanel.title') }}
      <span v-if="autoPanelReady" class="panel-meta em-muted">
        {{ $t('annotation.xalPanel.modelsCount', { count: modelOptions.length }) }}
      </span>
    </div>
    <div v-else class="panel-status-row">
      <span class="status-dot" :class="{ ready: autoPanelReady }"></span>
      <span v-if="autoPanelReady" class="panel-meta em-muted">
        {{ $t('annotation.xalPanel.modelsCount', { count: modelOptions.length }) }}
      </span>
    </div>

    <p v-if="!autoPanelReady && !hasEmviewModels" class="panel-warn">{{ $t('annotation.xalPanel.serverNotReady') }}</p>
    <p v-else-if="!serverReady && hasEmviewModels" class="panel-hint em-muted">{{ $t('annotation.xalPanel.emviewLocalHint') }}</p>
    <p v-if="displayAdjustActive" class="panel-hint em-muted">{{ $t('annotation.xalPanel.displayAdjustOn') }}</p>

    <el-tabs v-model="activeTab" class="ai-tabs">
      <el-tab-pane :label="$t('annotation.xalPanel.tabAuto')" name="auto">
        <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.autoHint') }}</p>
        <el-form label-position="top" size="small" class="panel-form">
          <el-form-item :label="$t('annotation.xalPanel.model')">
            <el-select v-model="selectedModel" :placeholder="$t('annotation.xalPanel.selectModel')" style="width: 100%">
              <el-option
                v-for="m in modelOptions"
                :key="m.id"
                :label="m.label"
                :value="m.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item :label="$t('annotation.xalPanel.conf')">
            <el-slider v-model="conf" :min="0.05" :max="0.95" :step="0.05" show-input />
          </el-form-item>
          <el-form-item label="IoU">
            <el-slider v-model="iou" :min="0.3" :max="0.9" :step="0.05" show-input />
          </el-form-item>
          <div class="auto-run-actions">
            <el-button
              type="primary"
              :loading="running && !runningAll"
              :disabled="!canRunAuto || running"
              @click="onRunAuto"
            >
              {{ $t('annotation.xalPanel.runAuto') }}
            </el-button>
            <el-button
              type="primary"
              plain
              :loading="runningAll"
              :disabled="!canRunAll || running"
              @click="onRunAllModels"
            >
              {{ runAllButtonText }}
            </el-button>
          </div>
        </el-form>
      </el-tab-pane>

      <el-tab-pane :label="$t('annotation.xalPanel.tabAssist')" name="assist">
        <p v-if="!interactiveModelId" class="panel-hint em-muted">
          {{ $t('annotation.xalPanel.sam2MissingResidualOk') }}
        </p>
        <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.interactiveHint') }}</p>
        <el-form label-position="top" size="small" class="panel-form">
            <el-form-item v-if="samActive" :label="$t('annotation.xalPanel.continuousLabel')">
              <el-switch
                v-model="samAutoRunSwitch"
                :disabled="samRunning"
                :active-text="$t('annotation.xalPanel.autoRunOn')"
                :inactive-text="$t('annotation.xalPanel.autoRunOff')"
              />
            </el-form-item>
            <el-form-item v-if="samActive" :label="$t('annotation.xalPanel.excludeExistingLabel')">
              <el-switch
                v-model="excludeExisting"
                :disabled="samRunning"
                :active-text="$t('annotation.xalPanel.excludeExistingOn')"
                :inactive-text="$t('annotation.xalPanel.excludeExistingOff')"
              />
              <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.excludeExistingHint') }}</p>
            </el-form-item>
            <el-form-item
              v-if="samActive && excludeExisting && !residualFill"
              :label="$t('annotation.xalPanel.excludeSameClassLabel')"
            >
              <el-switch
                v-model="excludeSameClassOnly"
                :disabled="samRunning"
                :active-text="$t('annotation.xalPanel.excludeSameClassOn')"
                :inactive-text="$t('annotation.xalPanel.excludeSameClassOff')"
              />
              <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.excludeSameClassHint') }}</p>
            </el-form-item>
            <el-form-item v-if="samActive" :label="$t('annotation.xalPanel.residualFillLabel')">
              <el-switch
                v-model="residualFill"
                :disabled="samRunning"
                :active-text="$t('annotation.xalPanel.residualFillOn')"
                :inactive-text="$t('annotation.xalPanel.residualFillOff')"
              />
              <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.residualFillHint') }}</p>
            </el-form-item>
            <div v-if="samActive && samAutoRun && samSessionCount > 0" class="panel-hint em-muted">
              {{ $t('annotation.xalPanel.sessionCount', { count: samSessionCount }) }}
            </div>
            <div v-if="samActive && samRunning" class="panel-warn">{{ $t('annotation.xalPanel.segmenting') }}</div>
            <el-form-item v-if="!residualFill && interactiveModelId" :label="$t('annotation.xalPanel.interactiveModel')">
              <el-select v-model="interactiveModelId" style="width: 100%">
                <el-option
                  v-for="mid in sortedInteractiveModels"
                  :key="mid"
                  :label="interactiveModelLabel(mid)"
                  :value="mid"
                />
              </el-select>
              <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.interactiveModelHint') }}</p>
            </el-form-item>
            <el-form-item :label="$t('annotation.xalPanel.promptMode')">
              <el-radio-group v-model="promptMode" :disabled="!samActive || samRunning">
                <el-radio-button v-if="!residualFill" value="point">{{ $t('annotation.xalPanel.pointMode') }}</el-radio-button>
                <el-radio-button value="rectangle">{{ $t('annotation.xalPanel.rectMode') }}</el-radio-button>
                <el-radio-button v-if="!residualFill" value="line">{{ $t('annotation.xalPanel.lineMode') }}</el-radio-button>
                <el-radio-button value="polygon">{{ $t('annotation.xalPanel.polygonMode') }}</el-radio-button>
                <el-radio-button value="brush">{{ $t('annotation.xalPanel.brushMode') }}</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item
              v-if="promptMode === 'brush'"
              :label="$t('annotation.xalPanel.brushTool')"
            >
              <el-radio-group
                v-model="brushToolLocal"
                size="small"
                :disabled="!samActive || samRunning"
              >
                <el-radio-button value="paint">{{ $t('annotation.xalPanel.brushPaint') }}</el-radio-button>
                <el-radio-button value="erase">{{ $t('annotation.xalPanel.brushErase') }}</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item
              v-if="promptMode === 'brush' || promptMode === 'line'"
              :label="promptMode === 'line' ? $t('annotation.xalPanel.lineWidth') : $t('annotation.xalPanel.brushSize')"
            >
              <el-slider
                v-model="brushSizeLocal"
                :min="8"
                :max="256"
                :step="2"
                show-input
                :disabled="!samActive || samRunning"
              />
            </el-form-item>
            <p v-if="!samActive" class="panel-hint em-muted">
              {{ $t('annotation.xalPanel.enterInteractiveFirst') }}
            </p>
            <p v-else class="panel-hint em-muted">{{ samPromptHintText }}</p>
            <p v-if="samActive && !defaultClass" class="panel-warn">
              {{ $t('annotation.xalPanel.selectClassFirst') }}{{ taskClassHint }}
            </p>
            <el-button
              v-if="samActive && samPromptCount > 0 && !samRunning"
              size="small"
              style="width: 100%; margin-top: 8px"
              @click="onClearPrompts"
            >
              {{ $t('annotation.xalPanel.clearPrompts') }}
            </el-button>
            <el-button
              size="small"
              style="width: 100%; margin-top: 8px"
              :type="samActive ? 'warning' : 'default'"
              :disabled="samRunning || exemplarPickActive"
              @click="toggleSamMode"
            >
              {{ samActive ? $t('annotation.xalPanel.exitInteractive') : $t('annotation.xalPanel.enterInteractive') }}
            </el-button>
            <el-button
              v-if="!samAutoRun"
              type="primary"
              style="width: 100%; margin-top: 8px; margin-left: 0"
              :loading="running"
              :disabled="!canRunInteractive"
              @click="onRunInteractive"
            >
              {{ runInteractiveButtonLabel }}
            </el-button>
        </el-form>

          <template v-if="hasSam3TextModel">
            <el-divider content-position="left">{{ $t('annotation.xalPanel.tabSam3Exemplar') }}</el-divider>
            <p class="panel-hint em-muted">{{ $t('annotation.xalPanel.sam3ExemplarHint') }}</p>
            <el-form label-position="top" size="small" class="panel-form">
              <el-form-item :label="$t('annotation.xalPanel.exemplarClassLabel')">
                <el-radio-group
                  :model-value="classPickMode"
                  size="small"
                  @update:model-value="$emit('update:classPickMode', $event)"
                >
                  <el-radio-button value="dict">{{ $t('annotation.editorUi.dict') }}</el-radio-button>
                  <el-radio-button value="custom">{{ $t('annotation.editorUi.custom') }}</el-radio-button>
                </el-radio-group>
                <el-select
                  v-if="classPickMode === 'dict'"
                  :model-value="currentClass"
                  filterable
                  clearable
                  style="width: 100%; margin-top: 8px"
                  :placeholder="$t('annotation.editorUi.canvasTargetPlaceholder')"
                  @update:model-value="$emit('update:currentClass', $event)"
                >
                  <el-option v-for="o in classOptions" :key="o.code" :label="o.label" :value="o.code" />
                </el-select>
                <el-input
                  v-else
                  :model-value="customClassCode"
                  style="margin-top: 8px"
                  :placeholder="$t('annotation.editorUi.customCodePlaceholder')"
                  class="em-mono-input"
                  @update:model-value="$emit('update:customClassCode', $event)"
                />
              </el-form-item>
              <el-form-item :label="$t('annotation.xalPanel.exemplarPickLabel')">
                <el-button
                  size="small"
                  style="width: 100%"
                  :type="exemplarPickActive ? 'warning' : 'default'"
                  :disabled="samRunning"
                  @click="onToggleExemplarPick"
                >
                  {{ exemplarPickActive
                    ? $t('annotation.xalPanel.exitExemplarPick')
                    : $t('annotation.xalPanel.enterExemplarPick') }}
                </el-button>
                <p class="panel-hint em-muted">{{ exemplarPickHelpText }}</p>
                <el-select
                  v-if="exemplarCandidates.length"
                  :model-value="exemplarSelectIds"
                  multiple
                  collapse-tags
                  collapse-tags-tooltip
                  :max-collapse-tags="2"
                  filterable
                  size="small"
                  style="width: 100%; margin-top: 8px"
                  :placeholder="$t('annotation.xalPanel.exemplarListPlaceholder')"
                  :disabled="samRunning"
                  @update:model-value="onExemplarSelectIdsChange"
                >
                  <el-option
                    v-for="item in exemplarCandidates"
                    :key="item.object_id"
                    :label="item.label"
                    :value="item.object_id"
                    :disabled="exemplarAtLimit && !exemplarSelectIds.includes(item.object_id)"
                  />
                </el-select>
                <div v-if="exemplarPickCount > 0" class="exemplar-chip-row">
                  <el-tag
                    v-for="obj in resolvedExemplarObjects"
                    :key="obj.object_id"
                    size="small"
                    type="warning"
                    closable
                    @close="$emit('remove-exemplar', obj.object_id)"
                  >
                    {{ exemplarChipLabel(obj) }}
                  </el-tag>
                </div>
                <p v-if="exemplarPickCount > 0" class="panel-hint em-muted">
                  {{ $t('annotation.xalPanel.exemplarPicked', { count: exemplarPickCount }) }}
                </p>
                <el-button
                  v-if="exemplarPickCount > 0"
                  size="small"
                  link
                  type="warning"
                  style="margin-top: 4px"
                  @click="$emit('clear-exemplars')"
                >
                  {{ $t('annotation.xalPanel.clearExemplars') }}
                </el-button>
              </el-form-item>
              <el-form-item :label="$t('annotation.xalPanel.conf')">
                <el-slider v-model="textConf" :min="0.05" :max="0.95" :step="0.05" show-input />
              </el-form-item>
              <el-button
                type="primary"
                style="width: 100%"
                :loading="running"
                :disabled="sam3ExemplarButtonDisabled || !canRunSam3Exemplar"
                @click="onRunSam3Exemplar"
              >
                {{ $t('annotation.xalPanel.sam3Exemplar') }}
              </el-button>
            </el-form>
          </template>
          <p v-else class="panel-hint em-muted">{{ $t('annotation.xalPanel.sam3NotLoaded') }}</p>
      </el-tab-pane>
    </el-tabs>

    <div class="panel-footer">
      <el-button
        size="small"
        type="danger"
        plain
        style="width: 100%"
        :loading="clearing"
        :disabled="!taskId || !imageId"
        @click="onClearPrelabel"
      >
        {{ $t('annotation.xalPanel.clearPrelabel') }}
      </el-button>
    </div>
  </div>
</template>

<script>
import { polygonFromObject, isExemplarObject } from '../../utils/polygonNormalize.js'
import { isDefaultAdjust } from '../../utils/imageAdjust.js'
import { isDemoReadonlyUser } from '../../utils/auth.js'
import {
  interactiveSegModelLabel,
  preferInteractiveModelId,
  sortInteractiveModelIds
} from '../../utils/sam2Variants.js'

function polygonToBbox (polygon) {
  if (!polygon || polygon.length < 3) return null
  let minX = Infinity
  let minY = Infinity
  let maxX = -Infinity
  let maxY = -Infinity
  polygon.forEach((p) => {
    minX = Math.min(minX, p[0])
    minY = Math.min(minY, p[1])
    maxX = Math.max(maxX, p[0])
    maxY = Math.max(maxY, p[1])
  })
  return [minX, minY, maxX - minX, maxY - minY]
}

function shapesToLocalObjects (shapes, imageId, defaultClass) {
  const out = []
  ;(shapes || []).forEach((shape, idx) => {
    const points = shape.points || shape.polygon || []
    if (!points || points.length < 3) return
    const label = String(shape.label || shape.class_name || defaultClass || 'unknown').trim()
    out.push({
      object_id: `local-ai-${Date.now().toString(36)}-${idx}-${Math.random().toString(36).slice(2, 6)}`,
      image_id: imageId,
      class_name: label,
      polygon: points,
      bbox: polygonToBbox(points),
      confidence: shape.score != null ? shape.score : shape.confidence,
      source: 'ai_prelabel',
      review_status: 'pending',
      included: true,
      ephemeral: true
    })
  })
  return out
}

export default {
  name: 'XalPredictPanel',
  props: {
    taskId: {
      type: String,
      required: true
    },
    imageId: {
      type: String,
      default: ''
    },
    defaultClass: {
      type: String,
      default: ''
    },
    taskClassHint: {
      type: String,
      default: ''
    },
    samActive: {
      type: Boolean,
      default: false
    },
    samPromptCount: {
      type: Number,
      default: 0
    },
    samAutoRun: {
      type: Boolean,
      default: true
    },
    samRunning: {
      type: Boolean,
      default: false
    },
    samSessionCount: {
      type: Number,
      default: 0
    },
    embedded: {
      type: Boolean,
      default: false
    },
    exemplarObject: {
      type: Object,
      default: null
    },
    exemplarObjects: {
      type: Array,
      default: () => []
    },
    taskTargetCode: {
      type: String,
      default: ''
    },
    classOptions: {
      type: Array,
      default: () => []
    },
    classPickMode: {
      type: String,
      default: 'dict'
    },
    currentClass: {
      type: String,
      default: ''
    },
    customClassCode: {
      type: String,
      default: ''
    },
    exemplarPickActive: {
      type: Boolean,
      default: false
    },
    exemplarCandidates: {
      type: Array,
      default: () => []
    },
    /** Current brightness/contrast on the annotation page. When non-default it is sent with the prediction request and only affects the grayscale the model sees */
    imageAdjust: {
      type: Object,
      default: null
    },
    /** Brush diameter (image pixels) */
    samBrushSize: {
      type: Number,
      default: 24
    },
    /** Brush tool: paint / erase */
    samBrushTool: {
      type: String,
      default: 'paint'
    }
  },
  emits: [
    'applied',
    'cleared',
    'toggle-sam',
    'run-interactive',
    'clear-prompts',
    'error',
    'update:samAutoRun',
    'predict-busy-change',
    'update:classPickMode',
    'update:currentClass',
    'update:customClassCode',
    'toggle-exemplar-pick',
    'clear-exemplars',
    'exemplar-ids-change',
    'remove-exemplar',
    'update:samBrushSize',
    'update:samBrushTool'
  ],
  data () {
    return {
      activeTab: 'auto',
      serverInfo: null,
      modelMap: {},
      predictBusyTimer: null,
      predictBusyElapsed: 0,
      selectedModel: '',
      interactiveModels: [],
      interactiveModelChoices: [],
      interactiveModelId: '',
      defaultInteractiveModelId: '',
      textPromptModels: [],
      textConf: 0.25,
      conf: 0.25,
      iou: 0.7,
      promptMode: 'point',
      /** Subtract existing annotations from new results to avoid overlap */
      excludeExisting: true,
      // Prompt segmentation avoids only existing objects of the same class (off by default; behavior unchanged)
      excludeSameClassOnly: false,
      /** Box/brush the remaining region directly into one class (no SAM) */
      residualFill: false,
      running: false,
      runningAll: false,
      runAllProgress: '',
      clearing: false,
      emviewModels: []
    }
  },
  computed: {
    hasEmviewModels () {
      return (this.emviewModels || []).length > 0
    },
    /** Current brightness/contrast differs from the original; prediction sends these parameters */
    displayAdjustActive () {
      return !isDefaultAdjust(this.imageAdjust)
    },
    autoPanelReady () {
      return this.serverReady || this.hasEmviewModels
    },
    emviewModelIdSet () {
      const set = {}
      ;(this.emviewModels || []).forEach((m) => {
        if (m && m.model_id) set[m.model_id] = m
      })
      return set
    },
    serverReady () {
      const s = this.serverInfo
      return !!(s && s.enabled && s.reachable && (s.models_loaded || 0) > 0)
    },
    serverHint () {
      return (this.serverInfo && this.serverInfo.url_hint) || ''
    },
    modelOptions () {
      // Whole-image detection lists only the auto-segmentation models of the inference service (cell wall / organelle)
      const entries = Object.entries(this.modelMap || {})
      const autoIds = entries
        .filter(([id, meta]) => !this._isInteractiveId(id, meta) && !this._isTextPromptId(id, meta))
        .map(([id]) => id)
      const preferred = ['organelle7_instance', 'cell_wall_semantic']
      autoIds.sort((a, b) => {
        const ia = preferred.indexOf(a)
        const ib = preferred.indexOf(b)
        if (ia === -1 && ib === -1) return a.localeCompare(b)
        if (ia === -1) return 1
        if (ib === -1) return -1
        return ia - ib
      })
      return autoIds.map((id) => {
        const meta = this.modelMap[id] || {}
        return {
          id,
          label: this.autoModelLabel(id, meta)
        }
      })
    },
    hasSam3TextModel () {
      return !!(this.sam3ModelId)
    },
    sam3ModelId () {
      return (this.textPromptModels || []).find((id) => (
        String(id).toLowerCase().includes('segment_anything_3')
      )) || ''
    },
    canRunSam3Exemplar () {
      return this.canRunSam3ExemplarBase
        && this.buildExemplarShapes().length > 0
        && !!this.exemplarTargetClass
    },
    canRunSam3ExemplarBase () {
      return this.serverReady
        && this.taskId
        && this.imageId
        && this.hasSam3TextModel
    },
    sam3ExemplarButtonDisabled () {
      return this.running || !this.canRunSam3ExemplarBase
    },
    samPromptHintText () {
      if (!this.samActive) return ''
      if (this.residualFill) {
        if (this.promptMode === 'brush') {
          return this.samAutoRun
            ? this.$t('annotation.xalPanel.residualBrushHint')
            : this.$t('annotation.xalPanel.residualBrushThenRun')
        }
        if (this.promptMode === 'polygon') {
          return this.samAutoRun
            ? this.$t('annotation.xalPanel.residualPolygonHint')
            : this.$t('annotation.xalPanel.residualPolygonThenRun')
        }
        return this.samAutoRun
          ? this.$t('annotation.xalPanel.residualRectHint')
          : this.$t('annotation.xalPanel.residualRectThenRun')
      }
      if (this.promptMode === 'brush') {
        if (this.samBrushTool === 'erase') {
          return this.$t('annotation.xalPanel.brushEraseHint')
        }
        return this.samAutoRun
          ? this.$t('annotation.xalPanel.brushTargetHint')
          : this.$t('annotation.xalPanel.brushThenRun')
      }
      if (this.promptMode === 'polygon') {
        return this.samAutoRun
          ? this.$t('annotation.xalPanel.polygonTargetHint')
          : this.$t('annotation.xalPanel.polygonThenRun')
      }
      if (this.promptMode === 'line') {
        return this.samAutoRun
          ? this.$t('annotation.xalPanel.lineTargetHint')
          : this.$t('annotation.xalPanel.lineThenRun')
      }
      if (this.samAutoRun) {
        return this.promptMode === 'point'
          ? this.$t('annotation.xalPanel.pointTargetHint')
          : this.$t('annotation.xalPanel.dragBoxHint')
      }
      return this.promptMode === 'point'
        ? this.$t('annotation.xalPanel.pointThenRun')
        : this.$t('annotation.xalPanel.rectThenRun')
    },
    runInteractiveButtonLabel () {
      return this.residualFill
        ? this.$t('annotation.xalPanel.runResidualFill')
        : this.$t('annotation.xalPanel.runInteractive')
    },
    sam3ExemplarHint () {
      if (!this.taskId || !this.imageId) return this.$t('annotation.xalPanel.loadImageFirst')
      if (!this.serverReady) return this.$t('annotation.xalPanel.serverNotReadyShort')
      if (!this.hasSam3TextModel) return this.$t('annotation.xalPanel.sam3NotLoaded')
      if (this.buildExemplarShapes().length > 0) return ''
      return this.$t('annotation.xalPanel.exemplarSelectHint')
    },
    exemplarTargetClass () {
      if (this.defaultClass) return this.defaultClass
      const objs = this.resolvedExemplarObjects
      if (!objs.length) return ''
      const names = [...new Set(objs.map((o) => String(o.class_name || '').trim()).filter(Boolean))]
      return names.length === 1 ? names[0] : ''
    },
    resolvedExemplarObjects () {
      const picked = (this.exemplarObjects || []).filter((o) => isExemplarObject(o))
      if (picked.length) return picked
      const single = this.exemplarObject
      if (isExemplarObject(single)) {
        return [single]
      }
      return []
    },
    exemplarPickCount () {
      return this.resolvedExemplarObjects.length
    },
    exemplarSelectIds () {
      return this.resolvedExemplarObjects.map((o) => o.object_id)
    },
    exemplarAtLimit () {
      return this.exemplarPickCount >= 5
    },
    exemplarPickHelpText () {
      if (this.exemplarPickCount > 0) {
        return this.$t('annotation.xalPanel.exemplarPickActiveHint')
      }
      if (this.exemplarPickActive) {
        return this.$t('annotation.xalPanel.exemplarCanvasHint')
      }
      if (this.exemplarCandidates.length) {
        return this.$t('annotation.xalPanel.exemplarPickIntro')
      }
      return this.sam3ExemplarHint
    },
    canRunAuto () {
      if (!this.taskId || !this.imageId || !this.selectedModel) return false
      if (this.emviewModelIdSet[this.selectedModel]) return true
      return this.serverReady
    },
    canRunAll () {
      return !!(this.taskId && this.imageId && this.serverReady && (this.modelOptions || []).length)
    },
    runAllButtonText () {
      if (this.runningAll && this.runAllProgress) return this.runAllProgress
      return this.$t('annotation.xalPanel.runAll')
    },
    canRunInteractive () {
      const base = this.taskId
        && this.imageId
        && this.samActive
        && !this.samRunning
        && this.samPromptCount > 0
        && !!this.defaultClass
        && !this.samAutoRun
      if (!base) return false
      if (this.residualFill) return true
      return this.serverReady && !!this.interactiveModelId
    },
    samAutoRunSwitch: {
      get () { return this.samAutoRun },
      set (val) { this.$emit('update:samAutoRun', val) }
    },
    brushSizeLocal: {
      get () { return this.samBrushSize },
      set (val) { this.$emit('update:samBrushSize', Number(val) || 48) }
    },
    brushToolLocal: {
      get () { return this.samBrushTool === 'erase' ? 'erase' : 'paint' },
      set (val) { this.$emit('update:samBrushTool', val === 'erase' ? 'erase' : 'paint') }
    },
    sortedInteractiveModels () {
      const base = (this.interactiveModelChoices && this.interactiveModelChoices.length)
        ? this.interactiveModelChoices
        : this.interactiveModels
      return sortInteractiveModelIds(base)
    }
  },
  watch: {
    activeTab (val) {
      if (
        val === 'assist'
        && (this.interactiveModelId || this.residualFill)
        && !this.samActive
        && !this.exemplarPickActive
      ) {
        this.$emit('toggle-sam', { active: true, promptMode: this.promptMode })
      }
      if (val === 'auto') {
        if (this.samActive) {
          this.$emit('toggle-sam', { active: false, promptMode: this.promptMode })
        }
        if (this.exemplarPickActive) {
          this.$emit('toggle-exemplar-pick', { active: false })
        }
      }
    },
    promptMode (val) {
      if (this.samActive) {
        this.$emit('toggle-sam', { active: true, promptMode: val })
      }
    },
    residualFill (val) {
      if (val && (this.promptMode === 'point' || this.promptMode === 'line')) {
        this.promptMode = 'rectangle'
      }
      if (val && !this.excludeExisting) {
        this.excludeExisting = true
      }
    }
  },
  mounted () {
    this.refreshStatus()
  },
  beforeUnmount () {
    this._clearPredictBusyTimer()
  },
  methods: {
    _predictBusyProfile (options, modelId) {
      options = options || {}
      const mid = String(modelId || '').toLowerCase()
      if (options.residual || mid === 'residual_fill') {
        return {
          title: this.$t('annotation.xalPanel.busyResidualFill'),
          hint: this.$t('annotation.xalPanel.busyResidualFillHint'),
          etaHint: this.$t('annotation.xalPanel.etaResidualFill')
        }
      }
      if (options.workflow === 'sam3_exemplar') {
        return {
          title: this.$t('annotation.xalPanel.busySam3Exemplar'),
          hint: this.$t('annotation.xalPanel.busySam3ExemplarHint'),
          etaHint: this.$t('annotation.xalPanel.etaSam3')
        }
      }
      if (options.workflow === 'grounding_then_sam3') {
        return {
          title: this.$t('annotation.xalPanel.busyGroundingSam3'),
          hint: this.$t('annotation.xalPanel.busyGroundingSam3Hint'),
          etaHint: this.$t('annotation.xalPanel.etaCombo')
        }
      }
      if (options.workflow === 'sam3_text' || mid.includes('segment_anything_3')) {
        return {
          title: this.$t('annotation.xalPanel.busySam3Text'),
          hint: this.$t('annotation.xalPanel.busySam3TextHint'),
          etaHint: this.$t('annotation.xalPanel.etaSam3')
        }
      }
      if (options.interactive) {
        return {
          title: this.$t('annotation.xalPanel.busySam2'),
          hint: this.$t('annotation.xalPanel.busySam2Hint'),
          etaHint: this.$t('annotation.xalPanel.etaSam2')
        }
      }
      if (mid.includes('grounding') || mid.includes('qwen3vl')) {
        return {
          title: this.$t('annotation.xalPanel.busyGrounding'),
          hint: this.$t('annotation.xalPanel.busyGroundingHint'),
          etaHint: this.$t('annotation.xalPanel.etaGrounding')
        }
      }
      return {
        title: this.$t('annotation.xalPanel.busyAuto'),
        hint: this.$t('annotation.xalPanel.busyAutoHint'),
        etaHint: this.$t('annotation.xalPanel.etaAuto')
      }
    },
    _emitPredictBusy (active, profile) {
      const payload = active
        ? {
          active: true,
          title: profile.title,
          hint: profile.hint,
          etaHint: profile.etaHint,
          elapsedSec: this.predictBusyElapsed
        }
        : { active: false }
      this.$emit('predict-busy-change', payload)
    },
    _clearPredictBusyTimer () {
      if (this.predictBusyTimer) {
        clearInterval(this.predictBusyTimer)
        this.predictBusyTimer = null
      }
    },
    _startPredictBusy (profile) {
      this._clearPredictBusyTimer()
      this.predictBusyElapsed = 0
      this._emitPredictBusy(true, profile)
      this.predictBusyTimer = setInterval(() => {
        this.predictBusyElapsed += 1
        this._emitPredictBusy(true, profile)
      }, 1000)
    },
    _stopPredictBusy () {
      this._clearPredictBusyTimer()
      this.predictBusyElapsed = 0
      this._emitPredictBusy(false, {})
    },
    _defaultPredictTimeout (options, modelId) {
      options = options || {}
      const mid = String(modelId || '').toLowerCase()
      if (options.residual || mid === 'residual_fill') return 60000
      if (options.workflow === 'sam3_exemplar') return 300000
      if (options.workflow === 'grounding_then_sam3') return 300000
      if (options.workflow === 'sam3_text' || mid.includes('segment_anything_3')) return 300000
      if (options.interactive) return 120000
      return 180000
    },
    _formatPredictError (err) {
      const detail = err && err.response && err.response.data && err.response.data.detail
      const raw = detail || (err && err.message) || this.$t('annotation.xalPanel.predictFailed')
      const code = err && err.code
      if (code === 'ECONNABORTED' || /timeout/i.test(String(raw))) {
        return this.$t('annotation.xalPanel.predictTimeout')
      }
      return typeof raw === 'string' ? raw : JSON.stringify(raw)
    },
    _isInteractiveId (id, meta) {
      const lower = String(id || '').toLowerCase()
      if (lower.startsWith('micro_sam_')) return true
      if (lower.includes('segment_anything_3') || lower.includes('sam3')) return false
      if (lower.includes('grounding') || lower.includes('qwen3vl')) return false
      const text = `${id} ${(meta && meta.display_name) || ''} ${(meta && meta.type) || ''}`.toLowerCase()
      return text.includes('sam2')
        || text.includes('sam_2')
        || (text.includes('segment_anything') && !text.includes('segment_anything_3'))
        || text.includes('interactive')
    },
    _preferInteractiveModelId (ids) {
      return preferInteractiveModelId(ids, this.defaultInteractiveModelId)
    },
    interactiveModelLabel (mid) {
      return interactiveSegModelLabel(
        mid,
        this.modelMap[mid],
        this.$i18n && this.$i18n.locale
      )
    },
    /**
     * Display name of the whole-image detection model: prefer i18n, fall back to XAL display_name
     * @param {string} id
     * @param {object} meta
     */
    autoModelLabel (id, meta) {
      const key = `annotation.xalPanel.modelNames.${id}`
      const translated = this.$t(key)
      if (translated && translated !== key) return translated
      return (meta && meta.display_name) || id
    },
    buildExemplarShapes () {
      return this.resolvedExemplarObjects.map((obj) => ({
        shape_type: 'polygon',
        points: polygonFromObject(obj),
        label: obj.class_name
      })).filter((s) => s.points && s.points.length >= 3)
    },
    _isTextPromptId (id, meta) {
      const mode = ((meta && meta.batch_processing_mode) || '').toLowerCase()
      if (mode === 'text_prompt') return true
      const lower = String(id || '').toLowerCase()
      return lower.includes('segment_anything_3')
    },
    refreshStatus () {
      const emviewReq = this.$api.annotation.emviewPrelabelModels({
        target_code: (this.taskTargetCode || '').trim() || undefined
      }).then((r) => {
        this.emviewModels = (r && r.data) || []
      }).catch(() => {
        this.emviewModels = []
      })
      const xalReq = this.$api.annotation.xalServerStatus()
        .then((r) => {
          const d = (r && r.data) || {}
          this.serverInfo = d
          return this.$api.annotation.xalServerModels()
        })
        .then((r) => {
          const d = (r && r.data) || {}
          this.modelMap = d.models || {}
          this.defaultInteractiveModelId = d.default_interactive_model_id || d.sam2_default_model_id || ''
          const ids = Object.keys(this.modelMap)
          const fromApi = Array.isArray(d.interactive_model_ids) && d.interactive_model_ids.length
            ? d.interactive_model_ids
            : ids.filter((id) => this._isInteractiveId(id, this.modelMap[id]))
          this.interactiveModels = fromApi
          const curated = Array.isArray(d.interactive_model_choices) && d.interactive_model_choices.length
            ? d.interactive_model_choices.filter((id) => fromApi.includes(id))
            : []
          this.interactiveModelChoices = curated.length ? curated : fromApi
          const selectable = this.interactiveModelChoices
          if (selectable.length) {
            const preferred = this._preferInteractiveModelId(selectable)
            if (!this.interactiveModelId || !selectable.includes(this.interactiveModelId)) {
              this.interactiveModelId = preferred
            }
          } else {
            this.interactiveModelId = ''
            this.residualFill = true
          }
          this.textPromptModels = ids.filter((id) => this._isTextPromptId(id, this.modelMap[id]))
        })
        .catch(() => {
          this.serverInfo = null
          this.modelMap = {}
          this.interactiveModelId = ''
          this.residualFill = true
        })
      return Promise.all([emviewReq, xalReq]).then(() => {
        const ids = (this.modelOptions || []).map((item) => item.id)
        if (!ids.length) {
          this.selectedModel = ''
          return
        }
        if (!ids.includes(this.selectedModel)) {
          this.selectedModel = ids.includes('organelle7_instance')
            ? 'organelle7_instance'
            : ids[0]
        }
      })
    },
    buildAutoParams () {
      const base = {
        conf_threshold: this.conf,
        iou_threshold: this.iou
      }
      if (String(this.selectedModel || '').startsWith('micro_sam_')) {
        base.segmentation_mode = 'ais'
        base.min_area = 150
      }
      return base
    },
    /**
     * Demo account: calls the compute-only endpoint and converts shapes into local- objects
     */
    _demoPredictRequest (modelId, sentParams, replaceExisting, options) {
      const isEmview = !!this.emviewModelIdSet[modelId]
      const reqOpts = {
        timeout: options.timeout || this._defaultPredictTimeout(options, modelId)
      }
      const defaultClass = options.defaultClass || this.defaultClass || undefined
      // Complex workflows depend on apply-predict; the demo side only runs a single-model predict
      if (options.workflow && !isEmview) {
        this.$message.warning(this.$t('annotation.xalPanel.serverNotReadyShort'))
        return Promise.resolve(null)
      }
      let req
      if (isEmview) {
        req = this.$api.annotation.emviewPredict({
          annotation_task_id: this.taskId,
          image_id: this.imageId,
          model_id: modelId,
          params: sentParams,
          replace_existing: replaceExisting,
          default_class: defaultClass
        }, reqOpts)
      } else {
        const predictParams = Object.assign({}, sentParams)
        // display_adjust is handled by the backend predict route; point prompts are passed via params.points
        req = this.$api.annotation.xalServerPredict({
          image_id: this.imageId,
          model_id: modelId,
          task_id: this.taskId,
          params: predictParams
        }, reqOpts)
      }
      return req.then((r) => {
        const raw = (r && r.data) || {}
        let objects = raw.objects || []
        if (!objects.length) {
          const shapes = raw.shapes || []
          objects = shapesToLocalObjects(shapes, this.imageId, defaultClass)
        } else {
          objects = objects.map((obj, idx) => {
            const poly = obj.polygon || obj.points || []
            return Object.assign({}, obj, {
              object_id: `local-ai-${Date.now().toString(36)}-${idx}`,
              image_id: this.imageId,
              polygon: poly,
              bbox: obj.bbox || polygonToBbox(poly),
              source: 'ai_prelabel',
              ephemeral: true
            })
          })
        }
        if (defaultClass) {
          objects.forEach((obj) => {
            const rawLabel = String(obj.class_name || '').trim().toLowerCase()
            if (!rawLabel || rawLabel === 'unknown' || rawLabel === 'autolabel_object') {
              obj.class_name = defaultClass
            }
          })
        }
        return {
          ephemeral: true,
          persist: false,
          backend: isEmview ? 'emview_local' : 'xal_server',
          model_id: modelId,
          shape_count: objects.length,
          object_ids: objects.map((o) => o.object_id),
          objects,
          shapes: raw.shapes || [],
          replace_ai: !!replaceExisting
        }
      })
    },
    applyPredict (modelId, params, replaceExisting, options) {
      options = options || {}
      if (!this.taskId || !this.imageId) {
        this.$message.warning(this.$t('annotation.xalPanel.loadImageFirst'))
        return Promise.resolve()
      }
      this.running = true
      const isInteractive = options.interactive === true
      // Continuous point segmentation: no full-screen loading mask, to avoid flicker on every click
      const silentInteractive = isInteractive && this.samAutoRun
      const busyProfile = this._predictBusyProfile(options, modelId)
      if (!silentInteractive) {
        this._startPredictBusy(busyProfile)
      }
      const sentParams = Object.assign({}, params || {})
      if (this.displayAdjustActive) {
        const p = this.imageAdjust
        sentParams.display_adjust = {
          black: Number(p.black),
          white: Number(p.white),
          brightness: Number(p.brightness),
          contrast: Number(p.contrast),
          gamma: Number(p.gamma),
          invert: !!p.invert
        }
      }
      const payload = {
        annotation_task_id: this.taskId,
        image_id: this.imageId,
        model_id: modelId,
        params: sentParams,
        replace_existing: replaceExisting,
        default_class: this.defaultClass || undefined
      }
      if (options.workflow) {
        payload.workflow = options.workflow
      }
      if (options.groundingModelId) {
        payload.grounding_model_id = options.groundingModelId
      }
      if (options.sam3ModelId) {
        payload.sam3_model_id = options.sam3ModelId
      }
      if (options.defaultClass) {
        payload.default_class = options.defaultClass
      }
      const reqOpts = {
        timeout: options.timeout || this._defaultPredictTimeout(options, modelId)
      }
      const isEmview = !!this.emviewModelIdSet[modelId]
      const demoMode = isDemoReadonlyUser()
      const req = demoMode
        ? this._demoPredictRequest(modelId, sentParams, replaceExisting, options)
        : (isEmview
          ? this.$api.annotation.emviewApplyPredict(payload, reqOpts)
          : this.$api.annotation.xalApplyPredict(payload, reqOpts))
      return req
        .then((r) => {
          if (r == null) return null
          const d = demoMode ? r : ((r && r.data) || {})
          const count = d.shape_count || (d.objects || []).length || 0
          const isCombo = options.workflow === 'grounding_then_sam3'
          const isExemplar = options.workflow === 'sam3_exemplar'
          // Continuous auto segmentation: no toast per item; the count appears in the panel ("N segmented in a row")
          if (count > 0) {
            let hint = isInteractive
              ? this.$t('annotation.xalPanel.interactiveDone', { count })
              : this.$t('annotation.xalPanel.detectDone', { count })
            if (options.residual || d.fill_mode === 'residual' || d.backend === 'residual_fill') {
              hint = this.$t('annotation.xalPanel.residualDone', { count })
            }
            if (isExemplar) {
              const mk = d.exemplar_mark_count != null ? d.exemplar_mark_count : this.exemplarPickCount
              hint = this.$t('annotation.xalPanel.exemplarDone', { marks: mk, count })
              if (d.degenerate_removed_count > 0) {
                hint += this.$t('annotation.xalPanel.degenerateRemoved', {
                  count: d.degenerate_removed_count
                })
              }
              if (d.dedup_removed_count > 0) {
                hint += this.$t('annotation.xalPanel.dedupRemoved', { count: d.dedup_removed_count })
              }
            }
            if (isCombo && d.grounding_shape_count != null) {
              hint = this.$t('annotation.xalPanel.comboDone', {
                boxes: d.grounding_shape_count,
                count
              })
            }
            if (!silentInteractive && !options.quiet) {
              this.$message.success(hint)
            }
          } else if (isInteractive) {
            if (!silentInteractive) {
              this.$message.warning(this.$t('annotation.xalPanel.samNoContour'))
            }
          } else if (isCombo) {
            if (!options.quiet) {
              this.$message.warning(this.$t('annotation.xalPanel.comboNoContour', {
                boxes: d.grounding_shape_count || 0
              }))
            }
          } else if (!options.quiet) {
            this.$message.warning(this.$t('annotation.xalPanel.detectZero'))
          }
          this.$emit('applied', d)
          return d
        })
        .catch((err) => {
          if (err && err.__demoReadonlyBlocked) {
            return null
          }
          const msg = this._formatPredictError(err)
          this.$message.error(msg)
          this.$emit('error', msg)
        })
        .finally(() => {
          this.running = false
          if (!silentInteractive) {
            this._stopPredictBusy()
          }
        })
    },
    onRunAuto () {
      this.applyPredict(this.selectedModel, this.buildAutoParams(), true)
    },
    /**
     * Run inference in turn over the current whole-image detection model list; results of all classes accumulate on the same image
     */
    onRunAllModels () {
      const models = (this.modelOptions || []).slice()
      if (!models.length || this.running) return
      const parts = []
      this.runningAll = true
      let chain = Promise.resolve()
      models.forEach((model, index) => {
        chain = chain.then(() => {
          this.runAllProgress = this.$t('annotation.xalPanel.runAllProgress', {
            current: index + 1,
            total: models.length,
            name: model.label
          })
          return this.applyPredict(model.id, this.buildAutoParams(), true, { quiet: true })
        }).then((result) => {
          if (!result) {
            return Promise.reject(new Error('stop'))
          }
          parts.push(this.$t('annotation.xalPanel.runAllItem', {
            name: model.label,
            count: result.shape_count || 0
          }))
          return null
        })
      })
      chain.then(() => {
        this.$message.success(this.$t('annotation.xalPanel.runAllDone', {
          summary: parts.join('; ')
        }))
      }).catch(() => {}).finally(() => {
        this.runningAll = false
        this.runAllProgress = ''
      })
    },
    onRunSam3Exemplar () {
      if (!this.canRunSam3ExemplarBase) {
        this.$message.warning(this.sam3ExemplarHint || this.$t('annotation.xalPanel.serverNotReadyShort'))
        return
      }
      const shapes = this.buildExemplarShapes()
      if (!shapes.length) {
        this.$message.warning(this.$t('annotation.xalPanel.exemplarPickWarning'))
        return
      }
      if (shapes.length > 5) {
        this.$message.warning(this.$t('annotation.xalPanel.exemplarMaxFive'))
        return
      }
      const sam3Id = this.sam3ModelId
      // Example expansion also reads the avoid-existing-annotations switch;
      // when on, only existing objects of the same class are avoided (starch granules nest inside chloroplasts and must not be subtracted by them)
      const params = {
        exemplar_shapes: shapes,
        conf_threshold: this.textConf,
        exclude_existing: this.excludeExisting !== false,
        exclude_scope: 'same_class'
      }
      const className = this.exemplarTargetClass
      if (!className) {
        this.$message.warning(this.$t('annotation.xalPanel.selectClassFirst'))
        return
      }
      this.applyPredict(sam3Id || 'segment_anything_3', params, false, {
        workflow: 'sam3_exemplar',
        sam3ModelId: sam3Id || 'segment_anything_3',
        defaultClass: className
      })
    },
    onRunInteractive () {
      this.$emit('run-interactive', {
        modelId: this.interactiveModelId,
        promptMode: this.promptMode
      })
    },
    runInteractivePredict (payload) {
      const params = Object.assign({}, payload.params || {})
      if (params.exclude_existing === undefined) {
        params.exclude_existing = this.excludeExisting !== false
      }
      if (this.residualFill || params.fill_mode === 'residual') {
        params.fill_mode = 'residual'
        params.exclude_existing = params.exclude_existing !== false
      } else if (this.excludeSameClassOnly && params.exclude_scope === undefined) {
        params.exclude_scope = 'same_class'
      }
      const modelId = this.residualFill
        ? (payload.modelId || this.interactiveModelId || 'residual_fill')
        : payload.modelId
      return this.applyPredict(modelId, params, payload.replaceExisting !== false, {
        interactive: true,
        residual: !!this.residualFill || params.fill_mode === 'residual'
      })
    },
    toggleSamMode () {
      if (this.exemplarPickActive) {
        this.$emit('toggle-exemplar-pick', { active: false })
      }
      this.$emit('toggle-sam', {
        active: !this.samActive,
        promptMode: this.promptMode
      })
    },
    onToggleExemplarPick () {
      const next = !this.exemplarPickActive
      if (next && this.samActive) {
        this.$emit('toggle-sam', { active: false, promptMode: this.promptMode })
      }
      this.$emit('toggle-exemplar-pick', { active: next })
    },
    onExemplarSelectIdsChange (ids) {
      this.$emit('exemplar-ids-change', ids || [])
    },
    exemplarChipLabel (obj) {
      const idx = this.exemplarCandidates.findIndex((c) => c.object_id === obj.object_id)
      const base = obj.class_name || this.$t('annotation.xalPanel.exemplarUnknownClass')
      return idx >= 0 ? this.exemplarCandidates[idx].label : base
    },
    onClearPrompts () {
      this.$emit('clear-prompts')
    },
    onClearPrelabel () {
      if (!this.taskId || !this.imageId) {
        this.$message.warning(this.$t('annotation.xalPanel.loadCurrentImage'))
        return
      }
      this.$confirm(
        this.$t('annotation.xalPanel.clearPrelabelConfirm'),
        this.$t('annotation.xalPanel.clearPrelabelTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('annotation.xalPanel.clear'),
          cancelButtonText: this.$t('annotation.xalPanel.cancel')
        }
      )
        .then(() => {
          this.clearing = true
          // Demo account: only clear this page's local AI results; no clear-prelabel request
          if (isDemoReadonlyUser()) {
            this.$emit('cleared', { localOnly: true })
            return null
          }
          return this.$api.annotation.xalClearPrelabel(this.taskId, this.imageId)
        })
        .then((r) => {
          if (r == null) return
          if (!r) return
          const d = (r && r.data) || {}
          this.$message.success(this.$t('annotation.xalPanel.clearedCount', { count: d.deleted || 0 }))
          this.$emit('cleared', d)
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          if (err && err.__demoReadonlyBlocked) return
          const msg = (err && err.message) || this.$t('annotation.xalPanel.clearFailed')
          if (!String(msg).includes('cancel')) {
            this.$message.error(msg)
          }
        })
        .finally(() => { this.clearing = false })
    }
  }
}
</script>

<style scoped>
.xal-predict-panel {
  background: var(--em-bg-card);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  padding: var(--em-card-padding-compact);
}

.xal-predict-panel.embedded {
  border: none;
  border-radius: 0;
  padding: 0;
  background: transparent;
}

.panel-status-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--em-text-primary);
  border-bottom: 1px solid var(--em-border-base);
  padding-bottom: 8px;
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.panel-meta {
  margin-left: auto;
  font-size: 11px;
  font-weight: 400;
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background-color: var(--em-color-warning);
  flex-shrink: 0;
}

.status-dot.ready {
  background-color: var(--em-color-success);
}

.panel-hint {
  margin: 0 0 10px;
  font-size: 12px;
  line-height: 1.45;
}

.panel-warn {
  margin: 0 0 10px;
  font-size: 12px;
  line-height: 1.45;
  color: var(--em-color-warning);
}

.ai-tabs :deep(.el-tabs__header) {
  margin-bottom: 6px;
}

.ai-tabs :deep(.el-tabs__item) {
  font-size: 12px;
  padding: 0 10px;
}

.panel-form :deep(.el-form-item) {
  margin-bottom: 12px;
}

.panel-form :deep(.el-form-item__label) {
  font-size: 12px;
  color: var(--em-text-secondary);
}

.auto-run-actions {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}

.auto-run-actions :deep(.el-button) {
  width: 100%;
  margin: 0;
  height: 32px;
}

.panel-footer {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--em-border-base);
}

.exemplar-chip-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 8px;
}
</style>
