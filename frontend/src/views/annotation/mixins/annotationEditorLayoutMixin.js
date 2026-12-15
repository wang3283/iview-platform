/**
 * Split out of AnnotationEditor.vue: layout / focus mode / panel resizing.
 * Moved without behavior change; method names unchanged, aggregated by annotationEditorMethodsMixin.
 */
import {
  TOOL_PANEL_W_MIN,
  TOOL_PANEL_W_MAX,
  TOOL_PANEL_W_DEFAULT,
  CANVAS_W_MIN,
  CANVAS_H_MIN,
  CANVAS_H_MAX,
  LAYOUT_PREF_KEY
} from './annotationEditorConstants.js'

export default {
  methods: {
    /**
     * Toggle fullscreen floating editing
     */
    toggleFocusMode () {
      if (this.focusMode) {
        this.exitFocusMode()
      } else {
        this.enterFocusMode()
      }
    },
    /**
     * Enter fullscreen editing: canvas fills the viewport, tools move to a left rail plus floating panel
     */
    enterFocusMode () {
      if (this.focusMode) return
      this.focusSavedCanvasWidth = this.canvasWidth
      this.focusSavedCanvasHeight = this.canvasHeight
      this.canvasWidth = null
      this.canvasHeight = null
      this.focusFloatOpen = false
      this.focusMode = true
      document.body.classList.add('emview-annotation-focus')
      document.body.style.overflow = 'hidden'
      this.$nextTick(() => {
        window.dispatchEvent(new Event('resize'))
      })
    },
    /**
     * Exit fullscreen editing
     * @param {boolean} [silent] Exit silently on unmount, without the canvas resize animation
     */
    exitFocusMode (silent) {
      if (!this.focusMode && !document.body.classList.contains('emview-annotation-focus')) {
        document.body.style.overflow = ''
        return
      }
      this.focusMode = false
      document.body.classList.remove('emview-annotation-focus')
      document.body.style.overflow = ''
      if (!silent) {
        this.canvasWidth = this.focusSavedCanvasWidth
        this.canvasHeight = this.focusSavedCanvasHeight
        this.$nextTick(() => {
          window.dispatchEvent(new Event('resize'))
        })
      }
    },
    /**
     * Switch edit mode from the fullscreen rail
     * @param {string} mode pick|create|edit
     */
    setFocusEditMode (mode) {
      if (this.samModeActive) return
      if (mode === 'edit' && !this.editObject) return
      this.editMode = mode
      this.onEditModeChange(mode)
    },
    /**
     * Open the floating panel and switch to the given sidebar tab
     * @param {string} tab objects|ai
     */
    openFocusSideTab (tab) {
      this.sideTab = tab
      this.focusFloatOpen = true
    },
    loadLayoutPrefs () {
      try {
        const raw = localStorage.getItem(LAYOUT_PREF_KEY)
        if (!raw) return
        const prefs = JSON.parse(raw)
        const sw = Number(prefs.toolPanelWidth ?? prefs.sidebarWidth)
        const cw = Number(prefs.canvasWidth)
        const ch = Number(prefs.canvasHeight)
        if (sw >= TOOL_PANEL_W_MIN && sw <= TOOL_PANEL_W_MAX) {
          this.toolPanelWidth = sw
        }
        if (cw >= CANVAS_W_MIN) this.canvasWidth = cw
        if (ch >= CANVAS_H_MIN && ch <= CANVAS_H_MAX) this.canvasHeight = ch
      } catch (e) {
        /* ignore */
      }
    },
    saveLayoutPrefs () {
      try {
        localStorage.setItem(LAYOUT_PREF_KEY, JSON.stringify({
          toolPanelWidth: this.toolPanelWidth,
          canvasWidth: this.canvasWidth,
          canvasHeight: this.canvasHeight
        }))
      } catch (e) {
        /* ignore */
      }
    },
    clamp (n, min, max) {
      return Math.min(max, Math.max(min, n))
    },
    clearLayoutDragState () {
      this.layoutDrag = null
      document.body.style.cursor = ''
      document.body.style.userSelect = ''
    },
    startToolPanelResize (ev) {
      this.layoutDrag = {
        type: 'toolPanel',
        startX: ev.clientX,
        startW: this.toolPanelWidth
      }
      document.body.style.cursor = 'col-resize'
      document.body.style.userSelect = 'none'
    },
    resetToolPanelWidth () {
      this.toolPanelWidth = TOOL_PANEL_W_DEFAULT
      this.saveLayoutPrefs()
    },
    startCanvasResize (dir, ev) {
      const wrap = this.resolveShellRef('canvasResizeWrap')
      const rect = wrap ? wrap.getBoundingClientRect() : { width: 600, height: 480 }
      this.layoutDrag = {
        type: 'canvas',
        dir,
        startX: ev.clientX,
        startY: ev.clientY,
        startW: this.canvasWidth || rect.width,
        startH: this.canvasHeight || rect.height
      }
      const cursorMap = {
        n: 'ns-resize', s: 'ns-resize', e: 'ew-resize', w: 'ew-resize',
        ne: 'nesw-resize', sw: 'nesw-resize', nw: 'nwse-resize', se: 'nwse-resize'
      }
      document.body.style.cursor = cursorMap[dir] || 'nwse-resize'
      document.body.style.userSelect = 'none'
    },
    onLayoutDragMove (ev) {
      if (!this.layoutDrag) return
      const drag = this.layoutDrag
      if (drag.type === 'toolPanel') {
        const delta = drag.startX - ev.clientX
        this.toolPanelWidth = this.clamp(
          drag.startW + delta,
          TOOL_PANEL_W_MIN,
          TOOL_PANEL_W_MAX
        )
        return
      }
      if (drag.type === 'canvas') {
        const dir = drag.dir || ''
        let w = drag.startW
        let h = drag.startH
        const dx = ev.clientX - drag.startX
        const dy = ev.clientY - drag.startY
        if (dir.includes('e')) w = drag.startW + dx
        if (dir.includes('w')) w = drag.startW - dx
        if (dir.includes('s')) h = drag.startH + dy
        if (dir.includes('n')) h = drag.startH - dy
        const wrapEl = this.resolveShellRef('canvasResizeWrap')
        const panel = wrapEl && wrapEl.parentElement
        const maxW = panel ? panel.clientWidth : 1600
        const maxH = Math.min(CANVAS_H_MAX, window.innerHeight - 120)
        this.canvasWidth = this.clamp(w, CANVAS_W_MIN, maxW)
        this.canvasHeight = this.clamp(h, CANVAS_H_MIN, maxH)
      }
    },
    onLayoutDragEnd () {
      if (!this.layoutDrag) return
      this.saveLayoutPrefs()
      this.clearLayoutDragState()
      window.dispatchEvent(new Event('resize'))
    },
    resetPreviewLayout () {
      this.canvasWidth = null
      this.canvasHeight = null
      this.toolPanelWidth = TOOL_PANEL_W_DEFAULT
      this.saveLayoutPrefs()
      window.dispatchEvent(new Event('resize'))
    },
  }
}
