/**
 * Split out of ImageDetail.vue: metadata / status / dictionary / editing.
 * Moved without behavior change; method names unchanged, aggregated by imageDetailMethodsMixin.
 */
import { formatPixelSize } from '../../../utils/format.js'
import {
  formatMicroscopeFromRecord,
  formatMicroscopeDictOption
} from '../../../utils/microscopeLabel.js'
import { workflowStatusLabel } from '../../../utils/imageI18n.js'
import {
  buildSampleTags,
  parseSampleTags
} from '../../../utils/sampleTags.js'
import { dictLabel, isEnglishLocale } from '../../../utils/dictLabel.js'

export default {
  methods: {
formatUploadTime (val) {
      if (!val) return '-'
      return String(val).replace('T', ' ').substring(0, 19)
    },
classificationValueLabel (row) {
      if (!row || row.missing) return '-'
      const locale = this.$i18n && this.$i18n.locale
      const en = isEnglishLocale(locale)
      const key = row.key
      const code = row.value
      if (key === 'microscope_code' && code) {
        const opt = (this.dictMicroscope || []).find((o) => o.code === code)
        if (opt) return formatMicroscopeDictOption(opt, locale)
        if (en && this.detail && this.detail.microscope_name_en) {
          return this.detail.microscope_name_en
        }
      }
      if ((key === 'sample_type_code' || key === 'sample_group') && code) {
        const opt = (this.sampleTypeOptions || []).find((o) => o.code === code)
        if (opt) return dictLabel(opt, locale) || code
      }
      if (en && row.display_name_en) return row.display_name_en
      // English: prefer code (already TEM/PLANT), avoiding the Chinese display_name from the back end
      if (en && code && /[A-Za-z]/.test(String(code))) return String(code)
      return row.display_name || code || '-'
    },
structureClassLabel (c) {
      if (!c) return '-'
      const en = isEnglishLocale(this.$i18n && this.$i18n.locale)
      if (en) return c.label_en || c.label_zh || c.code || '-'
      return c.label_zh || c.label_en || c.code || '-'
    },
structureDescriptionVisible (c) {
      if (!c || !c.description) return false
      const en = isEnglishLocale(this.$i18n && this.$i18n.locale)
      if (!en) return true
      // English UI: hide the description if it is still Chinese, avoiding Chinese leftovers
      return !/[\u4e00-\u9fff]/.test(String(c.description))
    },
onThemeChange () {
      this.themeRevision += 1
    },
statusLabel (status) {
      return workflowStatusLabel(this.$t.bind(this), status)
    },
fetchDetail () {
      this.loading = true
      this.$api.image.detail(this.imageId)
        .then((resp) => {
          this.detail = (resp && resp.data) || null
          this.annotation = null
          this.annotationLoaded = false
          if (this.detail && this.detail.has_annotation) {
            this.fetchAnnotations()
          }
          this.maybeOpenGroupingEdit()
        })
        .catch(() => {})
        .finally(() => { this.loading = false })
    },
maybeOpenGroupingEdit () {
      if (this.editGroupingOpened) return
      if (this.$route.query.edit !== 'grouping') return
      this.editGroupingOpened = true
      this.openEditMeta('grouping')
    },
focusEditGrouping () {
      const el = this.resolveDetailRef('editGroupingSection')
      if (!el) return
      const node = el.$el || el
      if (node && node.scrollIntoView) {
        node.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }
      const input = node && node.querySelector && node.querySelector('input')
      if (input && input.focus) {
        input.focus()
      }
    },
onMetaTabChange (name) {
      if (name === 'annotations') {
        this.annotationOverlayKey += 1
        this.ensureAnnotationsLoaded()
      }
      if (name === 'classification') {
        this.ensureClassificationLoaded()
      }
    },
onChangeStatus () {
      if (!this.newStatus) return
      this.$api.image.updateStatus(this.imageId, this.newStatus)
        .then(() => {
          this.$message.success(this.$t('imageDb.message.statusUpdated'))
          this.fetchDetail()
        })
    },
    formatPixelSize,
formatMicroscopeDisplay (d) {
      return formatMicroscopeFromRecord(d, this.$i18n.locale)
    },
microscopeDictLabel (opt) {
      return formatMicroscopeDictOption(opt, this.$i18n.locale)
    },
formatSampleTypeDisplay (d) {
      if (!d || !d.sample_type_code) return '-'
      const locale = this.$i18n && this.$i18n.locale
      const en = String(locale || '').toLowerCase().startsWith('en')
      const opt = (this.sampleTypeOptions || []).find((o) => o.code === d.sample_type_code)
      if (opt) {
        if (en) return String(opt.name_en || opt.name_zh || opt.code || '').trim()
        return String(opt.name_zh || opt.name_en || opt.code || '').trim()
      }
      if (en) {
        return String(d.sample_type_name_en || d.sample_type_code || '').trim()
      }
      return String(d.sample_type_name || d.sample_type_code || '').trim()
    },
formatOrganDisplay (d) {
      if (!d || !d.organ) return '-'
      const locale = this.$i18n && this.$i18n.locale
      const en = String(locale || '').toLowerCase().startsWith('en')
      const key = String(d.organ || '').trim()
      const opt = (this.organOptions || []).find(
        (o) => o && (o.code === key || o.name_zh === key)
      )
      if (opt) {
        if (en) return String(opt.name_en || opt.name_zh || key).trim()
        return String(opt.name_zh || opt.name_en || key).trim()
      }
      return key
    },
    // The stored cell_level is a Chinese code; the detail view shows it via i18n keys
    formatCellLevelDisplay (d) {
      const raw = d && d.cell_level != null ? String(d.cell_level).trim() : ''
      if (!raw) return '-'
      const preset = (this.cellLevelPresets || []).find(
        (p) => p && (p.code === raw || p === raw)
      )
      const labelKey = preset && preset.labelKey
        ? preset.labelKey
        : (raw === 'cell'
          ? 'ingest.field.cellLevelOptions.cell'
          : (raw === 'organelle' ? 'ingest.field.cellLevelOptions.organelle' : ''))
      if (labelKey && this.$te && this.$te(labelKey)) return this.$t(labelKey)
      return raw
    },
formatScaleBrief () {
      const s = this.detail && this.detail.scale
      if (!s) return '-'
      if (s.scale_bar_real_length != null && Number(s.scale_bar_real_length) > 0) {
        const unit = s.scale_bar_unit || 'μm'
        return this.$t('imageDb.detailPage.scaleValueWithUnit', {
          length: s.scale_bar_real_length,
          unit
        })
      }
      if (s.is_calibrated && s.pixel_size_um) {
        return this.$t('imageDb.detailPage.onePxEquals', {
          um: formatPixelSize(s.pixel_size_um)
        })
      }
      return '-'
    },
formatScaleDetailNote (scale) {
      if (!scale) return ''
      const method = scale.calibration_method
        ? this.scaleMethodLabel(scale.calibration_method)
        : this.$t('imageDb.detailPage.calibrated')
      let reading = ''
      if (scale.scale_bar_real_length != null) {
        reading = this.$t('imageDb.detailPage.scaleReadingSuffix', {
          length: scale.scale_bar_real_length,
          unit: scale.scale_bar_unit || 'μm'
        })
      }
      return this.$t('imageDb.detailPage.scaleMethodWrap', { method, reading })
    },
scaleMethodLabel (method) {
      const key = `scaleBarPicker.method.${method}`
      const text = this.$t(key)
      return text !== key ? text : (method || '')
    },
loadDictOptions () {
      this.$api.system.listMicroscope()
        .then((r) => { this.dictMicroscope = r.data || [] })
        .catch(() => {})
      this.$api.system.listSampleType()
        .then((r) => { this.sampleTypeOptions = r.data || [] })
        .catch(() => {})
      this.$api.system.listOrgan()
        .then((r) => { this.organOptions = r.data || [] })
        .catch(() => { this.organOptions = [] })
      this.$api.system.listResearchGroups({ page_size: 200 })
        .then((r) => {
          this.researchGroups = (r && r.data && r.data.items) || []
        })
        .catch(() => {
          this.researchGroups = []
        })
    },
openEditMeta (focusField) {
      const d = this.detail || {}
      if (!this.projectOptions.length) {
        this.loadProjectOptions(d.research_group_id)
      }
      if (!this.sampleTypeOptions.length) {
        this.loadDictOptions()
      }
      this.editFocusField = focusField || null
      const parsed = parseSampleTags(d.tags || '')
      this.editForm = {
        image_name: d.image_name || '',
        sample_type_code: d.sample_type_code || '',
        species: d.species || '',
        organ: d.organ || '',
        tissue: d.tissue || '',
        cell_level: d.cell_level || '',
        microscope_code: d.microscope_code || '',
        treatment: d.treatment || '',
        replicate_id: d.replicate_id || '',
        sample_time_point: parsed.time_point || '',
        sample_batch_tag: parsed.batch_tag || '',
        custom_group_rows: parsed.custom_groups.length
          ? parsed.custom_groups.map((g) => ({ ...g }))
          : [],
        operator: d.operator || '',
        research_group_id: d.research_group_id || '',
        project_id: d.project_id || ''
      }
      this.editDialog = true
      if (this.editFocusField === 'grouping') {
        this.$nextTick(() => this.focusEditGrouping())
      }
    },
addEditCustomGroupRow () {
      if (!this.editForm) return
      if (!this.editForm.custom_group_rows) {
        this.editForm.custom_group_rows = []
      }
      this.editForm.custom_group_rows.push({ label: '', value: '' })
    },
removeEditCustomGroupRow (index) {
      if (!this.editForm || !this.editForm.custom_group_rows) return
      this.editForm.custom_group_rows.splice(index, 1)
    },
onEditResearchGroupChange () {
      const gid = this.editForm && this.editForm.research_group_id
      this.loadProjectOptions(gid)
      if (
        this.editForm
        && this.editForm.project_id
        && !this.projectOptions.some((p) => p.project_id === this.editForm.project_id)
      ) {
        this.editForm.project_id = ''
      }
    },
submitEditMeta () {
      if (!this.editForm) return
      this.editSaving = true
      const tagsStr = buildSampleTags({
        time_point: this.editForm.sample_time_point,
        batch_tag: this.editForm.sample_batch_tag,
        custom_groups: this.editForm.custom_group_rows
      })
      const groupingOnly = this.editFocusField === 'grouping'
      const payload = groupingOnly
        ? { tags: tagsStr || '' }
        : {
          image_name: this.editForm.image_name,
          sample_type_code: this.editForm.sample_type_code,
          species: this.editForm.species,
          organ: this.editForm.organ,
          tissue: this.editForm.tissue,
          cell_level: this.editForm.cell_level,
          microscope_code: this.editForm.microscope_code,
          treatment: this.editForm.treatment,
          replicate_id: this.editForm.replicate_id,
          operator: this.editForm.operator,
          research_group_id: this.editForm.research_group_id || undefined,
          project_id: this.editForm.project_id || undefined,
          tags: tagsStr || ''
        }
      this.$api.image.update(this.imageId, payload)
        .then((resp) => {
          const msg = (resp && resp.message) || ''
          const returnTo = this.$route.query.return_to
          if (groupingOnly && returnTo && !(resp && resp.data && resp.data.edit_id)) {
            this.$message.success(msg || this.$t('imageDb.message.metaUpdated'))
            this.editDialog = false
            this.$router.push({
              path: returnTo,
              query: { refresh_grouping: '1' }
            })
            return
          }
          if (resp && resp.data && resp.data.edit_id) {
            this.$message.warning(msg || this.$t('imageDb.message.metaPendingApproval'))
          } else {
            this.$message.success(msg || this.$t('imageDb.message.metaUpdated'))
          }
          this.editDialog = false
          this.fetchDetail()
          if (this.classificationLoaded) {
            this.fetchClassificationSummary()
          }
        })
        .finally(() => { this.editSaving = false })
    },
onScaleLabelUpdated ({ scale }) {
      if (this.detail && scale) {
        this.detail.scale = { ...(this.detail.scale || {}), ...scale }
      } else {
        this.fetchDetail()
      }
    },
loadProjectOptions (researchGroupId) {
      // Only list projects under the given research group; with no group, list none, to avoid unrelated projects
      const gid = researchGroupId || (this.editForm && this.editForm.research_group_id)
        || (this.detail && this.detail.research_group_id)
      if (!gid) {
        this.projectOptions = []
        return Promise.resolve()
      }
      const params = {
        page_size: 200,
        mine_only: true,
        research_group_id: gid
      }
      return this.$api.system.listProject(params)
        .then((r) => {
          this.projectOptions = (r && r.data && r.data.items) || []
        })
        .catch(() => {
          this.projectOptions = []
        })
    },
  }
}
