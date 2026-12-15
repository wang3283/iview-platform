import { readCssVar } from '../../../utils/theme.js'
import { hexToRgba, resolveClassDisplayColor } from '../../../utils/classColor.js'

export default {
  methods: {
    /**
     * Whether per-class coloring is enabled (when the color map has entries).
     */
    hasClassColors () {
      const map = this.classColorMap || {}
      return Object.keys(map).length > 0
    },
    /**
     * Resolve the final display color for a class.
     */
    colorForClass (code) {
      return resolveClassDisplayColor(code, this.classColorMap, null)
    },
    /**
     * Generate stroke/fill per class; fall back to the theme color when there is no color map.
     */
    colorsForClass (code, selected) {
      const theme = this.editorColors()
      if (!this.hasClassColors() || !code) {
        return {
          stroke: selected ? theme.activeStroke : theme.peerStroke,
          fill: selected ? theme.activeFill : theme.peerFill
        }
      }
      const hex = this.colorForClass(code)
      return {
        stroke: hexToRgba(hex, selected ? 0.98 : 0.88),
        fill: hexToRgba(hex, selected ? 0.28 : 0.18)
      }
    },
    /**
     * Stroke color used by the polygon being drawn / the active polygon.
     */
    activeDrawColors () {
      const theme = this.editorColors()
      if (!this.hasClassColors() || !this.className) {
        return {
          stroke: theme.activeStroke,
          fill: theme.activeFill,
          drawStroke: theme.drawStroke,
          cursorFill: theme.cursorFill
        }
      }
      const hex = this.colorForClass(this.className)
      return {
        stroke: hexToRgba(hex, 0.98),
        fill: hexToRgba(hex, 0.28),
        drawStroke: hexToRgba(hex, 0.95),
        cursorFill: hexToRgba(hex, 0.35)
      }
    },
    /**
     * Sync the active line / preview line / cursor after a theme or class color change.
     */
    applyClassThemeColors () {
      if (!this.stage) return
      const colors = this.activeDrawColors()
      if (this.activePolyLine) {
        this.activePolyLine.stroke(colors.stroke)
        this.activePolyLine.fill(colors.fill)
      }
      if (this.previewLine) {
        this.previewLine.stroke(colors.drawStroke)
      }
      if (this.cursorNode) {
        this.cursorNode.stroke(colors.drawStroke)
        this.cursorNode.fill(colors.cursorFill)
      }
      if (this.layer) this.layer.batchDraw()
    },
    editorColors () {
      if (this.peerOverlayStrong) {
        return {
          peerStroke: 'rgba(14, 165, 164, 0.92)',
          peerFill: 'rgba(14, 165, 164, 0.20)',
          activeStroke: readCssVar('--em-editor-active-stroke'),
          activeFill: readCssVar('--em-editor-active-fill'),
          drawStroke: readCssVar('--em-editor-draw-stroke'),
          cursorFill: readCssVar('--em-editor-cursor-fill')
        }
      }
      return {
        peerStroke: readCssVar('--em-editor-peer-stroke'),
        peerFill: readCssVar('--em-editor-peer-fill'),
        activeStroke: readCssVar('--em-editor-active-stroke'),
        activeFill: readCssVar('--em-editor-active-fill'),
        drawStroke: readCssVar('--em-editor-draw-stroke'),
        cursorFill: readCssVar('--em-editor-cursor-fill')
      }
    },
    onThemeChange () {
      if (!this.stage) return
      this.applyClassThemeColors()
      this.redrawPeerPolygons()
    },
    isObjectRejected () {
      if (!this.objectItem) return false
      return this.objectItem.included === false || this.objectItem.review_status === 'rejected'
    },
    isPeerRejected (o) {
      return o.included === false || o.review_status === 'rejected'
    },
  }
}
