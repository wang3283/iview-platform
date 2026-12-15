/**
 * Split out of ImageDb.vue: filters, dictionaries, pagination, route parameters.
 * Moved without behavior change; method names are unchanged, aggregated by imageDbMethodsMixin.
 */
import { IMAGE_DB_STATUS_CATEGORIES } from '../../../config/navigation.js'

export default {
  methods: {
    applyToSelected (count) {
      return this.$t('imageDb.applyTo', { count: count || this.selected.length })
    },
    applyRouteFilters () {
      const q = this.$route.query
      let adv = false
      if (q.status) {
        this.filters.status = String(q.status)
      }
      if (q.calibrated === 'false' || q.calibrated === '0') {
        this.filters.calibrated = false
      } else if (q.calibrated === 'true' || q.calibrated === '1') {
        this.filters.calibrated = true
      }
      if (q.has_annotation === 'true') {
        this.filters.has_annotation = true
        adv = true
      }
      if (adv) {
        this.advancedOpen = true
      }
    },
    loadDicts () {
      this.$api.system.listMicroscope().then((r) => { this.dictMicroscope = r.data || [] })
      this.$api.system.listSampleType().then((r) => { this.dictSampleType = r.data || [] })
      this.$api.system.listTargetType().then((r) => { this.dictTarget = r.data || [] })
      this.$api.system.myGroups().then((r) => {
        this.researchGroups = r.data || []
        this.loadProjectOptions()
      }).catch(() => {
        this.$api.system.listResearchGroups({ page_size: 200 }).then((gr) => {
          this.researchGroups = (gr.data && gr.data.items) || []
          this.loadProjectOptions()
        }).catch(() => {
          this.loadProjectOptions()
        })
      })
      this.$api.image.listPartitions().then((r) => {
        this.partitions = r.data || []
      }).catch(() => {})
    },
    /**
     * Load project filter options:
     * - research group selected: list only that group's projects
     * - only one research group: list by that group
     * - several groups and none selected: list no projects, to avoid mixing in unrelated ones
     */
    loadProjectOptions () {
      let gid = this.filters.research_group_id
      if (gid === '__none__') {
        this.projects = []
        this.filters.project_id = null
        return Promise.resolve()
      }
      if (!gid && (this.researchGroups || []).length === 1) {
        gid = this.researchGroups[0].group_id
      }
      if (!gid) {
        this.projects = []
        if (this.filters.project_id) {
          this.filters.project_id = null
        }
        return Promise.resolve()
      }
      const params = {
        page_size: 200,
        mine_only: true,
        research_group_id: gid
      }
      return this.$api.system.listProject(params)
        .then((r) => {
          this.projects = (r && r.data && r.data.items) || []
          if (
            this.filters.project_id
            && !this.projects.some((p) => p.project_id === this.filters.project_id)
          ) {
            this.filters.project_id = null
          }
        })
        .catch(() => {
          this.projects = []
        })
    },
    /**
     * Research group filter changed: clear/reload the project dropdown and refresh the list.
     */
    onResearchGroupFilterChange () {
      this.filters.project_id = null
      this.loadProjectOptions()
      this.refresh()
    },
    buildParams () {
      const p = { page: this.page, page_size: this.pageSize }
      Object.assign(p, this.buildFilterParams())
      return p
    },
    /** Current filters (without pagination), used for selecting all query results */
    buildFilterParams () {
      const p = {}
      Object.keys(this.filters).forEach((k) => {
        const v = this.filters[k]
        if (v === '' || v === null || v === undefined) return
        p[k] = v
      })
      if (this.microscopeCodeNotIn) {
        p.microscope_code_not_in = this.microscopeCodeNotIn
      }
      if (this.representativeOnly) {
        p.representative_only = true
      } else {
        // All/SEM/TEM etc.: collapse SBFSEM slices, show one representative image per project
        p.collapse_stack_slices = true
      }
      return p
    },
    /**
     * Redirect the legacy sidebar status category to status_tab (compatible with historical links)
     */
    normalizeLegacyCategoryQuery () {
      const cat = String(this.$route.query.category || '')
      const statusCats = IMAGE_DB_STATUS_CATEGORIES.map((item) => item.category)
      if (!statusCats.includes(cat)) {
        return
      }
      const query = { ...this.$route.query }
      delete query.category
      query.status_tab = cat
      this.$router.replace({ path: this.$route.path, query })
    },
    /** Apply the filter by sidebar instrument category (modality dimension) */
    applyModalityFilters (modalityVal) {
      const val = modalityVal != null ? modalityVal : this.modalityTab
      this.microscopeCodeNotIn = null
      this.filters.microscope_code = null
      this.representativeOnly = false
      if (val === 'sem') {
        this.filters.microscope_code = 'SEM'
      } else if (val === 'tem') {
        this.filters.microscope_code = 'TEM'
      } else if (val === 'sbfsem') {
        this.filters.microscope_code = 'SBFSEM'
        this.representativeOnly = true
      } else if (val === 'photo') {
        this.filters.microscope_code = 'PHOTO'
      } else if (val === 'other') {
        this.microscopeCodeNotIn = 'SEM,TEM,SBFSEM,PHOTO'
      }
    },
    /** Apply the filter by the in-page status tab (independent of modality) */
    applyStatusFilters (statusVal) {
      const val = statusVal != null ? statusVal : this.statusTab
      this.filters.has_structure_labels = null
      if (!val) {
        return
      }
      if (val === 'pending') {
        this.filters.has_structure_labels = false
      } else if (val === 'annotated') {
        this.filters.has_structure_labels = true
      }
    },
    /** Apply the instrument category and status tab filters together */
    applyCategoryTabFilters (refresh) {
      this.applyModalityFilters()
      this.applyStatusFilters()
      this.page = 1
      if (refresh !== false) {
        this.refresh()
      }
    },
    /** Switch the in-page status tab and write query.status_tab */
    onStatusTabChange (val) {
      const query = { ...this.$route.query }
      const next = String(val || '')
      if (!next) {
        delete query.status_tab
      } else {
        query.status_tab = next
      }
      this.$router.push({ path: '/image-db', query })
    },
    refresh () {
      this.loading = true
      this.$api.image.list(this.buildParams())
        .then((resp) => {
          const data = (resp && resp.data) || {}
          this.items = data.items || []
          this.total = data.total || 0
        })
        .catch(() => {})
        .finally(() => { this.loading = false })
    },
    onPageChange (p) {
      this.page = p
      this.refresh()
    },
    resetFilters () {
      if (this.modalityTab !== 'all' || this.statusTab) {
        this.$router.push({ path: '/image-db' })
      }
      this.microscopeCodeNotIn = null
      this.filters = {
        microscope_code: null, sample_type_code: null, target_code: null,
        status: null, keyword: '', fulltext: '', tags: '',
        has_annotation: null, has_structure_labels: null,
        calibrated: null,
        magnification_min: null, magnification_max: null,
        scale_bar_um_min: null, scale_bar_um_max: null,
        pixel_size_um_min: null, pixel_size_um_max: null,
        research_group_id: null, project_id: null, admin_partition: null
      }
      this.page = 1
      this.loadProjectOptions()
      this.refresh()
    },
  }
}
