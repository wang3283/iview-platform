/**
 * Aggregation of Ingest methods: Format/History/Standalone/Upload/Context.
 * Method names unchanged.
 */
import formatMixin from './ingestFormatMixin.js'
import historyMixin from './ingestHistoryMixin.js'
import standaloneMixin from './ingestStandaloneMixin.js'
import uploadMixin from './ingestUploadMixin.js'
import contextMixin from './ingestContextMixin.js'

const parts = [formatMixin, historyMixin, standaloneMixin, uploadMixin, contextMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`ingestMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
