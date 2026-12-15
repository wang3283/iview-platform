<template>
  <div class="task-image-scale-table">
    <div class="batch-bar">
      <span class="batch-summary">
        Selected <strong>{{ selectedIds.length }}</strong> / {{ rows.length }}
      </span>
      <el-button
        v-for="um in presets"
        :key="'b-' + um"
        size="small"
        :disabled="!selectedIds.length"
        :loading="batchLoading"
        @click="applyBatch(um)"
      >
        Batch {{ um }} μm
      </el-button>
      <el-input-number
        v-model="batchCustomUm"
        :min="0.001"
        :step="1"
        size="small"
        controls-position="right"
        placeholder="Custom"
        class="batch-custom"
      />
      <el-button
        size="small"
        type="primary"
        :disabled="!selectedIds.length"
        :loading="batchLoading"
        @click="applyBatchCustom"
      >
        Apply to selected
      </el-button>
      <el-button
        size="small"
        :disabled="!selectedIds.length"
        :loading="batchLoading"
        @click="onBatchOcr"
      >
        OCR selected
      </el-button>
    </div>

    <el-table
      ref="tableRef"
      :data="rows"
      stripe
      size="small"
      row-key="image_id"
      max-height="280"
      @selection-change="onSelectionChange"
    >
      <el-table-column type="selection" width="42" reserve-selection />
      <el-table-column label="Image" min-width="180" show-overflow-tooltip>
        <template #default="scope">
          <span class="image-name-cell" :title="scope.row.image_id">
            {{ scope.row.image_name || scope.row.image_id }}
          </span>
        </template>
      </el-table-column>
      <el-table-column prop="object_count" label="Objects" width="72" align="center" />
      <el-table-column label="Group" width="130">
        <template #default="scope">
          <el-select
            :model-value="groupNameForRow(scope.row.image_id)"
            size="small"
            placeholder="Ungrouped"
            @change="(v) => onGroupChange(scope.row.image_id, v)"
          >
            <el-option label="Ungrouped" value="" />
            <el-option
              v-for="g in groupOptions"
              :key="'sc-' + g.group_id"
              :label="g.group_name"
              :value="g.group_name"
            />
          </el-select>
        </template>
      </el-table-column>
      <el-table-column label="Scale bar (μm)" width="150">
        <template #default="scope">
          <el-input-number
            :model-value="scaleDraftValue(scope.row)"
            :min="0.001"
            :step="1"
            size="small"
            controls-position="right"
            placeholder="—"
            :disabled="!!rowSaving[scope.row.image_id]"
            @change="(v) => onScaleInput(scope.row, v)"
          />
        </template>
      </el-table-column>
      <el-table-column label="Calibration" width="88" align="center">
        <template #default="scope">
          <el-tag v-if="scope.row.scale_calibrated" size="small" type="success">Calibrated</el-tag>
          <el-tag v-else size="small" type="warning">Not calibrated</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="Pixel size" min-width="120">
        <template #default="scope">
          <span v-if="scope.row.pixel_size_um" class="em-muted pixel-hint">
            1 px = {{ formatPixel(scope.row.pixel_size_um) }} μm
          </span>
          <span v-else class="em-muted">—</span>
        </template>
      </el-table-column>
      <el-table-column label="Actions" width="120" fixed="right">
        <template #default="scope">
          <el-button
            link
            type="primary"
            size="small"
            @click="$emit('focus-image', scope.row.image_id)"
          >
            View objects
          </el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>

<script>
/**
 * Per-image scale bar table of a task
 * props.rows: items from the analysis results
 * props.taskId: used to recompute physical object sizes after saving
 */
export default {
  name: 'TaskImageScaleTable',
  props: {
    rows: { type: Array, default: () => [] },
    taskId: { type: String, required: true },
    groupOptions: { type: Array, default: () => [] },
    imageGroups: { type: Object, default: () => ({}) },
    presets: {
      type: Array,
      default () {
        return [1, 2, 5, 10]
      }
    }
  },
  emits: ['updated', 'focus-image', 'assign-group'],
  data () {
    return {
      selectedIds: [],
      batchLoading: false,
      batchCustomUm: null,
      rowSaving: {}
    }
  },
  methods: {
    formatPixel (v) {
      if (v == null) return '—'
      return Number(v).toFixed(4)
    },
    scaleDraftValue (row) {
      const v = row.scale_bar_real_length
      return v != null && v > 0 ? Number(v) : undefined
    },
    groupNameForRow (imageId) {
      const ig = this.imageGroups && this.imageGroups[imageId]
      return (ig && ig.group_name) || ''
    },
    onGroupChange (imageId, groupName) {
      this.$emit('assign-group', imageId, groupName || null)
    },
    onSelectionChange (rows) {
      this.selectedIds = (rows || []).map((r) => r.image_id)
    },
    /**
     * Edit the scale bar reading of one image
     * @param {object} row Result row
     * @param {number|null} um
     */
    onScaleInput (row, um) {
      if (!row || !row.image_id) return
      if (um == null || um <= 0) return
      this.saveOne(row.image_id, um, { quiet: true })
    },
    applyBatchCustom () {
      const v = this.batchCustomUm
      if (v == null || v <= 0) {
        this.$message.warning('Please enter a valid scale bar reading')
        return
      }
      this.applyBatch(v)
    },
    /**
     * Apply the scale bar reading in batch
     * @param {number} um
     */
    applyBatch (um) {
      if (!this.selectedIds.length) return
      this.batchLoading = true
      this.runSequential(this.selectedIds, (imageId) => this.saveOne(imageId, um, { quiet: true }))
        .then((ok) => {
          this.$message.success(`Set scale bar ${um} μm for ${ok} images`)
          this.$emit('updated', { image_ids: [...this.selectedIds] })
        })
        .catch(() => {
          this.$message.error('Failed to save the scale bar of some images')
        })
        .finally(() => { this.batchLoading = false })
    },
    onBatchOcr () {
      if (!this.selectedIds.length) return
      this.batchLoading = true
      this.runSequential(this.selectedIds, (imageId) => {
        return this.$api.ingest.autoScale(imageId, true).then((r) => {
          const d = (r && r.data) || {}
          if (this.taskId && d.is_calibrated) {
            return this.$api.analysis.recalcImageMetrics(this.taskId, imageId)
          }
          return r
        })
      })
        .then((ok) => {
          this.$message.success(`Tried OCR on ${ok} images`)
          this.$emit('updated', { image_ids: [...this.selectedIds] })
        })
        .finally(() => { this.batchLoading = false })
    },
    /**
     * Save the scale bar of one image and optionally recompute
     * @param {string} imageId
     * @param {number} um
     * @param {object} opts
     */
    saveOne (imageId, um, opts = {}) {
      this.rowSaving = { ...this.rowSaving, [imageId]: true }
      return this.$api.image.setScaleLabel(imageId, {
        scale_label_um: um,
        scale_bar_unit: 'μm'
      })
        .then(() => {
          if (this.taskId) {
            return this.$api.analysis.recalcImageMetrics(this.taskId, imageId)
          }
          return null
        })
        .then(() => {
          if (!opts.quiet) {
            this.$message.success(`Saved scale bar ${um} μm for ${imageId}`)
          }
          this.$emit('updated', { image_ids: [imageId] })
          return 1
        })
        .catch((err) => {
          if (!opts.quiet) {
            this.$message.error(`Failed to save ${imageId}`)
          }
          return Promise.reject(err)
        })
        .finally(() => {
          const next = { ...this.rowSaving }
          delete next[imageId]
          this.rowSaving = next
        })
    },
    runSequential (ids, fn) {
      let count = 0
      let chain = Promise.resolve()
      ids.forEach((id) => {
        chain = chain.then(() => fn(id).then(() => { count += 1 }))
      })
      return chain.then(() => count)
    }
  }
}
</script>

<style scoped>
.task-image-scale-table {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.batch-summary {
  font-size: 12px;
  color: var(--em-text-secondary);
  margin-right: 4px;
}

.batch-custom {
  width: 110px;
}

.image-id {
  font-size: 11px;
}

.pixel-hint {
  font-size: 11px;
}
</style>
