import formatMixin from './imageDbFormatMixin.js'
import filterMixin from './imageDbFilterMixin.js'
import selectionMixin from './imageDbSelectionMixin.js'
import annotateMixin from './imageDbAnnotateMixin.js'
import groupMixin from './imageDbGroupMixin.js'
import batchMixin from './imageDbBatchMixin.js'

const parts = [formatMixin, filterMixin, selectionMixin, annotateMixin, groupMixin, batchMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`imageDbMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
