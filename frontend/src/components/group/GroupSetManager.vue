<!-- Group set list (multi-select, batch delete, load into the editor) -->
<template>
  <div class="group-set-manager">
    <div class="manager-toolbar">
      <el-input v-model="keyword" clearable size="small" :placeholder="$t('groupPicker.setKeyword')"
                style="width: 200px" @keyup.enter="fetchList(1)" />
      <el-button size="small" type="primary" @click="fetchList(1)">{{ $t('groupPicker.query') }}</el-button>
      <el-button size="small" @click="fetchList(page)">{{ $t('groupPicker.refresh') }}</el-button>
      <el-button size="small" type="danger" plain :disabled="!selectedIds.length"
                 :loading="deleting" @click="onBatchDelete">
        {{ $t('groupPicker.deleteSelected', { count: selectedIds.length }) }}
      </el-button>
    </div>
    <el-table ref="tableRef" v-loading="loading" :data="rows" size="small" stripe
              max-height="420" @selection-change="onSelectionChange">
      <el-table-column type="selection" width="42" />
      <el-table-column prop="set_name" :label="$t('groupPicker.colSetName')" min-width="160" show-overflow-tooltip />
      <el-table-column prop="set_id" :label="$t('groupPicker.colSetId')" width="168" show-overflow-tooltip />
      <el-table-column prop="group_count" :label="$t('groupPicker.colGroups')" width="56" align="center" />
      <el-table-column prop="image_count" :label="$t('groupPicker.colImages')" width="56" align="center" />
      <el-table-column prop="updated_at" :label="$t('groupPicker.colUpdated')" width="150" show-overflow-tooltip />
      <el-table-column :label="$t('groupPicker.colActions')" width="248" fixed="right">
        <template #default="scope">
          <el-button link type="primary" size="small" @click="onLoad(scope.row)">
            {{ $t('groupPicker.load') }}
          </el-button>
          <el-button link type="primary" size="small" @click="onGoStats(scope.row)">
            {{ $t('groupPicker.goStats') }}
          </el-button>
          <el-button link type="primary" size="small" @click="onGoCompare(scope.row)">
            {{ $t('groupPicker.goCompare') }}
          </el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination size="small" background layout="prev, pager, next, total"
                   :page-size="pageSize" :current-page="page" :total="total"
                   class="manager-pager" @current-change="fetchList" />
  </div>
</template>

<script>
import { goCompareWithGroupSet, pickSourceTaskId } from '../../utils/groupSetWorkflow'

export default {
  name: 'GroupSetManager',
  props: {
    projectId: { type: String, default: '' }
  },
  emits: ['load', 'deleted'],
  data () {
    return {
      loading: false,
      deleting: false,
      rows: [],
      total: 0,
      page: 1,
      pageSize: 20,
      keyword: '',
      selectedIds: []
    }
  },
  watch: {
    projectId () {
      this.fetchList(1)
    }
  },
  mounted () {
    this.fetchList(1)
  },
  methods: {
    fetchList (p) {
      this.page = p || 1
      this.loading = true
      const params = { page: this.page, page_size: this.pageSize }
      if (this.keyword) params.keyword = this.keyword.trim()
      if (this.projectId) params.project_id = this.projectId
      this.$api.image.listGroupSets(params).then((r) => {
        const data = (r && r.data) || {}
        this.rows = data.items || []
        this.total = data.total || 0
        this.selectedIds = []
      }).catch(() => {}).finally(() => { this.loading = false })
    },
    onSelectionChange (rows) {
      this.selectedIds = (rows || []).map((r) => r.set_id).filter(Boolean)
    },
    onLoad (row) {
      if (!row || !row.set_id) return
      this.$emit('load', row.set_id)
    },
    /** After loading set details, jump to group comparison (quantitative summary config) */
    onGoCompare (row) {
      this.navigateWithSet(row, 'setup')
    },
    /** Open the summary config and try to generate the quantitative summary automatically */
    onGoStats (row) {
      this.navigateWithSet(row, 'setup', true)
    },
    navigateWithSet (row, tab, ensureSummary) {
      const setId = row && row.set_id
      if (!setId) return
      this.loading = true
      this.$api.image.getGroupSet(setId).then((r) => {
        const data = (r && r.data) || {}
        if (!data.image_count) {
          this.$message.warning(this.$t('groupPicker.emptySet'))
          return
        }
        const src = pickSourceTaskId(data)
        if (!src && (data.annotated_image_count || 0) < 1) {
          this.$message.warning(this.$t('groupPicker.needAnnotationOrTask'))
          return
        }
        if (data.groups_span_multiple_tasks) {
          this.$message.warning(this.$t('groupPicker.groupsSpanTasks'))
        }
        goCompareWithGroupSet(this.$router, {
          groupSetId: setId,
          sourceTaskId: src,
          tab: tab || 'setup',
          ensureSummary: !!ensureSummary
        })
      }).catch((err) => {
        const msg = (err && err.response && err.response.data && err.response.data.message)
          || (err && err.message)
          || this.$t('groupPicker.loadSetFailed')
        this.$message.error(msg)
      }).finally(() => { this.loading = false })
    },
    onBatchDelete () {
      const ids = (this.selectedIds || []).slice()
      if (!ids.length) return
      this.$confirm(
        this.$t('groupPicker.confirmDeleteSets', { count: ids.length }),
        this.$t('groupPicker.deleteSetsTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('common.actions.delete'),
          cancelButtonText: this.$t('common.actions.cancel')
        }
      ).then(() => {
        this.deleting = true
        return this.$api.image.batchDeleteGroupSets({ set_ids: ids })
      }).then((r) => {
        const data = (r && r.data) || {}
        const n = data.deleted != null ? data.deleted : ids.length
        this.$message.success(this.$t('groupPicker.setsDeleted', { count: n }))
        this.$emit('deleted', ids)
        this.fetchList(this.page)
      }).catch((err) => {
        if (err === 'cancel' || (err && err.message === 'cancel')) return
      }).finally(() => { this.deleting = false })
    }
  }
}
</script>

<style scoped>
.group-set-manager {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.manager-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.manager-pager {
  justify-content: flex-end;
}
</style>
