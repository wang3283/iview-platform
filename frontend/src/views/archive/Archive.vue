<template>
  <div>
    <div class="em-page-title">{{ $t('archive.title') }}</div>
    <el-alert type="info" show-icon :closable="false" class="hint">
      {{ $t('archive.hint') }}
    </el-alert>

    <el-card shadow="never" class="em-card">
      <div class="em-table-scroll-wrap">
      <el-table v-loading="loading" :data="items" stripe size="small">
        <el-table-column prop="image_id" :label="$t('archive.colImageId')" min-width="120" show-overflow-tooltip />
        <el-table-column :label="$t('archive.colSnapshot')" min-width="160">
          <template #default="scope">
            {{ snapshotName(scope.row) }}
          </template>
        </el-table-column>
        <el-table-column prop="research_group_id" :label="$t('archive.colGroup')" width="100" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column prop="project_id" :label="$t('archive.colProject')" width="110" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column prop="archived_at" :label="$t('archive.colArchived')" width="150" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            {{ formatDt(scope.row.archived_at) }}
          </template>
        </el-table-column>
        <el-table-column prop="purge_after" :label="$t('archive.colPurge')" width="150" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            {{ formatDt(scope.row.purge_after) }}
          </template>
        </el-table-column>
        <el-table-column :label="$t('archive.colActions')" :width="isAdmin ? 180 : 90" fixed="right">
          <template #default="scope">
            <el-button size="small" type="primary" plain
                       @click="onRestore(scope.row.archive_id)">
              {{ $t('archive.restore') }}
            </el-button>
            <el-button v-if="isAdmin" size="small" type="danger" plain
                       @click="onPurge(scope.row.archive_id)">
              {{ $t('archive.purge') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      </div>
      <el-pagination class="pager" background layout="prev, pager, next, total"
                     :page-size="pageSize" :current-page="page"
                     :total="total" @current-change="onPageChange" />
    </el-card>
  </div>
</template>

<script>
import { getCurrentUser } from '../../utils/auth.js'

export default {
  name: 'Archive',
  data () {
    return {
      loading: false,
      items: [],
      total: 0,
      page: 1,
      pageSize: 50,
      isAdmin: false
    }
  },
  mounted () {
    const u = getCurrentUser()
    this.isAdmin = u && u.role === 'admin'
    this.refresh()
  },
  methods: {
    refresh () {
      this.loading = true
      this.$api.image.listArchives({ page: this.page, page_size: this.pageSize })
        .then((r) => {
          const d = (r && r.data) || {}
          this.items = d.items || []
          this.total = d.total || 0
        })
        .catch(() => {})
        .finally(() => { this.loading = false })
    },
    onPageChange (p) {
      this.page = p
      this.refresh()
    },
    snapshotName (row) {
      const s = row.snapshot_json || {}
      return s.image_name || s.reason || '—'
    },
    formatDt (val) {
      if (!val) return '—'
      return String(val).replace('T', ' ').substring(0, 19)
    },
    /**
     * Restore an archived image
     * @param {string} archiveId archive record ID
     */
    onRestore (archiveId) {
      this.$confirm(this.$t('archive.confirmRestore'), this.$t('archive.confirmTitle'), { type: 'info' })
        .then(() => this.$api.image.restoreArchive(archiveId))
        .then(() => {
          this.$message.success(this.$t('archive.restored'))
          this.refresh()
        })
        .catch(() => {})
    },
    /**
     * Mark an archive record for purge (administrators only)
     * @param {string} archiveId archive record ID
     */
    onPurge (archiveId) {
      this.$confirm(this.$t('archive.confirmPurge'), this.$t('archive.confirmTitle'), { type: 'warning' })
        .then(() => this.$api.image.purgeArchive(archiveId))
        .then(() => {
          this.$message.success(this.$t('archive.purged'))
          this.refresh()
        })
        .catch(() => {})
    }
  }
}
</script>

<style scoped>
.hint { margin-bottom: 16px; }
.pager { margin-top: 16px; display: flex; justify-content: center; }

@media (max-width: 767px) {
  .pager {
    flex-wrap: wrap;
  }
}
</style>
