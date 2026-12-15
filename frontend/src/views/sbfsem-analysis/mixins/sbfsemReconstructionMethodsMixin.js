import blockMixin from './sbfsemReconBlockMixin.js'
import componentMixin from './sbfsemReconComponentMixin.js'
import viewerMixin from './sbfsemReconViewerMixin.js'
import buildMixin from './sbfsemReconBuildMixin.js'

const parts = [blockMixin, componentMixin, viewerMixin, buildMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`sbfsemReconstructionMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
