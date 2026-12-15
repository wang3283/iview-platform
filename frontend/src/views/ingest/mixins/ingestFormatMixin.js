/**
 * Split out of Ingest.vue: formatting / tag display (microscope, legacy tags, etc.).
 * Moved without behavior change; method names unchanged, aggregated by ingestMethodsMixin.
 * formatOrganText: organ is stored as Chinese name/code, displayed by dictionary per language.
 */
import {
  formatMicroscopeFromRecord,
  formatMicroscopeDictOption,
  formatMicroscopeCodesList
} from '../../../utils/microscopeLabel.js'

export default {
  methods: {
    microscopeDictLabel (opt) {
      return formatMicroscopeDictOption(opt, this.$i18n.locale)
    },
    /**
     * Organ display name (dictionary code / Chinese name -> name in the current language; returned as is if unmatched)
     * @param {string} organ Organ value stored in the library
     * @returns {string}
     */
    formatOrganText (organ) {
      const key = String(organ || '').trim()
      if (!key) return '—'
      const en = String((this.$i18n && this.$i18n.locale) || '').toLowerCase().startsWith('en')
      const opt = (this.dictOrgan || []).find(
        (o) => o && (o.code === key || o.name_zh === key || o.name_en === key)
      )
      if (!opt) return key
      return en
        ? String(opt.name_en || opt.name_zh || key).trim()
        : String(opt.name_zh || opt.name_en || key).trim()
    },
    formatRowMicroscope (row) {
      if (!row || !row.microscope_code) return '—'
      return formatMicroscopeFromRecord(row, this.$i18n.locale)
    },
    formatHistoryMicroscopeCodes (codesStr) {
      return formatMicroscopeCodesList(codesStr, this.$i18n.locale, this.dictMicroscope)
    },
    formatHistoryTime (value) {
      if (!value) return '—'
      const text = String(value).replace('T', ' ')
      return text.length > 19 ? text.slice(0, 19) : text
    },
    historySourceLabel (mode) {
      const key = `ingest.history.source_${mode || 'files'}`
      const t = this.$t(key)
      return t === key ? mode : t
    },
    historyLabelText (row) {
      if (!row) return '—'
      if (row.label_status === 'full') {
        return this.$t('ingest.history.labelFull', { count: row.labeled_image_count || row.image_count })
      }
      if (row.label_status === 'partial') {
        return this.$t('ingest.history.labelPartial', {
          labeled: row.labeled_image_count || 0,
          total: row.image_count || 0
        })
      }
      return this.$t('ingest.history.labelNone')
    },
    historyLabelClass (status) {
      if (status === 'full') return 'label-full'
      if (status === 'partial') return 'label-partial'
      return 'label-none'
    },
    formatHistoryBatchTag (batchId) {
      const row = (this.historyItems || []).find((b) => b.batch_id === batchId)
      if (!row) return batchId
      return `${this.formatHistoryTime(row.created_at)} · ${row.image_count}${this.$t('ingest.history.imageCountUnit')}`
    },
    formatBatchOptionLabel (row) {
      if (!row) return ''
      const time = this.formatHistoryTime(row.created_at)
      const micro = this.formatHistoryMicroscopeCodes(row.microscope_codes)
      const ext = row.file_extensions || '—'
      return `${time} · ${row.image_count}${this.$t('ingest.history.imageCountUnit')} · ${micro} · ${ext}`
    },
  }
}
