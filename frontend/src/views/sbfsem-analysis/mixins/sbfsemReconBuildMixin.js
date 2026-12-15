import roiMixin from './sbfsemReconRoiMixin.js'
import jobMixin from './sbfsemReconJobMixin.js'
import exportMixin from './sbfsemReconExportMixin.js'

const parts = [roiMixin, jobMixin, exportMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`sbfsemReconBuildMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
