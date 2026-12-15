<!-- Whole-image classification annotation: gallery + quick class selection -->
<template>
  <div class="cls-editor">
    <div class="cls-head">
      <div>
        <div class="em-page-title">{{ $t('annotation.clsEditor.title') }}</div>
        <div class="cls-subtitle em-muted">
          {{ taskName || $t('annotation.editorUi.defaultTaskName') }}
          <code>{{ taskId }}</code>
        </div>
      </div>
      <div class="cls-head-actions">
        <el-button size="small" link type="primary" @click="goList">
          {{ $t('annotation.editorUi.backList') }}
        </el-button>
      </div>
    </div>

    <el-card class="em-card cls-progress-card">
      <div class="cls-progress-row">
        <span>{{ $t('annotation.clsEditor.progress', { labeled: progress.labeled, total: progress.total }) }}</span>
        <el-progress
          :percentage="progressPct"
          :stroke-width="10"
          style="flex: 1; max-width: 360px"
        />
        <el-tag v-if="progress.unlabeled" type="warning" effect="plain">
          {{ $t('annotation.clsEditor.unlabeled', { count: progress.unlabeled }) }}
        </el-tag>
        <el-tag v-else type="success" effect="plain">
          {{ $t('annotation.clsEditor.allLabeled') }}
        </el-tag>
      </div>
    </el-card>

    <div class="cls-layout">
      <el-card class="em-card cls-preview-card">
        <div v-if="currentImageId" class="cls-preview-wrap">
          <el-image
            v-if="previewUrl"
            :src="previewUrl"
            fit="contain"
            class="cls-preview-img"
          />
          <div v-else class="cls-preview-placeholder">
            <el-skeleton animated />
          </div>
          <div class="cls-preview-meta">
            <code>{{ currentImageId }}</code>
            <span class="cls-index">{{ currentIndex + 1 }} / {{ taskImageIds.length }}</span>
          </div>
          <div v-if="currentLabel" class="cls-current-label">
            <span class="cls-dot" :style="{ background: classColor(currentLabel) }" />
            {{ classLabelText(currentLabel) }}
          </div>
          <div v-else class="cls-current-label em-muted">
            {{ $t('annotation.clsEditor.noLabel') }}
          </div>
        </div>
        <el-empty v-else :description="$t('annotation.clsEditor.noImages')" />

        <div class="cls-nav-row">
          <el-button :disabled="!canPrev" @click="goPrev">
            {{ $t('annotation.clsEditor.prev') }}
          </el-button>
          <el-button :disabled="!canNext" @click="goNext">
            {{ $t('annotation.clsEditor.next') }}
          </el-button>
          <el-button
            v-if="currentLabel"
            type="danger"
            plain
            :loading="saving"
            @click="onClearLabel"
          >
            {{ $t('annotation.clsEditor.clearLabel') }}
          </el-button>
        </div>
      </el-card>

      <div class="cls-side">
        <el-card class="em-card">
          <div class="em-section-title">{{ $t('annotation.clsEditor.pickClass') }}</div>
          <p class="cls-hint em-muted">{{ $t('annotation.clsEditor.pickHint') }}</p>
          <div class="cls-class-grid">
            <button
              v-for="(opt, idx) in classOptions"
              :key="opt.code"
              type="button"
              class="cls-class-btn"
              :class="{ active: currentLabel === opt.code }"
              :style="{ borderColor: classColor(opt.code) }"
              :disabled="saving"
              @click="onPickClass(opt.code)"
            >
              <span class="cls-dot" :style="{ background: classColor(opt.code) }" />
              <span class="cls-class-text">{{ opt.label }}</span>
              <kbd v-if="idx < 9" class="cls-kbd">{{ idx + 1 }}</kbd>
            </button>
          </div>
        </el-card>

        <el-card class="em-card cls-grid-card">
          <div class="cls-grid-head">
            <span class="em-section-title">{{ $t('annotation.clsEditor.thumbGrid') }}</span>
            <el-radio-group v-model="gridFilter" size="small">
              <el-radio-button value="all">{{ $t('annotation.clsEditor.filterAll') }}</el-radio-button>
              <el-radio-button value="unlabeled">{{ $t('annotation.clsEditor.filterUnlabeled') }}</el-radio-button>
            </el-radio-group>
          </div>
          <div class="cls-thumb-grid">
            <button
              v-for="id in filteredImageIds"
              :key="id"
              type="button"
              class="cls-thumb"
              :class="{ active: id === currentImageId, labeled: !!labels[id] }"
              @click="selectImage(id)"
            >
              <el-image
                v-if="thumbUrl(id)"
                :src="thumbUrl(id)"
                fit="cover"
                lazy
                class="cls-thumb-img"
              />
              <div v-else class="cls-thumb-fallback">{{ id.slice(-4) }}</div>
              <span
                v-if="labels[id]"
                class="cls-thumb-dot"
                :style="{ background: classColor(labels[id]) }"
              />
            </button>
          </div>
        </el-card>
      </div>
    </div>
  </div>
</template>

<script>
import { filterAnnotatableTargetCodes } from '../../utils/targetCode.js'

const CLASS_COLORS = [
  '#2563eb', '#059669', '#d97706', '#dc2626', '#0891b2',
  '#7c3aed', '#4f46e5', '#0d9488', '#ca8a04', '#be123c'
]

export default {
  name: 'ClassificationEditor',
  props: {
    taskId: { type: String, default: '' }
  },
  data () {
    return {
      taskName: '',
      taskTargetCodes: [],
      taskImageIds: [],
      labels: {},
      dictTarget: [],
      currentImageId: '',
      previewUrl: '',
      thumbCache: {},
      progress: { total: 0, labeled: 0, unlabeled: 0 },
      gridFilter: 'all',
      saving: false
    }
  },
  computed: {
    resolvedTaskId () {
      return this.taskId || String(this.$route.params.taskId || '').trim()
    },
    classOptions () {
      const codes = filterAnnotatableTargetCodes(this.taskTargetCodes)
      const map = {}
      ;(this.dictTarget || []).forEach((row) => {
        if (row && row.code) map[row.code] = row.label || row.code
      })
      return codes.map((code) => ({
        code,
        label: map[code] || code
      }))
    },
    currentLabel () {
      return this.labels[this.currentImageId] || ''
    },
    currentIndex () {
      return this.taskImageIds.indexOf(this.currentImageId)
    },
    canPrev () {
      return this.currentIndex > 0
    },
    canNext () {
      return this.currentIndex >= 0 && this.currentIndex < this.taskImageIds.length - 1
    },
    progressPct () {
      const t = this.progress.total || 0
      if (!t) return 0
      return Math.round((this.progress.labeled / t) * 100)
    },
    filteredImageIds () {
      if (this.gridFilter === 'unlabeled') {
        return this.taskImageIds.filter((id) => !this.labels[id])
      }
      return this.taskImageIds
    }
  },
  mounted () {
    this.$api.system.listTargetType().then((r) => {
      this.dictTarget = (r && r.data) || []
    })
    this.loadAll()
    window.addEventListener('keydown', this.onKeydown)
  },
  beforeUnmount () {
    window.removeEventListener('keydown', this.onKeydown)
  },
  methods: {
    goList () {
      this.$router.push('/annotation')
    },
    classColor (code) {
      const idx = this.classOptions.findIndex((o) => o.code === code)
      if (idx >= 0) return CLASS_COLORS[idx % CLASS_COLORS.length]
      let hash = 0
      const s = String(code || '')
      for (let i = 0; i < s.length; i++) hash = (hash + s.charCodeAt(i) * 17) % CLASS_COLORS.length
      return CLASS_COLORS[hash]
    },
    classLabelText (code) {
      const hit = this.classOptions.find((o) => o.code === code)
      return hit ? hit.label : code
    },
    thumbUrl (imageId) {
      return this.thumbCache[imageId] || ''
    },
    loadAll () {
      if (!this.resolvedTaskId) return
      Promise.all([
        this.$api.annotation.taskDetail(this.resolvedTaskId),
        this.$api.annotation.taskClassLabels(this.resolvedTaskId),
        this.$api.annotation.taskProgress(this.resolvedTaskId)
      ]).then(([detailRes, labelRes, progRes]) => {
        const d = (detailRes && detailRes.data) || {}
        const l = (labelRes && labelRes.data) || {}
        const p = (progRes && progRes.data) || {}
        this.taskName = d.task_name || ''
        this.taskTargetCodes = (d.target_codes || '').split(',').map((s) => s.trim()).filter(Boolean)
        this.taskImageIds = Array.isArray(d.image_ids) ? d.image_ids.filter(Boolean) : []
        this.labels = Object.assign({}, l.labels || {})
        this.progress = {
          total: p.total || this.taskImageIds.length,
          labeled: p.labeled || 0,
          unlabeled: p.unlabeled || 0
        }
        const queryImage = this.$route.query.image_id
        if (queryImage && this.taskImageIds.includes(String(queryImage))) {
          this.currentImageId = String(queryImage)
        } else if (!this.currentImageId && this.taskImageIds.length) {
          const firstUnlabeled = this.taskImageIds.find((id) => !this.labels[id])
          this.currentImageId = firstUnlabeled || this.taskImageIds[0]
        }
        if (this.currentImageId) {
          this.loadPreview(this.currentImageId)
        }
        this.prefetchThumbs(this.taskImageIds.slice(0, 40))
      }).catch(() => {})
    },
    refreshProgress () {
      if (!this.resolvedTaskId) return
      this.$api.annotation.taskProgress(this.resolvedTaskId)
        .then((r) => {
          const p = (r && r.data) || {}
          this.progress = {
            total: p.total || this.taskImageIds.length,
            labeled: p.labeled || 0,
            unlabeled: p.unlabeled || 0
          }
        })
        .catch(() => {})
    },
    loadPreview (imageId) {
      if (!imageId) return
      this.previewUrl = ''
      this.$api.image.detail(imageId).then((r) => {
        const d = (r && r.data) || {}
        const url = d.display_url || d.file_url || d.thumbnail_url
        if (url) {
          const full = this.$mediaUrl(url)
          this.previewUrl = full
          this.thumbCache = { ...this.thumbCache, [imageId]: full }
        }
      }).catch(() => {})
    },
    prefetchThumbs (ids) {
      ;(ids || []).forEach((id) => {
        if (this.thumbCache[id]) return
        this.$api.image.detail(id).then((r) => {
          const d = (r && r.data) || {}
          const url = d.thumbnail_url || d.display_url || d.file_url
          if (url) {
            this.thumbCache = { ...this.thumbCache, [id]: this.$mediaUrl(url) }
          }
        }).catch(() => {})
      })
    },
    selectImage (imageId) {
      this.currentImageId = imageId
      this.loadPreview(imageId)
    },
    goPrev () {
      if (!this.canPrev) return
      this.selectImage(this.taskImageIds[this.currentIndex - 1])
    },
    goNext () {
      if (!this.canNext) return
      this.selectImage(this.taskImageIds[this.currentIndex + 1])
    },
    onPickClass (className) {
      if (!this.currentImageId || !className || this.saving) return
      this.saving = true
      this.$api.annotation.saveClassLabel(this.resolvedTaskId, {
        image_id: this.currentImageId,
        class_name: className
      }).then(() => {
        this.labels = { ...this.labels, [this.currentImageId]: className }
        this.refreshProgress()
        this.$message.success(this.$t('annotation.clsEditor.saved'))
        if (this.canNext) {
          this.goNext()
        }
      }).catch(() => {}).finally(() => {
        this.saving = false
      })
    },
    onClearLabel () {
      if (!this.currentImageId || this.saving) return
      // Confirm again before clearing labels
      this.$confirm(
        this.$t('annotation.clsEditor.clearLabelConfirm'),
        this.$t('common.actions.confirm'),
        { type: 'warning' }
      ).then(() => this.doClearLabel()).catch(() => {})
    },
    doClearLabel () {
      if (!this.currentImageId || this.saving) return
      this.saving = true
      this.$api.annotation.clearClassLabel(this.resolvedTaskId, this.currentImageId)
        .then(() => {
          const next = { ...this.labels }
          delete next[this.currentImageId]
          this.labels = next
          this.refreshProgress()
        })
        .catch(() => {})
        .finally(() => {
          this.saving = false
        })
    },
    onKeydown (ev) {
      if (!this.classOptions.length || this.saving) return
      const tag = (ev.target && ev.target.tagName) || ''
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return
      if (ev.key === 'ArrowLeft') {
        ev.preventDefault()
        this.goPrev()
        return
      }
      if (ev.key === 'ArrowRight') {
        ev.preventDefault()
        this.goNext()
        return
      }
      const num = parseInt(ev.key, 10)
      if (num >= 1 && num <= 9 && num <= this.classOptions.length) {
        ev.preventDefault()
        this.onPickClass(this.classOptions[num - 1].code)
      }
    }
  }
}
</script>

<style scoped>
.cls-editor {
  padding: 16px 20px 28px;
  max-width: 1400px;
  margin: 0 auto;
}

.cls-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  margin-bottom: 12px;
}

.cls-subtitle code {
  font-size: 12px;
  margin-left: 6px;
}

.cls-progress-card {
  margin-bottom: 16px;
}

.cls-progress-row {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.cls-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(280px, 0.9fr);
  gap: 16px;
  align-items: start;
}

@media (max-width: 960px) {
  .cls-layout {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 767px) {
  .cls-editor {
    padding: 12px 10px 20px;
  }
  .cls-progress-row {
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
  }
  .cls-progress-row :deep(.el-progress) {
    width: 100%;
  }
  .cls-nav-row {
    flex-wrap: wrap;
  }
  .cls-nav-row :deep(.el-button) {
    flex: 1 1 auto;
    min-width: 0;
  }
  .cls-thumb-grid {
    grid-template-columns: repeat(auto-fill, minmax(56px, 1fr));
    max-height: 320px;
  }
}

.cls-preview-wrap {
  min-height: 320px;
}

.cls-preview-img {
  width: 100%;
  max-height: 520px;
  background: var(--em-bg-muted, #f3f4f6);
  border-radius: 8px;
}

.cls-preview-placeholder {
  min-height: 280px;
  padding: 24px;
}

.cls-preview-meta {
  display: flex;
  justify-content: space-between;
  margin-top: 10px;
  font-size: 13px;
}

.cls-current-label {
  margin-top: 12px;
  font-size: 18px;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 8px;
}

.cls-nav-row {
  margin-top: 16px;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.cls-hint {
  font-size: 13px;
  margin: 0 0 12px;
}

.cls-class-grid {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cls-class-btn {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px 12px;
  border: 2px solid var(--em-border-base);
  border-radius: 8px;
  background: var(--em-bg-card);
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s, background 0.15s;
}

.cls-class-btn:hover {
  background: var(--em-bg-card);
}

.cls-class-btn.active {
  background: var(--em-primary-soft);
}

.cls-class-text {
  flex: 1;
  font-size: 14px;
}

.cls-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex-shrink: 0;
}

.cls-kbd {
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
  background: var(--em-bg-field);
  color: var(--em-text-secondary);
  border: 1px solid var(--em-border-base);
}

.cls-grid-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}

.cls-thumb-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
  gap: 8px;
  max-height: 420px;
  overflow-y: auto;
}

.cls-thumb {
  position: relative;
  aspect-ratio: 1;
  border: 2px solid transparent;
  border-radius: 6px;
  overflow: hidden;
  padding: 0;
  cursor: pointer;
  background: var(--em-bg-field);
}

.cls-thumb.active {
  border-color: var(--em-color-primary);
}

.cls-thumb.labeled {
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.06);
}

.cls-thumb-img {
  width: 100%;
  height: 100%;
}

.cls-thumb-fallback {
  font-size: 11px;
  color: var(--em-text-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}

.cls-thumb-dot {
  position: absolute;
  right: 4px;
  bottom: 4px;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  border: 1px solid var(--em-border-base);
}
</style>
