<template>
  <el-dialog :model-value="visible" :title="dialogTitle" width="720px"
             destroy-on-close @close="onClose">
    <div class="picker-toolbar">
      <el-input v-model="keyword" clearable size="small" :placeholder="$t('groupPicker.searchPlaceholder')"
                class="em-mono-input" style="width: 220px" @keyup.enter="search(1)" />
      <el-select v-model="filterProject" clearable filterable size="small"
                 :placeholder="$t('groupPicker.project')" style="width: 160px" @change="search(1)">
        <el-option v-for="p in projects" :key="p.project_id"
                   :label="p.project_name" :value="p.project_id" />
      </el-select>
      <el-button size="small" type="primary" @click="search(1)">{{ $t('groupPicker.search') }}</el-button>
      <span class="pick-count">{{ $t('groupPicker.pickedCount', { count: picked.length }) }}</span>
    </div>
    <el-table ref="tableRef" v-loading="loading" :data="rows" size="small" stripe
              max-height="360" @selection-change="onSelectionChange">
      <el-table-column type="selection" width="42" :selectable="rowSelectable" />
      <el-table-column prop="image_id" :label="$t('groupPicker.colImageId')" width="160" show-overflow-tooltip />
      <el-table-column prop="image_name" :label="$t('groupPicker.colName')" min-width="180" show-overflow-tooltip />
      <el-table-column prop="species" :label="$t('groupPicker.colSpecies')" width="140" show-overflow-tooltip>
        <template #default="s">
          {{ s.row.species || '-' }} / {{ s.row.tissue || '-' }}
        </template>
      </el-table-column>
    </el-table>
    <el-pagination size="small" background layout="prev, pager, next"
                   :page-size="pageSize" :current-page="page" :total="total"
                   class="picker-pager" @current-change="search" />
    <template #footer>
      <el-button @click="onClose">{{ $t('common.actions.cancel') }}</el-button>
      <el-button type="primary" @click="confirmPick">{{ $t('groupPicker.confirmPick', { count: picked.length }) }}</el-button>
    </template>
  </el-dialog>
</template>

<script>
import { imageDisplayLabel } from '../../utils/imageLabel.js'

export default {
  name: 'ImageMultiPicker',
  props: {
    visible: { type: Boolean, default: false },
    title: { type: String, default: '' },
    /** Initially selected image_id list */
    initialIds: { type: Array, default: () => [] },
    /** Disabled image_ids (already in another group) */
    disabledIds: { type: Array, default: () => [] },
    /** Extra list query parameters (e.g. microscope_code: 'LM') */
    listParams: { type: Object, default: () => ({}) },
    /** image_id -> image_name, unified display name for selected tags */
    imageNameMap: { type: Object, default: () => ({}) }
  },
  emits: ['update:visible', 'confirm'],
  data () {
    return {
      loading: false,
      rows: [],
      total: 0,
      page: 1,
      pageSize: 15,
      keyword: '',
      filterProject: null,
      projects: [],
      picked: [],
      /** image_id -> { image_id, image_name }, keeps selected image metadata across pages */
      pickedMeta: {},
      tableSelection: []
    }
  },
  computed: {
    dialogTitle () {
      return this.title || this.$t('groupPicker.pickImages')
    }
  },
  watch: {
    visible (val) {
      if (val) {
        this.picked = (this.initialIds || []).slice()
        this.pickedMeta = {}
        ;(this.initialIds || []).forEach((id) => {
          const iid = String(id || '').trim()
          if (iid) {
            this.pickedMeta[iid] = {
              image_id: iid,
              image_name: imageDisplayLabel(iid, null, this.imageNameMap)
            }
          }
        })
        this.tableSelection = []
        this.loadProjects()
        this.search(1)
      }
    },
    disabledIds () {
      if (!this.visible) return
      this.syncTableSelection()
    }
  },
  methods: {
    loadProjects () {
      this.$api.system.listProject({ page_size: 200 }).then((r) => {
        this.projects = (r && r.data && r.data.items) || []
      }).catch(() => {})
    },
    search (p) {
      this.page = p || 1
      this.loading = true
      const params = {
        page: this.page,
        page_size: this.pageSize,
        ...(this.listParams || {})
      }
      if (this.keyword) params.keyword = this.keyword
      if (this.filterProject) params.project_id = this.filterProject
      this.$api.image.list(params).then((resp) => {
        const data = (resp && resp.data) || {}
        this.rows = data.items || []
        this.total = data.total || 0
        this.syncTableSelection()
      }).catch(() => {}).finally(() => { this.loading = false })
    },
    rowSelectable (row) {
      return !(this.disabledIds || []).includes(row.image_id)
    },
    syncTableSelection () {
      this.$nextTick(() => {
        const table = this.$refs.tableRef
        if (!table || !this.rows.length) return
        const disabled = new Set(this.disabledIds || [])
        const picked = new Set(this.picked || [])
        this.rows.forEach((row) => {
          const shouldSelect = picked.has(row.image_id) && !disabled.has(row.image_id)
          table.toggleRowSelection(row, shouldSelect)
        })
      })
    },
    onSelectionChange (rows) {
      const disabled = new Set(this.disabledIds || [])
      const pageIds = (this.rows || []).map((r) => r.image_id)
      const selectedOnPage = new Set((rows || []).map((r) => r.image_id))
      const next = new Set(this.picked || [])
      pageIds.forEach((id) => {
        if (disabled.has(id)) {
          next.delete(id)
          delete this.pickedMeta[id]
          return
        }
        if (selectedOnPage.has(id)) {
          next.add(id)
          const row = (this.rows || []).find((r) => r.image_id === id)
          if (row) {
            this.pickedMeta[id] = {
              image_id: row.image_id,
              image_name: imageDisplayLabel(row.image_id, row.image_name, this.imageNameMap)
            }
          }
        } else {
          next.delete(id)
          delete this.pickedMeta[id]
        }
      })
      this.picked = Array.from(next)
    },
    confirmPick () {
      const items = (this.picked || []).map((id) => {
        const hit = this.pickedMeta[id]
        return hit || {
          image_id: id,
          image_name: imageDisplayLabel(id, null, this.imageNameMap)
        }
      })
      this.$emit('confirm', items)
      this.onClose()
    },
    onClose () {
      this.$emit('update:visible', false)
    }
  }
}
</script>

<style scoped>
.picker-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.pick-count {
  margin-left: auto;
  font-size: 12px;
  color: var(--em-text-muted, #64748b);
}
.picker-pager {
  margin-top: 10px;
  justify-content: flex-end;
}
</style>
