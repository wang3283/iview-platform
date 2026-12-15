/**
 * Moved without behavior change; method names unchanged, aggregated by taskDetailMethodsMixin.
 */
import { classLabel } from '../../../utils/classLabel.js'
import { dictLabel } from '../../../utils/dictLabel.js'
import { aiTaskStatusLabel } from '../../../utils/taskStatusI18n.js'
import { formatConf, formatMetric } from '../../../utils/format.js'

export default {
  methods: {

    formatConf,
    formatMetric,
    classLabel,
    buildClassOptionList (codes) {
      const map = new Map()
      const locale = this.$i18n && this.$i18n.locale
      const add = (code) => {
        const v = (code || '').trim()
        if (!v || NON_OBJECT_CLASS_CODES.has(v)) return
        if (map.has(v)) return
        const dictRow = (this.dictTarget || []).find((d) => d.code === v)
        let label
        if (dictRow) {
          label = dictLabel(dictRow, locale) || classLabel(v)
        } else {
          label = classLabel(v)
        }
        map.set(v, label)
      }
      ;(codes || []).forEach(add)
      return Array.from(map.entries()).map(([value, label]) => ({ value, label }))
    },
    mediaUrl (url) {
      return this.$mediaUrl(url)
    },
    imageOptionLabel (row) {
      if (!row) return ''
      const name = this.imageDisplayName(row.image_id, row)
      const n = row.object_count != null ? row.object_count : '-'
      const scaleTag = row.scale_calibrated ? '' : this.$t('aiAnalysis.taskDetail.scaleMissingSuffix')
      const g = this.groupNameForImage(row.image_id)
      const groupTag = g ? ` · ${g}` : ''
      return `${name} · ${n}${groupTag}${scaleTag}`
    },
    imageDisplayName (imageId, row) {
      if (row && row.image_name && row.image_name !== row.image_id) {
        return row.image_name
      }
      const r = (this.results || []).find((x) => x.image_id === imageId)
      if (r && r.image_name) return r.image_name
      return imageId || '-'
    },
    qualityLabel (flag) {
      const f = (flag || '').toLowerCase()
      if (f === 'ok') return 'OK'
      if (f === 'no_object') return this.$t('aiAnalysis.taskDetail.qualityNoObject')
      if (f === 'low_conf') return this.$t('aiAnalysis.taskDetail.qualityLowConf')
      if (f === 'missing_scale') return this.$t('aiAnalysis.taskDetail.qualityMissingScale')
      return flag || '-'
    },
    /**
     * Format the object operator: username (full name), or fall back to user_id.
     */
    formatAnnotator (row) {
      if (!row) return '-'
      const username = (row.annotator_username || '').trim()
      const fullName = (row.annotator_full_name || '').trim()
      const fallback = (row.annotator || '').trim()
      if (username) {
        if (fullName && fullName !== username) {
          return `${username} (${fullName})`
        }
        return username
      }
      if (fallback && fallback !== 'unknown') {
        return fallback
      }
      return '-'
    },
    objectStatusLabel (row) {
      if (this.isRejected(row)) return this.$t('aiAnalysis.taskDetail.discardShort')
      if (row.source === 'manual') return this.$t('aiAnalysis.taskDetail.statusManual')
      if (row.review_status === 'accepted') return this.$t('aiAnalysis.taskDetail.keepShort')
      return this.$t('aiAnalysis.taskDetail.statusPending')
    },
    statusBadgeClass (row) {
      if (this.isRejected(row)) return 'sig-badge danger-sig'
      if (row.review_status === 'accepted') return 'sig-badge success-sig'
      return 'sig-badge warning-sig'
    },
  }
}
