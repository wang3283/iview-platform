<template>
  <div class="sbfsem-page">
    <header v-if="stackId" class="sbfsem-page-header">
      <div class="sbfsem-page-header-main">
        <div>
          <h1 class="page-title">{{ $t('sbfsem.pageTitle') }}</h1>
          <p class="page-subtitle">{{ $t('sbfsem.pageSubtitle') }}</p>
        </div>
      </div>
      <div class="sbfsem-page-header-meta">
        <el-button size="small" @click="goStackList">
          {{ $t('sbfsem.backToStackList') }}
        </el-button>
        <el-select
          v-if="stackItems.length"
          class="sbfsem-header-switcher"
          :model-value="stackId"
          size="small"
          filterable
          :placeholder="$t('sbfsem.switchStack')"
          @change="openStackById"
        >
          <el-option
            v-for="item in stackItems"
            :key="item.project_id"
            :label="formatStackOption(item)"
            :value="item.project_id"
          />
        </el-select>
        <el-tag v-else type="primary" effect="plain">{{ stackId }}</el-tag>
      </div>
    </header>

    <div v-if="!stackId" class="sbfsem-stack-picker">
      <h1 class="page-title">{{ $t('sbfsem.pageTitle') }}</h1>
      <p class="page-subtitle">{{ $t('sbfsem.pickStackHint') }}</p>

      <div class="stack-toolbar">
        <el-select
         
          v-model="listFilter.microscopeCode"
          clearable
          size="small"
          style="width: 180px"
          :placeholder="$t('sbfsem.filterDataType')"
          @change="onFilterChange"
        >
          <el-option :label="$t('sbfsem.dataTypeAll')" value="" />
          <el-option label="SBFSEM" value="SBFSEM" />
        </el-select>
        <el-input
         
          v-model="listFilter.keyword"
          clearable
          size="small"
          style="width: 240px"
          :placeholder="$t('sbfsem.filterKeyword')"
          @keyup.enter="onFilterChange"
          @clear="onFilterChange"
        />
        <el-button size="small" type="primary" @click="onFilterChange">
          {{ $t('sbfsem.filterQuery') }}
        </el-button>
        <el-button size="small" @click="loadStackList">
          {{ $t('sbfsem.filterRefresh') }}
        </el-button>
      </div>

      <div v-if="!demoReadonly && selectedStacks.length" class="stack-batch-bar">
        <span>{{ $t('sbfsem.selectedCount', { count: selectedStacks.length }) }}</span>
        <el-button
          size="small"
          type="danger"
          plain
          :loading="batchDeleteLoading"
          @click="onBatchDeleteStacks"
        >
          {{ $t('sbfsem.batchDelete') }}
        </el-button>
        <el-button size="small" link @click="clearSelection">
          {{ $t('sbfsem.clearSelection') }}
        </el-button>
      </div>

      <el-skeleton v-if="stackLoading" :rows="4" animated />
      <el-empty v-else-if="!pagedStackItems.length && !stackItems.length" :description="$t('sbfsem.noStackHint')" />
      <el-empty v-else-if="!pagedStackItems.length" :description="$t('sbfsem.noFilterResult')" />
      <div v-else class="em-table-scroll-wrap">
        <el-table
          ref="stackTableRef"
          :data="pagedStackItems"
          stripe
          row-key="project_id"
          :default-sort="{ prop: listSort.prop, order: listSort.order }"
          @selection-change="onSelectionChange"
          @sort-change="onSortChange"
          @row-click="openStack"
        >
          <el-table-column v-if="!demoReadonly" type="selection" width="42" reserve-selection />
          <el-table-column
            prop="microscope_code"
            :label="$t('sbfsem.colDataType')"
            width="150"
            sortable="custom"
          >
            <template #default="{ row }">
              <el-tag
                size="small"
                effect="plain"
                :type="dataTypeTagType(row.microscope_code)"
              >
                {{ formatDataType(row) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column
            prop="project_id"
            :label="$t('sbfsem.colProjectId')"
            min-width="120"
            sortable="custom"
          />
          <el-table-column
            prop="project_name"
            :label="$t('sbfsem.colProjectName')"
            min-width="140"
            sortable="custom"
            show-overflow-tooltip
            class-name="em-col-hide-mobile"
            label-class-name="em-col-hide-mobile"
          />
          <el-table-column
            prop="species"
            :label="$t('sbfsem.colSpecies')"
            min-width="100"
            sortable="custom"
            show-overflow-tooltip
            class-name="em-col-hide-mobile"
            label-class-name="em-col-hide-mobile"
          >
            <template #default="{ row }">
              {{ row.species || '—' }}
            </template>
          </el-table-column>
          <el-table-column
            prop="image_name"
            :label="$t('sbfsem.colRepSlice')"
            min-width="160"
            sortable="custom"
            show-overflow-tooltip
            class-name="em-col-hide-mobile"
            label-class-name="em-col-hide-mobile"
          />
          <el-table-column
            prop="slice_total"
            :label="$t('sbfsem.colSliceCount')"
            width="100"
            sortable="custom"
          >
            <template #default="{ row }">
              {{ row.slice_total || '—' }}
            </template>
          </el-table-column>
          <el-table-column :label="$t('sbfsem.colAction')" width="120" fixed="right">
            <template #default="{ row }">
              <el-button type="primary" link @click.stop="openStack(row)">
                {{ $t('sbfsem.openStackAnalysis') }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-pagination
          class="stack-pagination"
          v-model:current-page="listPage"
          v-model:page-size="listPageSize"
          :total="filteredStackItems.length"
          :page-sizes="[10, 20, 50, 100]"
          layout="total, sizes, prev, pager, next"
          size="small"
          @size-change="listPage = 1"
        />
      </div>
    </div>

    <SbfsemWorkspace
      v-else
      :key="stackId"
      :stack-id="stackId"
      :stack-switcher-options="stackItems"
    />
  </div>
</template>

<script>
import SbfsemWorkspace from './components/SbfsemWorkspace.vue'
import { formatMicroscopeFromRecord } from '../../utils/microscopeLabel.js'
import { isDemoReadonlyUser } from '../../utils/auth.js'

export default {
  name: 'SbfsemAnalysisIndex',
  components: { SbfsemWorkspace },
  data () {
    return {
      stackLoading: false,
      stackItems: [],
      selectedStacks: [],
      batchDeleteLoading: false,
      listPage: 1,
      listPageSize: 20,
      listFilter: {
        microscopeCode: '',
        keyword: ''
      },
      listSort: {
        prop: 'project_name',
        order: 'ascending'
      }
    }
  },
  computed: {
    demoReadonly () {
      return isDemoReadonlyUser()
    },
    stackId () {
      return String(this.$route.params.stackId || '').trim()
    },
    /**
     * Stack list filtered by data type and keyword.
     */
    filteredStackItems () {
      const code = String(this.listFilter.microscopeCode || '').trim().toUpperCase()
      const kw = String(this.listFilter.keyword || '').trim().toLowerCase()
      let rows = (this.stackItems || []).slice()
      if (code) {
        rows = rows.filter((row) => String(row.microscope_code || '').toUpperCase() === code)
      }
      if (kw) {
        rows = rows.filter((row) => {
          const blob = [
            row.project_id,
            row.project_name,
            row.image_name,
            row.species,
            row.organ,
            row.microscope_code
          ].map((v) => String(v || '').toLowerCase()).join(' ')
          return blob.includes(kw)
        })
      }
      const prop = this.listSort.prop
      const order = this.listSort.order
      if (prop && order) {
        const dir = order === 'ascending' ? 1 : -1
        rows.sort((a, b) => {
          const va = a[prop]
          const vb = b[prop]
          if (typeof va === 'number' && typeof vb === 'number') {
            return (va - vb) * dir
          }
          return String(va || '').localeCompare(String(vb || ''), 'zh-CN') * dir
        })
      }
      return rows
    },
    /**
     * Table data for the current page.
     */
    pagedStackItems () {
      const start = (this.listPage - 1) * this.listPageSize
      return this.filteredStackItems.slice(start, start + this.listPageSize)
    }
  },
  watch: {
    stackId (val) {
      if (!val) {
        this.loadStackList()
      } else {
        this.ensureStackListForSwitcher()
      }
    }
  },
  mounted () {
    this.loadStackList()
  },
  methods: {
    /**
     * Load the list of analyzable slice stacks (representative-image level, SBFSEM).
     */
    loadStackList () {
      this.stackLoading = true
      this.$api.image.list({
        microscope_code_in: 'SBFSEM',
        representative_only: true,
        page: 1,
        page_size: 200
      }).then((res) => {
        const data = (res && res.data) || {}
        this.stackItems = data.items || []
        this.listPage = 1
        this.clearSelection()
      }).catch(() => {
        this.stackItems = []
      }).finally(() => {
        this.stackLoading = false
      })
    },
    /**
     * Load the list once more if not yet loaded, for the top-bar project switcher.
     */
    ensureStackListForSwitcher () {
      if (this.stackItems.length || this.stackLoading) {
        return
      }
      this.loadStackList()
    },
    /**
     * Return to the project list page (does not open any stack).
     */
    goStackList () {
      this.$router.push({ path: '/sbfsem-analysis' })
    },
    /**
     * Open the stack analysis page of a project.
     * @param {object} row - image library list row
     */
    openStack (row) {
      const pid = String((row && row.project_id) || '').trim()
      if (!pid) {
        return
      }
      this.$router.push({ path: `/sbfsem-analysis/${encodeURIComponent(pid)}` })
    },
    /**
     * Switch project from the top-bar dropdown.
     * @param {string} projectId - project ID
     */
    openStackById (projectId) {
      const pid = String(projectId || '').trim()
      if (!pid || pid === this.stackId) {
        return
      }
      this.$router.push({ path: `/sbfsem-analysis/${encodeURIComponent(pid)}` })
    },
    /**
     * Display text of a dropdown option.
     * @param {object} item - stack list item
     */
    formatStackOption (item) {
      const name = String((item && item.project_name) || '').trim()
      const pid = String((item && item.project_id) || '').trim()
      const typeLabel = this.formatDataType(item)
      const base = (name && name !== pid) ? `${name} (${pid})` : (pid || name || '—')
      return typeLabel && typeLabel !== '—' ? `${typeLabel} · ${base}` : base
    },
    /**
     * Display name of the data type (SBFSEM).
     * @param {object} row - list row
     */
    formatDataType (row) {
      return formatMicroscopeFromRecord(row, this.$i18n.locale)
    },
    /**
     * Tag color of the data type.
     * @param {string} code - microscope_code
     */
    dataTypeTagType (code) {
      const c = String(code || '').trim().toUpperCase()
      if (c === 'SBFSEM') return 'success'
      return 'info'
    },
    /**
     * Go back to page 1 when the filter changes.
     */
    onFilterChange () {
      this.listPage = 1
    },
    /**
     * Table selection changed.
     * @param {Array} rows - selected rows
     */
    onSelectionChange (rows) {
      this.selectedStacks = rows || []
    },
    /**
     * Clear the table selection.
     */
    clearSelection () {
      this.selectedStacks = []
      const table = this.$refs.stackTableRef
      if (table && typeof table.clearSelection === 'function') {
        table.clearSelection()
      }
    },
    /**
     * Column sort changed (client-side sorting).
     * @param {object} payload - Element Plus sort-change payload
     */
    onSortChange (payload) {
      const prop = payload && payload.prop
      const order = payload && payload.order
      if (!prop || !order) {
        this.listSort = { prop: 'project_name', order: 'ascending' }
      } else {
        this.listSort = { prop, order }
      }
      this.listPage = 1
    },
    /**
     * Batch-delete selected stacks: fetch all slices of each project, then call image batch deletion.
     */
    onBatchDeleteStacks () {
      const rows = this.selectedStacks || []
      if (!rows.length) {
        return
      }
      const projectIds = rows.map((r) => r.project_id).filter(Boolean)
      const names = rows.map((r) => r.project_name || r.project_id).join(', ')
      this.$confirm(
        this.$t('sbfsem.batchDeleteConfirm', { count: projectIds.length, names }),
        this.$t('sbfsem.batchDelete'),
        { type: 'warning' }
      ).then(() => {
        this.batchDeleteLoading = true
        return this.collectStackImageIds(projectIds)
      }).then((imageIds) => {
        if (!imageIds.length) {
          this.$message.warning(this.$t('sbfsem.batchDeleteEmpty'))
          return null
        }
        return this.$api.image.batchDelete({ image_ids: imageIds })
      }).then((res) => {
        if (!res) return
        this.$message.success(this.$t('sbfsem.batchDeleteSuccess', { count: projectIds.length }))
        this.clearSelection()
        this.loadStackList()
      }).catch((err) => {
        if (err === 'cancel' || (err && err === 'close')) return
        this.$message.error((err && err.message) || this.$t('sbfsem.batchDeleteFail'))
      }).finally(() => {
        this.batchDeleteLoading = false
      })
    },
    /**
     * Collect all slice image_ids under several stack projects (paged fetch, compatible with API page_size <= 200).
     * @param {string[]} projectIds - list of project IDs
     * @returns {Promise<string[]>}
     */
    collectStackImageIds (projectIds) {
      const pageSize = 200
      const loadOneProject = (pid) => {
        const ids = []
        const fetchPage = (page) => {
          return this.$api.image.list({
            project_id: pid,
            microscope_code_in: 'SBFSEM',
            page,
            page_size: pageSize
          }).then((res) => {
            const data = (res && res.data) || {}
            const items = data.items || []
            items.forEach((it) => {
              if (it.image_id) ids.push(it.image_id)
            })
            const total = Number(data.total || 0)
            if (ids.length < total && items.length > 0) {
              return fetchPage(page + 1)
            }
            return ids
          })
        }
        return fetchPage(1)
      }
      return Promise.all((projectIds || []).map(loadOneProject)).then((groups) => {
        const ids = []
        groups.forEach((arr) => {
          arr.forEach((id) => {
            if (ids.indexOf(id) < 0) ids.push(id)
          })
        })
        return ids
      })
    }
  }
}
</script>

<style scoped>
.sbfsem-page {
  padding: 10px 14px 0;
}
.sbfsem-page-header,
.sbfsem-stack-picker {
  margin-bottom: 10px;
}
.sbfsem-page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 40px;
}
.sbfsem-page-header-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.sbfsem-page-header-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.sbfsem-header-switcher {
  width: 260px;
}
.page-title {
  margin: 0;
  font-size: 22px;
  font-weight: 600;
  color: var(--em-text-primary, #1e293b);
}
.page-subtitle {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--em-text-secondary, #64748b);
}
.stack-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 8px;
}
.stack-batch-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--em-text-secondary, #64748b);
}
.stack-pagination {
  margin-top: 10px;
  justify-content: flex-end;
}

@media (max-width: 1100px) {
  .sbfsem-page-header {
    align-items: flex-start;
    flex-direction: column;
  }

  .sbfsem-page-header-meta {
    width: 100%;
  }

  .sbfsem-header-switcher {
    flex: 1;
    width: auto;
  }
}

@media (max-width: 767px) {
  .sbfsem-page {
    padding: 8px 10px 0;
  }

  .page-title {
    font-size: 18px;
  }

  .page-subtitle {
    font-size: 12px;
  }

  .sbfsem-page-header-meta {
    flex-wrap: wrap;
  }

  .sbfsem-header-switcher {
    width: 100%;
    min-width: 0;
  }
}
.sbfsem-stack-picker :deep(.el-table__row) {
  cursor: pointer;
}
</style>
