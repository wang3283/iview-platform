/**
 * Aggregates AnnotationEditor methods: Layout/ClassUi/TaskNav/History/Objects/Sam.
 * No behavior change; method names unchanged.
 */
import layoutMixin from './annotationEditorLayoutMixin.js'
import classUiMixin from './annotationEditorClassUiMixin.js'
import taskNavMixin from './annotationEditorTaskNavMixin.js'
import historyMixin from './annotationEditorHistoryMixin.js'
import objectsMixin from './annotationEditorObjectsMixin.js'
import samMixin from './annotationEditorSamMixin.js'

const parts = [layoutMixin, classUiMixin, taskNavMixin, historyMixin, objectsMixin, samMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`annotationEditorMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
