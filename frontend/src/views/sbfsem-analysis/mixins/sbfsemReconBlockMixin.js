/**
 * Block view (volume brick): fetch/poll the brick, window contrast, background removal, sweep autoplay.
 * Methods are aggregated by sbfsemReconstructionMethodsMixin.
 */
export default {
  methods: {
    /**
     * Fetch the volume brick; for a large stack without cache the back end returns status=building, so poll until rawUrl is ready.
     *
     * Parameters:
     *   params: getVolumeBrick query parameters (preview / force_rebuild)
     * Returns:
     *   Promise<bricks>: brick meta containing rawUrl, or null on failure
     */
    fetchVolumeBrickUntilReady(params = {}) {
      const maxAttempts = 180
      const intervalMs = 2000
      let attempt = 0
      const poll = () => {
        attempt += 1
        return this.sbfsem.reconstruction.getVolumeBrick(params)
          .then((response) => {
            const brick = (response && response.data) || null
            if (!brick) {
              throw new Error(this.$t('sbfsem.viewer.block.empty'))
            }
            const status = String(brick.status || '')
            const building = status === 'building' || status === 'running' || status === 'pending'
            const failed = status === 'failed' || status === 'canceled'
            if (failed) {
              throw new Error(brick.error || brick.message || this.$t('sbfsem.viewer.block.buildFailed'))
            }
            if (building || !brick.rawUrl) {
              this.reconstruction3d.volumeBrickProgress = {
                jobId: brick.jobId || '',
                status: 'building',
                percent: Number(brick.percent || brick.current || 0),
                message: this.$t('sbfsem.viewer.block.building')
              }
              if (attempt >= maxAttempts) {
                throw new Error(this.$t('sbfsem.viewer.block.buildTimeout'))
              }
              return new Promise((resolve) => {
                window.setTimeout(() => resolve(poll()), intervalMs)
              })
            }
            this.reconstruction3d.volumeBrickProgress = {
              jobId: brick.jobId || '',
              status: 'completed',
              percent: 100,
              message: this.$t('sbfsem.viewer.block.ready')
            }
            return brick
          })
      }
      this.reconstruction3d.volumeBrickProgress = {
        jobId: '',
        status: 'loading',
        percent: 0,
        message: this.$t('sbfsem.viewer.block.requesting')
      }
      return poll()
    },
    /**
     * After the reconstruction ROI is saved/cleared, block mode rebuilds the volume brick with the new ROI.
     * The ROI XY applies to every slice within zMin-zMax; the back end brick fingerprint includes the ROI, so it is downsampled again.
     */
    refreshSbfsemBlockPreviewAfterRoiChange() {
      if (this.reconstruction3d.sbfsemDisplayMode !== 'block') {
        return Promise.resolve(null)
      }
      this.reconstruction3d.volumeBrick = null
      if (!this.isReconstructionTabActive) {
        return Promise.resolve(null)
      }
      return this.loadSbfsemBlockPreview()
    },
    /**
     * Block view: fetch the grayscale brick (no mask editing); uses the reconstruction ROI saved for the stack.
     */
    loadSbfsemBlockPreview(options = {}) {
      if (!this.sbfsem || !this.sbfsem.reconstruction) {
        return Promise.resolve(null)
      }
      const forceRebuild = Boolean(options && options.forceRebuild)
      const prep = this.reconstruction3d.reconstructionRoiDraftDirty
        ? this.ensureReconstructionRoiSavedForBuild()
        : Promise.resolve(true)
      return prep.then((saved) => {
        if (this.reconstruction3d.reconstructionRoiDraftDirty) {
          this.$message.warning(this.$t('sbfsem.viewer.block.roiUnsaved'))
          return null
        }
        if (!saved) {
          return null
        }
        const roi = this.reconstruction3d.reconstructionRoi
        if (
          roi &&
          roi.zMin != null &&
          roi.zMax != null &&
          Number(roi.zMin) === Number(roi.zMax)
        ) {
          this.$message.warning(this.$t('sbfsem.viewer.block.roiSingleLayer', {
            layer: Number(roi.zMin) + 1,
            max: this.maxSliceIndex
          }))
        }
        this.reconstruction3d.volumeBrick = null
        this.reconstruction3d.volumeLoading = true
        return this.fetchVolumeBrickUntilReady({
          preview: true,
          force_rebuild: forceRebuild
        })
          .then((brick) => {
            if (brick) {
              brick.clientCacheBust = Date.now()
              this.applySbfsemBlockContrastFromBrick(brick)
            }
            this.reconstruction3d.volumeBrick = brick
            return brick
          })
          .catch((error) => {
            const detail = (error && error.response && error.response.data && error.response.data.detail) ||
              (error && error.message) ||
              this.$t('sbfsem.viewer.block.failed')
            this.$message.warning(String(detail))
            return null
          })
          .finally(() => {
            this.reconstruction3d.volumeLoading = false
          })
      })
    },
    /**
     * Set the block window width according to the brick contrast mode:
     * - per_slice: data is already stretched per slice (p0.5-p99.5 + gamma) to 0-255; full window + opaque gain matches 2D
     * - global: still uses percentiles, but avoids p1=0 flattening the contrast to gray
     */
    applySbfsemBlockContrastFromBrick(brick) {
      const browse = this.reconstruction3d.blockBrowse
      if (!browse || !brick) {
        return
      }
      const mode = String(brick.contrastMode || '')
      const p = brick.percentiles || {}
      if (mode === 'per_slice_p1_p99') {
        browse.windowMin = 0
        browse.windowMax = 255
        browse.opacity = 1
        return
      }
      if (Number.isFinite(Number(p.p1)) || Number.isFinite(Number(p.p25))) {
        const dark = Number(p.p5 != null ? p.p5 : (p.p10 != null ? p.p10 : (p.p25 != null ? Number(p.p25) * 0.35 : 8)))
        browse.windowMin = Math.max(0, Math.round(Number.isFinite(dark) ? dark : 8))
        browse.windowMax = Math.min(
          255,
          Math.round(Number(p.p99 != null ? p.p99 : p.p95) || 245)
        )
        browse.opacity = 1
      }
    },
    /**
     * Manually reset the block window width to "match slice contrast".
     */
    matchSbfsemBlockSliceContrast() {
      const brick = this.reconstruction3d.volumeBrick
      if (!brick) {
        this.$message.warning(this.$t('sbfsem.viewer.block.loadFirst'))
        return
      }
      this.applySbfsemBlockContrastFromBrick(brick)
      if (String(brick.contrastMode || '') !== 'per_slice_p1_p99') {
        // Old brick / global normalization: still stretch the effective window as far as possible
        this.reconstruction3d.blockBrowse.windowMin = 0
        this.reconstruction3d.blockBrowse.windowMax = 255
        this.reconstruction3d.blockBrowse.opacity = 1
      }
      this.$message.success('Matched slice contrast')
    },
    /**
     * One-click background removal: raise the window lower limit so rays skip resin/cavities and only the first-hit tissue surface is shown.
     * The threshold prefers brick percentiles p10/p25, otherwise the empirical value 36.
     */
    applySbfsemBlockClearBackground() {
      const brick = this.reconstruction3d.volumeBrick
      const browse = this.reconstruction3d.blockBrowse
      if (!brick || !browse) {
        this.$message.warning(this.$t('sbfsem.viewer.block.loadFirst'))
        return
      }
      const p = brick.percentiles || {}
      let thr = 36
      if (Number.isFinite(Number(p.p10))) {
        thr = Math.round(Number(p.p10))
      } else if (Number.isFinite(Number(p.p25))) {
        thr = Math.round(Number(p.p25) * 0.55)
      } else if (Number.isFinite(Number(p.p5))) {
        thr = Math.round(Number(p.p5) + 8)
      }
      // After per_slice stretching, resin often falls in the low range; raise slightly to avoid residual gray haze
      if (String(brick.contrastMode || '') === 'per_slice_p1_p99') {
        thr = Math.max(thr, 28)
      }
      thr = Math.max(8, Math.min(120, thr))
      browse.windowMin = thr
      if (!(Number(browse.windowMax) > thr + 8)) {
        browse.windowMax = 255
      }
      browse.opacity = 1
      this.$message.success(`Background removed: window lower limit = ${thr} (drag the slider to fine-tune)`)
    },
    setSbfsemDisplayMode(mode) {
      const next = mode === 'mesh' ? 'mesh' : 'block'
      this.reconstruction3d.sbfsemDisplayMode = next
      if (next === 'block' && !this.hasSbfsemBlockPreview) {
        this.loadSbfsemBlockPreview()
      }
    },
    /**
     * Autoplay: rotation plus back-and-forth sweep.
     */
    toggleSbfsemBlockTour() {
      const browse = this.reconstruction3d.blockBrowse
      if (browse.playing) {
        this.stopSbfsemBlockTour()
        return
      }
      browse.playing = true
      browse.autoRotate = true
      let t = 0
      if (browse.playTimer) {
        window.clearInterval(browse.playTimer)
      }
      browse.playTimer = window.setInterval(() => {
        t += 1
        const phase = (t % 120) / 120
        const wave = phase < 0.5 ? phase * 2 : (1 - phase) * 2
        const thickness = 0.08 + wave * 0.55
        const center = 0.15 + wave * 0.55
        browse.slabMin = Math.max(0, center - thickness * 0.5)
        browse.slabMax = Math.min(1, center + thickness * 0.5)
      }, 80)
    },
    stopSbfsemBlockTour() {
      const browse = this.reconstruction3d.blockBrowse
      browse.playing = false
      browse.autoRotate = false
      if (browse.playTimer) {
        window.clearInterval(browse.playTimer)
        browse.playTimer = null
      }
    }
  }
}
