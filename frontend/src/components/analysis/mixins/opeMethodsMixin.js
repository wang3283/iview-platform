/**
 * Behavior unchanged; method names unchanged. classLabel is attached by the shell component methods.
 */
import opeThemeMixin from './opeThemeMixin.js'
import opeSampleMixin from './opeSampleMixin.js'
import opeStageMixin from './opeStageMixin.js'
import opeDrawMixin from './opeDrawMixin.js'
import opeSamBrushMixin from './opeSamBrushMixin.js'
import opeSamShapeMixin from './opeSamShapeMixin.js'
import opeSaveMixin from './opeSaveMixin.js'

const parts = [opeThemeMixin, opeSampleMixin, opeStageMixin, opeDrawMixin, opeSamBrushMixin, opeSamShapeMixin, opeSaveMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`opeMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
