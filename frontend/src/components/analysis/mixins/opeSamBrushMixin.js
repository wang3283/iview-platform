import Konva from 'konva'

export default {
  methods: {
    /**
     * Whether the current stroke erases (toolbar eraser / holding Option/Alt or Ctrl).
     * Macs have no separate Alt key; Option is altKey in browsers; ctrlKey is also supported as a fallback.
     * @param {Event|{evt?: Event}|null} evt
     * @returns {boolean}
     */
    isSamBrushErasing (evt) {
      if (this.samBrushTool === 'erase') return true
      // Prefer global keydown state: on Mac, Option sometimes lacks altKey on Konva pointer events
      if (this.samBrushModEraseHeld) return true
      const native = (evt && evt.evt) || evt || {}
      return !!(native.altKey || native.ctrlKey)
    },
    /**
     * Refresh the temporary erase cursor from the Option/Ctrl state (when not mid-stroke).
     */
    syncSamBrushModEraseCursor () {
      if (this.interactionMode !== 'sam-brush' || this.samBrushDrawing) return
      const erase = this.samBrushTool === 'erase' || this.samBrushModEraseHeld
      this.applySamBrushCursorStyle(erase)
      if (this.layer) this.layer.batchDraw()
    },
    /**
     * Make sure the brush mask buffer matches the current image size.
     */
    ensureSamBrushMask () {
      const w = Math.max(1, Math.floor(this.imageSize.w))
      const h = Math.max(1, Math.floor(this.imageSize.h))
      const size = w * h
      if (!this.samBrushMask || this.samBrushMask.length !== size) {
        this.samBrushMask = new Uint8Array(size)
        this.samBrushPixelCount = 0
        this.samBrushDirtyBox = null
      }
      if (!this.samBrushPreviewCanvas) {
        this.samBrushPreviewCanvas = document.createElement('canvas')
      }
      if (this.samBrushPreviewCanvas.width !== w || this.samBrushPreviewCanvas.height !== h) {
        this.samBrushPreviewCanvas.width = w
        this.samBrushPreviewCanvas.height = h
        this.samBrushDirtyBox = null
      }
    },
    /**
     * Expand the brush dirty rectangle, used for the bounding box and export cropping.
     *
     * Parameters:
     *   x0/y0/x1/y1: image pixel bounds (inclusive)
     */
    expandSamBrushDirtyBox (x0, y0, x1, y1) {
      const w = Math.floor(this.imageSize.w)
      const h = Math.floor(this.imageSize.h)
      const nx0 = Math.max(0, Math.floor(x0))
      const ny0 = Math.max(0, Math.floor(y0))
      const nx1 = Math.min(w - 1, Math.ceil(x1))
      const ny1 = Math.min(h - 1, Math.ceil(y1))
      if (!this.samBrushDirtyBox) {
        this.samBrushDirtyBox = [nx0, ny0, nx1, ny1]
        return
      }
      const box = this.samBrushDirtyBox
      box[0] = Math.min(box[0], nx0)
      box[1] = Math.min(box[1], ny0)
      box[2] = Math.max(box[2], nx1)
      box[3] = Math.max(box[3], ny1)
    },
    /**
     * Add/erase the brush disc on the preview canvas (incremental, avoids a full-image putImageData every frame).
     *
     * Parameters:
     *   cx/cy: center in image coordinates
     *   radius: radius in image pixels
     *   erase: whether to erase
     */
    paintSamBrushPreviewDisk (cx, cy, radius, erase) {
      if (!this.samBrushPreviewCanvas) return
      const ctx = this.samBrushPreviewCanvas.getContext('2d')
      ctx.save()
      if (erase) {
        ctx.globalCompositeOperation = 'destination-out'
        ctx.fillStyle = 'rgba(0, 0, 0, 1)'
      } else {
        ctx.globalCompositeOperation = 'source-over'
        ctx.fillStyle = 'rgba(56, 189, 248, 0.55)'
      }
      ctx.beginPath()
      ctx.arc(cx, cy, radius, 0, Math.PI * 2)
      ctx.fill()
      ctx.restore()
    },
    /**
     * Draw or erase a brush disc at image coordinates.
     *
     * Parameters:
     *   cx: image X
     *   cy: image Y
     *   erase: whether to erase (defaults to the current tool)
     */
    paintSamBrushDisk (cx, cy, erase) {
      this.ensureSamBrushMask()
      const doErase = erase === true
      const w = Math.floor(this.imageSize.w)
      const h = Math.floor(this.imageSize.h)
      const radius = Math.max(2, Math.round(Number(this.samBrushSize) || 24) / 2)
      const x0 = Math.max(0, Math.floor(cx - radius))
      const x1 = Math.min(w - 1, Math.ceil(cx + radius))
      const y0 = Math.max(0, Math.floor(cy - radius))
      const y1 = Math.min(h - 1, Math.ceil(cy + radius))
      const r2 = radius * radius
      for (let y = y0; y <= y1; y += 1) {
        for (let x = x0; x <= x1; x += 1) {
          const dx = x - cx
          const dy = y - cy
          if (dx * dx + dy * dy > r2) continue
          const idx = y * w + x
          if (doErase) {
            if (this.samBrushMask[idx]) {
              this.samBrushMask[idx] = 0
              this.samBrushPixelCount = Math.max(0, this.samBrushPixelCount - 1)
            }
          } else if (!this.samBrushMask[idx]) {
            this.samBrushMask[idx] = 1
            this.samBrushPixelCount += 1
          }
        }
      }
      this.expandSamBrushDirtyBox(cx - radius, cy - radius, cx + radius, cy + radius)
      this.paintSamBrushPreviewDisk(cx, cy, radius, doErase)
    },
    /**
     * Interpolate between two points to draw/erase a brush stroke, avoiding gaps on fast drags.
     *
     * Parameters:
     *   from: start point {x,y}
     *   to: end point {x,y}
     *   erase: whether to erase
     */
    paintSamBrushStroke (from, to, erase) {
      if (!to) return
      if (!from) {
        this.paintSamBrushDisk(to.x, to.y, erase)
        return
      }
      const dist = Math.hypot(to.x - from.x, to.y - from.y)
      const step = Math.max(1, (Number(this.samBrushSize) || 24) / 4)
      const n = Math.max(1, Math.ceil(dist / step))
      for (let i = 0; i <= n; i += 1) {
        const t = i / n
        this.paintSamBrushDisk(
          from.x + (to.x - from.x) * t,
          from.y + (to.y - from.y) * t,
          erase
        )
      }
    },
    /**
     * Coalesce brush overlay redraws into the next frame so dragging does not block pointer events.
     */
    scheduleSamBrushOverlayDraw () {
      if (this.samBrushOverlayRaf) return
      this.samBrushOverlayRaf = window.requestAnimationFrame(() => {
        this.samBrushOverlayRaf = 0
        this.refreshSamBrushOverlay()
      })
    },
    /**
     * Sync the preview canvas to the Konva overlay (no more full-image mask pixel scans).
     */
    refreshSamBrushOverlay () {
      if (!this.contentGroup || !this.layer) return
      this.ensureSamBrushMask()
      const w = Math.floor(this.imageSize.w)
      const h = Math.floor(this.imageSize.h)
      if (!this.samBrushOverlayNode) {
        this.samBrushOverlayNode = new Konva.Image({
          x: 0,
          y: 0,
          image: this.samBrushPreviewCanvas,
          width: w,
          height: h,
          listening: false,
          name: 'sam-brush-overlay'
        })
        this.contentGroup.add(this.samBrushOverlayNode)
      } else {
        this.samBrushOverlayNode.image(this.samBrushPreviewCanvas)
        this.samBrushOverlayNode.width(w)
        this.samBrushOverlayNode.height(h)
      }
      this.samBrushOverlayNode.visible(this.samBrushPixelCount > 0)
      this.samBrushOverlayNode.moveToTop()
      this.layer.batchDraw()
    },
    /**
     * Compute the brush bounding box [x1,y1,x2,y2] (dirty rectangle first).
     */
    computeSamBrushBox () {
      if (!this.samBrushMask || this.samBrushPixelCount <= 0) return null
      if (this.samBrushDirtyBox && this.samBrushDirtyBox.length >= 4) {
        const [x0, y0, x1, y1] = this.samBrushDirtyBox
        return [x0, y0, x1 + 1, y1 + 1]
      }
      const w = Math.floor(this.imageSize.w)
      const h = Math.floor(this.imageSize.h)
      let minX = w
      let minY = h
      let maxX = -1
      let maxY = -1
      for (let y = 0; y < h; y += 1) {
        const row = y * w
        for (let x = 0; x < w; x += 1) {
          if (!this.samBrushMask[row + x]) continue
          if (x < minX) minX = x
          if (y < minY) minY = y
          if (x > maxX) maxX = x
          if (y > maxY) maxY = y
        }
      }
      if (maxX < 0) return null
      return [minX, minY, maxX + 1, maxY + 1]
    },
    /**
     * Export the cropped brush mask region as PNG Base64 (no data: prefix), matching SBFSEM to reduce upload size.
     *
     * Parameters:
     *   box: [x1,y1,x2,y2]; defaults to the dirty bounding box
     */
    exportSamBrushPngBase64 (box) {
      if (!this.samBrushMask || this.samBrushPixelCount <= 0) return ''
      const w = Math.floor(this.imageSize.w)
      const h = Math.floor(this.imageSize.h)
      const useBox = box && box.length >= 4 ? box : this.computeSamBrushBox()
      if (!useBox) return ''
      const x1 = Math.max(0, Math.floor(useBox[0]))
      const y1 = Math.max(0, Math.floor(useBox[1]))
      const x2 = Math.min(w, Math.ceil(useBox[2]))
      const y2 = Math.min(h, Math.ceil(useBox[3]))
      const cropW = Math.max(1, x2 - x1)
      const cropH = Math.max(1, y2 - y1)
      const canvas = document.createElement('canvas')
      canvas.width = cropW
      canvas.height = cropH
      const ctx = canvas.getContext('2d')
      const imageData = ctx.createImageData(cropW, cropH)
      for (let y = 0; y < cropH; y += 1) {
        for (let x = 0; x < cropW; x += 1) {
          const src = (y + y1) * w + (x + x1)
          const v = this.samBrushMask[src] ? 255 : 0
          const o = (y * cropW + x) * 4
          imageData.data[o] = v
          imageData.data[o + 1] = v
          imageData.data[o + 2] = v
          imageData.data[o + 3] = 255
        }
      }
      ctx.putImageData(imageData, 0, 0)
      const dataUrl = canvas.toDataURL('image/png')
      return dataUrl.split(',')[1] || ''
    },
    /**
     * Build the brush prompt payload.
     *
     * Parameters:
     *   options.includePng: whether to export the PNG (can be off at stroke start, on at release)
     */
    buildSamBrushPayload (options = {}) {
      const includePng = options.includePng !== false
      const box = this.computeSamBrushBox()
      return {
        roughMaskPng: includePng ? this.exportSamBrushPngBase64(box) : '',
        box,
        placementBox: box,
        pixelCount: this.samBrushPixelCount
      }
    },
    /**
     * Clear the interactive brush buffer.
     *
     * Parameters:
     *   emitEvent: whether to notify the parent that it was cleared
     */
    clearSamBrush (emitEvent) {
      this.samBrushDrawing = false
      this.samBrushStrokeErase = false
      this.samBrushLastPt = null
      this.samBrushPixelCount = 0
      this.samBrushDirtyBox = null
      if (this.samBrushOverlayRaf) {
        window.cancelAnimationFrame(this.samBrushOverlayRaf)
        this.samBrushOverlayRaf = 0
      }
      if (this.samBrushMask) {
        this.samBrushMask.fill(0)
      }
      if (this.samBrushPreviewCanvas) {
        const ctx = this.samBrushPreviewCanvas.getContext('2d')
        ctx.clearRect(0, 0, this.samBrushPreviewCanvas.width, this.samBrushPreviewCanvas.height)
      }
      if (this.samBrushOverlayNode) {
        this.samBrushOverlayNode.visible(false)
      }
      if (this.layer) this.layer.batchDraw()
      if (emitEvent) {
        this.$emit('interaction-brush', {
          phase: 'clear',
          roughMaskPng: '',
          box: null,
          placementBox: null,
          pixelCount: 0
        })
      }
    },
  }
}
