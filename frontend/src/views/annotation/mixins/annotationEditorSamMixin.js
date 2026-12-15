/**
 * Split out of AnnotationEditor.vue: SAM interaction prompts / AI apply and clear.
 * Moved without behavior change; method names unchanged, aggregated by annotationEditorMethodsMixin.
 * Demo account AI results are written to the local- layer and disappear after refresh.
 * Default confidence is 0.25 (consistent with the back end and the model service).
 */

export default {
  methods: {
    /**
     * Write compute-only (unsaved) AI contours into the local layer and refresh the list
     *
     * Parameters:
     *   result: normalized predict data (ephemeral / objects / replace_ai)
     */
    applyEphemeralAiObjects (result) {
      const incoming = (result && result.objects) || []
      if (!incoming.length && result && result.replace_ai === false) {
        return
      }
      const imageId = this.currentImageId
      const normalized = incoming.map((obj, idx) => {
        const oid = obj.object_id && String(obj.object_id).startsWith('local-')
          ? obj.object_id
          : `local-ai-${Date.now().toString(36)}-${idx}`
        return Object.assign({}, obj, {
          object_id: oid,
          image_id: imageId,
          source: obj.source || 'ai_prelabel',
          ephemeral: true
        })
      }).filter((o) => o.polygon && o.polygon.length >= 3)
      this.upsertLocalObjects(normalized, {
        imageId,
        replaceAi: result && result.replace_ai !== false,
        replaceClassNames: result && result.replace_class_names
      })
      Promise.resolve(this.loadTaskObjects()).then(() => {
        if (normalized.length) {
          this.recordSegmentHistory({
            object_ids: normalized.map((o) => o.object_id)
          })
        }
      })
    },
    onAiApplied (result) {
      const pending = result
      if (pending && pending.ephemeral) {
        this.applyEphemeralAiObjects(pending)
        this.clearSamPromptsOnly()
        return
      }
      Promise.resolve(this.loadTaskObjects()).then(() => {
        if (pending && (pending.object_ids || []).length) {
          this.recordSegmentHistory(pending)
        }
      })
      this.clearSamPromptsOnly()
    },
    onAiCleared (payload) {
      this.editMode = 'pick'
      this.clearPicked()
      this.clearExemplarSelection()
      this.exemplarPickMode = false
      if (payload && payload.localOnly) {
        const deleted = this.clearLocalAiObjects(this.currentImageId)
        this.$message.success(this.$t('annotation.xalPanel.clearedCount', { count: deleted }))
      }
      this.loadTaskObjects()
      this.resetSamPrompts(false)
      this.editorKey += 1
    },
    onToggleSam (payload) {
      const active = !!(payload && payload.active)
      if (active) {
        this.exemplarPickMode = false
      }
      this.samModeActive = active
      if (payload && payload.promptMode) {
        this.samPromptMode = payload.promptMode
      }
      if (!active) {
        this.resetSamPrompts(false)
        this.samSessionCount = 0
      } else {
        this.sideTab = 'ai'
        this.ensureTargetClass()
        this.samSessionCount = 0
        const continuousKey = {
          rectangle: 'annotation.editorUi.samContinuousBox',
          brush: 'annotation.editorUi.samContinuousBrush',
          polygon: 'annotation.editorUi.samContinuousPolygon',
          line: 'annotation.editorUi.samContinuousLine',
          point: 'annotation.editorUi.samContinuousPoint'
        }
        const manualKey = {
          rectangle: 'annotation.editorUi.samInteractiveBox',
          brush: 'annotation.editorUi.samInteractiveBrush',
          polygon: 'annotation.editorUi.samInteractivePolygon',
          line: 'annotation.editorUi.samInteractiveLine',
          point: 'annotation.editorUi.samInteractivePoint'
        }
        const mode = this.samPromptMode || 'point'
        this.$message.info(
          this.samAutoRun
            ? this.$t(continuousKey[mode] || continuousKey.point)
            : this.$t(manualKey[mode] || manualKey.point)
        )
      }
    },
    ensureTargetClass () {
      if (this.effectiveClass) return
      if (this.annotatableTaskTargetCodes.length) {
        this.classPickMode = 'dict'
        this.currentClass = this.annotatableTaskTargetCodes[0]
        return
      }
      if (this.annotatableImageTargetCodes.length) {
        this.classPickMode = 'dict'
        this.currentClass = this.annotatableImageTargetCodes[0]
        return
      }
      if (this.inferredClassFromObjects) {
        this.classPickMode = 'dict'
        this.currentClass = this.inferredClassFromObjects
      }
    },
    resolveClassForSam () {
      return this.effectiveClass
        || this.annotatableTaskTargetCodes[0]
        || ''
    },
    resetSamPrompts (bumpEditorKey) {
      this.clearSamPromptsOnly()
      if (bumpEditorKey !== false) {
        this.editorKey += 1
      }
    },
    clearSamPromptsOnly () {
      this.samPoints = []
      this.samPointLabels = []
      this.samRect = null
      this.samRoughMaskPng = ''
      this.samRoughBox = null
      this.samRoughPlacementBox = null
      this.samPolygon = []
      this.samLineStart = null
      this.samBrushTool = 'paint'
      const editor = this.resolveShellRef('polyEditor')
      if (editor && typeof editor.clearSamBrush === 'function') {
        editor.clearSamBrush(false)
      }
      if (editor && typeof editor.clearSamPolygon === 'function') {
        editor.clearSamPolygon(false)
      }
      if (editor && typeof editor.clearSamLine === 'function') {
        editor.clearSamLine(false)
      }
    },
    onInteractionPoint ({ imagePoint, label }) {
      if (!this.samModeActive || this.samRunning) return
      if (this.samAutoRun) {
        this.samPoints = [imagePoint]
        this.samPointLabels = [label]
        this.$nextTick(() => {
          this.triggerSamRun()
        })
        return
      }
      this.samPoints.push(imagePoint)
      this.samPointLabels.push(label)
      this.recordPromptHistory()
    },
    onInteractionRect (payload) {
      if (!this.samModeActive || this.samRunning) return
      if (payload.phase === 'move' || payload.phase === 'end') {
        this.samRect = {
          x: payload.x,
          y: payload.y,
          w: payload.w,
          h: payload.h
        }
      }
      if (payload.phase === 'end' && this.samAutoRun && payload.w > 2 && payload.h > 2) {
        this.$nextTick(() => {
          this.triggerSamRun()
        })
      }
    },
    /**
     * Handle rough scribble prompts.
     *
     * Parameters:
     *   payload: { phase, roughMaskPng, box, pixelCount }
     */
    onInteractionBrush (payload) {
      if (!this.samModeActive || this.samRunning) return
      if (!payload || payload.phase === 'clear') {
        this.samRoughMaskPng = ''
        this.samRoughBox = null
        this.samRoughPlacementBox = null
        return
      }
      if (payload.phase === 'start') {
        // Pen-down only syncs the pixel count; the PNG is exported on release
        this.samRoughBox = payload.box || null
        this.samRoughPlacementBox = payload.placementBox || payload.box || null
        return
      }
      if (payload.phase === 'end') {
        this.samRoughMaskPng = payload.roughMaskPng || ''
        this.samRoughBox = payload.box || null
        this.samRoughPlacementBox = payload.placementBox || payload.box || null
      }
      if (
        payload.phase === 'end'
        && this.samAutoRun
        && payload.pixelCount > 0
        && this.samRoughMaskPng
      ) {
        this.$nextTick(() => {
          this.triggerSamRun()
        })
      }
    },
    /**
     * Handle polygon box prompts: add points one by one, recognize via the mask path once closed.
     *
     * Parameters:
     *   payload: { phase, polygon, roughMaskPng, box, pixelCount }
     */
    onInteractionPolygon (payload) {
      if (!this.samModeActive || this.samRunning) return
      if (!payload || payload.phase === 'clear') {
        this.samPolygon = []
        this.samRoughMaskPng = ''
        this.samRoughBox = null
        this.samRoughPlacementBox = null
        return
      }
      if (payload.phase === 'vertex') {
        this.samPolygon = (payload.polygon || []).map((p) => [p[0], p[1]])
        return
      }
      if (payload.phase === 'end') {
        this.samPolygon = (payload.polygon || []).map((p) => [p[0], p[1]])
        this.samRoughMaskPng = payload.roughMaskPng || ''
        this.samRoughBox = payload.box || null
        this.samRoughPlacementBox = payload.placementBox || payload.box || null
        if (
          this.samAutoRun
          && payload.pixelCount > 0
          && this.samRoughMaskPng
        ) {
          this.$nextTick(() => {
            this.triggerSamRun()
          })
        }
      }
    },
    /**
     * Handle line prompts: click the arrow head and tail, then recognize via a thick-line mask along the connecting line.
     *
     * Parameters:
     *   payload: { phase, start, end, roughMaskPng, box, pixelCount }
     */
    onInteractionLine (payload) {
      if (!this.samModeActive || this.samRunning) return
      if (!payload || payload.phase === 'clear') {
        this.samLineStart = null
        this.samRoughMaskPng = ''
        this.samRoughBox = null
        this.samRoughPlacementBox = null
        return
      }
      if (payload.phase === 'start') {
        this.samLineStart = payload.start ? [payload.start[0], payload.start[1]] : null
        return
      }
      if (payload.phase === 'end') {
        this.samLineStart = null
        this.samRoughMaskPng = payload.roughMaskPng || ''
        this.samRoughBox = payload.box || null
        this.samRoughPlacementBox = payload.placementBox || payload.box || null
        if (
          this.samAutoRun
          && payload.pixelCount > 0
          && this.samRoughMaskPng
        ) {
          this.$nextTick(() => {
            this.triggerSamRun()
          })
        }
      }
    },
    triggerSamRun (modelIdOverride) {
      if (this.samRunning) return Promise.resolve()
      const panel = this.resolveShellRef('xalPanel')
      if (!panel) return Promise.resolve()
      if (!this.samModeActive) {
        this.$message.warning(this.$t('annotation.editor.enterInteractive'))
        return Promise.resolve()
      }
      const className = this.resolveClassForSam()
      if (!className) {
        this.$message.warning(this.$t('annotation.editor.selectClassForSam'))
        return Promise.resolve()
      }
      if (this.classPickMode === 'dict' && !this.currentClass && this.taskTargetCodes.length) {
        this.currentClass = className
      }
      const params = { conf_threshold: 0.25 }
      const residualFill = !!(panel.residualFill)
      if (panel.excludeExisting !== false) {
        params.exclude_existing = true
      } else {
        params.exclude_existing = false
      }
      if (residualFill) {
        params.fill_mode = 'residual'
      }
      const useMaskPrompt = (
        (
          this.samPromptMode === 'brush'
          || this.samPromptMode === 'polygon'
          || this.samPromptMode === 'line'
        )
        && this.samRoughMaskPng
      )
      if (useMaskPrompt) {
        params.prompt_type = 'mask'
        params.rough_mask_png = this.samRoughMaskPng
        if (this.samRoughBox && this.samRoughBox.length >= 4) {
          params.rect = this.samRoughBox.slice(0, 4)
        }
        // A cropped PNG pasted back onto the full image needs placement (aligned with SBFSEM / back end _decode_rough_mask_png)
        const place = this.samRoughPlacementBox || this.samRoughBox
        if (place && place.length >= 4) {
          params.rough_placement_box = place.slice(0, 4)
        }
      } else if (this.samPromptMode === 'rectangle' && this.samRect && this.samRect.w > 2 && this.samRect.h > 2) {
        const r = this.samRect
        params.prompt_type = 'rectangle'
        params.rect = [r.x, r.y, r.x + r.w, r.y + r.h]
      } else if (!residualFill && this.samPoints.length) {
        params.prompt_type = 'point'
        params.points = this.samPoints.slice()
        params.point_labels = this.samPointLabels.slice()
      } else {
        this.$message.warning(
          residualFill
            ? this.$t('annotation.xalPanel.residualNeedRegion')
            : this.$t('annotation.editor.addPromptFirst')
        )
        return Promise.resolve()
      }
      this.samRunning = true
      const modelId = residualFill
        ? (modelIdOverride || panel.interactiveModelId || 'residual_fill')
        : (modelIdOverride || panel.interactiveModelId)
      return panel.runInteractivePredict({
        modelId,
        params,
        replaceExisting: false
      })
        .then((d) => {
          const count = (d && d.shape_count) || 0
          if (count > 0) {
            this.samSessionCount += count
          }
          return d
        })
        .finally(() => {
          this.samRunning = false
          this.clearSamPromptsOnly()
        })
    },
    onRunInteractive (payload) {
      if (payload && payload.promptMode) {
        this.samPromptMode = payload.promptMode
      }
      this.triggerSamRun(payload && payload.modelId)
    },
  }
}
