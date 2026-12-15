
export default {
  computed: {
hasAlignmentTransforms() {
      return Boolean(
        this.alignmentInfo &&
        Array.isArray(this.alignmentInfo.transforms) &&
        this.alignmentInfo.transforms.length > 0
      )
    },
currentAlignmentShiftText() {
      if (!this.hasAlignmentTransforms || !this.alignmentInfo.transforms[this.sliceIndex]) {
        return '-'
      }
      const transform = this.alignmentInfo.transforms[this.sliceIndex]
      return `X ${transform.shiftX || 0} px, Y ${transform.shiftY || 0} px`
    },
alignmentMaxShiftText() {
      if (!this.hasAlignmentTransforms) {
        return '-'
      }
      const maxX = Math.max(...this.alignmentInfo.transforms.map((item) => Math.abs(item.shiftX || 0)))
      const maxY = Math.max(...this.alignmentInfo.transforms.map((item) => Math.abs(item.shiftY || 0)))
      return `X ${maxX} px, Y ${maxY} px`
    },
alignmentPreviewShiftText() {
      if (!this.hasAlignmentTransforms || !this.stackInfo || !this.stackInfo.firstSlice) {
        return '-'
      }
      const imageWidth = this.stackInfo.firstSlice.width
      const maxX = Math.max(...this.alignmentInfo.transforms.map((item) => Math.abs(item.shiftX || 0)))
      const previewX = maxX / imageWidth * this.displayParams.maxWidth
      return this.$t('sbfsem.ws.alignmentPreviewShift', { px: previewX.toFixed(1) })
    },
alignmentMeanScore() {
      const quality = this.alignmentInfo && this.alignmentInfo.quality
      if (quality && quality.meanScore != null && Number(quality.scoreVersion) >= 2) {
        return Number(quality.meanScore)
      }
      if (!this.alignmentInfo || !Array.isArray(this.alignmentInfo.pairs) || !this.alignmentInfo.pairs.length) {
        return null
      }
      const scores = this.alignmentInfo.pairs.map((item) => Number(item.score || 0))
      // Old scores are often all 1.0; treat them as unreliable
      if (this.alignmentScoreSaturated) {
        return null
      }
      return scores.reduce((total, score) => total + score, 0) / scores.length
    },
alignmentScoreSaturated() {
      const quality = this.alignmentInfo && this.alignmentInfo.quality
      if (quality && Number(quality.scoreVersion) >= 2) {
        return false
      }
      const pairs = (this.alignmentInfo && this.alignmentInfo.pairs) || []
      if (pairs.length < 3) {
        return false
      }
      const scores = pairs.map((item) => Number(item.score || 0))
      const minScore = Math.min(...scores)
      const maxScore = Math.max(...scores)
      return minScore >= 0.999 && maxScore <= 1.001
    },
alignmentJumpStats() {
      const quality = this.alignmentInfo && this.alignmentInfo.quality
      if (quality && quality.largeJumpCount != null && Number(quality.scoreVersion) >= 2) {
        return {
          largeJumpCount: Number(quality.largeJumpCount) || 0,
          maxPairStep: Number(quality.maxPairStep) || 0,
          minScore: quality.minScore == null ? null : Number(quality.minScore),
          lowScoreRatio: quality.lowScoreRatio == null ? null : Number(quality.lowScoreRatio)
        }
      }
      const transforms = (this.alignmentInfo && this.alignmentInfo.transforms) || []
      let largeJumpCount = 0
      let maxPairStep = 0
      for (let index = 1; index < transforms.length; index += 1) {
        const prev = transforms[index - 1] || {}
        const curr = transforms[index] || {}
        const dx = (Number(curr.shiftX) || 0) - (Number(prev.shiftX) || 0)
        const dy = (Number(curr.shiftY) || 0) - (Number(prev.shiftY) || 0)
        const mag = Math.hypot(dx, dy)
        if (mag > maxPairStep) {
          maxPairStep = mag
        }
        if (mag >= 20) {
          largeJumpCount += 1
        }
      }
      return {
        largeJumpCount,
        maxPairStep,
        minScore: null,
        lowScoreRatio: null
      }
    },
alignmentMeanScoreText() {
      if (this.alignmentScoreSaturated) {
        return this.$t('sbfsem.ws.alignmentNeedRecalc')
      }
      if (this.alignmentMeanScore === null) {
        return '-'
      }
      return this.alignmentMeanScore.toFixed(3)
    },
alignmentJumpStatsText() {
      const stats = this.alignmentJumpStats
      if (!stats) {
        return '-'
      }
      return this.$t('sbfsem.ws.alignmentJumpStats', {
        count: stats.largeJumpCount,
        max: stats.maxPairStep.toFixed(0)
      })
    },
alignmentBreaks() {
      // Breakpoints identified during alignment (discontinuous adjacent slices); toSlice is the 0-based first slice of the new segment
      const list = this.alignmentInfo && this.alignmentInfo.breaks
      return Array.isArray(list) ? list : []
    },
alignmentBreaksUnverified() {
      // Breakpoints from the old algorithm with no post-alignment image similarity are unverified and require re-alignment
      return !!(this.alignmentInfo && this.alignmentInfo.breaksUnverified)
    },
alignmentSuspectSlices() {
      const list = this.alignmentInfo && this.alignmentInfo.suspectSlices
      return Array.isArray(list) ? list : []
    },
alignmentBreakMarks() {
      // Mark breakpoints on the browse slider: key is the UI slice number (1-based) = first slice of the new segment
      const marks = {}
      // Unverified breakpoints left by the old algorithm are not marked on the slider, to avoid misleading
      if (this.alignmentBreaksUnverified) {
        return marks
      }
      this.alignmentBreaks.forEach((item) => {
        marks[Number(item.toSlice) + 1] = {
          label: '|',
          style: { color: '#d97706', fontWeight: '700' }
        }
      })
      return marks
    },
alignmentBreakText() {
      // For the Browse / 3D pages: breakpoint positions and suspected bad slices (both UI slice numbers, 1-based)
      if (!this.alignmentBreaks.length && !this.alignmentSuspectSlices.length) {
        return ''
      }
      const parts = []
      if (this.alignmentBreaksUnverified) {
        // Breakpoints of old results are unverified: prompt re-alignment before segment-wise alignment; do not claim "aligned by segment"
        const text = this.alignmentBreaks
          .map((item) => `${Number(item.fromSlice) + 1}/${Number(item.toSlice) + 1}`)
          .join(', ')
        parts.push(this.$t('sbfsem.ws.alignmentBreaksUnverified', { list: text }))
      } else if (this.alignmentBreaks.length) {
        const text = this.alignmentBreaks
          .map((item) => `${Number(item.fromSlice) + 1}/${Number(item.toSlice) + 1}`)
          .join(', ')
        parts.push(this.$t('sbfsem.ws.alignmentBreaks', { list: text }))
      }
      if (this.alignmentSuspectSlices.length) {
        const text = this.alignmentSuspectSlices.map((index) => Number(index) + 1).join(', ')
        parts.push(this.$t('sbfsem.ws.alignmentSuspect', { list: text }))
      }
      return parts.join(' ')
    },
alignmentQualityType() {
      // Do not show "done" hints while computation is in progress
      if (this.isAlignmentJobRunning) {
        return 'info'
      }
      if (!this.hasAlignmentTransforms || !this.isAlignmentResultComplete) {
        return 'info'
      }
      const stats = this.alignmentJumpStats
      if (stats.largeJumpCount >= 5 || stats.maxPairStep >= 80) {
        return 'warning'
      }
      if (this.alignmentMeanScore !== null && this.alignmentMeanScore < 0.25) {
        return 'warning'
      }
      if (stats.lowScoreRatio != null && stats.lowScoreRatio >= 0.2) {
        return 'warning'
      }
      return 'success'
    },
isAlignmentResultComplete() {
      if (!this.hasAlignmentTransforms || !this.stackInfo) {
        return false
      }
      const transformCount = this.alignmentInfo.transforms.length
      const sliceCount = Number(this.stackInfo.sliceCount) || 0
      return sliceCount > 0 && transformCount >= sliceCount
    },
alignmentQualityText() {
      // Task in progress (including a progress bar still at running): do not show "alignment completed"
      if (
        this.isAlignmentJobRunning ||
        (this.alignmentJob && this.alignmentJob.active && this.alignmentJob.status === 'running')
      ) {
        return ''
      }
      if (!this.hasAlignmentTransforms) {
        return ''
      }
      if (!this.isAlignmentResultComplete) {
        return this.$t('sbfsem.ws.alignmentIncomplete')
      }
      const stats = this.alignmentJumpStats
      const jumpHint = this.$t('sbfsem.ws.alignmentJumpHint', {
        count: stats.largeJumpCount,
        max: stats.maxPairStep.toFixed(0)
      })
      if (this.alignmentScoreSaturated) {
        return this.$t('sbfsem.ws.alignmentCompletedSaturated', { jumpHint })
      }
      if (stats.largeJumpCount >= 5 || stats.maxPairStep >= 80) {
        return this.$t('sbfsem.ws.alignmentCompletedLargeJump', { jumpHint })
      }
      if (this.alignmentMeanScore !== null && this.alignmentMeanScore < 0.25) {
        return this.$t('sbfsem.ws.alignmentLowConfidence')
      }
      if (stats.lowScoreRatio != null && stats.lowScoreRatio >= 0.2) {
        return this.$t('sbfsem.ws.alignmentLowScoreRatio', {
          pct: (stats.lowScoreRatio * 100).toFixed(0)
        })
      }
      return this.$t('sbfsem.ws.alignmentCompleted', { jumpHint })
    },
alignmentProgressStatus() {
      if (this.alignmentJob.status === 'completed') {
        return 'success'
      }
      if (this.alignmentJob.status === 'failed') {
        return 'exception'
      }
      return ''
    },
isAlignmentJobRunning() {
      return Boolean(this.alignmentJobType) || (
        this.alignmentJob
        && this.alignmentJob.active
        && (this.alignmentJob.status === 'running' || this.alignmentJob.status === 'pending')
      )
    },
alignmentJobTypeLabel() {
      if (this.alignmentJobType === 'smart') {
        return this.$t('sbfsem.ws.alignmentJobSmart')
      }
      if (this.alignmentJobType === 'pairwise-gradient') {
        return this.$t('sbfsem.ws.alignmentJobPairwise')
      }
      if (this.alignmentJobType === 'reference-gradient') {
        return this.$t('sbfsem.ws.alignmentJobReference')
      }
      if (this.alignmentJobType === 'full') {
        return this.$t('sbfsem.ws.alignmentJobFull')
      }
      return this.$t('sbfsem.ws.alignmentJobRunning')
    },
alignmentMethodText() {
      if (!this.alignmentInfo || !this.alignmentInfo.method) {
        return '-'
      }
      const methodMap = {
        'reference-gradient': this.$t('sbfsem.ws.alignmentMethodReference'),
        'pairwise-gradient': this.$t('sbfsem.ws.alignmentMethodPairwise'),
        'phase-correlation-translation': this.$t('sbfsem.ws.alignmentMethodPhase'),
        'roi-phase-correlation-translation': this.$t('sbfsem.ws.alignmentMethodRoiPhase')
      }
      return methodMap[this.alignmentInfo.method] || this.alignmentInfo.method
    },
  }
}
