<!-- Dashboard home page -->
<template>
  <div class="dashboard-page">
    <div class="em-page-title">{{ $t('dashboard.title') }}</div>

    <el-card class="em-card" shadow="never">
      <div class="section-head">
        <span class="em-section-title">{{ $t('dashboard.overview') }}</span>
        <span v-if="overview && overview.scoped" class="scoped-hint em-muted">
          {{ $t('dashboard.kpi.scopedHint') }}
        </span>
        <el-button size="small" :loading="overviewLoading" @click="fetchOverview">
          {{ $t('common.refresh') }}
        </el-button>
      </div>
      <div class="kpi-grid">
        <div
          v-for="item in kpiItems"
          :key="item.key"
          class="kpi-item"
          @click="goto(item)"
        >
          <div class="kpi-label">{{ item.label }}</div>
          <div class="kpi-value" :class="item.valueClass">{{ item.value }}</div>
          <div class="kpi-hint em-muted">{{ item.hint }}</div>
        </div>
      </div>
    </el-card>
  </div>
</template>

<script>
import { formatMetric } from '../utils/format.js'

export default {
  name: 'Dashboard',
  data () {
    return {
      overview: null,
      overviewLoading: false
    }
  },
  computed: {
    kpiItems () {
      const img = (this.overview && this.overview.images) || {}
      const tasks = (this.overview && this.overview.tasks) || {}
      const projects = (this.overview && this.overview.projects) || {}
      const models = (this.overview && this.overview.models) || {}
      const fmt = (n) => (this.overview ? formatMetric(n, 0) : '-')
      return [
        {
          key: 'projects',
          label: this.$t('dashboard.kpi.projects'),
          value: fmt(projects.total),
          hint: this.$t('dashboard.kpi.projectsHint'),
          path: '/system',
          query: { tab: 'projects' },
          valueClass: ''
        },
        {
          key: 'models',
          label: this.$t('dashboard.kpi.models'),
          value: fmt(models.total),
          hint: this.$t('dashboard.kpi.modelsHint'),
          path: '/ai-analysis',
          query: { tab: 'models' },
          valueClass: ''
        },
        {
          key: 'total',
          label: this.$t('dashboard.kpi.totalImages'),
          value: fmt(img.total),
          hint: this.$t('dashboard.kpi.totalImagesHint'),
          path: '/image-db',
          query: {},
          valueClass: ''
        },
        {
          key: 'no_scale',
          label: this.$t('dashboard.kpi.noScale'),
          value: fmt(img.no_scale != null ? img.no_scale : img.need_qc),
          hint: this.$t('dashboard.kpi.noScaleHint'),
          path: '/image-db',
          query: { calibrated: 'false' },
          valueClass: (img.no_scale || img.need_qc) > 0 ? 'kpi-warn' : ''
        },
        {
          key: 'pending_ann',
          label: this.$t('dashboard.kpi.pendingAnnotation'),
          value: fmt(img.pending_annotation),
          hint: this.$t('dashboard.kpi.pendingAnnotationHint'),
          path: '/image-db',
          query: { category: 'pending' },
          valueClass: img.pending_annotation > 0 ? 'kpi-warn' : ''
        },
        {
          key: 'annotated',
          label: this.$t('dashboard.kpi.annotated'),
          value: fmt(img.annotated != null ? img.annotated : img.analyzed),
          hint: this.$t('dashboard.kpi.annotatedHint'),
          path: '/image-db',
          query: { category: 'annotated' },
          valueClass: ''
        },
        {
          key: 'ai_run',
          label: this.$t('dashboard.kpi.aiRunning'),
          value: fmt(tasks.analysis_running),
          hint: this.$t('dashboard.kpi.aiRunningHint', { count: fmt(tasks.analysis_total) }),
          path: '/ai-analysis',
          query: { task_filter: 'active' },
          valueClass: tasks.analysis_running > 0 ? 'kpi-warn' : ''
        },
        {
          key: 'ann_active',
          label: this.$t('dashboard.kpi.annotationActive'),
          value: fmt(tasks.annotation_active),
          hint: this.$t('dashboard.kpi.annotationActiveHint'),
          path: '/annotation',
          query: { active: '1' },
          valueClass: ''
        }
      ]
    }
  },
  mounted () {
    this.fetchOverview()
  },
  methods: {
    fetchOverview () {
      this.overviewLoading = true
      this.$api.system.overview()
        .then((r) => { this.overview = (r && r.data) || null })
        .catch(() => { this.overview = null })
        .finally(() => { this.overviewLoading = false })
    },
    goto (item) {
      const path = typeof item === 'string' ? item : item.path
      const query = (item && item.query) || {}
      if (query && Object.keys(query).length) {
        this.$router.push({ path, query })
      } else {
        this.$router.push(path)
      }
    }
  }
}
</script>

<style scoped>
.dashboard-page {
  display: flex;
  flex-direction: column;
  gap: var(--em-space-md);
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  gap: 12px;
  margin-bottom: 16px;
}

.section-head .el-button {
  margin-left: auto;
}

.scoped-hint {
  font-size: var(--em-font-xs);
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 12px;
}

.kpi-item {
  min-height: 96px;
  padding: 14px 16px;
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  background: var(--em-kpi-bg);
  cursor: pointer;
  transition: border-color 0.2s, background-color 0.2s, transform 0.2s;
}

.kpi-item:hover {
  transform: translateY(-1px);
  border-color: var(--em-border-light);
  background-color: var(--em-bg-hover);
}

.kpi-label {
  font-size: var(--em-font-xs);
  color: var(--em-text-secondary);
}

.kpi-value {
  font-size: 30px;
  font-weight: 750;
  margin: 8px 0 4px;
  color: var(--em-text-primary);
}

.kpi-value.kpi-warn {
  color: var(--em-color-warning);
}

.kpi-hint {
  font-size: var(--em-font-xs);
}

@media (max-width: 767px) {
  .kpi-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .kpi-value {
    font-size: 24px;
  }

  .section-head {
    flex-wrap: wrap;
    gap: 8px;
  }
}
</style>
