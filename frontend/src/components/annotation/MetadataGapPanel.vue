<template>
  <div v-if="preview" class="metadata-gap-panel">
    <el-alert
      :type="preview.ready ? 'success' : 'warning'"
      show-icon
      :closable="false"
      class="metadata-gap-alert"
      :title="preview.ready
        ? $t('annotation.metadataGap.readyTitle', { total: preview.total })
        : $t('annotation.metadataGap.missingTitle', { count: preview.unlabeled_count })"
    >
      <div v-if="preview.class_distribution && Object.keys(preview.class_distribution).length" class="metadata-gap-tags">
        <el-tag
          v-for="(cnt, cls) in preview.class_distribution"
          :key="cls"
          size="small"
        >
          {{ cls }} · {{ cnt }}
        </el-tag>
      </div>
    </el-alert>

    <div v-if="!preview.ready && missingRows.length" class="metadata-gap-body">
      <div class="metadata-gap-toolbar">
        <span class="metadata-gap-field">
          {{ $t('annotation.metadataGap.missingField') }}:
          <strong>{{ fieldLabel }}</strong>
        </span>
        <el-input
          v-model="keyword"
          clearable
          size="small"
          class="metadata-gap-search em-mono-input"
          :placeholder="$t('annotation.metadataGap.searchPlaceholder')"
        />
        <el-button size="small" @click="$emit('supplement', allMissingIds)">
          {{ $t('annotation.metadataGap.goSupplement') }}
        </el-button>
        <el-button size="small" type="warning" plain @click="$emit('remove-all', allMissingIds)">
          {{ $t('annotation.metadataGap.removeAllMissing', { count: allMissingIds.length }) }}
        </el-button>
      </div>

      <el-table
        :data="filteredRows"
        size="small"
        max-height="280"
        class="metadata-gap-table"
        row-key="image_id"
      >
        <el-table-column prop="image_id" :label="$t('annotation.metadataGap.colImageId')" min-width="140">
          <template #default="{ row }">
            <span class="em-mono">{{ row.image_id }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="image_name" :label="$t('annotation.metadataGap.colImageName')" min-width="120" show-overflow-tooltip />
        <el-table-column :label="$t('annotation.metadataGap.colCurrentValue')" min-width="100">
          <template #default="{ row }">
            <span v-if="row.not_found" class="metadata-gap-warn">
              {{ $t('annotation.metadataGap.notFound') }}
            </span>
            <span v-else-if="!row.current_value" class="metadata-gap-empty">
              {{ $t('annotation.metadataGap.emptyValue') }}
            </span>
            <span v-else>{{ row.current_value }}</span>
          </template>
        </el-table-column>
        <el-table-column :label="$t('annotation.metadataGap.colActions')" width="160" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="goDetail(row.image_id)">
              {{ $t('annotation.metadataGap.editMetadata') }}
            </el-button>
            <el-button link type="warning" size="small" @click="$emit('remove-one', row.image_id)">
              {{ $t('annotation.metadataGap.removeOne') }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <p v-if="filteredRows.length < missingRows.length" class="em-muted metadata-gap-filter-hint">
        {{ $t('annotation.metadataGap.filteredHint', {
          shown: filteredRows.length,
          total: missingRows.length
        }) }}
      </p>
    </div>
  </div>
</template>

<script>
/**
 * Preview panel for missing metadata labels
 *
 * Parameters:
 *   preview - object returned by the backend preview_metadata_labels
 *   labelSource - current label source value
 *
 * Events:
 *   remove-one(imageId) - remove a single image from the training set image list
 *   remove-all(imageIds[]) - remove missing images in bulk
 *   supplement(imageIds[]) - go to the image library to fill in metadata
 */
export default {
  name: 'MetadataGapPanel',
  props: {
    preview: {
      type: Object,
      default: null
    },
    labelSource: {
      type: String,
      default: ''
    }
  },
  emits: ['remove-one', 'remove-all', 'supplement'],
  data () {
    return {
      keyword: ''
    }
  },
  computed: {
    missingRows () {
      const p = this.preview
      if (!p || p.ready) return []
      if (Array.isArray(p.unlabeled_images) && p.unlabeled_images.length) {
        return p.unlabeled_images
      }
      return (p.unlabeled_image_ids || []).map((id) => ({
        image_id: id,
        image_name: '',
        current_value: null,
        not_found: false
      }))
    },
    allMissingIds () {
      return this.missingRows.map((r) => r.image_id).filter(Boolean)
    },
    filteredRows () {
      const kw = (this.keyword || '').trim().toLowerCase()
      if (!kw) return this.missingRows
      return this.missingRows.filter((row) => {
        const id = (row.image_id || '').toLowerCase()
        const name = (row.image_name || '').toLowerCase()
        return id.includes(kw) || name.includes(kw)
      })
    },
    fieldLabel () {
      const map = {
        segmentation: 'annotation.dataset.labelSourceSegmentation',
        classification_task: 'annotation.dataset.labelSourceClassificationTask',
        'metadata:microscope_code': 'annotation.dataset.labelSourceMetadataMicroscope',
        'metadata:sample_type_code': 'annotation.dataset.labelSourceMetadataSampleType',
        'metadata:sample_group': 'annotation.dataset.labelSourceMetadataSampleGroup',
        'metadata:tissue': 'annotation.dataset.labelSourceMetadataTissue',
        'metadata:organ': 'annotation.dataset.labelSourceMetadataOrgan'
      }
      const src = this.labelSource || (this.preview && this.preview.label_source) || ''
      const key = map[src]
      if (key) return this.$t(key)
      const field = this.preview && this.preview.metadata_field
      return field || '—'
    }
  },
  watch: {
    preview () {
      this.keyword = ''
    }
  },
  methods: {
    /** Open image details to fill in metadata */
    goDetail (imageId) {
      if (!imageId) return
      this.$router.push(`/image-db/${imageId}`)
    }
  }
}
</script>

<style scoped>
.metadata-gap-panel {
  margin-bottom: 12px;
}
.metadata-gap-alert {
  margin-bottom: 8px;
}
.metadata-gap-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}
.metadata-gap-body {
  border: 1px solid var(--em-border-soft, #e5e7eb);
  border-radius: 8px;
  padding: 10px 12px;
  background: var(--em-bg-subtle, #fafafa);
}
.metadata-gap-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.metadata-gap-field {
  font-size: 13px;
  color: var(--em-text-secondary, #64748b);
}
.metadata-gap-search {
  width: 180px;
}
.metadata-gap-table {
  width: 100%;
}
.metadata-gap-empty,
.metadata-gap-warn {
  color: var(--em-color-warning, #d97706);
}
.metadata-gap-filter-hint {
  margin: 6px 0 0;
  font-size: 12px;
}
</style>
