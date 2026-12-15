/**
 * opeStageMixin: split out of ObjectPolygonEditor, behavior unchanged.
 * Base image is redrawn through a lookup table per imageAdjust (only the imageNode source is replaced).
 * Tracks held Option/Ctrl so painting can temporarily erase (Mac compatible).
 * Emits when base image decoding starts/ends, for the annotation page large-image loading hint.
 */
import Konva from 'konva'
import { buildLut, isDefaultAdjust } from '../../../utils/imageAdjust.js'

const MOD_ERASE_CODES = new Set(['AltLeft', 'AltRight', 'ControlLeft', 'ControlRight'])

export default {
  methods: {
    bindGlobalKeys () {
      this.keyHandlers = {
        down: (e) => {
          const tag = (e.target && e.target.tagName) || ''
          const inField = ['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)
          if (MOD_ERASE_CODES.has(e.code)) {
            // Option(Mac)=Alt*; does not rely on altKey of pointer events
            if (!this.samBrushModEraseHeld) {
              this.samBrushModEraseHeld = true
              this.syncSamBrushModEraseCursor()
            }
          }
          if (e.code === 'Space') {
            if (inField) return
            e.preventDefault()
            this.spaceHeld = true
            if (this.stage && this.stage.container()) {
              this.stage.container().style.cursor = 'grab'
            }
            return
          }
          if (inField || this.interactionLocked) return
          if (this.interactionMode === 'sam-line') {
            if ((e.code === 'Escape' || e.code === 'Backspace') && this.samLineStart) {
              e.preventDefault()
              this.clearSamLine(true)
            }
            return
          }
          if (this.interactionMode !== 'sam-polygon') return
          if (e.code === 'Enter' || e.code === 'NumpadEnter') {
            if (this.samPolygonPoints.length >= 3) {
              e.preventDefault()
              this.finishSamPolygon()
            }
            return
          }
          if ((e.code === 'Escape' || e.code === 'Backspace') && this.samPolygonPoints.length > 0) {
            e.preventDefault()
            this.samPolygonPoints.pop()
            this.refreshSamPolygonPreview()
            this.$emit('interaction-polygon', {
              phase: 'vertex',
              polygon: this.samPolygonPoints.map((p) => [p[0], p[1]]),
              vertexCount: this.samPolygonPoints.length
            })
          }
        },
        up: (e) => {
          if (MOD_ERASE_CODES.has(e.code)) {
            // Keep temporary erase while any modifier is held (left/right Option/Ctrl)
            const stillHeld = !!(e.altKey || e.ctrlKey)
            if (this.samBrushModEraseHeld !== stillHeld) {
              this.samBrushModEraseHeld = stillHeld
              this.syncSamBrushModEraseCursor()
            }
          }
          if (e.code !== 'Space') return
          this.spaceHeld = false
          this.isPanning = false
          this.panStart = null
          if (this.stage && this.stage.container()) {
            this.stage.container().style.cursor = this.isDrawing ? 'none' : 'crosshair'
          }
        },
        blur: () => {
          if (!this.samBrushModEraseHeld) return
          this.samBrushModEraseHeld = false
          this.syncSamBrushModEraseCursor()
        }
      }
      window.addEventListener('keydown', this.keyHandlers.down)
      window.addEventListener('keyup', this.keyHandlers.up)
      window.addEventListener('blur', this.keyHandlers.blur)
    },
    unbindGlobalKeys () {
      if (!this.keyHandlers) return
      window.removeEventListener('keydown', this.keyHandlers.down)
      window.removeEventListener('keyup', this.keyHandlers.up)
      window.removeEventListener('blur', this.keyHandlers.blur)
      this.keyHandlers = null
      this.samBrushModEraseHeld = false
    },
    destroyStage () {
      this.unbindStageEvents()
      if (this.samBrushOverlayRaf) {
        window.cancelAnimationFrame(this.samBrushOverlayRaf)
        this.samBrushOverlayRaf = 0
      }
      if (this.baseAdjustRaf) {
        window.cancelAnimationFrame(this.baseAdjustRaf)
        this.baseAdjustRaf = 0
      }
      this.baseImageEl = null
      this.baseImageData = null
      this.adjustCanvas = null
      this.samBrushOverlayNode = null
      this.samBrushPreviewCanvas = null
      this.samBrushMask = null
      this.samBrushPixelCount = 0
      this.samBrushDirtyBox = null
      if (this.wheelHandler && this.$refs.viewportRef) {
        this.$refs.viewportRef.removeEventListener('wheel', this.wheelHandler)
        this.wheelHandler = null
      }
      if (this.resizeHandler) {
        window.removeEventListener('resize', this.resizeHandler)
        this.resizeHandler = null
      }
      if (this.resizeObserver) {
        this.resizeObserver.disconnect()
        this.resizeObserver = null
      }
      if (this.scrollHandler && this.$refs.viewportRef) {
        this.$refs.viewportRef.removeEventListener('scroll', this.scrollHandler)
        this.scrollHandler = null
      }
      if (this.viewStateEmitTimer) {
        clearTimeout(this.viewStateEmitTimer)
        this.viewStateEmitTimer = null
      }
      if (this.stage) {
        this.stage.destroy()
        this.stage = null
        this.layer = null
        this.contentGroup = null
        this.imageNode = null
        this.activePolyLine = null
        this.previewLine = null
        this.cursorNode = null
      }
    },
    initEditor () {
      const viewport = this.$refs.viewportRef
      const container = this.$refs.containerRef
      if (!viewport || !container) return
      if (this.mode === 'edit' && !this.objectItem) return

      if (this.useExternalBaseImage) {
        const w = Number(this.externalImageWidth) || 0
        const h = Number(this.externalImageHeight) || 0
        if (!w || !h) {
          return
        }
        this.bootstrapStage(w, h)
        return
      }

      if (!this.imageUrl) return

      this.syncViewportSize()

      this.stage = new Konva.Stage({
        container,
        width: this.viewportSize.w,
        height: this.viewportSize.h
      })
      this.layer = new Konva.Layer()
      this.stage.add(this.layer)

      this.contentGroup = new Konva.Group()
      this.layer.add(this.contentGroup)

      const img = new window.Image()
      const useCrossOrigin = this.shouldUseImageCrossOrigin(this.imageUrl)
      if (useCrossOrigin) {
        img.crossOrigin = 'anonymous'
      }
      this.$emit('image-load-start')
      img.onerror = () => {
        this.$emit('image-load-end', { ok: false })
        this.$message.error(this.$t('polygonEditor.imageLoadFailed'))
      }
      img.onload = () => {
        this.imageSize = { w: img.width, h: img.height }
        this.baseImageEl = img
        this.baseImageData = null
        this.finishStageBootstrap(() => {
          this.imageNode = new Konva.Image({
            image: this.buildAdjustedBaseImage() || img,
            x: 0,
            y: 0,
            width: img.width,
            height: img.height
          })
          this.contentGroup.add(this.imageNode)
          this.afterStageReady()
          this.$emit('image-load-end', {
            ok: true,
            width: img.width,
            height: img.height
          })
        })
      }
      img.src = this.imageUrl
    },
    /**
     * Build the adjusted base-image canvas per imageAdjust; returns null (use original) if params are empty or pixels are unreadable
     */
    buildAdjustedBaseImage () {
      const img = this.baseImageEl
      const p = this.imageAdjust
      if (!img || !p || isDefaultAdjust(p)) return null
      const w = img.naturalWidth || img.width
      const h = img.naturalHeight || img.height
      if (!w || !h) return null
      try {
        if (!this.baseImageData) {
          const src = document.createElement('canvas')
          src.width = w
          src.height = h
          const sctx = src.getContext('2d', { willReadFrequently: true })
          sctx.drawImage(img, 0, 0)
          this.baseImageData = sctx.getImageData(0, 0, w, h)
        }
        if (!this.adjustCanvas || this.adjustCanvas.width !== w || this.adjustCanvas.height !== h) {
          this.adjustCanvas = document.createElement('canvas')
          this.adjustCanvas.width = w
          this.adjustCanvas.height = h
        }
        const ctx = this.adjustCanvas.getContext('2d')
        const out = ctx.createImageData(w, h)
        const s = this.baseImageData.data
        const d = out.data
        const lut = buildLut(p)
        for (let i = 0; i < s.length; i += 4) {
          d[i] = lut[s[i]]
          d[i + 1] = lut[s[i + 1]]
          d[i + 2] = lut[s[i + 2]]
          d[i + 3] = s[i + 3]
        }
        ctx.putImageData(out, 0, 0)
        return this.adjustCanvas
      } catch (e) {
        return null
      }
    },
    /**
     * Redraw the base image once per frame when imageAdjust changes, so dragging a slider stays smooth
     */
    scheduleBaseImageAdjust () {
      if (this.baseAdjustRaf) return
      this.baseAdjustRaf = window.requestAnimationFrame(() => {
        this.baseAdjustRaf = 0
        if (!this.imageNode || !this.baseImageEl) return
        this.imageNode.image(this.buildAdjustedBaseImage() || this.baseImageEl)
        if (this.layer) this.layer.batchDraw()
      })
    },
    /**
     * Whether crossOrigin is needed when loading the base image (only for cross-origin URLs).
     *
     * Params:
     *   url: image URL
     */
    shouldUseImageCrossOrigin (url) {
      if (!url || typeof window === 'undefined') {
        return false
      }
      try {
        const parsed = new URL(url, window.location.origin)
        return parsed.origin !== window.location.origin
      } catch (error) {
        return false
      }
    },
    /**
     * External base-image mode: only initialize the Konva stage with the given size.
     *
     * Params:
     *   width: base image width
     *   height: base image height
     */
    bootstrapStage (width, height) {
      const container = this.$refs.containerRef
      if (!container) {
        return
      }
      this.destroyStage()
      this.imageSize = { w: width, h: height }
      this.syncViewportSize()
      this.stage = new Konva.Stage({
        container,
        width: this.viewportSize.w,
        height: this.viewportSize.h
      })
      this.layer = new Konva.Layer()
      this.stage.add(this.layer)
      this.contentGroup = new Konva.Group()
      this.layer.add(this.contentGroup)
      this.finishStageBootstrap(() => {
        this.afterStageReady()
      })
    },
    /**
     * Rebuild the stage when the external base-image size changes.
     *
     * Params:
     *   none
     */
    handleExternalImageSizeChange () {
      const w = Number(this.externalImageWidth) || 0
      const h = Number(this.externalImageHeight) || 0
      if (!w || !h) {
        return
      }
      if (this.stage && this.imageSize.w === w && this.imageSize.h === h) {
        this.handleViewportResize()
        return
      }
      this.destroyStage()
      this.$nextTick(() => this.initEditor())
    },
    /**
     * Common view initialization after the stage is created.
     *
     * Params:
     *   afterLayout: callback after layout completes
     */
    finishStageBootstrap (afterLayout) {
      this.syncViewportSize()
      this.recalculateFitScale()
      const saved = this.initialViewState || null
      if (saved && saved.viewZoom > 0) {
        this.viewZoom = this.clamp(Number(saved.viewZoom) || 1, 0.35, 8)
        this.userAdjustedZoom = Math.abs(this.viewZoom - 1) > 0.02
      } else {
        this.viewZoom = 1
        this.userAdjustedZoom = false
      }
      this.updateStageLayout()
      if (saved && (saved.scrollLeft != null || saved.scrollTop != null)) {
        const viewport = this.$refs.viewportRef
        if (viewport) {
          viewport.scrollLeft = Math.max(0, Number(saved.scrollLeft) || 0)
          viewport.scrollTop = Math.max(0, Number(saved.scrollTop) || 0)
        }
      } else {
        this.resetScrollToCenter()
      }
      this.applyContentCentering()
      if (typeof afterLayout === 'function') {
        afterLayout()
      }
    },
    /**
     * Bind interactions once the stage and layers are ready.
     *
     * Params:
     *   none
     */
    afterStageReady () {
      this.schedulePeerRedraw()
      this.redrawInteractionMarkers()
      if (this.mode === 'edit') {
        this.snapshotOriginalPolygon()
      } else {
        this.originalPolygon = []
        this.workingPolygon = []
      }
      this.loadInitialPolygon()
      this.createPreviewLine()
      this.createCursor()
      this.bindStageEvents()
      this.bindWheel()
      this.bindResize()
      this.bindViewportScroll()
      this.redrawInteractionMarkers()
      this.layer.draw()
      this.emitViewStateChange()
    },
    syncViewportSize () {
      const viewport = this.$refs.viewportRef
      if (!viewport) return
      const w = viewport.clientWidth || 800
      const h = viewport.clientHeight || 520
      this.viewportSize = { w, h }
    },
    recalculateFitScale () {
      const { w, h } = this.imageSize
      if (!w || !h) return
      this.fitScale = Math.min(
        this.viewportSize.w / w,
        this.viewportSize.h / h
      )
    },
    bindResize () {
      if (this.resizeHandler) return
      this.resizeHandler = () => {
        if (!this.stage) return
        this.handleViewportResize()
      }
      window.addEventListener('resize', this.resizeHandler)
      const viewport = this.$refs.viewportRef
      if (viewport && typeof window.ResizeObserver !== 'undefined') {
        this.resizeObserver = new window.ResizeObserver(() => {
          this.handleViewportResize()
        })
        this.resizeObserver.observe(viewport)
      }
    },
    contentOffsetX () {
      const container = this.$refs.containerRef
      if (!container) return 0
      return parseFloat(container.style.marginLeft) || 0
    },
    contentOffsetY () {
      const container = this.$refs.containerRef
      if (!container) return 0
      return parseFloat(container.style.marginTop) || 0
    },
    viewportPointToImage (viewportX, viewportY) {
      const viewport = this.$refs.viewportRef
      if (!viewport) return [0, 0]
      const contentX = viewport.scrollLeft + viewportX - this.contentOffsetX()
      const contentY = viewport.scrollTop + viewportY - this.contentOffsetY()
      const scale = this.currentScale()
      if (scale <= 0) return [0, 0]
      return [
        this.clamp(contentX / scale, 0, this.imageSize.w),
        this.clamp(contentY / scale, 0, this.imageSize.h)
      ]
    },
    pointerFromEvent (evt) {
      const container = this.stage && this.stage.container()
      if (!container) return null
      const native = evt && evt.evt ? evt.evt : null
      if (!native || native.clientX == null) {
        return this.stage.getPointerPosition()
      }
      const rect = container.getBoundingClientRect()
      return {
        x: native.clientX - rect.left,
        y: native.clientY - rect.top
      }
    },
    handleViewportResize () {
      if (!this.stage) return
      const prevScale = this.currentScale()
      const viewport = this.$refs.viewportRef
      const centerRatio = viewport && prevScale > 0
        ? {
          x: (viewport.scrollLeft + this.viewportSize.w / 2 - this.contentOffsetX()) / prevScale,
          y: (viewport.scrollTop + this.viewportSize.h / 2 - this.contentOffsetY()) / prevScale
        }
        : null
      this.syncViewportSize()
      if (!this.userAdjustedZoom) {
        this.recalculateFitScale()
        this.viewZoom = 1
      }
      this.updateStageLayout()
      if (this.userAdjustedZoom && centerRatio && viewport) {
        const newScale = this.currentScale()
        const { w: cw, h: ch } = this.contentSize
        const needsCenter = cw <= this.viewportSize.w + 2 && ch <= this.viewportSize.h + 2
        if (needsCenter) {
          this.applyContentCentering()
        } else {
          viewport.scrollLeft = Math.max(0, centerRatio.x * newScale - this.viewportSize.w / 2)
          viewport.scrollTop = Math.max(0, centerRatio.y * newScale - this.viewportSize.h / 2)
          this.applyContentCentering()
        }
      } else {
        this.resetScrollToCenter()
        this.applyContentCentering()
      }
      this.emitViewStateChange()
    },
    bindViewportScroll () {
      const viewport = this.$refs.viewportRef
      if (!viewport || this.scrollHandler) return
      this.scrollHandler = () => {
        this.emitViewStateChange()
      }
      viewport.addEventListener('scroll', this.scrollHandler, { passive: true })
    },
    emitViewStateChange () {
      if (this.viewStateEmitTimer) {
        clearTimeout(this.viewStateEmitTimer)
      }
      this.viewStateEmitTimer = setTimeout(() => {
        this.viewStateEmitTimer = null
        const viewport = this.$refs.viewportRef
        if (!viewport) return
        this.$emit('view-state-change', {
          viewZoom: this.viewZoom,
          scrollLeft: viewport.scrollLeft,
          scrollTop: viewport.scrollTop,
          fitScale: this.fitScale
        })
      }, 80)
    },
    applyContentCentering () {
      const viewport = this.$refs.viewportRef
      const container = this.$refs.containerRef
      if (!viewport || !container) return
      const { w: cw, h: ch } = this.contentSize
      const { w: vw, h: vh } = this.viewportSize
      const needsCenter = cw <= vw + 2 && ch <= vh + 2
      if (needsCenter) {
        container.style.marginLeft = `${Math.max(0, (vw - cw) / 2)}px`
        container.style.marginTop = `${Math.max(0, (vh - ch) / 2)}px`
        viewport.scrollLeft = 0
        viewport.scrollTop = 0
      } else {
        container.style.marginLeft = '0'
        container.style.marginTop = '0'
      }
    },
    currentScale () {
      return this.fitScale * this.viewZoom
    },
    updateStageLayout () {
      if (!this.stage || !this.contentGroup) return
      const { w, h } = this.contentSize
      this.stage.width(w)
      this.stage.height(h)
      const container = this.$refs.containerRef
      if (container) {
        container.style.width = `${w}px`
        container.style.height = `${h}px`
      }
      const s = this.currentScale()
      this.contentGroup.position({ x: 0, y: 0 })
      this.contentGroup.scale({ x: s, y: s })
      if (this.previewLine) {
        this.previewLine.strokeWidth(2.5 / s)
      }
      this.applyContentCentering()
      this.redrawInteractionMarkers()
      this.layer.batchDraw()
    },
    resetScrollToCenter () {
      const viewport = this.$refs.viewportRef
      if (!viewport) return
      const { w, h } = this.contentSize
      viewport.scrollLeft = Math.max(0, (w - this.viewportSize.w) / 2)
      viewport.scrollTop = Math.max(0, (h - this.viewportSize.h) / 2)
    },
    applyViewTransform () {
      this.updateStageLayout()
      this.renderActivePolygon()
    },
    resetView (redrawPeers) {
      this.viewZoom = 1
      this.userAdjustedZoom = false
      this.recalculateFitScale()
      this.updateStageLayout()
      this.resetScrollToCenter()
      this.applyContentCentering()
      this.emitViewStateChange()
      if (redrawPeers !== false) {
        this.renderActivePolygon()
      }
    },
    zoomAt (viewportX, viewportY, factor) {
      const viewport = this.$refs.viewportRef
      if (!viewport) return
      const imagePt = this.viewportPointToImage(viewportX, viewportY)
      const imageX = imagePt[0]
      const imageY = imagePt[1]
      this.viewZoom = this.clamp(this.viewZoom * factor, 0.35, 8)
      this.userAdjustedZoom = Math.abs(this.viewZoom - 1) > 0.02
      this.updateStageLayout()
      this.$nextTick(() => {
        const newScale = this.currentScale()
        const { w: cw, h: ch } = this.contentSize
        const { w: vw, h: vh } = this.viewportSize
        const needsCenter = cw <= vw + 2 && ch <= vh + 2
        if (needsCenter) {
          this.applyContentCentering()
        } else {
          const container = this.$refs.containerRef
          if (container) {
            container.style.marginLeft = '0'
            container.style.marginTop = '0'
          }
          viewport.scrollLeft = Math.max(0, imageX * newScale - viewportX)
          viewport.scrollTop = Math.max(0, imageY * newScale - viewportY)
        }
        this.renderActivePolygon()
        this.redrawInteractionMarkers()
        this.emitViewStateChange()
      })
    },
    zoomIn () {
      const center = { x: this.viewportSize.w / 2, y: this.viewportSize.h / 2 }
      this.zoomAt(center.x, center.y, 1.18)
    },
    zoomOut () {
      const center = { x: this.viewportSize.w / 2, y: this.viewportSize.h / 2 }
      this.zoomAt(center.x, center.y, 1 / 1.18)
    },
    bindWheel () {
      const viewport = this.$refs.viewportRef
      if (!viewport) return
      this.wheelHandler = (e) => {
        e.preventDefault()
        const rect = viewport.getBoundingClientRect()
        const viewportX = e.clientX - rect.left
        const viewportY = e.clientY - rect.top
        const factor = e.deltaY > 0 ? 1 / 1.12 : 1.12
        this.zoomAt(viewportX, viewportY, factor)
      }
      viewport.addEventListener('wheel', this.wheelHandler, { passive: false })
    },
    stageToImage (stageX, stageY) {
      if (!this.contentGroup) return [0, 0]
      const inv = this.contentGroup.getAbsoluteTransform().copy().invert()
      const pt = inv.point({ x: stageX, y: stageY })
      return [
        this.clamp(pt.x, 0, this.imageSize.w),
        this.clamp(pt.y, 0, this.imageSize.h)
      ]
    },
    imageToStage (ix, iy) {
      if (!this.contentGroup) return { x: 0, y: 0 }
      const tr = this.contentGroup.getAbsoluteTransform()
      return tr.point({ x: ix, y: iy })
    },
    isInsideImage (stageX, stageY) {
      const pt = this.stageToImage(stageX, stageY)
      return pt[0] >= 0 && pt[1] >= 0 && pt[0] <= this.imageSize.w && pt[1] <= this.imageSize.h
    },
    clamp (v, min, max) {
      return Math.max(min, Math.min(max, v))
    },
    schedulePeerRedraw () {
      if (!this.contentGroup || !this.imageNode) {
        this.pendingPeerRedraw = true
        return
      }
      this.pendingPeerRedraw = false
      this.redrawPeerPolygons()
    },
  }
}
