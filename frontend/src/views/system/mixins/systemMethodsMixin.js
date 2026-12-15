/**
 * Behavior unchanged; method names unchanged.
 */
import systemInferenceMixin from './systemInferenceMixin.js'
import systemProjectMixin from './systemProjectMixin.js'
import systemReviewMixin from './systemReviewMixin.js'

const parts = [systemInferenceMixin, systemProjectMixin, systemReviewMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`systemMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: merged
}
