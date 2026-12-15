import segmentPainterCoreMixin from './segmentPainterCoreMixin.js'
import segmentPainterDrawMixin from './segmentPainterDrawMixin.js'
import segmentPainterRegionMixin from './segmentPainterRegionMixin.js'
import segmentPainterIOMixin from './segmentPainterIOMixin.js'
import segmentPainterInputMixin from './segmentPainterInputMixin.js'

const parts = [segmentPainterCoreMixin, segmentPainterDrawMixin, segmentPainterRegionMixin, segmentPainterIOMixin, segmentPainterInputMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`segmentPainterMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: merged
}
