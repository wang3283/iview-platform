<template>
  <div class="ai-predict-busy-overlay" role="status" aria-live="polite">
    <div class="busy-card">
      <div class="busy-title">{{ displayTitle }}</div>
      <div class="busy-hint">{{ displayHint }}</div>
      <el-progress
        :percentage="progressPercent"
        :stroke-width="10"
        striped
        striped-flow
        :duration="12"
      />
      <div class="busy-meta">
        <span>{{ $t('annotation.busyOverlay.waiting', { label: elapsedLabel }) }}</span>
        <span class="busy-eta">{{ displayEta }}</span>
      </div>
      <div class="busy-note em-muted">{{ $t('annotation.busyOverlay.note') }}</div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'AiPredictBusyOverlay',
  props: {
    title: {
      type: String,
      default: ''
    },
    hint: {
      type: String,
      default: ''
    },
    etaHint: {
      type: String,
      default: ''
    },
    elapsedSec: {
      type: Number,
      default: 0
    }
  },
  computed: {
    displayTitle () {
      return this.title || this.$t('annotation.busyOverlay.defaultTitle')
    },
    displayHint () {
      return this.hint || this.$t('annotation.busyOverlay.defaultHint')
    },
    displayEta () {
      return this.etaHint || this.$t('annotation.busyOverlay.defaultEta')
    },
    progressPercent () {
      const t = Math.max(0, this.elapsedSec || 0)
      return Math.min(90, 8 + Math.floor(t / 2) * 4)
    },
    elapsedLabel () {
      const s = Math.max(0, this.elapsedSec || 0)
      if (s < 60) return this.$t('annotation.busyOverlay.elapsedSec', { s })
      const m = Math.floor(s / 60)
      const r = s % 60
      return r
        ? this.$t('annotation.busyOverlay.elapsedMinSec', { m, r })
        : this.$t('annotation.busyOverlay.elapsedMin', { m })
    }
  }
}
</script>

<style scoped>
.ai-predict-busy-overlay {
  position: absolute;
  inset: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: center;
  background: color-mix(in srgb, var(--em-bg-app) 55%, transparent);
  backdrop-filter: blur(2px);
  border-radius: var(--em-radius-md);
}

.busy-card {
  width: min(420px, 92%);
  padding: 20px 22px;
  background: var(--em-bg-elevated, #0f171c);
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-lg);
  box-shadow: var(--em-shadow-elevated);
}

.busy-title {
  font-size: var(--em-font-lg);
  font-weight: 600;
  color: var(--em-text-primary);
  margin-bottom: 6px;
}

.busy-hint {
  font-size: var(--em-font-sm);
  color: var(--em-text-regular);
  margin-bottom: 14px;
  line-height: 1.45;
}

.busy-meta {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  margin-top: 10px;
  font-size: var(--em-font-sm);
  color: var(--em-text-secondary);
}

.busy-eta {
  text-align: right;
  color: var(--em-color-warning);
}

.busy-note {
  margin-top: 12px;
  font-size: var(--em-font-xs);
  text-align: center;
}
</style>
