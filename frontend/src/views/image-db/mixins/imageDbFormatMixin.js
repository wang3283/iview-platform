/**
 * Display of status / microscope / thumbnail / tags / scale bar, split out of ImageDb.vue.
 * Method names unchanged; aggregated by imageDbMethodsMixin.
 */
import { workflowStatusLabel } from '../../../utils/imageI18n.js'
import { formatMicroscopeFromRecord, formatMicroscopeDictOption, isStackMicroscope } from '../../../utils/microscopeLabel.js'
import { dictLabel } from '../../../utils/dictLabel.js'

export default {
  methods: {
    statusLabel (status) {
      return workflowStatusLabel(this.$t.bind(this), status)
    },
    microscopeLabel (row) {
      if (!row || !row.microscope_code) return this.$t('imageDb.unspecified')
      return formatMicroscopeFromRecord(row, this.$i18n.locale)
    },
    microscopeDictLabel (opt) {
      return formatMicroscopeDictOption(opt, this.$i18n.locale)
    },
    /** Dictionary dropdowns such as sample type / target class: English shows name_en only */
    dictOptionLabel (opt) {
      return dictLabel(opt, this.$i18n && this.$i18n.locale) || (opt && opt.code) || ''
    },
    /** Sample-type chip on image library cards: Plant / Bacteria, not the PLANT code */
    sampleTypeChipLabel (item) {
      if (!item || !item.sample_type_code) return ''
      const opt = (this.dictSampleType || []).find((o) => o.code === item.sample_type_code)
      if (opt) return dictLabel(opt, this.$i18n && this.$i18n.locale) || opt.code
      const code = String(item.sample_type_code)
      const map = {
        PLANT: 'Plant',
        ANIMAL: 'Animal',
        CELL: 'Cell',
        MICROBE_BACTERIA: 'Bacteria',
        MICROBE: 'Microbe',
        MATERIAL: 'Material'
      }
      const en = String(this.$i18n && this.$i18n.locale || '').toLowerCase().startsWith('en')
      if (en && map[code]) return map[code]
      return code
    },
    isSbfsemRepresentative (row) {
      if (!row) return false
      return isStackMicroscope(row.microscope_code) && row.is_stack_representative
    },
    sbfsemBadgeTitle (row) {
      const total = row.slice_total
      if (total) {
        return this.$t('sbfsem.stackSliceCount', { count: total })
      }
      return this.$t('imageDb.badge.sbfsemHint')
    },
    cardThumbUrl (row) {
      if (!row) return ''
      // Prefer the static thumbnail generated at ingest, to avoid loading a 201MB raw TIFF in the list
      if (row.thumbnail_url) {
        return this.$mediaUrl(row.thumbnail_url)
      }
      if (isStackMicroscope(row.microscope_code) && row.project_id) {
        const idx = row.slice_index != null ? row.slice_index : 0
        return this.$api.sbfsem.forStack(row.project_id).stack.buildPreviewUrl(idx, {
          maxWidth: 512,
          low: 0.5,
          high: 99.5,
          gamma: 0.95,
          sharpen: 0.1,
          mode: 'local',
          aligned: false
        })
      }
      return ''
    },

    // ===== Selection / batch =====
    splitTags (raw) {
      if (!raw) return []
      return String(raw).split(',').map((t) => t.trim()).filter(Boolean)
    },
    limitedTags (raw) {
      return this.splitTags(raw).slice(0, 2)
    },
    scaleBadgeText (item) {
      if (!item) return ''
      if (item.scale_bar_real_length != null && item.scale_bar_unit) {
        const len = Number(item.scale_bar_real_length)
        const unit = item.scale_bar_unit || 'μm'
        const text = Number.isFinite(len)
          ? (Number.isInteger(len) ? String(len) : String(len))
          : String(item.scale_bar_real_length)
        return `${text}${unit}`
      }
      if (item.is_scale_calibrated && item.pixel_size_um) {
        const px = Number(item.pixel_size_um)
        if (Number.isFinite(px)) {
          return `1px=${px.toFixed(3)}μm`
        }
      }
      if (item.is_scale_calibrated) {
        return this.$t('imageDb.badge.calibratedShort')
      }
      return this.$t('imageDb.badge.noScale')
    },
    scaleBadgeTitle (item) {
      if (!item) return ''
      if (item.is_scale_calibrated && item.pixel_size_um) {
        const parts = [this.$t('imageDb.badge.calibratedHint')]
        if (item.scale_bar_real_length != null && item.scale_bar_unit) {
          parts.push(`${item.scale_bar_real_length} ${item.scale_bar_unit}`)
        }
        parts.push(`1 px = ${Number(item.pixel_size_um).toFixed(4)} μm`)
        if (item.calibration_method) {
          parts.push(item.calibration_method)
        }
        return parts.join(' · ')
      }
      return this.$t('imageDb.badge.noScaleHint')
    },
    tagMoreCount (raw) {
      const total = this.splitTags(raw).length
      return total > 2 ? total - 2 : 0
    },
    parseList (s) {
      return String(s || '').split(',').map((x) => x.trim()).filter(Boolean)
    },
    isMetadataLabelSource (src) {
      return String(src || '').startsWith('metadata:')
    },
    labelSourceLabel (value) {
      const map = {
        segmentation: 'annotation.dataset.labelSourceSegmentation',
        classification_task: 'annotation.dataset.labelSourceClassificationTask',
        'metadata:microscope_code': 'annotation.dataset.labelSourceMetadataMicroscope',
        'metadata:sample_type_code': 'annotation.dataset.labelSourceMetadataSampleType',
        'metadata:sample_group': 'annotation.dataset.labelSourceMetadataSampleGroup',
        'metadata:tissue': 'annotation.dataset.labelSourceMetadataTissue',
        'metadata:organ': 'annotation.dataset.labelSourceMetadataOrgan'
      }
      const key = map[value]
      return key ? this.$t(key) : (value || '—')
    },
  }
}
