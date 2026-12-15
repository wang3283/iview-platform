<template>
  <div v-loading="loading" class="image-detail-page">
    <div class="detail-page-head">
      <div class="em-page-title">{{ $t('imageDb.detailTitle') }}</div>
      <div class="detail-nav-bar">
        <el-button size="small" link type="primary" @click="goBackList">
          {{ $t('imageDb.detailPage.backToList') }}
        </el-button>
        <template v-if="navVisible">
          <el-button-group class="detail-nav-group">
            <el-button
              size="small"
              :disabled="!navCanGoPrev || navLoading"
              :loading="navLoading && navDirection === 'prev'"
              @click="goPrevImage"
            >
              {{ $t('imageDb.detailPage.prevImage') }}
            </el-button>
            <el-button
              size="small"
              :disabled="!navCanGoNext || navLoading"
              :loading="navLoading && navDirection === 'next'"
              @click="goNextImage"
            >
              {{ $t('imageDb.detailPage.nextImage') }}
            </el-button>
          </el-button-group>
          <span v-if="navPositionText" class="nav-position em-muted">{{ navPositionText }}</span>
          <span v-if="navScopeHint" class="nav-scope-hint em-muted">{{ navScopeHint }}</span>
        </template>
        <span v-else class="nav-position em-muted">{{ $t('imageDb.detailPage.navFromListHint') }}</span>
      </div>
    </div>

    <div v-if="detail" class="layout">
      <ImageDetailImageCard ref="imageDetailImageCard" :vm="imageDetailVm" />
      <ImageDetailMetaCard ref="imageDetailMetaCard" :vm="imageDetailVm" />
    </div>
    <ImageDetailDialogs ref="imageDetailDialogs" :vm="imageDetailVm" />
    <!-- Must be mounted on the detail page host: if the child shell is not registered the ref is unavailable and clicking annotate fails silently -->
    <QuickAnnotateDialog ref="quickAnnotateRef" />
  </div>
</template>

<script>
import ScaleLabelPanel from '../../components/image/ScaleLabelPanel.vue'
import StructureRecognitionOverlay from '../../components/image/StructureRecognitionOverlay.vue'
import QuickAnnotateDialog from '../../components/annotation/QuickAnnotateDialog.vue'
import DictCreatableSelect from '../../components/form/DictCreatableSelect.vue'
import {
  workflowStatusLabel
} from '../../utils/imageI18n.js'
import { buildStatusOptions } from '../../utils/imageStatus.js'
import {
  syncNavContextIndex,
  navGlobalPosition,
  navCanPrev,
  navCanNext
} from '../../utils/imageDbNav.js'
import { CELL_LEVEL_PRESETS } from '../../constants/ingestMetaOptions.js'
import OrganSelect from '../../components/form/OrganSelect.vue'
import { parseSampleTags } from '../../utils/sampleTags.js'

import imageDetailMethodsMixin from './mixins/imageDetailMethodsMixin.js'
import ImageDetailImageCard from './components/ImageDetailImageCard.vue'
import ImageDetailMetaCard from './components/ImageDetailMetaCard.vue'
import ImageDetailDialogs from './components/ImageDetailDialogs.vue'
import './ImageDetail.css'

export default {
  name: 'ImageDetail',
  components: {
    ScaleLabelPanel,
    StructureRecognitionOverlay,
    QuickAnnotateDialog,
    DictCreatableSelect,
    OrganSelect,
    ImageDetailImageCard,
    ImageDetailMetaCard,
    ImageDetailDialogs
  },
  mixins: [imageDetailMethodsMixin],
  data () {
    return {
      loading: false,
      detail: null,
      activeTab: 'basic',
      newStatus: null,
      editDialog: false,
      editSaving: false,
      editForm: null,
      // Structure recognition tab
      annotation: null,
      annotationLoading: false,
      annotationLoaded: false,
      selectedClass: null,
      annotationOverlayKey: 0,
      classificationSummary: null,
      classificationLoading: false,
      classificationLoaded: false,
      themeRevision: 0,
      themeBound: false,
      navContext: null,
      navLoading: false,
      navDirection: '',
      navKeyHandler: null,
      projectOptions: [],
      researchGroups: [],
      dictMicroscope: [],
      sampleTypeOptions: [],
      organOptions: [],
      cellLevelPresets: CELL_LEVEL_PRESETS,
      editFocusField: null,
      editGroupingOpened: false,
      // Image display adjustment (panel toggle + CSS filter returned from the sub-panel)
      imageAdjustOpen: false,
      imageAdjustFilter: ''
    }
  },
  computed: {
    imageDetailVm () {
      return this
    },
    /** Main image display adjustment style; empty object when not adjusted */
    imageAdjustStyle () {
      return this.imageAdjustFilter ? { filter: this.imageAdjustFilter } : {}
    },
    statusOptions () {
      const current = this.detail && this.detail.status
      return buildStatusOptions(
        (s) => workflowStatusLabel(this.$t.bind(this), s),
        current
      )
    },
    imageId () { return this.$route.params.imageId },
    scaleCalibrated () {
      const s = (this.detail && this.detail.scale) || {}
      return !!(s.is_calibrated || (s.pixel_size_um && s.pixel_size_um > 0))
    },
    // Preview URL the browser can display (TIFF etc. use normalized or thumbnail)
    previewUrl () {
      if (!this.detail) return ''
      const u = this.detail.display_url || this.detail.thumbnail_url || this.detail.file_url
      if (u) return this.$mediaUrl(u)
      // When the thumbnail is not yet generated, SBFSEM falls back to the stack L1 preview API (not a direct link to the raw TIFF)
      if (this.isSbfsemStack && this.detail.project_id) {
        const idx = this.detail.slice_index != null ? this.detail.slice_index : 0
        return this.$api.sbfsem.forStack(this.detail.project_id).stack.buildPreviewUrl(idx, {
          maxWidth: 1200,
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
    isSbfsemStack () {
      const d = this.detail || {}
      return String(d.microscope_code || '').toUpperCase() === 'SBFSEM'
        && d.project_id
        && (d.is_stack_representative !== false)
    },
    /** SBFSEM slices: the scale bar is calibrated in stack analysis; the image library no longer offers two-point calibration */
    isSbfsemImage () {
      const d = this.detail || {}
      return String(d.microscope_code || '').toUpperCase() === 'SBFSEM' && !!d.project_id
    },
    parsedSampleTags () {
      return parseSampleTags((this.detail && this.detail.tags) || '')
    },
    displayImageUrl () {
      return this.previewUrl
    },
    imageCaption () {
      if (!this.detail) return ''
      const parts = []
      if (this.detail.width && this.detail.height) {
        parts.push(this.$t('imageDb.detailPage.pxSize', {
          w: this.detail.width,
          h: this.detail.height
        }))
      }
      if (this.detail.magnification != null) {
        parts.push(this.$t('imageDb.detailPage.captionMagnification', {
          mag: Number(this.detail.magnification).toLocaleString()
        }))
      }
      const src = this.detail.display_source
      if (src === 'thumbnail') {
        parts.push(this.$t('imageDb.detailPage.captionThumbPreview'))
      } else if (src === 'normalized') {
        parts.push(this.$t('imageDb.detailPage.captionPngPreview'))
      }
      return parts.join(' · ')
    },
    // Structure recognition tab: SBFSEM uses server-side pixel-level compositing (same as the workspace); EM/AI use the base image + SVG
    annotationUseRasterOverlay () {
      const ann = this.annotation
      if (!ann || ann.source !== 'sbfsem') return false
      const ov = ann.sbfsem_overlay
      return !!(ov && ov.stack_id)
    },
    annotationStageImage () {
      if (!this.annotation) return ''
      if (this.annotationUseRasterOverlay) {
        const ov = this.annotation.sbfsem_overlay
        const idx = ov.slice_index != null
          ? ov.slice_index
          : (this.detail && this.detail.slice_index != null ? this.detail.slice_index : 0)
        const options = {
          maxWidth: 1200,
          low: 0.5,
          high: 99.5,
          gamma: 0.95,
          sharpen: 0.1,
          mode: 'local',
          aligned: false,
          displayMode: 'contour'
        }
        if (this.selectedClass) {
          const labelId = parseInt(this.selectedClass, 10)
          if (Number.isFinite(labelId) && labelId > 0) {
            options.labelId = labelId
          }
        }
        return this.$api.sbfsem.forStack(ov.stack_id).segmentation.buildOverlayUrl(idx, options)
      }
      const hasPoly = (this.annotation.objects || []).some(
        (o) => o.polygon && o.polygon.length >= 3
      )
      if (hasPoly) {
        return this.$mediaUrl(this.annotation.base_image_url || this.annotation.overlay_url)
      }
      if (!this.annotation.overlay_url) {
        return this.$mediaUrl(this.annotation.base_image_url || this.annotation.overlay_url)
      }
      if (!this.selectedClass) {
        return this.$mediaUrl(this.annotation.overlay_url || this.annotation.base_image_url)
      }
      return this.$mediaUrl(this.annotation.base_image_url || this.annotation.overlay_url)
    },
    annotationClassList () {
      return (this.annotation && this.annotation.classes) || []
    },
    annotationOverlayObjects () {
      if (this.annotationUseRasterOverlay) return []
      return (this.annotation && this.annotation.objects) || []
    },
    annotationImageWidth () {
      return Number(this.annotation && this.annotation.image_width) || Number(this.detail && this.detail.width) || 0
    },
    annotationImageHeight () {
      return Number(this.annotation && this.annotation.image_height) || Number(this.detail && this.detail.height) || 0
    },
    navVisible () {
      return !!(this.navContext && this.navContext.ids && this.navContext.ids.length > 0
        && syncNavContextIndex(this.navContext, this.imageId).index >= 0)
    },
    navCanGoPrev () {
      return navCanPrev(this.navContext, this.imageId)
    },
    navCanGoNext () {
      return navCanNext(this.navContext, this.imageId)
    },
    navPositionText () {
      const pos = navGlobalPosition(this.navContext, this.imageId)
      if (!pos) return ''
      return this.$t('imageDb.detailPage.navPosition', pos)
    },
    navScopeHint () {
      if (!this.navVisible || !this.navContext) return ''
      const modality = this.navContext.modalityTab || this.navContext.categoryTab || 'all'
      const modalityKey = `imageDb.category.${modality}`
      const modalityLabel = this.$te(modalityKey) ? this.$t(modalityKey) : modality
      const status = this.navContext.statusTab
      if (status) {
        const statusKey = `imageDb.category.${status}`
        const statusLabel = this.$te(statusKey) ? this.$t(statusKey) : status
        return this.$t('imageDb.detailPage.navScopeHintDual', {
          modality: modalityLabel,
          status: statusLabel
        })
      }
      return this.$t('imageDb.detailPage.navScopeHint', { category: modalityLabel })
    },
    classificationMetadataRows () {
      const dims = (this.classificationSummary && this.classificationSummary.metadata_dimensions) || []
      return dims.map((row) => ({
        ...row,
        dimensionLabel: this.classificationDimensionLabel(row.key)
      }))
    },
    classificationTaskRows () {
      return (this.classificationSummary && this.classificationSummary.task_labels) || []
    }
  },
  watch: {
    activeTab (val) {
      if (val === 'annotations') {
        this.annotationOverlayKey += 1
        this.ensureAnnotationsLoaded()
      }
      if (val === 'classification') {
        this.ensureClassificationLoaded()
      }
    },
    imageId () {
      this.syncNavContext()
      this.annotation = null
      this.annotationLoaded = false
      this.classificationSummary = null
      this.classificationLoaded = false
      this.editGroupingOpened = false
      this.fetchDetail()
    }
  },
  mounted () {
    this.syncNavContext()
    this.fetchDetail()
    this.loadProjectOptions()
    this.loadDictOptions()
    this.navKeyHandler = (e) => this.onNavKeydown(e)
    window.addEventListener('keydown', this.navKeyHandler)
    window.addEventListener('emview-theme-change', this.onThemeChange)
    this.themeBound = true
  },
  beforeUnmount () {
    if (this.navKeyHandler) {
      window.removeEventListener('keydown', this.navKeyHandler)
      this.navKeyHandler = null
    }
    if (this.themeBound) {
      window.removeEventListener('emview-theme-change', this.onThemeChange)
      this.themeBound = false
    }
  },
}
</script>

