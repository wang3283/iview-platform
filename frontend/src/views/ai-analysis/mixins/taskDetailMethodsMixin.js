/**
 * Aggregates the taskDetailMethodsMixin methods.
 */
import taskDetailFormatMixin from './taskDetailFormatMixin.js'
import taskDetailGroupMixin from './taskDetailGroupMixin.js'
import taskDetailNavMixin from './taskDetailNavMixin.js'
import taskDetailDataMixin from './taskDetailDataMixin.js'
import taskDetailReviewMixin from './taskDetailReviewMixin.js'

const parts = [taskDetailFormatMixin, taskDetailGroupMixin, taskDetailNavMixin, taskDetailDataMixin, taskDetailReviewMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`taskDetailMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: merged
}
