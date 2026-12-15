import { formatMetric, formatPValue } from '../../../utils/format.js'
import { aiTaskLabel, classLabel } from '../../../utils/classLabel.js'
import { dictLabel } from '../../../utils/dictLabel.js'
import { statsTaskStatusLabel } from '../../../utils/taskStatusI18n.js'
import { translateStatWarning } from '../../../utils/statWarnings.js'

export default {
  methods: {

    /** Show statistics warnings (from the backend) in the current language */
    warnText (text) {
      return translateStatWarning((...a) => this.$t(...a), this.$i18n && this.$i18n.locale, text)
    },
    formatNum: formatMetric,
    formatP: formatPValue,
    formatDatetime (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    classLabel,
    aiTaskLabel,
    dictItemLabel (item) {
      return dictLabel(item, this.$i18n && this.$i18n.locale) || (item && item.code) || ''
    },
    sourceTaskOptionLabel (t) {
      if (!t) return ''
      const prefix = t._sourceType === 'annotation'
        ? this.$t('compare.stats.tagAnnotation')
        : this.$t('compare.stats.tagAi')
      const name = t.task_name || t.task_id
      const imgs = t.image_count != null ? ` · ${t.image_count} images` : ''
      return `${prefix} ${name} (${t.task_id})${imgs}`
    },
    taskStatusLabel (status) {
      return statsTaskStatusLabel(this.$t.bind(this), status)
    },
    methodLabel (m) {
      const key = `compare.stats.testMethods.${m}`
      const label = this.$t(key)
      return label === key ? m : label
    },
    /**
     * Display name of the statistics unit
     * @param {string} unit replicate / image / object
     */
    unitLabel (unit) {
      if (!unit) return '-'
      const key = `compare.units.${unit}`
      const label = this.$t(key)
      return label === key ? unit : label
    },
    pAsterisk (p) {
      if (p == null || p === '') return '-'
      const val = Number(p)
      if (val < 0.001) return '***'
      if (val < 0.01) return '**'
      if (val < 0.05) return '*'
      return 'ns'
    },
    pClass (p) {
      if (p == null) return 'p-ns'
      const val = Number(p)
      if (val < 0.001) return 'p-sig3'
      if (val < 0.01) return 'p-sig2'
      if (val < 0.05) return 'p-sig1'
      return 'p-ns'
    },
    pcaVarianceText (idx) {
      const ev = (this.pcaResult && this.pcaResult.explained_variance) || []
      if (ev[idx] == null) return '-'
      return `${(ev[idx] * 100).toFixed(1)}%`
    },
  }
}
