<template>
  <div class="scale-bar-picker">
    <p class="picker-hint">{{ hintText }}</p>
    <div class="picker-stage">
      <div ref="stageRef" class="picker-img-wrap" @click="onStageClick">
        <img
          ref="imgRef"
          :src="imageUrl"
          alt=""
          class="picker-img"
          draggable="false"
          @load="onImageLoad"
        />
        <svg
          v-if="viewBox && (p1 || p2)"
          class="picker-overlay"
          :viewBox="viewBox"
          preserveAspectRatio="xMidYMid meet"
        >
          <circle v-if="p1" :cx="p1.x" :cy="p1.y" r="6" class="pt-a" />
          <circle v-if="p2" :cx="p2.x" :cy="p2.y" r="6" class="pt-b" />
          <line
            v-if="p1 && p2"
            :x1="p1.x"
            :y1="p1.y"
            :x2="p2.x"
            :y2="p2.y"
            class="scale-line"
          />
        </svg>
      </div>
    </div>
    <div v-if="pixelLength" class="picker-meta">
      {{ $t('scaleBarPicker.pixelLength', { px: Math.round(pixelLength) }) }}
    </div>
    <div class="picker-actions">
      <el-button size="small" @click="resetPoints">{{ $t('scaleBarPicker.reset') }}</el-button>
    </div>
  </div>
</template>

<script>
/**
 * Click both ends of the scale bar on the image; the Euclidean distance becomes scale_bar_pixel_length
 */
export default {
  name: 'ScaleBarPicker',
  props: {
    imageUrl: { type: String, required: true },
    hint: { type: String, default: '' }
  },
  emits: ['change'],
  data () {
    return {
      naturalWidth: 0,
      naturalHeight: 0,
      p1: null,
      p2: null
    }
  },
  computed: {
    hintText () {
      return this.hint || this.$t('scaleBarPicker.hint')
    },
    viewBox () {
      if (!this.naturalWidth || !this.naturalHeight) return ''
      return `0 0 ${this.naturalWidth} ${this.naturalHeight}`
    },
    pixelLength () {
      if (!this.p1 || !this.p2) return null
      const dx = this.p2.x - this.p1.x
      const dy = this.p2.y - this.p1.y
      return Math.sqrt(dx * dx + dy * dy)
    }
  },
  watch: {
    imageUrl () {
      this.resetPoints()
    },
    pixelLength (v) {
      this.$emit('change', {
        pixel_length: v,
        p1: this.p1,
        p2: this.p2,
        natural_width: this.naturalWidth,
        natural_height: this.naturalHeight
      })
    }
  },
  methods: {
    onImageLoad () {
      const img = this.$refs.imgRef
      if (!img) return
      this.naturalWidth = img.naturalWidth || 0
      this.naturalHeight = img.naturalHeight || 0
    },
    onStageClick (ev) {
      const img = this.$refs.imgRef
      if (!img || !this.naturalWidth) return
      const rect = img.getBoundingClientRect()
      const x = ((ev.clientX - rect.left) / rect.width) * this.naturalWidth
      const y = ((ev.clientY - rect.top) / rect.height) * this.naturalHeight
      const pt = { x: Math.round(x * 10) / 10, y: Math.round(y * 10) / 10 }
      if (!this.p1 || (this.p1 && this.p2)) {
        this.p1 = pt
        this.p2 = null
      } else {
        this.p2 = pt
      }
    },
    resetPoints () {
      this.p1 = null
      this.p2 = null
      this.$emit('change', { pixel_length: null, p1: null, p2: null, natural_width: 0, natural_height: 0 })
    }
  }
}
</script>

<style scoped>
.scale-bar-picker {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.picker-hint {
  margin: 0;
  font-size: 12px;
  color: var(--em-text-muted);
  line-height: 1.5;
}

.picker-stage {
  display: flex;
  justify-content: center;
  align-items: center;
  width: 100%;
  min-height: 200px;
  max-height: min(72vh, 640px);
  padding: 8px;
  background: var(--em-bg-canvas);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  box-sizing: border-box;
  overflow: auto;
}

.picker-img-wrap {
  position: relative;
  display: inline-block;
  max-width: 100%;
  line-height: 0;
  cursor: crosshair;
}

.picker-img {
  display: block;
  max-width: 100%;
  max-height: min(68vh, 600px);
  width: auto;
  height: auto;
  object-fit: contain;
}

.picker-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.pt-a {
  fill: var(--em-color-primary);
  stroke: var(--em-btn-primary-text);
  stroke-width: 2;
}

.pt-b {
  fill: var(--em-color-warning);
  stroke: var(--em-btn-primary-text);
  stroke-width: 2;
}

.scale-line {
  stroke: var(--em-color-success);
  stroke-width: 3;
}

.picker-meta {
  font-size: 13px;
  color: var(--em-text-secondary);
}

.picker-actions {
  display: flex;
  gap: 8px;
}
</style>
