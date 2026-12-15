import Konva from 'konva'

export default {
  methods: {
    closeStroke (points) {
      if (points.length < 3) return points
      const first = points[0]
      const last = points[points.length - 1]
      if (Math.hypot(first[0] - last[0], first[1] - last[1]) > 1.5) {
        points.push([first[0], first[1]])
      }
      return points
    },
    simplifyPolygon (points, epsilon) {
      if (points.length <= 3) return points
      return this.douglasPeucker(points, epsilon)
    },
    douglasPeucker (points, epsilon) {
      if (points.length <= 2) return points
      let maxDist = 0
      let index = 0
      const end = points.length - 1
      for (let i = 1; i < end; i += 1) {
        const dist = this.perpendicularDistance(points[i], points[0], points[end])
        if (dist > maxDist) {
          maxDist = dist
          index = i
        }
      }
      if (maxDist > epsilon) {
        const left = this.douglasPeucker(points.slice(0, index + 1), epsilon)
        const right = this.douglasPeucker(points.slice(index), epsilon)
        return left.slice(0, -1).concat(right)
      }
      return [points[0], points[end]]
    },
    perpendicularDistance (point, lineStart, lineEnd) {
      const dx = lineEnd[0] - lineStart[0]
      const dy = lineEnd[1] - lineStart[1]
      if (dx === 0 && dy === 0) {
        return Math.hypot(point[0] - lineStart[0], point[1] - lineStart[1])
      }
      const t = ((point[0] - lineStart[0]) * dx + (point[1] - lineStart[1]) * dy) / (dx * dx + dy * dy)
      const projX = lineStart[0] + t * dx
      const projY = lineStart[1] + t * dy
      return Math.hypot(point[0] - projX, point[1] - projY)
    },
    redrawPeerPolygons () {
      if (!this.contentGroup || !this.imageNode) return
      const keep = new Set([
        this.imageNode,
        this.activePolyLine,
        this.previewLine,
        this.samBrushOverlayNode,
        ...this.markerNodes
      ])
      const children = this.contentGroup.getChildren()
      children.slice().forEach((node) => {
        if (!keep.has(node)) {
          node.destroy()
        }
      })
      this.drawPeerPolygons()
      this.layer.batchDraw()
    },
    drawPeerPolygons () {
      const scale = this.currentScale()
      ;(this.peerObjects || []).forEach((o) => {
        if (!o.polygon || o.polygon.length < 3) return
        if (this.mode === 'edit' && this.objectItem && o.object_id === this.objectItem.object_id) return
        if (this.isPeerRejected(o)) return
        const flat = []
        o.polygon.forEach((p) => {
          flat.push(Number(p[0]), Number(p[1]))
        })
        const selected = (this.highlightObjectIds || []).includes(o.object_id)
        const paint = this.colorsForClass(o.class_name, selected)
        const line = new Konva.Line({
          points: flat,
          closed: true,
          stroke: paint.stroke,
          strokeWidth: (selected ? 3 : (this.peerOverlayStrong ? 2 : 1.5)) / scale,
          fill: paint.fill,
          listening: !!this.objectPickMode,
          hitStrokeWidth: Math.max(14 / scale, 10),
          name: `peer-${o.object_id}`
        })
        if (this.objectPickMode) {
          line.on('mousedown touchstart', (evt) => {
            if (evt.evt) evt.evt.cancelBubble = true
            const native = evt.evt || {}
            this.$emit('peer-pick', {
              object: o,
              additive: !!(native.ctrlKey || native.metaKey),
              shiftKey: !!native.shiftKey
            })
          })
          line.on('mouseenter', () => {
            if (this.stage && this.stage.container()) {
              this.stage.container().style.cursor = 'pointer'
            }
          })
          line.on('mouseleave', () => {
            if (this.stage && this.stage.container()) {
              this.stage.container().style.cursor = 'default'
            }
          })
        }
        this.contentGroup.add(line)
      })
    },
    snapshotOriginalPolygon () {
      // Clear the "fill hole" flag when switching objects / reloading
      this.fillHolesRequested = false
      const poly = (this.objectItem && this.objectItem.polygon) || []
      this.originalPolygon = poly.length >= 3
        ? poly.map((p) => [Number(p[0]), Number(p[1])])
        : []
    },
    loadInitialPolygon () {
      if (this.mode === 'create') {
        this.workingPolygon = []
        this.renderActivePolygon()
        return
      }
      if (this.isObjectRejected()) {
        this.workingPolygon = []
        this.renderActivePolygon()
        return
      }
      const poly = (this.objectItem && this.objectItem.polygon) || []
      this.workingPolygon = poly.length >= 3
        ? poly.map((p) => [Number(p[0]), Number(p[1])])
        : []
      this.renderActivePolygon()
    },
    renderActivePolygon () {
      if (this.activePolyLine) {
        this.activePolyLine.destroy()
        this.activePolyLine = null
      }
      if (this.workingPolygon.length < 3) {
        this.layer.batchDraw()
        return
      }
      const flat = []
      this.workingPolygon.forEach((p) => {
        flat.push(Number(p[0]), Number(p[1]))
      })
      const colors = this.activeDrawColors()
      this.activePolyLine = new Konva.Line({
        points: flat,
        closed: true,
        stroke: colors.stroke,
        strokeWidth: 2 / this.currentScale(),
        fill: colors.fill,
        listening: false
      })
      this.contentGroup.add(this.activePolyLine)
      this.layer.batchDraw()
    },
    createPreviewLine () {
      const colors = this.activeDrawColors()
      this.previewLine = new Konva.Line({
        points: [],
        stroke: colors.drawStroke,
        strokeWidth: 2.5 / this.currentScale(),
        lineCap: 'round',
        lineJoin: 'round',
        tension: 0.35,
        visible: false,
        listening: false
      })
      this.contentGroup.add(this.previewLine)
    },
    createCursor () {
      const colors = this.activeDrawColors()
      this.cursorNode = new Konva.Circle({
        radius: this.cursorRadius() / 2,
        stroke: colors.drawStroke,
        strokeWidth: 1.5,
        fill: colors.cursorFill,
        visible: false,
        listening: false
      })
      this.layer.add(this.cursorNode)
    },
    updateCursorRadius () {
      if (this.cursorNode) {
        this.cursorNode.radius(this.cursorRadius() / 2)
        this.applySamBrushCursorStyle(this.samBrushTool === 'erase')
        this.layer.batchDraw()
      }
    },
    /**
     * Cursor colors for brush/eraser mode.
     * @param {boolean} erase
     */
    applySamBrushCursorStyle (erase) {
      if (!this.cursorNode || this.interactionMode !== 'sam-brush') return
      if (erase) {
        this.cursorNode.stroke('rgba(245, 158, 11, 0.95)')
        this.cursorNode.fill('rgba(245, 158, 11, 0.18)')
      } else {
        const colors = this.activeDrawColors()
        this.cursorNode.stroke(colors.drawStroke)
        this.cursorNode.fill(colors.cursorFill)
      }
    },
    bindStageEvents () {
      this.unbindStageEvents()
      const onDown = (evt) => {
        if (this.saving || this.interactionLocked) return
        const pos = this.pointerFromEvent(evt)
        const viewport = this.$refs.viewportRef
        const usePan = this.spaceHeld || (evt && evt.evt && evt.evt.button === 1)
        if (usePan && viewport) {
          if (evt.evt && evt.evt.button === 1) {
            evt.evt.preventDefault()
          }
          this.isPanning = true
          const native = evt.evt || {}
          this.panStart = {
            clientX: native.clientX || 0,
            clientY: native.clientY || 0,
            scrollLeft: viewport.scrollLeft,
            scrollTop: viewport.scrollTop
          }
          if (this.stage.container()) {
            this.stage.container().style.cursor = 'grabbing'
          }
          return
        }
        if (!pos) return
        if (!this.isInsideImage(pos.x, pos.y)) return

        if (this.objectPickMode) {
          const hit = this.stage.getIntersection(pos)
          const hitName = hit && hit.name ? hit.name() : ''
          if (!hitName || !hitName.startsWith('peer-')) {
            this.$emit('peer-pick', null)
          }
          return
        }

        if (this.interactionMode === 'sam-point') {
          const imgPt = this.stageToImage(pos.x, pos.y)
          const native = evt.evt || {}
          this.$emit('interaction-point', {
            imagePoint: imgPt,
            label: native.shiftKey ? 0 : 1
          })
          return
        }
        if (this.interactionMode === 'sam-rect') {
          const imgPt = this.stageToImage(pos.x, pos.y)
          this.samRectStart = { x: imgPt[0], y: imgPt[1] }
          this.samRectImage = { x: imgPt[0], y: imgPt[1], w: 0, h: 0 }
          this.$emit('interaction-rect', { ...this.samRectImage, phase: 'start' })
          return
        }
        if (this.interactionMode === 'sam-brush') {
          const imgPt = this.stageToImage(pos.x, pos.y)
          const erase = this.isSamBrushErasing(evt)
          this.samBrushDrawing = true
          this.samBrushStrokeErase = erase
          this.samBrushLastPt = { x: imgPt[0], y: imgPt[1] }
          this.ensureSamBrushMask()
          this.paintSamBrushDisk(imgPt[0], imgPt[1], erase)
          this.scheduleSamBrushOverlayDraw()
          this.applySamBrushCursorStyle(erase)
          // Do not export a full-image PNG at stroke start, to avoid a stall on the first click with large images
          this.$emit('interaction-brush', {
            phase: 'start',
            erase,
            ...this.buildSamBrushPayload({ includePng: false })
          })
          return
        }
        if (this.interactionMode === 'sam-polygon') {
          const imgPt = this.stageToImage(pos.x, pos.y)
          this.appendSamPolygonVertex(imgPt)
          return
        }
        if (this.interactionMode === 'sam-line') {
          const imgPt = this.stageToImage(pos.x, pos.y)
          this.appendSamLinePoint(imgPt)
          return
        }

        this.isDrawing = true
        const imgPt = this.stageToImage(pos.x, pos.y)
        if (this.manualStrokeClose && this.strokeStagePoints.length >= 2) {
          this.previewLine.visible(true)
          this.layer.batchDraw()
          return
        }
        if (this.manualStrokeClose && this.workingPolygon.length >= 3) {
          this.workingPolygon = []
          this.renderActivePolygon()
        }
        this.strokeStagePoints = [imgPt[0], imgPt[1]]
        this.previewLine.points(this.strokeStagePoints)
        this.previewLine.strokeWidth(2.5 / this.currentScale())
        this.previewLine.visible(true)
        this.layer.batchDraw()
      }
      const onMove = (evt) => {
        const pos = this.pointerFromEvent(evt)
        const viewport = this.$refs.viewportRef
        const hideCursor = this.interactionMode !== 'draw'
          && this.interactionMode !== 'sam-brush'
          && this.interactionMode !== 'sam-line'
        if (this.cursorNode && pos) {
          this.cursorNode.position({ x: pos.x, y: pos.y })
          this.cursorNode.visible(
            !hideCursor && !this.spaceHeld && !this.isPanning && this.isInsideImage(pos.x, pos.y)
          )
        }
        if (this.isPanning && this.panStart && viewport) {
          const native = (evt && evt.evt) || {}
          const clientX = native.clientX != null ? native.clientX : this.panStart.clientX
          const clientY = native.clientY != null ? native.clientY : this.panStart.clientY
          viewport.scrollLeft = this.panStart.scrollLeft - (clientX - this.panStart.clientX)
          viewport.scrollTop = this.panStart.scrollTop - (clientY - this.panStart.clientY)
          this.layer.batchDraw()
          this.redrawInteractionMarkers()
          return
        }
        if (this.interactionMode === 'sam-rect' && this.samRectStart && pos) {
          const imgCur = this.stageToImage(pos.x, pos.y)
          this.samRectImage = {
            x: Math.min(this.samRectStart.x, imgCur[0]),
            y: Math.min(this.samRectStart.y, imgCur[1]),
            w: Math.abs(imgCur[0] - this.samRectStart.x),
            h: Math.abs(imgCur[1] - this.samRectStart.y)
          }
          this.$emit('interaction-rect', { ...this.samRectImage, phase: 'move' })
          return
        }
        if (this.interactionMode === 'sam-brush' && this.samBrushDrawing && pos) {
          const imgCur = this.stageToImage(pos.x, pos.y)
          const erase = this.samBrushStrokeErase === true
          this.paintSamBrushStroke(this.samBrushLastPt, { x: imgCur[0], y: imgCur[1] }, erase)
          this.samBrushLastPt = { x: imgCur[0], y: imgCur[1] }
          this.scheduleSamBrushOverlayDraw()
          return
        }
        if (this.interactionMode === 'sam-line' && this.samLineStart && pos) {
          if (this.isInsideImage(pos.x, pos.y)) {
            const imgCur = this.stageToImage(pos.x, pos.y)
            this.samLineHover = [imgCur[0], imgCur[1]]
            this.refreshSamLinePreview()
          }
          return
        }
        if (!pos || !this.isDrawing) return
        if (!this.isInsideImage(pos.x, pos.y)) return
        const imgPt = this.stageToImage(pos.x, pos.y)
        const len = this.strokeStagePoints.length
        if (len >= 2) {
          const lastX = this.strokeStagePoints[len - 2]
          const lastY = this.strokeStagePoints[len - 1]
          const minDist = this.sampleMinDist()
          if (Math.hypot(imgPt[0] - lastX, imgPt[1] - lastY) < minDist) {
            this.layer.batchDraw()
            return
          }
        }
        this.strokeStagePoints.push(imgPt[0], imgPt[1])
        this.previewLine.points(this.strokeStagePoints)
        this.layer.batchDraw()
      }
      const onUp = () => {
        if (this.isPanning) {
          this.isPanning = false
          this.panStart = null
          if (this.stage.container()) {
            this.stage.container().style.cursor = this.spaceHeld ? 'grab' : 'crosshair'
          }
          return
        }
        if (this.interactionMode === 'sam-rect' && this.samRectStart && this.samRectImage) {
          this.$emit('interaction-rect', { ...this.samRectImage, phase: 'end' })
          this.samRectStart = null
          return
        }
        if (this.interactionMode === 'sam-brush' && this.samBrushDrawing) {
          const erase = this.samBrushStrokeErase === true
          this.samBrushDrawing = false
          this.samBrushStrokeErase = false
          this.samBrushLastPt = null
          if (this.samBrushOverlayRaf) {
            window.cancelAnimationFrame(this.samBrushOverlayRaf)
            this.samBrushOverlayRaf = 0
          }
          this.refreshSamBrushOverlay()
          this.applySamBrushCursorStyle(this.samBrushTool === 'erase')
          this.$emit('interaction-brush', {
            phase: 'end',
            erase,
            ...this.buildSamBrushPayload({ includePng: true })
          })
          return
        }
        if (!this.isDrawing) return
        this.isDrawing = false
        if (this.manualStrokeClose) {
          this.layer.batchDraw()
          return
        }
        this.previewLine.visible(false)
        this.finishStroke()
      }
      const onDblClick = (evt) => {
        if (this.saving || this.interactionLocked) return
        if (this.interactionMode !== 'sam-polygon') return
        // A double click adds an extra vertex first; drop the last point, then close the loop
        if (this.samPolygonPoints.length >= 4) {
          this.samPolygonPoints.pop()
        }
        if (this.samPolygonPoints.length >= 3) {
          if (evt && evt.evt && typeof evt.evt.preventDefault === 'function') {
            evt.evt.preventDefault()
          }
          this.finishSamPolygon()
        }
      }
      this.stage.on('mousedown touchstart', onDown)
      this.stage.on('mousemove touchmove', onMove)
      this.stage.on('mouseup touchend mouseleave', onUp)
      this.stage.on('dblclick dbltap', onDblClick)
      this.boundHandlers = { onDown, onMove, onUp, onDblClick }
    },
    unbindStageEvents () {
      if (!this.stage || !this.boundHandlers) return
      const { onDown, onMove, onUp, onDblClick } = this.boundHandlers
      this.stage.off('mousedown touchstart', onDown)
      this.stage.off('mousemove touchmove', onMove)
      this.stage.off('mouseup touchend mouseleave', onUp)
      if (onDblClick) {
        this.stage.off('dblclick dbltap', onDblClick)
      }
      this.boundHandlers = null
    },
    finishStroke () {
      if (this.strokeStagePoints.length < 6) {
        this.$message.warning(this.$t('polygonEditor.strokeTooShort'))
        this.strokeStagePoints = []
        if (this.previewLine) {
          this.previewLine.points([])
          this.previewLine.visible(false)
        }
        this.layer.batchDraw()
        return
      }
      const raw = []
      for (let i = 0; i < this.strokeStagePoints.length; i += 2) {
        raw.push([this.strokeStagePoints[i], this.strokeStagePoints[i + 1]])
      }
      const closed = this.closeStroke(raw)
      const epsilon = this.sampleSimplifyEpsilon()
      const simplified = this.simplifyPolygon(closed, epsilon)
      if (simplified.length < 3) {
        this.$message.warning(this.$t('polygonEditor.tooFewPoints'))
        this.strokeStagePoints = []
        return
      }
      this.workingPolygon = simplified
      this.strokeStagePoints = []
      if (this.previewLine) {
        this.previewLine.points([])
        this.previewLine.visible(false)
      }
      this.renderActivePolygon()
    },
    /**
     * Close the current open stroke into a working polygon in manual mode.
     *
     * Parameters:
     *   none
     */
    closeCurrentStroke () {
      if (this.isDrawing) {
        this.isDrawing = false
      }
      if (this.strokeStagePoints.length >= 4) {
        this.finishStroke()
        return
      }
      if (this.workingPolygon.length >= 3) {
        return
      }
      this.$message.warning(this.$t('polygonEditor.strokeTooShort'))
    },
    clearDrawing () {
      this.workingPolygon = []
      this.strokeStagePoints = []
      if (this.previewLine) {
        this.previewLine.points([])
        this.previewLine.visible(false)
      }
      this.renderActivePolygon()
    },
  }
}
