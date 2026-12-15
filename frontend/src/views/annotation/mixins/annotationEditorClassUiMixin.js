/**
 * Split out of AnnotationEditor.vue: class labels / colors / confidence and source display.
 * Moved without behavior change; method names are unchanged, aggregated by annotationEditorMethodsMixin.
 */
import { classLabel } from '../../../utils/classLabel.js'
import { resolveClassDisplayColor, normalizeHexColor } from '../../../utils/classColor.js'
import { formatUserWithName } from '../../../utils/userDisplay.js'

export default {
  methods: {
    classLabelText (code) {
      return classLabel(code) || code || '-'
    },
    /**
     * Resolve the class display color (task override > dictionary > fallback).
     */
    classColorOf (code) {
      return resolveClassDisplayColor(code, this.classColorMap, this.dictTarget)
    },
    /**
     * Fill classes not yet overridden with the global dictionary colors.
     */
    enrichClassColorMapFromDict () {
      const map = { ...(this.classColorMap || {}) }
      let changed = false
      ;(this.dictTarget || []).forEach((row) => {
        if (!row || !row.code || map[row.code] || !row.color) return
        map[row.code] = normalizeHexColor(row.color)
        changed = true
      })
      if (changed) this.classColorMap = map
    },
    /**
     * Change the current class color within the task and sync the canvas.
     */
    onClassColorChange (color) {
      const code = this.effectiveClass
      if (!code || !color || !this.taskId) return
      const hex = normalizeHexColor(color)
      this.classColorSaving = true
      this.classColorMap = { ...this.classColorMap, [code]: hex }
      this.$api.annotation.updateTaskClassColor(this.taskId, {
        class_name: code,
        color: hex
      }).then((r) => {
        const d = (r && r.data) || {}
        if (d.resolved && typeof d.resolved === 'object') {
          this.classColorMap = { ...d.resolved }
        } else if (d.color) {
          this.classColorMap = { ...this.classColorMap, [code]: normalizeHexColor(d.color) }
        }
      }).catch(() => {
        this.$message.error(this.$t('annotation.editorUi.classColorSaveFail'))
      }).finally(() => {
        this.classColorSaving = false
      })
    },
    formatConf (v) {
      if (v == null || v === '') return '-'
      const n = Number(v)
      if (!Number.isFinite(n)) return '-'
      return n.toFixed(2)
    },
    matchObjectSource (row, filter) {
      if (!filter) return true
      const src = row.source || ''
      if (filter === 'ai') return src === 'ai' || src === 'ai_prelabel'
      if (filter === 'manual') return src === 'manual'
      if (filter === 'corrected') return src === 'corrected'
      return true
    },
    sourceLabel (source) {
      if (source === 'ai_prelabel' || source === 'ai') return this.$t('annotation.editorUi.sourceAiShort')
      if (source === 'manual') return this.$t('annotation.editorUi.sourceManualShort')
      if (source === 'corrected') return this.$t('annotation.editorUi.sourceCorrectedShort')
      return source || '-'
    },
    /**
     * Format the annotator display name: prefer login name (full name), otherwise fall back to user_id.
     */
    formatAnnotator (row) {
      if (!row) return '-'
      return formatUserWithName(
        row.annotator_username,
        row.annotator_full_name,
        row.annotator,
        this.$i18n && this.$i18n.locale
      )
    },
  }
}
