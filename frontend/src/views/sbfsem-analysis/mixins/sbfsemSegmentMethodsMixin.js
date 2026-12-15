import coreMixin from './sbfsemSegmentCoreMixin.js'
import labelsMixin from './sbfsemSegmentLabelsMixin.js'
import maskHistoryMixin from './sbfsemSegmentMaskHistoryMixin.js'
import maskEditMixin from './sbfsemSegmentMaskEditMixin.js'
import sam2Mixin from './sbfsemSegmentSam2Mixin.js'
import sam3Mixin from './sbfsemSegmentSam3Mixin.js'

const parts = [coreMixin, labelsMixin, maskHistoryMixin, maskEditMixin, sam2Mixin, sam3Mixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`sbfsemSegmentMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
