import stackDisplayMixin from './sbfsemComputedStackMixin.js'
import alignMixin from './sbfsemComputedAlignMixin.js'
import segmentMixin from './sbfsemComputedSegmentMixin.js'
import reconMixin from './sbfsemComputedReconMixin.js'

const parts = [stackDisplayMixin, alignMixin, segmentMixin, reconMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.computed).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`sbfsemComputedMixin: duplicate computed ${name}`)
    }
    merged[name] = part.computed[name]
  })
})

export default {
  computed: {
    ...merged
  }
}
