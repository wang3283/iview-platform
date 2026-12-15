
export default {
  methods: {
refreshAlignmentCompare() {
      if (!this.stackInfo) {
        return
      }
      const roi = this.getOrthogonalRoi()
      this.orthogonal.position = Math.min(this.orthogonal.position, this.orthogonalPositionMax)
      this.alignmentCompareLoading = true
      this.alignmentCompare.rawLoaded = false
      this.alignmentCompare.alignedLoaded = !this.hasAlignmentTransforms
      this.alignmentCompare.rawUrl = ''
      this.alignmentCompare.alignedUrl = ''
      const baseParams = this.getOrthogonalDisplayParams()
      this.alignmentCompare.rawUrl = this.sbfsem.stack.buildOrthogonalPreviewUrl(
        this.orthogonal.axis,
        { ...baseParams, aligned: false },
        roi,
        this.orthogonal.position
      )
      if (this.hasAlignmentTransforms) {
        this.alignmentCompare.alignedUrl = this.sbfsem.stack.buildOrthogonalPreviewUrl(
          this.orthogonal.axis,
          { ...baseParams, aligned: true },
          roi,
          this.orthogonal.position
        )
      }
    },
finishAlignmentCompareLoading() {
      if (this.alignmentCompare.rawLoaded && this.alignmentCompare.alignedLoaded) {
        this.alignmentCompareLoading = false
      }
    },
handleAlignedChange() {
      if (this.displayParams.aligned && !this.hasAlignmentTransforms) {
        this.displayParams.aligned = false
        this.$message.warning(this.$t('sbfsem.messages.alignmentResultRequired'))
        return
      }
      const next = Boolean(this.displayParams.aligned)
      if (this.stackWritable === false) {
        this.displayParams.aligned = !next
        this.$message.warning(this.$t('common.demoReadonly.tip'))
        return
      }
      this.applyAlignedDisplayState(next)
      this.sbfsem.stack.setAlignmentEnabled(next)
        .then((response) => {
          this.alignmentInfo = response.data
        })
        .catch((error) => {
          this.displayParams.aligned = !next
          this.applyAlignedDisplayState(!next)
          if (!(error && error.__demoReadonlyBlocked)) {
            this.$message.error(this.getErrorMessage(error))
          }
        })
    },
    /**
     * Refresh segmentation state, preview and comparison image per the alignment switch
     * @param {boolean} aligned whether to show the aligned result
     */
applyAlignedDisplayState(aligned) {
      this.segment.useAligned = Boolean(aligned)
      if (this.isSegmentTabActive) {
        this.clearSam2Points()
        this.clearSam2RoughPrompt()
      }
      this.clearPrefetchCache()
      this.refreshPreview()
      this.refreshMaskPreview()
      if (this.alignmentCompare.rawUrl || this.alignmentCompare.alignedUrl) {
        this.refreshAlignmentCompare()
      }
      if (this.shouldSyncSegmentMask()) {
        this.$nextTick(() => {
          this.syncSegmentOverlayAfterLayout()
        })
      }
    },
computeAlignment() {
      this.startAlignmentJob(null, 'pairwise', 'full')
    },
computeSmartAlignment() {
      this.startAlignmentJob(null, 'smart', 'smart')
    },
runSelectedAlignmentCompute() {
      const method = this.alignmentComputeMethod || 'smart'
      if (method === 'smart') {
        this.computeSmartAlignment()
        return
      }
      this.startAlignmentJob(null, method, method)
    },
syncAlignmentManualShiftFromCurrent() {
      if (!this.hasAlignmentTransforms || !this.alignmentInfo.transforms[this.sliceIndex]) {
        this.alignmentManualShift.shiftX = 0
        this.alignmentManualShift.shiftY = 0
        return
      }
      const transform = this.alignmentInfo.transforms[this.sliceIndex]
      this.alignmentManualShift.shiftX = Number(transform.shiftX) || 0
      this.alignmentManualShift.shiftY = Number(transform.shiftY) || 0
    },
saveCurrentSliceAlignmentShift() {
      if (!this.hasAlignmentTransforms) {
        return
      }
      this.alignmentSaving = true
      this.sbfsem.stack.updateSliceAlignmentShift(
        this.sliceIndex,
        this.alignmentManualShift.shiftX,
        this.alignmentManualShift.shiftY
      )
        .then((response) => {
          this.alignmentInfo = response.data
          this.displayParams.aligned = true
          this.applyDisplayParams()
          this.refreshAlignmentCompare()
          this.$message.success(this.$t('sbfsem.messages.sliceShiftSaved', { slice: this.sliceIndex + 1 }))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.alignmentSaving = false
        })
    },
nudgeCurrentSliceAlignment(deltaX, deltaY) {
      this.alignmentManualShift.shiftX += Number(deltaX) || 0
      this.alignmentManualShift.shiftY += Number(deltaY) || 0
      this.saveCurrentSliceAlignmentShift()
    },
applyAlignmentGlobalOffset() {
      if (!this.hasAlignmentTransforms) {
        return
      }
      const offsetX = Number(this.alignmentGlobalOffset.offsetX) || 0
      const offsetY = Number(this.alignmentGlobalOffset.offsetY) || 0
      if (offsetX === 0 && offsetY === 0) {
        this.$message.info(this.$t('sbfsem.messages.offsetIsZero'))
        return
      }
      this.alignmentSaving = true
      this.sbfsem.stack.applyAlignmentOffset(offsetX, offsetY)
        .then((response) => {
          this.alignmentInfo = response.data
          this.alignmentGlobalOffset.offsetX = 0
          this.alignmentGlobalOffset.offsetY = 0
          this.syncAlignmentManualShiftFromCurrent()
          this.displayParams.aligned = true
          this.applyDisplayParams()
          this.refreshAlignmentCompare()
          this.$message.success(this.$t('sbfsem.messages.globalOffsetApplied'))
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.alignmentSaving = false
        })
    },
alignmentJobStorageKey() {
      const stackId = (this.stackInfo && this.stackInfo.stackId) || this.$route.params.stackId || ''
      return `emview_sbfsem_alignment_job_${stackId}`
    },
persistAlignmentJobToStorage(jobId) {
      if (!jobId || typeof window === 'undefined' || !window.localStorage) {
        return
      }
      window.localStorage.setItem(this.alignmentJobStorageKey(), String(jobId))
    },
readAlignmentJobFromStorage() {
      if (typeof window === 'undefined' || !window.localStorage) {
        return ''
      }
      return window.localStorage.getItem(this.alignmentJobStorageKey()) || ''
    },
clearAlignmentJobStorage() {
      if (typeof window === 'undefined' || !window.localStorage) {
        return
      }
      window.localStorage.removeItem(this.alignmentJobStorageKey())
    },
refreshAlignmentInfo() {
      if (!this.sbfsem) {
        return Promise.resolve()
      }
      return this.sbfsem.stack.getAlignment()
        .then((response) => {
          this.alignmentInfo = response.data || null
        })
    },
finishAlignmentApply() {
      if (!this.hasAlignmentTransforms) {
        return
      }
      this.displayParams.aligned = true
      this.segment.useAligned = true
      this.syncAlignmentManualShiftFromCurrent()
      this.$message.success(this.$t('sbfsem.alignmentJob.completed'))
      this.refreshAlignedPreviewCacheStatus()
      this.applyDisplayParams()
      this.refreshAlignmentCompare()
    },
handleAlignmentJobCompleted(job) {
      this.stopAlignmentPolling()
      this.alignmentJobType = ''
      this.alignmentJob.active = false
      this.clearAlignmentJobStorage()
      const alignment = job && job.alignment
      if (alignment && Array.isArray(alignment.transforms) && alignment.transforms.length) {
        this.alignmentInfo = alignment
        this.finishAlignmentApply()
        return Promise.resolve()
      }
      return this.refreshAlignmentInfo()
        .then(() => {
          if (this.hasAlignmentTransforms) {
            this.finishAlignmentApply()
          }
        })
    },
resumeAlignmentJobAfterLoad() {
      if (!this.sbfsem || !this.stackInfo) {
        return Promise.resolve()
      }
      return this.sbfsem.stack.listAlignmentJobs(5)
        .then((response) => {
          const data = response.data || {}
          let activeJob = data.activeJob || null
          const storedId = this.readAlignmentJobFromStorage()
          if (!activeJob && storedId) {
            activeJob = (data.jobs || []).find((item) => item.jobId === storedId) || null
          }
          if (activeJob && (activeJob.status === 'running' || activeJob.status === 'pending')) {
            this.resumeAlignmentJob(activeJob)
            return
          }
          this.clearAlignmentJobStorage()
          if (activeJob && activeJob.status === 'completed') {
            return this.handleAlignmentJobCompleted(activeJob)
          }
        })
        .catch(() => Promise.resolve())
    },
resumeAlignmentJob(activeJob) {
      if (!activeJob || !activeJob.jobId) {
        return
      }
      this.alignmentJobType = activeJob.alignmentJobType || activeJob.method || 'smart'
      this.updateAlignmentJob(activeJob)
      this.persistAlignmentJobToStorage(activeJob.jobId)
      this.stopAlignmentPolling()
      this.alignmentJobTimer = window.setInterval(() => {
        this.pollAlignmentJob()
      }, 1000)
      this.pollAlignmentJob()
    },
startAlignmentJob(roi, method, jobType) {
      this.stopAlignmentPolling()
      this.alignmentJobType = jobType
      this.alignmentJob = {
        active: true,
        jobId: '',
        status: 'running',
        percent: 0,
        current: 0,
        total: 1,
        message: 'Preparing computation'
      }
      this.sbfsem.stack.startAlignmentJob(Number(this.alignmentTargetWidth) || 512, roi, method)
        .then((response) => {
          this.updateAlignmentJob(response.data)
          this.alignmentJobType = jobType || response.data.alignmentJobType || method
          this.persistAlignmentJobToStorage(response.data.jobId)
          this.alignmentJobTimer = window.setInterval(() => {
            this.pollAlignmentJob()
          }, 1000)
          this.$message.info(this.$t('sbfsem.alignmentJob.backgroundHint'))
        })
        .catch((error) => {
          this.alignmentJobType = ''
          this.alignmentJob.active = false
          this.$message.error(this.getErrorMessage(error))
        })
    },
pollAlignmentJob() {
      if (!this.alignmentJob.jobId) {
        return
      }
      this.sbfsem.stack.getAlignmentJob(this.alignmentJob.jobId)
        .then((response) => {
          this.updateAlignmentJob(response.data)
          if (response.data.status === 'completed') {
            this.handleAlignmentJobCompleted(response.data)
          } else if (response.data.status === 'failed') {
            this.stopAlignmentPolling()
            this.alignmentJobType = ''
            this.alignmentJob.active = false
            this.clearAlignmentJobStorage()
            this.$message.error(response.data.error || this.$t('sbfsem.alignmentJob.failed'))
          }
        })
        .catch((error) => {
          const status = error && error.response && error.response.status
          if (status === 404) {
            this.refreshAlignmentInfo()
              .then(() => {
                if (this.hasAlignmentTransforms) {
                  this.handleAlignmentJobCompleted({ alignment: this.alignmentInfo })
                } else {
                  this.stopAlignmentPolling()
                  this.alignmentJobType = ''
                  this.alignmentJob.active = false
                  this.clearAlignmentJobStorage()
                }
              })
            return
          }
          this.stopAlignmentPolling()
          this.alignmentJobType = ''
          this.alignmentJob.active = false
          this.clearAlignmentJobStorage()
          this.$message.error(this.getErrorMessage(error))
        })
    },
updateAlignmentJob(job) {
      this.alignmentJob = {
        active: true,
        jobId: job.jobId || this.alignmentJob.jobId,
        status: job.status || 'running',
        percent: Number(job.percent || 0),
        current: Number(job.current || 0),
        total: Number(job.total || 1),
        message: job.message || ''
      }
    },
refreshAlignedPreviewCacheStatus () {
      if (!this.sbfsem || !this.stackInfo) {
        return Promise.resolve()
      }
      return this.sbfsem.stack.getAlignedPreviewCacheStatus(true)
        .then((response) => {
          const data = response.data || {}
          const status = data.status || {}
          this.alignedPreviewCache = {
            cachedSlices: Number(status.cachedSlices) || 0,
            sliceCount: Number(status.sliceCount) || 0,
            complete: Boolean(status.complete),
            building: Boolean(status.building),
            percent: Number(status.percent) || 0,
            message: status.message || '',
            buildStatus: status.buildStatus || 'idle'
          }
          if (status.building || (!status.complete && status.buildStatus === 'running')) {
            this.startAlignedPreviewCachePolling()
          } else {
            this.stopAlignedPreviewCachePolling()
          }
        })
        .catch(() => {
          this.stopAlignedPreviewCachePolling()
        })
    },
startAlignedPreviewCachePolling () {
      if (this.alignedPreviewCacheTimer) {
        return
      }
      this.alignedPreviewCacheTimer = window.setInterval(() => {
        if (!this.sbfsem || !this.stackInfo) {
          this.stopAlignedPreviewCachePolling()
          return
        }
        this.sbfsem.stack.getAlignedPreviewCacheStatus(false)
          .then((response) => {
            const status = (response.data && response.data.status) || {}
            this.alignedPreviewCache = {
              cachedSlices: Number(status.cachedSlices) || 0,
              sliceCount: Number(status.sliceCount) || 0,
              complete: Boolean(status.complete),
              building: Boolean(status.building),
              percent: Number(status.percent) || 0,
              message: status.message || '',
              buildStatus: status.buildStatus || 'idle'
            }
            if (!status.building && status.complete) {
              this.stopAlignedPreviewCachePolling()
            }
          })
          .catch(() => {
            this.stopAlignedPreviewCachePolling()
          })
      }, 3000)
    },
stopAlignedPreviewCachePolling () {
      if (this.alignedPreviewCacheTimer) {
        window.clearInterval(this.alignedPreviewCacheTimer)
        this.alignedPreviewCacheTimer = null
      }
    },
stopAlignmentPolling() {
      if (this.alignmentJobTimer) {
        window.clearInterval(this.alignmentJobTimer)
        this.alignmentJobTimer = null
      }
    },
resetAlignment() {
      this.sbfsem.stack.resetAlignment()
        .then((response) => {
          this.alignmentInfo = response.data
          this.displayParams.aligned = false
          this.alignmentCompare.rawUrl = ''
          this.alignmentCompare.alignedUrl = ''
          this.$message.success(this.$t('sbfsem.messages.alignmentReset'))
          this.applyDisplayParams()
        })
        .catch((error) => {
          this.$message.error(this.getErrorMessage(error))
        })
    },
  }
}
