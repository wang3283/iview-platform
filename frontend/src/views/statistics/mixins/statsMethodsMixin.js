/**
 * Statistics methods aggregation: Format/Source/Task/Results.
 * No behavior changes; method names unchanged.
 */
import formatMixin from './statsFormatMixin.js'
import sourceMixin from './statsSourceMixin.js'
import taskMixin from './statsTaskMixin.js'
import resultsMixin from './statsResultsMixin.js'

const parts = [formatMixin, sourceMixin, taskMixin, resultsMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`statsMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: merged
}
