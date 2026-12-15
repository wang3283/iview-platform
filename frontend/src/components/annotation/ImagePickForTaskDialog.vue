<template>
  <el-dialog
    v-model="visible"
    :title="dialogTitle || $t('annotation.imagePick.title')"
    width="860px"
    destroy-on-close
    class="image-pick-dialog"
    @closed="onClosed"
  >
    <el-tabs v-model="activeTab" @tab-change="onTabChange">
      <el-tab-pane :label="$t('annotation.imagePick.tabSearch')" name="search">
        <div class="pick-filters">
          <el-input
            v-model="pickFilter.keyword"
            size="small"
            clearable
            :placeholder="$t('annotation.imagePick.keywordPlaceholder')"
            class="pick-filter-keyword"
            @keyup.enter="loadImages(1)"
          />
          <el-select
            v-model="pickFilter.status"
            size="small"
            clearable
            :placeholder="$t('annotation.imagePick.statusPlaceholder')"
            class="pick-filter-sm"
            @change="loadImages(1)"
          >
            <el-option
              v-for="s in statusOptions"
              :key="s.value"
              :label="s.label"
              :value="s.value"
            />
          </el-select>
          <el-select
            v-model="pickFilter.has_annotation"
            size="small"
            clearable
            :placeholder="$t('annotation.imagePick.annotationPlaceholder')"
            class="pick-filter-sm"
            @change="loadImages(1)"
          >
            <el-option :label="$t('annotation.imagePick.annotated')" :value="true" />
            <el-option :label="$t('annotation.imagePick.notAnnotated')" :value="false" />
          </el-select>
          <el-select
            v-model="pickFilter.calibrated"
            size="small"
            clearable
            :placeholder="$t('annotation.imagePick.calibratedPlaceholder')"
            class="pick-filter-sm"
            @change="loadImages(1)"
          >
            <el-option :label="$t('annotation.imagePick.calibratedYes')" :value="true" />
            <el-option :label="$t('annotation.imagePick.calibratedNo')" :value="false" />
          </el-select>
          <el-button size="small" type="primary" :loading="pickLoading" @click="loadImages(1)">
            {{ $t('annotation.imagePick.search') }}
          </el-button>
        </div>
        <el-table
          ref="pickTable"
          v-loading="pickLoading"
          :data="pickItems"
          row-key="image_id"
          size="small"
          max-height="360"
          @selection-change="onTableSelectionChange"
        >
          <el-table-column type="selection" width="44" reserve-selection />
          <el-table-column prop="image_id" :label="$t('annotation.imagePick.colId')" min-width="140" show-overflow-tooltip />
          <el-table-column prop="image_name" :label="$t('annotation.imagePick.colName')" min-width="160" show-overflow-tooltip />
          <el-table-column prop="status" :label="$t('annotation.imagePick.colStatus')" width="110">
            <template #default="scope">
              {{ statusText(scope.row.status) }}
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          class="pick-pager"
          background
          size="small"
          layout="prev, pager, next, total"
          :page-size="pickPageSize"
          :current-page="pickPage"
          :total="pickTotal"
          @current-change="loadImages"
        />
      </el-tab-pane>

      <el-tab-pane :label="$t('annotation.imagePick.tabGroups')" name="groups">
        <div class="pick-filters">
          <el-select
            v-model="groupSetId"
            size="small"
            filterable
            clearable
            :placeholder="$t('annotation.imagePick.groupSetPlaceholder')"
            class="pick-filter-group-set"
            @change="onGroupSetChange"
          >
            <el-option
              v-for="s in groupSets"
              :key="s.set_id"
              :label="s.set_name"
              :value="s.set_id"
            />
          </el-select>
          <el-button size="small" :disabled="!groupSetId" :loading="groupLoading" @click="loadGroupDetail">
            {{ $t('annotation.imagePick.reloadGroups') }}
          </el-button>
        </div>
        <div v-if="groupLoading" class="em-muted pick-group-loading">{{ $t('annotation.imagePick.reloadGroups') }}…</div>
        <div v-else-if="!groupDetail || !groupDetail.groups || !groupDetail.groups.length" class="em-muted pick-group-empty">
          {{ $t('annotation.imagePick.noGroups') }}
        </div>
        <el-table
          v-else
          :data="groupDetail.groups"
          size="small"
          max-height="360"
        >
          <el-table-column prop="group_name" :label="$t('annotation.imagePick.colGroup')" min-width="140" />
          <el-table-column :label="$t('annotation.imagePick.colCount')" width="88">
            <template #default="scope">
              {{ (scope.row.image_ids || []).length }}
            </template>
          </el-table-column>
          <el-table-column :label="$t('annotation.imagePick.colActions')" width="120" fixed="right">
            <template #default="scope">
              <el-button size="small" link type="primary" @click="addGroupImages(scope.row)">
                {{ $t('annotation.imagePick.addGroup') }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <div v-if="groupDetail && groupDetail.groups && groupDetail.groups.length" class="pick-group-all">
          <el-button size="small" @click="addAllGroupImages">
            {{ $t('annotation.imagePick.addAllGroups') }}
          </el-button>
        </div>
      </el-tab-pane>
    </el-tabs>

    <div class="pick-selected-bar">
      <span>{{ $t('annotation.imagePick.selectedCount', { count: selectedIds.length }) }}</span>
      <el-button v-if="selectedIds.length" link type="danger" @click="clearSelected">
        {{ $t('annotation.imagePick.clearSelected') }}
      </el-button>
    </div>

    <template #footer>
      <el-button @click="visible = false">{{ $t('common.actions.cancel') }}</el-button>
      <el-button type="primary" :disabled="!selectedIds.length" @click="onConfirm">
        {{ $t('annotation.imagePick.confirm') }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script>
import { workflowStatusLabel } from '../../utils/imageI18n.js'

export default {
  name: 'ImagePickForTaskDialog',
  data () {
    return {
      visible: false,
      activeTab: 'search',
      selectedIds: [],
      pickFilter: {
        keyword: '',
        status: '',
        has_annotation: null,
        calibrated: null
      },
      pickItems: [],
      pickPage: 1,
      pickPageSize: 20,
      pickTotal: 0,
      pickLoading: false,
      groupSets: [],
      groupSetId: '',
      groupDetail: null,
      groupLoading: false,
      listParams: {},
      dialogTitle: '',
      _resolve: null
    }
  },
  computed: {
    statusOptions () {
      return [
        { value: 'pending_label', label: this.$t('imageDb.statusMap.pending_label') },
        { value: 'annotated', label: this.$t('imageDb.statusMap.annotated') },
        { value: 'unorganized', label: this.$t('imageDb.statusMap.unorganized') }
      ]
    }
  },
  methods: {
    /**
     * Display name of the image workflow status
     * @param {string} status status stored in the library (Chinese)
     * @returns {string}
     */
    statusText (status) {
      return workflowStatusLabel(this.$t.bind(this), status)
    },
    /**
     * Open the image picker dialog
     * @param {object} [options]
     * @param {string[]} [options.initialIds] selected image IDs
     * @param {object} [options.listParams] extra list query params (e.g. microscope_code)
     * @param {string} [options.title] dialog title
     * @returns {Promise<string[]>}
     */
    start (options) {
      const initial = (options && options.initialIds) || []
      this.listParams = (options && options.listParams) || {}
      this.dialogTitle = (options && options.title) || ''
      this.selectedIds = [...new Set(
        initial.map((id) => String(id || '').trim()).filter(Boolean)
      )]
      this.activeTab = 'search'
      this.visible = true
      this.loadImages(1)
      this.loadGroupSets()
      return new Promise((resolve) => {
        this._resolve = resolve
      })
    },
    onTabChange (name) {
      if (name === 'groups' && this.groupSetId && !this.groupDetail) {
        this.loadGroupDetail()
      }
    },
    loadImages (page) {
      this.pickPage = page || 1
      this.pickLoading = true
      const params = {
        page: this.pickPage,
        page_size: this.pickPageSize
      }
      if (this.pickFilter.keyword) params.keyword = this.pickFilter.keyword
      if (this.pickFilter.status) params.status = this.pickFilter.status
      if (this.pickFilter.has_annotation !== null && this.pickFilter.has_annotation !== '') {
        params.has_annotation = this.pickFilter.has_annotation
      }
      if (this.pickFilter.calibrated !== null && this.pickFilter.calibrated !== '') {
        params.calibrated = this.pickFilter.calibrated
      }
      Object.assign(params, this.listParams || {})
      return this.$api.image.list(params)
        .then((r) => {
          const d = (r && r.data) || {}
          this.pickItems = d.items || []
          this.pickTotal = d.total || 0
          this.syncTableSelection()
        })
        .catch(() => {
          this.pickItems = []
          this.pickTotal = 0
        })
        .finally(() => { this.pickLoading = false })
    },
    syncTableSelection () {
      this.$nextTick(() => {
        const table = this.$refs.pickTable
        if (!table) return
        table.clearSelection()
        const idSet = new Set(this.selectedIds)
        this.pickItems.forEach((row) => {
          if (idSet.has(row.image_id)) {
            table.toggleRowSelection(row, true)
          }
        })
      })
    },
    onTableSelectionChange (rows) {
      const pageIds = this.pickItems.map((r) => r.image_id)
      const selectedOnPage = (rows || []).map((r) => r.image_id)
      const kept = this.selectedIds.filter((id) => !pageIds.includes(id))
      this.selectedIds = [...new Set([...kept, ...selectedOnPage])]
    },
    loadGroupSets () {
      return this.$api.image.listGroupSets({ page: 1, page_size: 100 })
        .then((r) => {
          const d = (r && r.data) || {}
          this.groupSets = d.items || []
          if (!this.groupSetId && this.groupSets.length) {
            this.groupSetId = this.groupSets[0].set_id
            this.loadGroupDetail()
          }
        })
        .catch(() => { this.groupSets = [] })
    },
    onGroupSetChange () {
      this.groupDetail = null
      if (this.groupSetId) {
        this.loadGroupDetail()
      }
    },
    loadGroupDetail () {
      if (!this.groupSetId) return Promise.resolve()
      this.groupLoading = true
      return this.$api.image.getGroupSet(this.groupSetId)
        .then((r) => {
          this.groupDetail = (r && r.data) || null
        })
        .catch(() => { this.groupDetail = null })
        .finally(() => { this.groupLoading = false })
    },
    mergeIds (ids) {
      const next = [...this.selectedIds]
      ids.forEach((id) => {
        const sid = String(id || '').trim()
        if (sid && !next.includes(sid)) next.push(sid)
      })
      this.selectedIds = next
      if (this.activeTab === 'search') {
        this.syncTableSelection()
      }
    },
    addGroupImages (group) {
      const ids = (group && group.image_ids) || []
      if (!ids.length) {
        this.$message.info(this.$t('annotation.imagePick.groupEmpty'))
        return
      }
      this.mergeIds(ids)
      this.$message.success(this.$t('annotation.imagePick.groupAdded', { count: ids.length }))
    },
    addAllGroupImages () {
      const groups = (this.groupDetail && this.groupDetail.groups) || []
      const ids = groups.flatMap((g) => g.image_ids || [])
      if (!ids.length) {
        this.$message.info(this.$t('annotation.imagePick.groupEmpty'))
        return
      }
      this.mergeIds(ids)
      this.$message.success(this.$t('annotation.imagePick.groupAdded', { count: ids.length }))
    },
    clearSelected () {
      this.selectedIds = []
      this.syncTableSelection()
    },
    onConfirm () {
      const ids = [...this.selectedIds]
      this.visible = false
      if (this._resolve) {
        this._resolve(ids)
        this._resolve = null
      }
    },
    onClosed () {
      if (this._resolve) {
        this._resolve(null)
        this._resolve = null
      }
      this.pickFilter = {
        keyword: '',
        status: '',
        has_annotation: null,
        calibrated: null
      }
      this.pickItems = []
      this.pickPage = 1
      this.pickTotal = 0
      this.groupDetail = null
      this.listParams = {}
      this.dialogTitle = ''
    }
  }
}
</script>

<style scoped>
.pick-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 10px;
  align-items: center;
}

.pick-filter-keyword {
  width: 220px;
}

.pick-filter-sm {
  width: 140px;
}

.pick-filter-group-set {
  min-width: 280px;
}

.pick-pager {
  margin-top: 10px;
  justify-content: flex-end;
}

.pick-group-loading,
.pick-group-empty {
  padding: 24px 0;
  text-align: center;
  font-size: 13px;
}

.pick-group-all {
  margin-top: 10px;
}

.pick-selected-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--em-border-subtle);
  font-size: 13px;
  color: var(--em-text-secondary);
}
</style>
