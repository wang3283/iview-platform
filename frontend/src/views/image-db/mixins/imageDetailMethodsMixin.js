/**
 * Behavior unchanged; method names unchanged.
 */
import refsMixin from './imageDetailRefsMixin.js'
import metaMixin from './imageDetailMetaMixin.js'
import relatedMixin from './imageDetailRelatedMixin.js'
import navMixin from './imageDetailNavMixin.js'

const parts = [refsMixin, metaMixin, relatedMixin, navMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`imageDetailMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
