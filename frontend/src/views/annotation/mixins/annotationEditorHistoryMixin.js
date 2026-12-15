/**
 * Edit history / undo-redo, split out of AnnotationEditor.vue.
 * Method names unchanged; aggregated by annotationEditorMethodsMixin.
 */

function isLocalObjectId (id) {
  return String(id || '').startsWith('local-')
}

export default {
  methods: {
    historyKey () {
      return this.currentImageId || '_'
    },
    pushEditHistory (entry) {
      const key = this.historyKey()
      const list = (this.editHistoryByImage[key] || []).slice(0, this.currentHistoryIndex + 1)
      list.push(entry)
      this.editHistoryByImage = { ...this.editHistoryByImage, [key]: list }
      this.historyIndexByImage = { ...this.historyIndexByImage, [key]: list.length - 1 }
    },
    recordSegmentHistory (applyResult) {
      const ids = (applyResult && applyResult.object_ids) || []
      if (!ids.length) return
      const snapshots = this.taskObjects
        .filter((o) => ids.includes(o.object_id))
        .map((o) => ({
          class_name: o.class_name,
          polygon: o.polygon,
          bbox: o.bbox,
          source: o.source || 'ai_prelabel',
          confidence: o.confidence
        }))
      if (!snapshots.length) return
      this.pushEditHistory({
        type: 'segment',
        objectIds: ids.slice(),
        snapshots
      })
    },
    recordPromptHistory () {
      this.pushEditHistory({
        type: 'prompt',
        points: this.samPoints.map((p) => [p[0], p[1]]),
        labels: this.samPointLabels.slice(),
        rect: this.samRect ? { ...this.samRect } : null,
        promptMode: this.samPromptMode
      })
    },
    applyPromptHistoryEntry (entry) {
      if (!entry) {
        this.clearSamPromptsOnly()
        return
      }
      this.samPoints = (entry.points || []).map((p) => [p[0], p[1]])
      this.samPointLabels = (entry.labels || []).slice()
      this.samRect = entry.rect ? { ...entry.rect } : null
      if (entry.promptMode) {
        this.samPromptMode = entry.promptMode
      }
    },
    undoEdit () {
      if (!this.canUndoEdit) return
      const key = this.historyKey()
      const list = this.currentEditHistory
      const idx = this.currentHistoryIndex
      const entry = list[idx]
      if (!entry) return
      this.historyBusy = true
      const finish = () => {
        this.historyIndexByImage = { ...this.historyIndexByImage, [key]: idx - 1 }
        this.historyBusy = false
      }
      if (entry.type === 'segment') {
        const ids = entry.objectIds || []
        const allLocal = ids.length > 0 && ids.every((id) => isLocalObjectId(id))
        if (allLocal) {
          this.removeLocalObjects(ids)
          this.pickedObjectIds = this.pickedObjectIds.filter((id) => !ids.includes(id))
          if (this.editObject && ids.includes(this.editObject.object_id)) {
            this.editObject = null
            this.editMode = 'pick'
          }
          this.$message.success(this.$t('annotation.editorUi.undoSegment', {
            count: ids.length
          }))
          Promise.resolve(this.loadTaskObjects()).finally(finish)
          return
        }
        this.$api.annotation.batchDeleteObjects(ids, this.taskId)
          .then((r) => {
            if (!r) return
            const d = (r && r.data) || {}
            this.$message.success(this.$t('annotation.editorUi.undoSegment', {
              count: d.deleted || ids.length
            }))
            this.pickedObjectIds = this.pickedObjectIds.filter((id) => !ids.includes(id))
            if (this.editObject && ids.includes(this.editObject.object_id)) {
              this.editObject = null
              this.editMode = 'pick'
            }
            return this.loadTaskObjects()
          })
          .catch((err) => {
            if (err && err.__demoReadonlyBlocked) return
            this.$message.error(this.$t('annotation.editorUi.undoFailed'))
          })
          .finally(finish)
        return
      }
      if (entry.type === 'prompt') {
        const prev = idx > 0 ? list[idx - 1] : null
        this.applyPromptHistoryEntry(prev)
        finish()
        return
      }
      finish()
    },
    redoEdit () {
      if (!this.canRedoEdit) return
      const key = this.historyKey()
      const list = this.currentEditHistory
      const idx = this.currentHistoryIndex + 1
      const entry = list[idx]
      if (!entry) return
      this.historyBusy = true
      const finish = () => {
        this.historyIndexByImage = { ...this.historyIndexByImage, [key]: idx }
        this.historyBusy = false
      }
      if (entry.type === 'segment') {
        const ids = entry.objectIds || []
        const snaps = entry.snapshots || []
        const allLocal = ids.length > 0 && ids.every((id) => isLocalObjectId(id))
        if (allLocal) {
          const restored = snaps.map((snap, i) => ({
            object_id: ids[i] || `local-redo-${i}`,
            image_id: this.currentImageId,
            class_name: snap.class_name,
            polygon: snap.polygon,
            bbox: snap.bbox,
            source: snap.source || 'ai_prelabel',
            confidence: snap.confidence,
            ephemeral: true,
            review_status: 'pending',
            included: true
          }))
          this.upsertLocalObjects(restored, { imageId: this.currentImageId })
          this.$message.success(this.$t('annotation.editorUi.redoSegment', {
            count: restored.length
          }))
          Promise.resolve(this.loadTaskObjects()).finally(finish)
          return
        }
        const saves = snaps.map((snap) => {
          return this.$api.annotation.save({
            image_id: this.currentImageId,
            annotation_task_id: this.taskId,
            class_name: snap.class_name,
            polygon: snap.polygon,
            bbox: snap.bbox
          })
        })
        Promise.all(saves)
          .then(() => {
            this.$message.success(this.$t('annotation.editorUi.redoSegment', {
              count: snaps.length
            }))
            return this.loadTaskObjects()
          })
          .catch((err) => {
            if (err && err.__demoReadonlyBlocked) return
            this.$message.error(this.$t('annotation.editorUi.redoFailed'))
          })
          .finally(finish)
        return
      }
      if (entry.type === 'prompt') {
        this.applyPromptHistoryEntry(entry)
        finish()
        return
      }
      finish()
    },
  }
}
