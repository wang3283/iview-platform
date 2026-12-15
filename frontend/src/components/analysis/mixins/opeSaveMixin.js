/**
 * opeSaveMixin, split out of ObjectPolygonEditor; behavior unchanged.
 * Demo account: annotations and outline edits stay local and do not call the save API.
 */
import Konva from 'konva'
import { isDemoReadonlyUser } from '../../../utils/auth.js'

function newLocalObjectId () {
  return `local-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
}

function isLocalObjectId (id) {
  return String(id || '').startsWith('local-')
}

export default {
  methods: {
    resetPolygon () {
      this.strokeStagePoints = []
      if (this.previewLine) {
        this.previewLine.points([])
        this.previewLine.visible(false)
      }
      this.workingPolygon = (this.originalPolygon || []).map((p) => [p[0], p[1]])
      this.fillHolesRequested = false
      this.renderActivePolygon()
    },
    /**
     * Fill holes: restore a displayed polygon with holes to its outer ring (drop hole vertices and bridge points),
     * submit holes=[] on save so the backend clears the holes and recomputes the area as solid. Undo with "Restore AI outline".
     */
    fillHoles () {
      const holes = (this.objectItem && this.objectItem.holes) || []
      if (!holes.length || this.workingPolygon.length < 3) return
      const keyOf = (p) => `${Number(p[0]).toFixed(4)},${Number(p[1]).toFixed(4)}`
      const holeKeys = new Set()
      holes.forEach((ring) => (ring || []).forEach((p) => holeKeys.add(keyOf(p))))
      const outer = []
      this.workingPolygon.forEach((p) => {
        if (holeKeys.has(keyOf(p))) return
        const last = outer[outer.length - 1]
        if (last && Math.abs(last[0] - p[0]) < 1e-9 && Math.abs(last[1] - p[1]) < 1e-9) return
        outer.push([p[0], p[1]])
      })
      if (outer.length >= 2) {
        const a = outer[0]
        const b = outer[outer.length - 1]
        if (Math.abs(a[0] - b[0]) < 1e-9 && Math.abs(a[1] - b[1]) < 1e-9) outer.pop()
      }
      if (outer.length < 3) {
        this.$message.warning(this.$t('polygonEditor.fillHolesFailed'))
        return
      }
      this.workingPolygon = outer
      this.fillHolesRequested = true
      this.renderActivePolygon()
    },
    redrawInteractionMarkers () {
      if (!this.layer || !this.contentGroup) return
      this.markerNodes.forEach((n) => n.destroy())
      this.markerNodes = []
      ;(this.interactionMarkers || []).forEach((m) => {
        if (m.type === 'point') {
          const color = m.label === 1 ? '#22c55e' : '#ef4444'
          const circle = new Konva.Circle({
            x: m.x,
            y: m.y,
            radius: 5 / this.currentScale(),
            fill: color,
            stroke: '#fff',
            strokeWidth: 1 / this.currentScale(),
            listening: false
          })
          this.contentGroup.add(circle)
          this.markerNodes.push(circle)
        } else if (m.type === 'rect') {
          const rect = new Konva.Rect({
            x: m.x,
            y: m.y,
            width: m.w,
            height: m.h,
            stroke: '#3b82f6',
            strokeWidth: 2 / this.currentScale(),
            dash: [4 / this.currentScale(), 4 / this.currentScale()],
            listening: false
          })
          this.contentGroup.add(rect)
          this.markerNodes.push(rect)
        } else if (m.type === 'polygon' && Array.isArray(m.points) && m.points.length >= 2) {
          const flat = []
          m.points.forEach((p) => {
            flat.push(p[0], p[1])
          })
          const line = new Konva.Line({
            points: flat,
            stroke: '#f59e0b',
            strokeWidth: 2 / this.currentScale(),
            closed: !!m.closed,
            dash: m.closed ? undefined : [5 / this.currentScale(), 4 / this.currentScale()],
            listening: false
          })
          this.contentGroup.add(line)
          this.markerNodes.push(line)
        }
      })
      // Polygon / line drafts are drawn by the local preview to avoid flicker after markers are cleared
      if (this.interactionMode === 'sam-polygon' && this.samPolygonPoints.length) {
        this.refreshSamPolygonPreview()
      }
      if (this.interactionMode === 'sam-line' && this.samLineStart) {
        this.refreshSamLinePreview()
      }
      this.layer.batchDraw()
    },
    polygonToBbox (polygon) {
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
    },
    onSave () {
      if (this.workingPolygon.length < 3) {
        this.$message.warning(this.$t('polygonEditor.drawBeforeSave'))
        return
      }
      this.saving = true
      if (this.mode === 'create') {
        const ctx = this.saveContext || 'analysis'
        if (ctx === 'external') {
          if (!this.className) {
            this.$message.warning(this.$t('polygonEditor.selectClass'))
            this.saving = false
            return
          }
          this.$emit('polygon-complete', {
            polygon: this.workingPolygon.map((point) => [point[0], point[1]]),
            bbox: this.polygonToBbox(this.workingPolygon)
          })
          this.clearDrawing()
          this.saving = false
          return
        }
        const imageId = this.imageId
        if (!imageId) {
          this.$message.error(this.$t('polygonEditor.missingImage'))
          this.saving = false
          return
        }
        if (!this.className) {
          this.$message.warning(this.$t('polygonEditor.selectClass'))
          this.saving = false
          return
        }
        if (ctx === 'annotation') {
          const annId = this.annotationTaskId || this.taskId
          if (!annId) {
            this.$message.error(this.$t('polygonEditor.missingAnnoTask'))
            this.saving = false
            return
          }
          // Demo account: stays on this page, does not request /annotation/save
          if (isDemoReadonlyUser()) {
            const polygon = this.workingPolygon.map((point) => [point[0], point[1]])
            const localObj = {
              object_id: newLocalObjectId(),
              image_id: imageId,
              class_name: this.className,
              polygon,
              bbox: this.polygonToBbox(this.workingPolygon),
              source: 'manual',
              confidence: 1,
              review_status: 'pending',
              included: true,
              ephemeral: true
            }
            this.$emit('created', localObj)
            this.clearDrawing()
            this.saving = false
            return
          }
          this.$api.annotation.save({
            image_id: imageId,
            annotation_task_id: annId,
            class_name: this.className,
            polygon: this.workingPolygon,
            bbox: this.polygonToBbox(this.workingPolygon)
          }).then((r) => {
            const d = (r && r.data) || {}
            this.$emit('created', d)
            this.clearDrawing()
          }).catch((err) => {
            if (err && err.__demoReadonlyBlocked) {
              return
            }
            this.$message.error(this.$t('polygonEditor.saveFailed'))
          }).finally(() => {
            this.saving = false
          })
          return
        }
        if (!this.taskId) {
          this.$message.error(this.$t('polygonEditor.missingTaskImage'))
          this.saving = false
          return
        }
        this.$api.analysis.createManualObject(this.taskId, {
          image_id: imageId,
          class_name: this.className,
          polygon: this.workingPolygon
        }).then((r) => {
          const d = (r && r.data) || {}
          this.$emit('created', d)
          this.clearDrawing()
        }).catch(() => {
          this.$message.error(this.$t('polygonEditor.addFailed'))
        }).finally(() => {
          this.saving = false
        })
        return
      }
      if (!this.objectItem) {
        this.saving = false
        return
      }
      const oid = this.objectItem.object_id
      // Local temporary object (including demo-account manual annotations): only update this page
      if (isLocalObjectId(oid) || isDemoReadonlyUser()) {
        const polygon = this.workingPolygon.map((point) => [point[0], point[1]])
        const localObj = Object.assign({}, this.objectItem, {
          object_id: isLocalObjectId(oid) ? oid : newLocalObjectId(),
          polygon,
          bbox: this.polygonToBbox(this.workingPolygon),
          ephemeral: true
        })
        this.$message.success(this.$t('polygonEditor.savedWithArea', { index: this.displayIndex }))
        this.$emit('saved', localObj)
        this.saving = false
        return
      }
      const geometryPayload = { polygon: this.workingPolygon }
      // Fill holes was clicked: holes=[] tells the backend to clear the holes
      if (this.fillHolesRequested) geometryPayload.holes = []
      this.$api.analysis.updateObjectGeometry(oid, geometryPayload).then((r) => {
        const d = (r && r.data) || {}
        this.$message.success(this.$t('polygonEditor.savedWithArea', { index: this.displayIndex }))
        this.$emit('saved', d)
      }).catch((err) => {
        if (err && err.__demoReadonlyBlocked) {
          return
        }
        this.$message.error(this.$t('polygonEditor.saveFailedRestart'))
      }).finally(() => {
        this.saving = false
      })
    }
  }
}
