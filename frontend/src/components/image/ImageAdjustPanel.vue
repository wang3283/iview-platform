<template>
  <div class="image-adjust-panel">
    <svg class="adjust-svg-defs" width="0" height="0" aria-hidden="true" focusable="false">
      <filter :id="filterId" color-interpolation-filters="sRGB">
        <feComponentTransfer>
          <feFuncR type="table" :tableValues="tableValues" />
          <feFuncG type="table" :tableValues="tableValues" />
          <feFuncB type="table" :tableValues="tableValues" />
        </feComponentTransfer>
      </filter>
    </svg>

    <div class="adjust-head">
      <span class="adjust-title">{{ $t('imageDb.detailPage.adjustTitle') }}</span>
      <span class="adjust-hint em-muted">{{ $t('imageDb.detailPage.adjustHint') }}</span>
      <span v-if="extraHint" class="adjust-hint em-muted">{{ extraHint }}</span>
    </div>

    <div class="adjust-body">
      <div class="adjust-hist">
        <canvas
          ref="histCanvas"
          class="hist-canvas"
          :width="HIST_W"
          :height="HIST_H"
        />
        <div v-if="histError" class="hist-error em-muted">{{ $t('imageDb.detailPage.adjustHistUnavailable') }}</div>
        <div class="hist-stats em-muted">
          <span v-if="histStats">{{ $t('imageDb.detailPage.adjustStats', histStats) }}</span>
        </div>
        <div class="adjust-auto-row">
          <el-button size="small" type="primary" plain :disabled="!histReady" @click="onAutoContrast">
            {{ $t('imageDb.detailPage.adjustAutoContrast') }}
          </el-button>
          <el-button size="small" type="primary" plain :disabled="!histReady" @click="onAutoBrightness">
            {{ $t('imageDb.detailPage.adjustAutoBrightness') }}
          </el-button>
          <el-button size="small" type="primary" :disabled="!histReady" @click="onAutoAll">
            {{ $t('imageDb.detailPage.adjustAutoAll') }}
          </el-button>
        </div>
      </div>

      <div class="adjust-controls">
        <div class="adjust-row">
          <span class="adjust-label">{{ $t('imageDb.detailPage.adjustBlack') }}</span>
          <el-slider
            v-model="params.black"
            :min="0"
            :max="254"
            :step="1"
            show-input
            input-size="small"
            class="adjust-slider"
            @input="onBlackInput"
          />
        </div>
        <div class="adjust-row">
          <span class="adjust-label">{{ $t('imageDb.detailPage.adjustWhite') }}</span>
          <el-slider
            v-model="params.white"
            :min="1"
            :max="255"
            :step="1"
            show-input
            input-size="small"
            class="adjust-slider"
            @input="onWhiteInput"
          />
        </div>
        <div class="adjust-row">
          <span class="adjust-label">{{ $t('imageDb.detailPage.brightness') }}</span>
          <el-slider
            v-model="params.brightness"
            :min="-100"
            :max="100"
            :step="1"
            show-input
            input-size="small"
            class="adjust-slider"
          />
        </div>
        <div class="adjust-row">
          <span class="adjust-label">{{ $t('imageDb.detailPage.contrast') }}</span>
          <el-slider
            v-model="params.contrast"
            :min="-100"
            :max="100"
            :step="1"
            show-input
            input-size="small"
            class="adjust-slider"
          />
        </div>
        <div class="adjust-row">
          <span class="adjust-label">Gamma</span>
          <el-slider
            v-model="params.gamma"
            :min="0.3"
            :max="3"
            :step="0.01"
            show-input
            input-size="small"
            class="adjust-slider"
          />
        </div>
        <div class="adjust-row adjust-row--actions">
          <el-checkbox v-model="params.invert" size="small">{{ $t('imageDb.detailPage.adjustInvert') }}</el-checkbox>
          <div class="adjust-actions-right">
            <el-button size="small" :disabled="isDefault" @click="onReset">
              {{ $t('imageDb.detailPage.adjustReset') }}
            </el-button>
            <el-button v-if="showExport" size="small" :disabled="isDefault || !imgReady" :loading="exporting" @click="onExport">
              {{ $t('imageDb.detailPage.adjustExport') }}
            </el-button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import {
  ADJUST_DEFAULTS,
  isDefaultAdjust,
  buildTableValues,
  buildLut,
  computeHistogram,
  autoLevels,
  autoGamma,
  renderAdjustedBlob
} from '../../utils/imageAdjust.js'

let panelSeq = 0

export default {
  name: 'ImageAdjustPanel',
  props: {
    /** URL of the displayed image (must be same-origin to read pixels for the histogram) */
    imageUrl: { type: String, default: '' },
    /** Export file name prefix */
    imageName: { type: String, default: '' },
    /** Keep parameters when the image changes (annotation page labels a batch of images in a row) */
    keepParams: { type: Boolean, default: false },
    /** Whether to show "Download adjusted PNG" */
    showExport: { type: Boolean, default: true },
    /** Extra note (the annotation page uses it to explain that SAM still saves in original-image coordinates) */
    extraHint: { type: String, default: '' }
  },
  emits: ['update:filter', 'update:params'],
  data () {
    panelSeq += 1
    return {
      HIST_W: 256,
      HIST_H: 72,
      filterId: `emview-img-adjust-${panelSeq}`,
      params: { ...ADJUST_DEFAULTS },
      bins: null,
      histTotal: 0,
      histError: false,
      imgReady: false,
      exporting: false,
      sourceImg: null
    }
  },
  computed: {
    isDefault () {
      return isDefaultAdjust(this.params)
    },
    tableValues () {
      return buildTableValues(this.params)
    },
    histReady () {
      return !!(this.bins && this.histTotal)
    },
    /** Median gray level of the original image and its 0.35%/99.65% range, to judge whether the image is dark/gray */
    histStats () {
      if (!this.histReady) return null
      const lv = autoLevels(this.bins)
      let acc = 0
      let median = 0
      const half = this.histTotal / 2
      for (let i = 0; i < 256; i++) {
        acc += this.bins[i]
        if (acc >= half) {
          median = i
          break
        }
      }
      return { median, low: lv.black, high: lv.white }
    }
  },
  watch: {
    imageUrl: {
      immediate: true,
      handler (url) {
        if (!this.keepParams) {
          this.params = { ...ADJUST_DEFAULTS }
        }
        this.loadSource(url)
      }
    },
    params: {
      deep: true,
      handler () {
        this.emitFilter()
        this.drawHistogram()
      }
    }
  },
  mounted () {
    this.emitFilter()
    this.drawHistogram()
  },
  beforeUnmount () {
    this.$emit('update:filter', '')
    this.$emit('update:params', null)
  },
  methods: {
    /**
     * Send the current parameters to the parent: CSS filter (for <img>) and a parameter copy (for canvas); empty string / null for default parameters
     */
    emitFilter () {
      this.$emit('update:filter', this.isDefault ? '' : `url(#${this.filterId})`)
      this.$emit('update:params', this.isDefault ? null : { ...this.params })
    },
    /**
     * Load the image and compute the histogram
     * @param {string} url image URL
     */
    loadSource (url) {
      this.bins = null
      this.histTotal = 0
      this.histError = false
      this.imgReady = false
      this.sourceImg = null
      if (!url) {
        this.drawHistogram()
        return
      }
      const img = new Image()
      img.decoding = 'async'
      img.onload = () => {
        if (url !== this.imageUrl) return
        this.sourceImg = img
        this.imgReady = true
        try {
          const h = computeHistogram(img)
          this.bins = h.bins
          this.histTotal = h.total
        } catch (e) {
          this.histError = true
        }
        this.drawHistogram()
      }
      img.onerror = () => {
        if (url !== this.imageUrl) return
        this.histError = true
        this.drawHistogram()
      }
      img.src = url
    },
    /**
     * Draw the histogram (square-root vertical axis), the adjusted curve and the black/white point markers
     */
    drawHistogram () {
      const canvas = this.$refs.histCanvas
      if (!canvas) return
      const ctx = canvas.getContext('2d')
      const W = this.HIST_W
      const H = this.HIST_H
      const css = getComputedStyle(canvas)
      const barColor = css.getPropertyValue('--em-text-secondary').trim() || '#8a94a6'
      const curveColor = css.getPropertyValue('--em-color-primary').trim() || '#3b82f6'
      const markColor = css.getPropertyValue('--em-color-warning').trim() || '#d97706'
      ctx.clearRect(0, 0, W, H)
      if (this.bins) {
        let max = 0
        for (let i = 3; i < 253; i++) {
          if (this.bins[i] > max) max = this.bins[i]
        }
        const scale = max > 0 ? (H - 2) / Math.sqrt(max) : 0
        ctx.fillStyle = barColor
        ctx.globalAlpha = 0.55
        for (let i = 0; i < 256; i++) {
          const bh = Math.min(H - 2, Math.sqrt(this.bins[i]) * scale)
          ctx.fillRect(i, H - bh, 1, bh)
        }
        ctx.globalAlpha = 1
      }
      const lut = buildLut(this.params)
      ctx.strokeStyle = curveColor
      ctx.lineWidth = 1.5
      ctx.beginPath()
      for (let i = 0; i < 256; i++) {
        const y = H - 1 - (lut[i] / 255) * (H - 2)
        if (i === 0) ctx.moveTo(i, y)
        else ctx.lineTo(i, y)
      }
      ctx.stroke()
      ctx.strokeStyle = markColor
      ctx.lineWidth = 1
      ;[this.params.black, this.params.white].forEach((x) => {
        ctx.beginPath()
        ctx.moveTo(x + 0.5, 0)
        ctx.lineTo(x + 0.5, H)
        ctx.stroke()
      })
    },
    /**
     * The black point cannot exceed the white point
     * @param {number} val new black point
     */
    onBlackInput (val) {
      if (val >= this.params.white) {
        this.params.white = Math.min(255, val + 1)
      }
    },
    /**
     * The white point cannot be below the black point
     * @param {number} val new white point
     */
    onWhiteInput (val) {
      if (val <= this.params.black) {
        this.params.black = Math.max(0, val - 1)
      }
    },
    /**
     * Auto contrast: sets only the black/white points
     */
    onAutoContrast () {
      if (!this.histReady) return
      const lv = autoLevels(this.bins)
      this.params.black = lv.black
      this.params.white = lv.white
    },
    /**
     * Auto brightness: computes gamma from the current black/white points
     */
    onAutoBrightness () {
      if (!this.histReady) return
      this.params.gamma = autoGamma(this.bins, this.params.black, this.params.white)
    },
    /**
     * One-click auto: black/white points + gamma; brightness/contrast reset to zero
     */
    onAutoAll () {
      if (!this.histReady) return
      const lv = autoLevels(this.bins)
      this.params = {
        ...ADJUST_DEFAULTS,
        invert: this.params.invert,
        black: lv.black,
        white: lv.white,
        gamma: autoGamma(this.bins, lv.black, lv.white)
      }
    },
    /**
     * Restore the original image display
     */
    onReset () {
      this.params = { ...ADJUST_DEFAULTS }
    },
    /**
     * Export the whole image as PNG with the current parameters (preview at display resolution)
     */
    onExport () {
      if (!this.sourceImg) return
      this.exporting = true
      renderAdjustedBlob(this.sourceImg, this.params)
        .then((blob) => {
          const base = String(this.imageName || 'image').replace(/\.[^.]+$/, '')
          const a = document.createElement('a')
          a.href = URL.createObjectURL(blob)
          a.download = `${base}_adjusted.png`
          document.body.appendChild(a)
          a.click()
          a.remove()
          setTimeout(() => URL.revokeObjectURL(a.href), 2000)
        })
        .catch(() => {
          this.$message.error(this.$t('imageDb.detailPage.adjustExportFailed'))
        })
        .finally(() => {
          this.exporting = false
        })
    }
  }
}
</script>

<style scoped>
.image-adjust-panel {
  margin-top: 10px;
  padding: 10px 12px;
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  background: var(--em-bg-card);
}

.adjust-svg-defs {
  position: absolute;
  width: 0;
  height: 0;
  overflow: hidden;
}

.adjust-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 8px;
}

.adjust-title {
  font-weight: 600;
  font-size: var(--em-font-sm);
  color: var(--em-text-primary);
}

.adjust-hint {
  font-size: var(--em-font-xs);
}

.adjust-body {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
}

.adjust-hist {
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
  position: relative;
}

.hist-canvas {
  width: 256px;
  height: 72px;
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-sm, 4px);
  background: var(--em-bg-hover);
}

.hist-error {
  position: absolute;
  top: 26px;
  left: 0;
  width: 256px;
  text-align: center;
  font-size: var(--em-font-xs);
}

.hist-stats {
  font-size: var(--em-font-xs);
  min-height: 16px;
}

.adjust-auto-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.adjust-auto-row .el-button + .el-button {
  margin-left: 0;
}

.adjust-controls {
  flex: 1 1 320px;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.adjust-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.adjust-label {
  flex: 0 0 52px;
  font-size: var(--em-font-xs);
  color: var(--em-text-regular);
}

.adjust-slider {
  flex: 1 1 auto;
  min-width: 0;
}

.adjust-row--actions {
  justify-content: space-between;
  margin-top: 4px;
}

.adjust-actions-right {
  display: flex;
  gap: 6px;
}

.adjust-actions-right .el-button + .el-button {
  margin-left: 0;
}
</style>
