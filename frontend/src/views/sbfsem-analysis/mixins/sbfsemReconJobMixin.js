import { manifestHasDisplayableMesh } from '../../../utils/sbfsemReconstructionMesh.js'

export default {
  methods: {
    loadReconstructionSpacing() {
      if (this.reconstruction3d.spacing) {
        return this.loadLatestReconstruction()
          .then(() => this.loadMaskVersions())
      }
      return this.sbfsem.reconstruction.getSpacing()
        .then((response) => {
          const spacing = response.data.spacingUm || {}
          this.reconstruction3d.spacing = spacing
          this.reconstruction3d.anisotropyRatio = response.data.anisotropyRatioZOverXY || 0
        })
        .catch(() => {})
        .then(() => this.loadLatestReconstruction())
        .then(() => this.loadMaskVersions())
    },

    /**
     * Load the latest 3D reconstruction result for the embedded preview.
     *
     * Params:
     *   none
     */
    /**
     * Pick the reconstruction best suited to open by default from the job list (non-preview jobs first, then the latest).
     */
    pickPreferredReconstructionJob(jobs) {
      const items = Array.isArray(jobs) ? jobs.filter((item) => item && item.jobName && item.manifestUrl) : []
      if (!items.length) {
        return null
      }
      const scoreJob = (job) => {
        const name = String((job && job.jobName) || '')
        if (name.toLowerCase().includes('preview')) {
          return 20
        }
        return 50
      }
      let best = items[0]
      let bestScore = scoreJob(best)
      items.forEach((job) => {
        const score = scoreJob(job)
        if (score > bestScore) {
          best = job
          bestScore = score
        }
      })
      return best
    },

    loadLatestReconstruction() {
      // Skip fetching when an in-memory preview or history result exists, to avoid racing with a running preview and overwriting lastResult
      if (this.reconstruction3d.lastResult || this.reconstruction3d.previewLoading) {
        return Promise.resolve()
      }
      return this.sbfsem.reconstruction.listJobs({
        page: 1,
        page_size: 20,
        sort_by: 'created_at',
        sort_order: 'desc',
        include_preview: false
      })
        .then((response) => {
          const jobs = response.data.items || []
          const preferred = this.pickPreferredReconstructionJob(jobs)
          if (!preferred) {
            return this.sbfsem.reconstruction.getJobManifest('_preview', { skipErrorToast: true })
              .then((manifestResponse) => ({
                manifest: manifestResponse.data,
                jobName: null
              }))
              .catch(() => null)
          }
          return this.sbfsem.reconstruction.getJobManifest(preferred.jobName)
            .then((manifestResponse) => ({
              manifest: manifestResponse.data,
              jobName: preferred.jobName
            }))
        })
        .then((payload) => {
          if (!payload || !payload.manifest) {
            return
          }
          if (this.reconstruction3d.lastResult || this.reconstruction3d.previewLoading) {
            return
          }
          const manifest = payload.manifest
          if (!manifestHasDisplayableMesh(manifest)) {
            return
          }
          this.reconstruction3d.lastResult = manifest
          this.reconstruction3d.activeJobName = payload.jobName || manifest.jobName || null
          this.reconstruction3d.latestLoadedAt = Date.now()
          this.reconstruction3d.previewStale = false
          this.reconstruction3d.previewStaleReason = ''
          if (manifest.labelIds && manifest.labelIds.length) {
            this.reconstruction3d.labelIds = manifest.labelIds.slice()
          } else if (manifest.labelId !== undefined && manifest.labelId !== null) {
            this.reconstruction3d.labelIds = [manifest.labelId]
          }
          this.syncReconstructionLabel()
        })
        .catch(() => {})
        .then(() => {
          this.refreshMainMeshViewer()
        })
    },

    /**
     * All labels used when building the 3D reconstruction (independent of display checkboxes).
     *
     * Params:
     *   none
     */
    reconstructionBuildLabelIds() {
      return (this.segment.labels || [])
        .map((item) => item.id)
        .filter((id) => id !== undefined && id !== null)
    },

    /**
     * Assemble the 3D reconstruction request params.
     *
     * Params:
     *   preview: whether in preview mode
     */
    buildReconstructionPayload(preview = false) {
      const keepCount = Number(this.reconstruction3d.componentKeepCount) || 0
      const minSlices = Number(this.reconstruction3d.componentMinSlices) || 0
      const payload = {
        label_ids: this.reconstructionBuildLabelIds(),
        crop_to_foreground: this.reconstruction3d.cropToForeground,
        component_min_fraction: 0,
        component_keep_count: keepCount > 0 ? keepCount : null,
        component_min_slices: minSlices > 1 ? minSlices : 0,
        mesh_engine: this.reconstruction3d.meshEngine || 'surface_nets',
        solidify_volume: this.reconstruction3d.solidifyVolume,
        bridge_z_gaps: this.reconstruction3d.bridgeZGaps,
        generate_mesh: preview ? true : this.reconstruction3d.generateMesh,
        preview
      }
      const roi = this.buildReconstructionRoiPayload()
      if (roi) {
        payload.roi = roi
      }
      const maskVersionId = this.reconstruction3d.maskVersions.selectedVersionId
      if (maskVersionId) {
        payload.mask_version_id = maskVersionId
      }
      return payload
    },

    /**
     * Load the mask version list and the live fingerprint.
     */
    loadMaskVersions() {
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        return Promise.resolve()
      }
      this.reconstruction3d.maskVersions.loading = true
      return this.sbfsem.segmentation.listMaskVersions()
        .then((response) => {
          const data = response.data || {}
          this.reconstruction3d.maskVersions.versions = data.versions || []
          this.reconstruction3d.maskVersions.fingerprint = data.fingerprint || data.liveFingerprint || ''
          this.reconstruction3d.maskVersions.activeVersionId = data.activeMaskVersionId || null
          this.reconstruction3d.maskVersions.maskedSliceCount = Number(data.maskedSliceCount) || 0
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.maskVersion.loadFailed'))
        })
        .then(() => {
          this.reconstruction3d.maskVersions.loading = false
        })
    },

    /**
     * Create a mask version snapshot.
     */
    createMaskVersionSnapshot() {
      if (!this.sbfsem || !this.sbfsem.segmentation) {
        return Promise.resolve()
      }
      const defaultName = this.$t('sbfsem.messages.snapshotDefaultName', {
        time: new Date().toLocaleString()
      })
      return this.$prompt(this.$t('sbfsem.maskVersion.createPrompt'), this.$t('sbfsem.maskVersion.createSnapshot'), {
        confirmButtonText: this.$t('common.actions.confirm'),
        cancelButtonText: this.$t('common.actions.cancel'),
        inputValue: defaultName
      })
        .then(({ value }) => {
          const name = String(value || '').trim()
          if (!name) {
            return Promise.reject(new Error('empty'))
          }
          this.reconstruction3d.maskVersions.creating = true
          return this.sbfsem.segmentation.createMaskVersion({ name })
            .then(() => {
              this.$message.success(this.$t('sbfsem.maskVersion.createSuccess'))
              return this.loadMaskVersions()
            })
            .then(() => {
              this.reconstruction3d.maskVersions.creating = false
            })
        })
        .catch(() => {})
    },

    /**
     * Mark the preview stale after switching the mask version used for reconstruction.
     */
    handleMaskVersionSelectChange() {
      this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.maskVersionSwitched'))
    },

    /**
     * Analyze the number of 3D connected components of the current labels.
     *
     * Params:
     *   none
     */
    loadReconstructionComponentAnalysis(force = false) {
      if (!this.canRunReconstruction3d) {
        this.reconstruction3d.componentAnalysis = null
        return Promise.resolve(null)
      }
      if (!force && this.reconstruction3d.componentAnalysis) {
        return Promise.resolve(this.reconstruction3d.componentAnalysis)
      }
      const roi = this.buildReconstructionRoiPayload()
      const analyzePayload = { label_ids: this.reconstruction3d.labelIds }
      if (roi) {
        analyzePayload.roi = roi
      }
      return this.sbfsem.reconstruction.analyzeComponents(analyzePayload)
        .then((response) => {
          this.reconstruction3d.componentAnalysis = response.data
          this.reconstruction3d.componentAnalysisLoadedAt = Date.now()
          if (response.data.spacingUm && !this.reconstruction3d.spacing) {
            this.reconstruction3d.spacing = response.data.spacingUm
          }
          const maxCount = Number(response.data.maxComponentCount) || 0
          if (
            this.reconstruction3d.componentKeepCount > 0 &&
            maxCount > 0 &&
            this.reconstruction3d.componentKeepCount > maxCount
          ) {
            this.reconstruction3d.componentKeepCount = 0
          }
          return response.data
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
          return null
        })
    },

    /**
     * Build a fingerprint of the annotated slice list to decide whether the 3D preview is stale.
     *
     * Params:
     *   slices: annotated slice index list
     */
    buildMaskedSlicesKey(slices) {
      return (slices || []).slice().sort((left, right) => left - right).join(',')
    },

    /**
     * Mark the 3D preview stale and prompt the user to refresh manually.
     *
     * Params:
     *   reason: reason the preview is stale
     */
    markReconstructionPreviewStale(reason) {
      if (!this.reconstruction3d.lastResult) {
        return
      }
      this.reconstruction3d.previewStale = true
      this.reconstruction3d.previewStaleReason = reason || this.$t('sbfsem.messages.previewStale.default')
    },

    /**
     * Build options changed: only mark the preview stale; the user refreshes manually.
     *
     * Params:
     *   refreshAnalysis: whether to refresh connected-component analysis first
     */
    handleReconstructionBuildOptionChange(refreshAnalysis = false) {
      if (!this.isReconstructionTabActive || !this.canRunReconstruction3d) {
        return
      }
      const applyChange = () => {
        if (this.reconstruction3d.lastResult) {
          this.markReconstructionPreviewStale(this.$t('sbfsem.messages.previewStale.buildOptionsChanged'))
        }
      }
      if (refreshAnalysis) {
        this.loadReconstructionComponentAnalysis(true)
          .then(applyChange)
          .catch(() => {})
        return
      }
      applyChange()
    },

    /**
     * Enter the 3D tab: load segmentation metadata first, then decide whether to build automatically or show the existing preview.
     *
     * Params:
     *   none
     */
    enterReconstructionTab() {
      this.syncReconstructionLabel()
      this.initReconstructionLabelStyles()
      if (!this.reconstruction3d.reconstructionRoiDraft) {
        this.reconstruction3d.reconstructionRoiDraft = this.createDefaultReconstructionRoiDraft()
      }
      if (!this.reconstruction3d.historyJobs.length) {
        this.loadReconstructionHistory()
      }
      const metaTask = this.segment.initialized
        ? Promise.resolve()
        : this.loadSegmentationMeta()
      return metaTask
        .then(() => {
          this.syncReconstructionLabel()
          return Promise.all([
            this.loadReconstructionSpacing(),
            this.loadReconstructionRoi(),
            this.loadReconstructionComponentAnalysis().catch(() => null)
          ])
        })
        .then(() => this.loadLayerStackInfo())
        .then(() => {
          if (!this.canRunReconstruction3d) {
            return
          }
          this.refreshMainMeshViewer()
          if (this.reconstruction3d.lastResult) {
            this.resetStackAnimation()
            this.ensureStackVisibleCount()
            this.maybeAutoPlayStackPreview()
          } else {
            this.ensureStackVisibleCount()
          }
        })
        .catch(() => {})
    },

    /**
     * Start simulated progress for the preview stage (the backend is a long synchronous request; the front end advances by estimated duration).
     *
     * Params:
     *   none
     */
    startReconstructionPreviewProgress() {
      this.stopReconstructionPreviewProgress()
      let tick = 0
      this.reconstruction3d.progress = {
        jobId: '',
        status: 'running',
        percent: 3,
        current: 0,
        total: 1,
        message: 'Generating 3D preview (3%)...'
      }
      this.reconstructionPreviewProgressTimer = window.setInterval(() => {
        tick += 1
        const percent = Math.min(92, 3 + tick * 3)
        this.reconstruction3d.progress = {
          ...this.reconstruction3d.progress,
          percent,
          message: `Generating 3D preview (${percent}%)...`
        }
      }, 2000)
    },

    /**
     * Stop the simulated preview progress timer.
     *
     * Params:
     *   none
     */
    stopReconstructionPreviewProgress() {
      if (this.reconstructionPreviewProgressTimer) {
        window.clearInterval(this.reconstructionPreviewProgressTimer)
        this.reconstructionPreviewProgressTimer = null
      }
    },

    /**
     * Trigger the 3D reconstruction preview with debounce.
     *
     * Params:
     *   none
     */
    scheduleReconstructionPreview() {
      if (!this.canRunReconstruction3d || this.reconstruction3d.loading) {
        return
      }
      this.stopReconstructionPreviewTimer()
      this.reconstructionPreviewTimer = window.setTimeout(() => {
        this.reconstructionPreviewTimer = null
        this.runReconstructionPreview()
      }, 500)
    },

    /**
     * Stop the preview debounce timer.
     *
     * Params:
     *   none
     */
    stopReconstructionPreviewTimer() {
      if (this.reconstructionPreviewTimer) {
        window.clearTimeout(this.reconstructionPreviewTimer)
        this.reconstructionPreviewTimer = null
      }
    },

    /**
     * Refresh the 3D preview live from the current connected-component settings.
     *
     * Params:
     *   none
     */
    runReconstructionPreview() {
      if (
        !this.canRunReconstruction3d ||
        this.reconstruction3d.loading
      ) {
        return
      }
      if (this.reconstruction3d.previewLoading) {
        this.reconstruction3d.previewRebuildQueued = true
        return
      }
      if (this.reconstruction3d.reconstructionRoiDraftDirty) {
        this.ensureReconstructionRoiSavedForBuild()
          .then((saved) => {
            if (saved) {
              this.runReconstructionPreview()
            }
          })
        return
      }
      this.stopReconstructionPreviewTimer()
      this.stopReconstructionPolling()
      this.reconstruction3d.previewLoading = true
      this.reconstruction3d.progress = {
        jobId: '',
        status: 'running',
        percent: 0,
        current: 0,
        total: 1,
        message: 'Preparing 3D preview...'
      }
      this.sbfsem.reconstruction.startJob(this.buildReconstructionPayload(true))
        .then((response) => {
          this.updateReconstructionProgress(response.data)
          this.reconstructionJobTimer = window.setInterval(() => {
            this.pollReconstructionJob()
          }, 800)
        })
        .catch((error) => {
          this.reconstruction3d.previewLoading = false
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Whether the existing preview can be saved directly without rebuilding.
     *
     * Params:
     *   none
     */
    canSaveReconstructionFromPreview() {
      const result = this.reconstruction3d.lastResult
      if (!result || this.reconstruction3d.previewStale) {
        return false
      }
      const activeJob = this.reconstruction3d.activeJobName
      if (!activeJob || activeJob === '_preview') {
        return true
      }
      return Boolean(result.preview || result.jobName === '_preview')
    },

    /**
     * Promote the current preview directory to a formal reconstruction record.
     *
     * Params:
     *   none
     */
    saveReconstructionFromPreview() {
      this.stopReconstructionPolling()
      this.reconstruction3d.loading = true
      this.reconstruction3d.progress = {
        jobId: '',
        status: 'running',
        percent: 20,
        current: 0,
        total: 1,
        message: 'Saving reconstruction result...'
      }
      this.sbfsem.reconstruction.savePreview({
        generate_mesh: this.reconstruction3d.generateMesh
      })
        .then((response) => {
          this.finishReconstructionJob(response.data)
        })
        .catch((error) => {
          this.reconstruction3d.loading = false
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Generate the 3D mesh and measurements from the current multi-slice annotations.
     *
     * Params:
     *   none
     */
    runReconstruction3d() {
      if (!this.canRunReconstruction3d) {
        this.$message.warning(this.$t('sbfsem.messages.minLayersForReconstruction'))
        return
      }
      if (this.reconstruction3d.reconstructionRoiDraftDirty) {
        this.ensureReconstructionRoiSavedForBuild()
          .then((saved) => {
            if (saved) {
              this.runReconstruction3d()
            }
          })
        return
      }
      if (this.canSaveReconstructionFromPreview()) {
        this.saveReconstructionFromPreview()
        return
      }
      this.stopReconstructionPolling()
      this.reconstruction3d.loading = true
      this.reconstruction3d.progress = {
        jobId: '',
        status: 'running',
        percent: 0,
        current: 0,
        total: 1,
        message: 'Preparing reconstruction'
      }
      this.sbfsem.reconstruction.startJob(this.buildReconstructionPayload(false))
        .then((response) => {
          this.updateReconstructionProgress(response.data)
          this.reconstructionJobTimer = window.setInterval(() => {
            this.pollReconstructionJob()
          }, 800)
        })
        .catch((error) => {
          this.reconstruction3d.loading = false
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Poll the current 3D reconstruction job status.
     *
     * Params:
     *   none
     */
    pollReconstructionJob() {
      if (!this.reconstruction3d.progress.jobId) {
        return
      }
      this.sbfsem.reconstruction.getJob(this.reconstruction3d.progress.jobId)
        .then((response) => {
          this.updateReconstructionProgress(response.data)
          if (response.data.status === 'completed') {
            if (this.reconstruction3d.previewLoading) {
              this.finishReconstructionPreviewJob(response.data.result)
            } else {
              this.finishReconstructionJob(response.data.result)
            }
          } else if (response.data.status === 'failed') {
            this.stopReconstructionPolling()
            this.reconstruction3d.loading = false
            this.reconstruction3d.previewLoading = false
            this.$message.error(response.data.error || this.$t('sbfsem.messages.reconstructionFailed'))
          } else if (response.data.status === 'canceled') {
            this.stopReconstructionPolling()
            this.reconstruction3d.loading = false
            this.reconstruction3d.previewLoading = false
            this.reconstruction3d.progress = {
              ...this.reconstruction3d.progress,
              status: 'canceled',
              message: response.data.message || this.$t('sbfsem.reconstructionProgress.canceled')
            }
            this.$message.warning(this.$t('sbfsem.reconstructionProgress.canceled'))
          }
        })
        .catch((error) => {
          this.stopReconstructionPolling()
          this.reconstruction3d.loading = false
          this.reconstruction3d.previewLoading = false
          this.$message.error(this.getErrorMessage(error))
        })
    },

    /**
     * Update the 3D reconstruction job progress kept on the front end.
     *
     * Params:
     *   job: backend job status
     */
    updateReconstructionProgress(job) {
      this.reconstruction3d.progress = {
        jobId: job.jobId || this.reconstruction3d.progress.jobId,
        status: job.status || 'running',
        percent: Number(job.percent || 0),
        current: Number(job.current || 0),
        total: Number(job.total || 1),
        stageKey: job.stageKey || '',
        message: job.message || ''
      }
    },

    /**
     * Write the result and refresh the view when the 3D preview job completes.
     *
     * Params:
     *   result: preview result summary
     */
    finishReconstructionPreviewJob(result) {
      this.stopReconstructionPolling()
      this.reconstruction3d.previewLoading = false
      this.reconstruction3d.progress = {
        ...this.reconstruction3d.progress,
        status: 'completed',
        percent: 100,
        message: '3D preview build complete'
      }
      this.reconstruction3d.lastResult = result
      this.reconstruction3d.activeJobName = null
      this.reconstruction3d.previewStale = false
      this.reconstruction3d.previewStaleReason = ''
      if (result.labelIds && result.labelIds.length) {
        this.reconstruction3d.labelIds = result.labelIds.slice()
      } else if (result.labelId !== undefined && result.labelId !== null) {
        this.reconstruction3d.labelIds = [result.labelId]
      }
      this.syncReconstructionLabel()
      const meshCount = (result.meshes || []).length || 1
      this.$message.success(this.$t('sbfsem.messages.reconstructionPreviewDone', { meshCount }))
      this.loadLayerStackInfo(true)
        .then(() => {
          this.refreshMainMeshViewer()
          this.resetStackAnimation()
          this.ensureStackVisibleCount()
          this.maybeAutoPlayStackPreview()
        })
        .finally(() => {
          if (this.reconstruction3d.previewRebuildQueued) {
            this.reconstruction3d.previewRebuildQueued = false
            this.scheduleReconstructionPreview()
          }
        })
    },

    /**
     * Write the result and refresh the preview when the 3D reconstruction completes.
     *
     * Params:
     *   result: reconstruction result summary
     */
    finishReconstructionJob(result) {
      this.stopReconstructionPolling()
      this.reconstruction3d.loading = false
      this.reconstruction3d.previewLoading = false
      this.reconstruction3d.previewRebuildQueued = false
      this.reconstruction3d.lastResult = result
      this.reconstruction3d.activeJobName = result.jobName || result.job_name || null
      this.reconstruction3d.previewStale = false
      this.reconstruction3d.previewStaleReason = ''
      if (result.labelIds && result.labelIds.length) {
        this.reconstruction3d.labelIds = result.labelIds.slice()
      }
      this.syncReconstructionLabel()
      // Mesh vertices are already in physical µm, so the default Z display scale is 1 (no stretching by voxel ratio or manifest)
      this.reconstruction3d.zExaggeration = 1
      const meshCount = (result.meshes || []).length || 1
      const names = result.labelName || this.reconstructionLabelNames
      this.$message.success(this.$t('sbfsem.messages.reconstructionDone', { names, meshCount }))
      this.loadReconstructionHistory()
      this.loadLayerStackInfo(true)
        .then(() => {
          this.refreshMainMeshViewer()
          this.resetStackAnimation()
          this.ensureStackVisibleCount()
          this.maybeAutoPlayStackPreview()
        })
    },

    /**
     * Stop polling the 3D reconstruction job.
     *
     * Params:
     *   none
     */
    stopReconstructionPolling() {
      if (this.reconstructionJobTimer) {
        window.clearInterval(this.reconstructionJobTimer)
        this.reconstructionJobTimer = null
      }
    },

    /**
     * Cancel the running 3D reconstruction job.
     *
     * Params:
     *   none
     */
    cancelReconstructionJob() {
      const jobId = this.reconstruction3d.progress.jobId
      if (!jobId || !this.sbfsem || !this.sbfsem.reconstruction) {
        return Promise.resolve(null)
      }
      return this.sbfsem.reconstruction.cancelJob(jobId)
        .then((response) => {
          const data = response.data || {}
          this.updateReconstructionProgress(data)
          this.stopReconstructionPolling()
          this.reconstruction3d.loading = false
          this.reconstruction3d.previewLoading = false
          this.reconstruction3d.progress = {
            ...this.reconstruction3d.progress,
            status: 'canceled',
            message: data.message || this.$t('sbfsem.reconstructionProgress.canceled')
          }
          this.$message.warning(this.$t('sbfsem.reconstructionProgress.canceled'))
          return data
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
          return null
        })
    },

    /**
     * Load the slice metadata needed for the stack animation.
     *
     * Params:
     *   none
     */
    loadLayerStackInfo(force = false) {
      if (!this.canRunReconstruction3d) {
        this.reconstruction3d.layerStack = null
        return Promise.resolve(null)
      }
      if (!force && this.reconstruction3d.layerStack) {
        return Promise.resolve(this.reconstruction3d.layerStack)
      }
      const roi = this.buildReconstructionRoiPayload()
      const stackPayload = { label_ids: this.reconstruction3d.labelIds }
      if (roi) {
        stackPayload.roi = roi
      }
      return this.sbfsem.reconstruction.getLayerStack(stackPayload)
        .then((response) => {
          this.reconstruction3d.layerStack = response.data
          this.reconstruction3d.layerStackLoadedAt = Date.now()
          return response.data
        })
        .catch(() => {
          this.reconstruction3d.layerStack = null
          return null
        })
    },

    /**
     * Load the 3D reconstruction history list.
     *
     * Params:
     *   none
     */
    loadReconstructionHistory() {
      const query = this.reconstruction3d.historyQuery
      this.reconstruction3d.historyLoading = true
      return this.sbfsem.reconstruction.listJobs({
        page: query.page,
        page_size: query.pageSize,
        keyword: query.keyword || undefined,
        label_id: query.labelId || undefined,
        sort_by: query.sortBy,
        sort_order: query.sortOrder,
        include_preview: false
      })
        .then((response) => {
          this.reconstruction3d.historyJobs = response.data.items || []
          this.reconstruction3d.historyTotal = Number(response.data.total || 0)
        })
        .catch(() => {
          this.reconstruction3d.historyJobs = []
          this.reconstruction3d.historyTotal = 0
        })
        .finally(() => {
          this.reconstruction3d.historyLoading = false
        })
    },

    /**
     * History table row style (highlight the currently loaded job).
     *
     * Params:
     *   payload: el-table row params
     */
    reconstructionHistoryRowClass({ row }) {
      if (row && row.jobName === this.reconstruction3d.activeJobName) {
        return 'is-active-row'
      }
      return ''
    },

    /**
     * History selection changed.
     *
     * Params:
     *   selection: selected rows
     */
    handleHistorySelectionChange(selection) {
      this.reconstruction3d.historySelected = selection || []
    },

    /**
     * History search (reset to the first page).
     *
     * Params:
     *   none
     */
    handleHistorySearch() {
      this.reconstruction3d.historyQuery.page = 1
      this.loadReconstructionHistory()
    },

    /**
     * History page size changed.
     *
     * Params:
     *   size: page size
     */
    handleHistoryPageSizeChange(size) {
      this.reconstruction3d.historyQuery.pageSize = size
      this.reconstruction3d.historyQuery.page = 1
      this.loadReconstructionHistory()
    },

    /**
     * History table sort changed.
     *
     * Params:
     *   payload: el-table sort-change params
     */
    handleHistorySortChange({ prop, order }) {
      const sortMap = {
        labelName: 'label_name',
        jobName: 'job_name',
        createdAt: 'created_at',
        sliceCount: 'slice_count',
        volumeUm3: 'volume_um3'
      }
      if (!order) {
        this.reconstruction3d.historyQuery.sortBy = 'created_at'
        this.reconstruction3d.historyQuery.sortOrder = 'desc'
      } else {
        this.reconstruction3d.historyQuery.sortBy = sortMap[prop] || 'created_at'
        this.reconstruction3d.historyQuery.sortOrder = order === 'ascending' ? 'asc' : 'desc'
      }
      this.reconstruction3d.historyQuery.page = 1
      this.loadReconstructionHistory()
    },

    /**
     * Load the single selected history record.
     *
     * Params:
     *   none
     */
    loadSelectedHistoryJob() {
      const selected = this.reconstruction3d.historySelected || []
      if (selected.length !== 1) {
        this.$message.warning(this.$t('sbfsem.messages.selectOneHistoryToLoad'))
        return
      }
      this.loadReconstructionFromJob(selected[0])
    },

    /**
     * Delete the selected history record directories in batch.
     *
     * Params:
     *   none
     */
    deleteSelectedHistoryJobs() {
      const selected = this.reconstruction3d.historySelected || []
      if (!selected.length) {
        return
      }
      const names = selected.map((item) => item.jobName)
      this.$confirm(this.$t('sbfsem.messages.confirmDeleteHistory', { count: names.length }), this.$t('sbfsem.messages.confirmDeleteHistoryTitle'), {
        confirmButtonText: this.$t('common.actions.delete') || this.$t('sbfsem.tabs.common.delete'),
        cancelButtonText: this.$t('common.actions.cancel'),
        type: 'warning'
      }).then(() => {
        this.reconstruction3d.historyDeleting = true
        return this.sbfsem.reconstruction.deleteJobs(names)
      }).then((response) => {
        const deleted = (response.data && response.data.deleted) || []
        this.$message.success(this.$t('sbfsem.messages.historyDeleted', { count: deleted.length }))
        if (deleted.includes(this.reconstruction3d.activeJobName)) {
          this.reconstruction3d.activeJobName = null
        }
        this.reconstruction3d.historySelected = []
        return this.loadReconstructionHistory()
      }).catch((error) => {
        if (error !== 'cancel' && error !== 'close') {
          this.$message.error(this.$t('sbfsem.messages.deleteFailed'))
        }
      }).finally(() => {
        this.reconstruction3d.historyDeleting = false
      })
    },

    /**
     * Compare the two selected history records.
     *
     * Params:
     *   none
     */
    compareSelectedHistoryJobs() {
      const selected = this.reconstruction3d.historySelected || []
      if (selected.length !== 2) {
        this.$message.warning(this.$t('sbfsem.messages.selectTwoHistoryToCompare'))
        return
      }
      const names = selected.map((item) => item.jobName)
      return this.sbfsem.reconstruction.compareJobs(names)
        .then((response) => {
          this.reconstruction3d.historyCompareResult = response.data
          this.reconstruction3d.historyCompareVisible = true
        })
        .catch(() => {
          this.$message.error(this.$t('sbfsem.messages.compareFailed'))
        })
    },

    /**
     * Format volume values in the comparison table.
     *
     * Params:
     *   value: volume
     */
    formatCompareVolume(value) {
      if (value == null || Number.isNaN(Number(value))) {
        return '—'
      }
      return Number(value).toFixed(2)
    },

    /**
     * Load the manifest from a history job and refresh the preview.
     *
     * Params:
     *   job: history job summary
     */
    loadReconstructionFromJob(job) {
      if (!job || !job.jobName) {
        return
      }
      this.reconstruction3d.historyLoadingJob = job.jobName
      this.sbfsem.reconstruction.getJobManifest(job.jobName)
        .then((response) => {
          const manifest = response.data
          this.reconstruction3d.lastResult = manifest
          this.reconstruction3d.activeJobName = job.jobName
          this.reconstruction3d.previewStale = false
          this.reconstruction3d.previewStaleReason = ''
          if (manifest.labelIds && manifest.labelIds.length) {
            this.reconstruction3d.labelIds = manifest.labelIds.slice()
          } else if (manifest.labelId) {
            this.reconstruction3d.labelIds = [manifest.labelId]
          }
          this.syncReconstructionLabel()
          this.initReconstructionLabelStyles()
          return this.loadLayerStackInfo(true)
        })
        .then(() => {
          this.refreshMainMeshViewer()
          this.resetStackAnimation()
          this.maybeAutoPlayStackPreview()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error) || this.$t('sbfsem.messages.loadHistoryFailed'))
        })
        .finally(() => {
          this.reconstruction3d.historyLoadingJob = ''
        })
    },

    /**
     * Format the history job time.
     *
     * Params:
     *   value: ISO time string
     */
    formatReconstructionJobTime(value) {
      if (!value) {
        return 'Unknown time'
      }
      const date = new Date(value)
      if (Number.isNaN(date.getTime())) {
        return value
      }
      return date.toLocaleString()
    },
  }
}

