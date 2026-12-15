<template>
  <el-dialog
    :model-value="visible"
    :title="$t('annotation.trainFramework.title')"
    width="520px"
    destroy-on-close
    @update:model-value="$emit('update:visible', $event)"
  >
    <p class="picker-desc em-muted">{{ $t('annotation.trainFramework.desc') }}</p>
    <div class="framework-grid">
      <button
        type="button"
        class="framework-card"
        @click="pick('yolo26')"
      >
        <div class="framework-name">YOLO26</div>
        <div class="framework-sub">{{ $t('annotation.trainFramework.yolo26Sub') }}</div>
        <p class="framework-hint em-muted">{{ $t('annotation.trainFramework.yolo26Hint') }}</p>
      </button>
      <button
        type="button"
        class="framework-card"
        @click="pick('nnunetv2')"
      >
        <div class="framework-name">nnUNet v2</div>
        <div class="framework-sub">{{ $t('annotation.trainFramework.nnunetSub') }}</div>
        <p class="framework-hint em-muted">{{ $t('annotation.trainFramework.nnunetHint') }}</p>
        <el-tag v-if="nnunetAvailable === false" type="warning" size="small" class="cli-tag">
          {{ $t('annotation.nnunetv2.cliMissing') }}
        </el-tag>
      </button>
    </div>
  </el-dialog>
</template>

<script>
export default {
  name: 'TrainFrameworkPicker',
  props: {
    visible: { type: Boolean, default: false }
  },
  emits: ['update:visible', 'pick'],
  data () {
    return {
      nnunetAvailable: null
    }
  },
  watch: {
    visible (val) {
      if (val) {
        this.checkNnunetCli()
      }
    }
  },
  methods: {
    checkNnunetCli () {
      this.$api.annotation.nnunetv2Status()
        .then((r) => {
          const d = (r && r.data) || {}
          this.nnunetAvailable = d.available === true
        })
        .catch(() => {
          this.nnunetAvailable = false
        })
    },
    pick (framework) {
      this.$emit('pick', framework)
      this.$emit('update:visible', false)
    }
  }
}
</script>

<style scoped>
.picker-desc {
  margin: 0 0 16px;
  font-size: var(--em-font-sm);
  line-height: 1.5;
}

.framework-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.framework-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 16px;
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  background: var(--em-bg-subtle);
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.framework-card:hover {
  border-color: var(--em-primary);
  box-shadow: var(--em-shadow-soft);
}

.framework-name {
  font-size: var(--em-font-md);
  font-weight: 600;
  color: var(--em-text-primary);
}

.framework-sub {
  font-size: var(--em-font-xs);
  color: var(--em-text-muted);
}

.framework-hint {
  margin: 4px 0 0;
  font-size: var(--em-font-xs);
  line-height: 1.45;
}

.cli-tag {
  margin-top: 4px;
}
</style>
