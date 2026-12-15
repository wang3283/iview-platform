import stackMixin from './sbfsemCoreStackMixin.js'
import alignMixin from './sbfsemCoreAlignMixin.js'
import viewerMixin from './sbfsemCoreViewerMixin.js'
import sliceMixin from './sbfsemCoreSliceMixin.js'
import routeMixin from './sbfsemCoreRouteMixin.js'

const parts = [stackMixin, alignMixin, viewerMixin, sliceMixin, routeMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`sbfsemCoreMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
