/**
 * Split out of ImageDetail.vue: jumps to annotation / classification / analysis.
 * Moved without behavior change; method names unchanged, aggregated by imageDetailMethodsMixin.
 */
import { parseTargetCodesHint } from '../../../utils/quickAnnotation.js'

export default {
  methods: {
ensureClassificationLoaded () {
      if (!this.classificationLoaded) {
        this.fetchClassificationSummary()
      }
    },
classificationDimensionLabel (key) {
      const map = {
        microscope_code: 'imageDb.table.microscope',
        sample_type_code: 'imageDb.detailPage.sampleType',
        sample_group: 'imageDb.detailPage.sampleGroup',
        species: 'imageDb.detailPage.species',
        tissue: 'imageDb.detailPage.tissue',
        organ: 'imageDb.detailPage.organ'
      }
      const i18nKey = map[key]
      return i18nKey && this.$te(i18nKey) ? this.$t(i18nKey) : key
    },
fetchClassificationSummary () {
      if (!this.imageId) return
      this.classificationLoading = true
      this.$api.image.classificationSummary(this.imageId)
        .then((resp) => {
          this.classificationSummary = (resp && resp.data) || null
          this.classificationLoaded = true
        })
        .catch(() => {
          this.classificationSummary = null
          this.classificationLoaded = false
        })
        .finally(() => { this.classificationLoading = false })
    },
goClassificationTask (taskId) {
      if (!taskId) return
      this.$router.push({ path: `/annotation/${taskId}` })
    },
ensureAnnotationsLoaded () {
      if (!this.detail || !this.detail.has_annotation) return
      if (!this.annotationLoaded) {
        this.fetchAnnotations()
      }
    },
normalizeAnnotationPayload (raw) {
      if (!raw) return null
      const objects = (raw.objects || []).map((item) => {
        let polygon = item.polygon
        if (typeof polygon === 'string') {
          try {
            polygon = JSON.parse(polygon)
          } catch (e) {
            polygon = null
          }
        }
        return Object.assign({}, item, { polygon })
      })
      return Object.assign({}, raw, { objects })
    },
fetchAnnotations () {
      if (!this.imageId) return
      this.annotationLoading = true
      this.$api.image.annotations(this.imageId)
        .then((resp) => {
          this.annotation = this.normalizeAnnotationPayload((resp && resp.data) || null)
          this.annotationLoaded = true
          this.selectedClass = null
          if (this.activeTab === 'annotations') {
            this.annotationOverlayKey += 1
          }
        })
        .catch(() => {
          this.annotation = null
          this.annotationLoaded = false
        })
        .finally(() => { this.annotationLoading = false })
    },
selectClass (code) {
      this.selectedClass = (this.selectedClass === code) ? null : code
      if (this.annotationUseRasterOverlay) {
        this.annotationOverlayKey += 1
      }
    },
goAnnotation () {
      const d = this.detail || {}
      const ref = this.resolveDetailRef('quickAnnotateRef')
      if (!ref || !ref.start) {
        this.$message.warning(this.$t('imageDb.message.operationFailed'))
        return
      }
      ref.start({
        imageIds: [this.imageId],
        targetCodesHint: parseTargetCodesHint(d.target_codes),
        imageName: d.image_name || this.imageId
      })
    },
goAnalysis () {
      this.$router.push({ path: '/ai-analysis', query: { image_id: this.imageId } })
    },
goSbfsemAnalysis () {
      const pid = this.detail && this.detail.project_id
      if (!pid) return
      this.$router.push({ path: `/sbfsem-analysis/${encodeURIComponent(pid)}` })
    },
goSbfsem3dWorkspace () {
      const pid = this.detail && this.detail.project_id
      if (!pid) return
      this.$router.push({ path: `/sbfsem-analysis/${encodeURIComponent(pid)}`, query: { tab: 'reconstruction' } })
    },
  }
}
