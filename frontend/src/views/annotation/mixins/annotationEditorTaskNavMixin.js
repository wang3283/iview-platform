/**
 * Moved without behavior change; method names unchanged, aggregated by annotationEditorMethodsMixin.
 */
import {
  loadImageDbNavContext,
  persistImageDbNavContext,
  resolveAdjacentImage
} from '../../../utils/imageDbNav.js'
import {
  defaultQuickTaskName,
  findActiveTasksForImage,
  goAnnotationEditor
} from '../../../utils/quickAnnotation.js'

export default {
  methods: {
    onPredictBusyChange (payload) {
      // SAM2 continuous point prompts: no full-screen inference mask, to avoid flicker on every click
      if (this.samModeActive && this.samAutoRun) {
        this.aiPredictBusy = null
        return
      }
      if (payload && payload.active) {
        this.aiPredictBusy = {
          title: payload.title,
          hint: payload.hint,
          etaHint: payload.etaHint,
          elapsedSec: payload.elapsedSec || 0
        }
        return
      }
      this.aiPredictBusy = null
    },
    loadTaskInit () {
      if (!this.taskId) return
      this.libraryNavContext = loadImageDbNavContext()
      this.$api.annotation.taskDetail(this.taskId).then((r) => {
        const d = (r && r.data) || {}
        this.taskName = d.task_name || ''
        this.taskTargetCodes = (d.target_codes || '').split(',').map((s) => s.trim()).filter(Boolean)
        this.taskImageIds = Array.isArray(d.image_ids) ? d.image_ids.filter(Boolean) : []
        this.classColorMap = { ...(d.class_color_map || {}) }
        this.enrichClassColorMapFromDict()
        const queryImage = this.$route.query.image_id
        this.pendingRouteObjectId = String(this.$route.query.object_id || '').trim()
        if (queryImage) {
          this.currentImageId = String(queryImage)
        } else if (!this.currentImageId && this.taskImageIds.length) {
          this.currentImageId = this.taskImageIds[0]
        }
        if (this.annotatableTaskTargetCodes.length && !this.currentClass) {
          this.currentClass = this.annotatableTaskTargetCodes[0]
        }
        this.syncCurrentClassFromOptions()
        if (this.currentImageId) {
          this.loadPreviewUrl()
        }
      }).catch(() => {})
    },
    onImagePick () {
      this.editObject = null
      this.editMode = 'create'
      this.exemplarPickMode = false
      this.clearExemplarSelection()
      this.resetSamPrompts(false)
      this.pickedObjectIds = []
      this.syncRouteImageQuery()
      this.loadPreviewUrl()
    },
    /**
     * Sync the current image to the route query so the same image is located after a refresh / share.
     */
    syncRouteImageQuery () {
      if (!this.currentImageId) return
      const query = { ...(this.$route.query || {}) }
      if (query.image_id === this.currentImageId && !query.object_id) return
      query.image_id = this.currentImageId
      if (query.object_id) {
        delete query.object_id
      }
      this.$router.replace({
        path: this.$route.path,
        query
      }).catch(() => {})
    },
    /**
     * Switch to a specific image within the task.
     */
    switchToImage (imageId) {
      const id = String(imageId || '').trim()
      if (!id || id === this.currentImageId) return
      if (!this.taskImageIds.includes(id)) return
      this.currentImageId = id
      this.onImagePick()
    },
    goPrevImage () {
      this.navigateAdjacentImage('prev')
    },
    goNextImage () {
      this.navigateAdjacentImage('next')
    },
    /**
     * Previous / next: multi-image tasks switch within the task; single-image tasks jump by the image library list context.
     */
    navigateAdjacentImage (direction) {
      if (this.imageNavLoading) return
      if (this.imageNavMode === 'task') {
        if (direction === 'prev' && this.canGoPrevImage) {
          this.switchToImage(this.taskImageIds[this.currentImageIndex - 1])
        } else if (direction === 'next' && this.canGoNextImage) {
          this.switchToImage(this.taskImageIds[this.currentImageIndex + 1])
        }
        return
      }
      if (this.imageNavMode !== 'library') return
      if (direction === 'prev' && !this.canGoPrevImage) return
      if (direction === 'next' && !this.canGoNextImage) return
      this.imageNavLoading = true
      resolveAdjacentImage(this, this.libraryNavContext, this.currentImageId, direction)
        .then((r) => {
          if (!r || !r.imageId) return null
          this.libraryNavContext = r.ctx
          persistImageDbNavContext(r.ctx)
          if (r.imageId === this.currentImageId) return null
          return this.openOrCreateAnnotationForImage(r.imageId)
        })
        .catch(() => {})
        .finally(() => {
          this.imageNavLoading = false
        })
    },
    /**
     * Jump to the annotation of the adjacent image: prefer an existing in-progress task, otherwise create a task for the current target.
     */
    openOrCreateAnnotationForImage (imageId) {
      const id = String(imageId || '').trim()
      if (!id) return Promise.resolve()
      return findActiveTasksForImage(this, id)
        .then((tasks) => {
          if (tasks && tasks.length) {
            const prefer = tasks.find((t) => t.task_id === this.taskId) || tasks[0]
            goAnnotationEditor(this, prefer.task_id, id)
            return null
          }
          const codes = (this.taskTargetCodes || []).filter(Boolean)
          const name = defaultQuickTaskName(id, 1)
          return this.$api.annotation.createTask({
            task_name: name,
            image_ids: [id],
            target_codes: codes.length ? codes.join(',') : '',
            annotation_type: 'polygon',
            enable_ai_prelabel: false
          }).then((r) => {
            const taskId = (r && r.data && r.data.task_id) || ''
            if (!taskId) {
              this.$message.error(this.$t('annotation.quickAnnotate.createFailed'))
              return null
            }
            if (codes.length) {
              this.$api.system.ensureTargetTypes(codes).catch(() => {})
            }
            goAnnotationEditor(this, taskId, id)
            return null
          })
        })
    },
    onViewStateChange (state) {
      if (!this.currentImageId || !state) return
      this.viewStateByImage = {
        ...this.viewStateByImage,
        [this.currentImageId]: {
          viewZoom: state.viewZoom,
          scrollLeft: state.scrollLeft,
          scrollTop: state.scrollTop,
          fitScale: state.fitScale
        }
      }
    },
    loadPreviewUrl () {
      if (!this.currentImageId) return
      this.previewLoading = true
      this.canvasImageLoading = false
      this.previewImageUrl = ''
      this.$api.image.detail(this.currentImageId).then((r) => {
        const d = (r && r.data) || {}
        const url = d.display_url || d.thumbnail_url || d.file_url
        if (!url) {
          this.$message.error(this.$t('annotation.editor.noPreview'))
          return
        }
        // Enter the base image decoding stage once the URL is ready, to avoid a long blank screen without feedback for large images
        this.canvasImageLoading = true
        this.previewImageUrl = this.$mediaUrl(url)
        this.imageScaleInfo = d.scale || null
        this.applyImageTargetCodes(d.target_codes)
        this.editorKey += 1
        this.loadTaskObjects().then(() => {
          this.ensureTargetClass()
        })
      }).catch(() => {
        this.canvasImageLoading = false
        this.$message.error(this.$t('annotation.editor.loadImageFailed'))
      }).finally(() => { this.previewLoading = false })
    },
    onCanvasImageLoadStart () {
      this.canvasImageLoading = true
    },
    onCanvasImageLoadEnd () {
      this.canvasImageLoading = false
    },
    onScaleUpdated ({ scale }) {
      if (scale) {
        this.imageScaleInfo = { ...(this.imageScaleInfo || {}), ...scale }
      }
    },
    applyImageTargetCodes (raw) {
      this.imageTargetCodes = String(raw || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean)
      this.syncCurrentClassFromOptions()
    },
    syncCurrentClassFromOptions () {
      const opts = this.classOptions || []
      const valid = new Set(opts.map((o) => o.code))
      if (this.classPickMode === 'dict') {
        if (this.currentClass && !valid.has(this.currentClass)) {
          this.currentClass = opts.length ? opts[0].code : ''
        }
        if (!this.currentClass && opts.length) {
          this.currentClass = opts[0].code
        }
      }
    },
    goAnnotationList () {
      this.$router.push({ path: '/annotation', query: { task_id: this.taskId } })
    },
  }
}
