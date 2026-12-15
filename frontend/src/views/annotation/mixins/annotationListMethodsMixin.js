/**
 * Annotation list page methods aggregation: Tasks/Datasets/Training.
 * No behavior changes; method names unchanged.
 */
import tasksMixin from './annotationListTasksMixin.js'
import datasetsMixin from './annotationListDatasetsMixin.js'
import trainingMixin from './annotationListTrainingMixin.js'

const parts = [tasksMixin, datasetsMixin, trainingMixin]
const merged = {}
parts.forEach((part) => {
  Object.keys(part.methods).forEach((name) => {
    if (Object.prototype.hasOwnProperty.call(merged, name)) {
      throw new Error(`annotationListMethodsMixin: duplicate method ${name}`)
    }
    merged[name] = part.methods[name]
  })
})

export default {
  methods: {
    ...merged
  }
}
