
export default {
  methods: {
loadStack(allowRetry = true) {
      this.loading = true
      return this.sbfsem.stack.getStack()
        .then((response) => {
          this.stackInfo = response.data
          if (typeof this.syncStackMetadataFromStackInfo === 'function') {
            this.syncStackMetadataFromStackInfo()
          }
          this.alignmentInfo = response.data.alignment || null
          // Fast browsing defaults to unaligned L1 static JPEG; aligned preview needs TIFF decoding and is enabled manually
          if (this.displayParams.aligned && !this.hasAlignmentTransforms) {
            this.displayParams.aligned = false
          }
          this.sliceIndex = 0
          // Apply ?slice= from the address bar once stack info is ready
          this.applyRouteSliceQuery()
          this.normalizeRoi()
          this.refreshPreview()
          this.loadSegmentationMeta()
          this.selectedSliceRows = []
          this.$nextTick(() => {
            this.syncSliceTableCurrentRow()
          })
          this.refreshAlignedPreviewCacheStatus()
          this.resumeAlignmentJobAfterLoad()
        })
        .catch((error) => {
          const status = error && error.response && error.response.status
          if (allowRetry && (status === 502 || status === 503)) {
            window.setTimeout(() => {
              this.loadStack(false)
            }, 1500)
            return
          }
          this.$message.error(this.getErrorMessage(error))
        })
        .finally(() => {
          this.loading = false
        })
    },
getPreviewCacheWidth() {
      const cache = this.stackInfo && this.stackInfo.previewCache
      if (cache && cache.width) {
        return cache.width
      }
      return 1024
    },
matchesDefaultBrowsePreviewParams(params) {
      if (!params || params.aligned) {
        return false
      }
      if (this.$api && this.$api.sbfsem && typeof this.$api.sbfsem.canUseStaticPreview === 'function') {
        return this.$api.sbfsem.canUseStaticPreview(params, this.getPreviewCacheWidth())
      }
      return false
    },
canUseStaticSlicePreview(params, sliceIndex = null) {
      const cache = this.stackInfo && this.stackInfo.previewCache
      if (!cache || !cache.available) {
        return false
      }
      // While the preview cache is incomplete, only slices below cachedSlices use static direct links (pre-generated, incrementing from 0)
      if (cache.complete === false) {
        const index = sliceIndex == null ? this.sliceIndex : Number(sliceIndex)
        if (!Number.isFinite(index) || index >= Number(cache.cachedSlices || 0)) {
          return false
        }
      }
      return this.matchesDefaultBrowsePreviewParams(params)
    },
getImageRowBySliceIndex(sliceIndex) {
      const rows = (this.stackInfo && this.stackInfo.imageRows) || []
      return rows.find((row) => Number(row.sliceIndex) === Number(sliceIndex)) || null
    },
getCurrentImageRow() {
      return this.getImageRowBySliceIndex(this.sliceIndex)
    },
canUseDisplayUrlPreview(params, sliceIndex = null) {
      if (!this.matchesDefaultBrowsePreviewParams(params)) {
        return false
      }
      const index = sliceIndex == null ? this.sliceIndex : Number(sliceIndex)
      const row = this.getImageRowBySliceIndex(index)
      return Boolean(row && row.displayUrl)
    },
getViewerPreviewCoordSize() {
      if (this.viewerPreviewNaturalWidth && this.viewerPreviewNaturalHeight) {
        return {
          width: this.viewerPreviewNaturalWidth,
          height: this.viewerPreviewNaturalHeight
        }
      }
      if (this.segment.maskWidth && this.segment.maskHeight) {
        return {
          width: this.segment.maskWidth,
          height: this.segment.maskHeight
        }
      }
      return this.getSegmentImageSize()
    },
buildSlicePreviewUrl(sliceIndex, params, options = {}) {
      const row = this.getImageRowBySliceIndex(sliceIndex)
      if (
        options.useDisplayUrl !== false
        && this.canUseDisplayUrlPreview(params, sliceIndex)
        && row
        && row.displayUrl
      ) {
        return row.displayUrl
      }
      const cacheWidth = this.getPreviewCacheWidth()
      const useStatic = options.useStatic !== false && this.canUseStaticSlicePreview(params, sliceIndex)
      const aligned = Boolean(params.aligned)
      return this.sbfsem.stack.buildPreviewUrl(sliceIndex, params, {
        cacheWidth,
        useStatic,
        aligned,
        bustCache: options.bustCache === true
      })
    },
refreshPreview() {
      if (!this.stackInfo) {
        return
      }
      if (this.displayParams.high <= this.displayParams.low) {
        this.$message.warning(this.$t('sbfsem.messages.highPercentileMustExceedLow'))
        return
      }
      const params = this.getPreviewParams()
      const targetSlice = this.sliceIndex
      this.previewSliceRequest = targetSlice
      this.previewGeneration = (this.previewGeneration || 0) + 1
      this.previewRefreshing = true
      if (this.shouldUseSegmentOverlay()) {
        this.previewUrl = this.sbfsem.segmentation.buildOverlayUrl(targetSlice, {
          maxWidth: params.maxWidth,
          low: params.low,
          high: params.high,
          gamma: params.gamma,
          sharpen: params.sharpen,
          mode: params.mode,
          aligned: params.aligned
        })
      } else {
        this.previewUrl = this.buildSlicePreviewUrl(targetSlice, params)
      }
      this.prefetchAdjacentSlices(targetSlice, params)
    },
scheduleSliceRefresh() {
      if (this.sliceRefreshTimer) {
        window.clearTimeout(this.sliceRefreshTimer)
      }
      this.sliceRefreshTimer = window.setTimeout(() => {
        this.sliceRefreshTimer = null
        this.refreshPreview()
      }, 40)
    },
flushSliceRefresh() {
      if (this.sliceRefreshTimer) {
        window.clearTimeout(this.sliceRefreshTimer)
        this.sliceRefreshTimer = null
      }
      this.refreshPreview()
    },
scheduleDisplayRefresh() {
      if (!this.stackInfo || this.playing) {
        return
      }
      if (this.displayRefreshTimer) {
        window.clearTimeout(this.displayRefreshTimer)
      }
      this.displayRefreshTimer = window.setTimeout(() => {
        this.refreshPreview()
      }, 250)
    },
getPreviewParams() {
      return {
        ...this.displayParams,
        aligned: this.getPreviewAlignedState(),
        maxWidth: this.playing
          ? Math.min(this.displayParams.maxWidth, this.playbackMaxWidth)
          : this.displayParams.maxWidth
      }
    },
getPreviewAlignedState() {
      if (!this.hasAlignmentTransforms) {
        return false
      }
      return Boolean(this.displayParams.aligned)
    },
getMaskAlignedOptions() {
      return {
        aligned: Boolean(this.getPreviewAlignedState())
      }
    },
buildSegmentMaskUrl(sliceIndex) {
      return this.sbfsem.segmentation.buildMaskUrl(sliceIndex, this.getMaskAlignedOptions())
    },
buildSegmentMaskSyncKey(sliceIndex) {
      const aligned = this.getPreviewAlignedState() ? '1' : '0'
      return `${sliceIndex}:${aligned}`
    },
rememberLoadedMaskSnapshot(sliceIndex) {
      const painter = this.segmentPainterRef()
      if (!painter || typeof painter.countForegroundPixels !== 'function') {
        return
      }
      const snapshot = typeof painter.exportLabelSnapshot === 'function'
        ? painter.exportLabelSnapshot()
        : null
      const labelSet = new Set()
      if (snapshot) {
        snapshot.forEach((value) => {
          if (value) {
            labelSet.add(value)
          }
        })
      }
      this.segment.loadedMaskSlice = sliceIndex
      this.segment.loadedMaskAligned = this.getPreviewAlignedState()
      this.segment.loadedMaskForeground = painter.countForegroundPixels()
      this.segment.loadedMaskLabelIds = Array.from(labelSet).sort((a, b) => a - b)
    },
shouldBlockUnsafeMaskSave(painter) {
      if (!painter || this.sliceIndex !== this.segment.loadedMaskSlice) {
        return false
      }
      if (this.getPreviewAlignedState() !== this.segment.loadedMaskAligned) {
        return true
      }
      const loadedForeground = this.segment.loadedMaskForeground || 0
      const currentForeground = painter.countForegroundPixels()
      if (loadedForeground > 300 && currentForeground < loadedForeground * 0.25) {
        return true
      }
      return false
    },
prefetchAdjacentSlices(sliceIndex, params) {
      if (!this.stackInfo) {
        return
      }
      const sliceCount = Number(this.stackInfo.sliceCount) || 0
      const wideStack = sliceCount > 300
      const offsets = this.playing
        ? (wideStack ? [-4, -3, -2, -1, 1, 2, 3, 4] : [-2, -1, 1, 2])
        : [-1, 1, -2, 2]
      offsets.forEach((offset) => {
        const targetIndex = sliceIndex + offset
        if (targetIndex < 0 || targetIndex > this.maxSliceIndex) {
          return
        }
        const cacheKey = this.buildPrefetchKey(targetIndex, params)
        if (this.prefetchCache[cacheKey]) {
          return
        }
        this.prefetchCache[cacheKey] = true
        const image = new Image()
        image.src = this.buildSlicePreviewUrl(targetIndex, params)
      })
    },
buildPrefetchKey(sliceIndex, params) {
      return [
        sliceIndex,
        params.maxWidth,
        params.low,
        params.high,
        params.gamma,
        params.sharpen,
        params.mode,
        params.aligned
      ].join('|')
    },
clearPrefetchCache() {
      this.prefetchCache = {}
    },
applyDisplayParams() {
      this.clearPrefetchCache()
      this.refreshPreview()
      if (this.alignmentCompare.rawUrl || this.alignmentCompare.alignedUrl) {
        this.refreshAlignmentCompare()
      }
    },
resetDisplayParams() {
      this.displayParams.maxWidth = 1000
      this.displayParams.orthogonalMaxWidth = 1200
      this.displayParams.orthogonalMaxSlices = 36
      this.displayParams.low = 0.5
      this.displayParams.high = 99.5
      this.displayParams.gamma = 0.95
      this.displayParams.sharpen = 0.1
      this.displayParams.mode = 'local'
      this.applyDisplayParams()
    },
getOrthogonalDisplayParams() {
      return {
        ...this.displayParams,
        maxWidth: this.displayParams.orthogonalMaxWidth,
        maxSlices: this.displayParams.orthogonalMaxSlices
      }
    },
handleImageLoad(event) {
      const generation = event && event.target && event.target.dataset
        ? Number(event.target.dataset.previewGeneration)
        : NaN
      if (Number.isFinite(generation) && generation !== this.previewGeneration) {
        return
      }
      if (this.previewSliceRequest !== this.sliceIndex) {
        return
      }
      const target = event && event.target
      if (target && target.naturalWidth && target.naturalHeight) {
        this.viewerPreviewNaturalWidth = target.naturalWidth
        this.viewerPreviewNaturalHeight = target.naturalHeight
      }
      this.loading = false
      this.previewRefreshing = false
      if (this.shouldSyncSegmentMask()) {
        this.syncSegmentOverlayAfterLayout()
      } else {
        this.bumpViewerImageLayout()
      }
      if (this.playing) {
        this.playbackPendingAdvance = false
        this.scheduleNextPlaybackFrame()
      }
    },
handleImageError(event) {
      const failedUrl = event && event.target ? event.target.src : ''
      if (failedUrl && failedUrl !== this.previewUrl) {
        return
      }
      if (this.previewSliceRequest !== this.sliceIndex) {
        return
      }
      const params = this.getPreviewParams()
      const fallbackUrl = this.buildSlicePreviewUrl(this.sliceIndex, params, {
        useStatic: false,
        bustCache: true
      })
      if (
        failedUrl
        && (
          failedUrl.includes('/media/sbfsem/')
          || (this.getCurrentImageRow() && this.getCurrentImageRow().displayUrl === failedUrl)
        )
        && fallbackUrl
        && fallbackUrl !== this.previewUrl
      ) {
        this.previewGeneration = (this.previewGeneration || 0) + 1
        this.previewRefreshing = true
        this.previewUrl = fallbackUrl
        return
      }
      this.previewRefreshing = false
      if (this.playing) {
        this.playbackPendingAdvance = false
        this.scheduleNextPlaybackFrame()
      }
      this.$message.error(this.$t('sbfsem.messages.slicePreviewLoadFailed'))
    },
handleOrthogonalLoad() {
      this.orthogonalLoading = false
    },
handleOrthogonalError() {
      this.orthogonalLoading = false
      this.$message.error(this.$t('sbfsem.messages.orthogonalViewLoadFailed'))
    },
handleCompareRawLoad() {
      this.alignmentCompare.rawLoaded = true
      this.finishAlignmentCompareLoading()
    },
handleCompareAlignedLoad() {
      this.alignmentCompare.alignedLoaded = true
      this.finishAlignmentCompareLoading()
    },
handleCompareError() {
      this.alignmentCompareLoading = false
      this.$message.error(this.$t('sbfsem.messages.orthogonalCompareLoadFailed'))
    },
getErrorMessage(error) {
      if (!error) {
        return this.$t('sbfsem.messages.operationFailed')
      }
      if (typeof error === 'string') {
        return error
      }
      const message = typeof error.message === 'string' ? error.message.trim() : ''
      if (message && message !== 'Network Error') {
        return message
      }
      const data = error.response && error.response.data
      if (data) {
        if (data.detail) {
          return typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
        }
        if (data.message) {
          return data.message
        }
      }
      return this.$t('sbfsem.messages.operationFailed')
    },
  }
}
