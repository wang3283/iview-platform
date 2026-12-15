<template>
  <el-dialog
    v-model="vm.editDialog"
    :title="$t('imageDb.detailPage.editDialogTitle')"
    width="560px"
    destroy-on-close
  >
    <el-form v-if="vm.editForm" :model="vm.editForm" label-width="100px" size="default">
      <el-form-item :label="$t('imageDb.detailPage.imageName')">
        <el-input v-model="vm.editForm.image_name" />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.speciesCategory')">
        <DictCreatableSelect
          v-model="vm.editForm.sample_type_code"
          dict-type="sample_type"
          :placeholder="$t('ingest.field.speciesCategoryPh')"
          width="100%"
        />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.speciesName')">
        <el-input v-model="vm.editForm.species" />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.organ')">
        <OrganSelect
          v-model="vm.editForm.organ"
          :placeholder="$t('ingest.field.organPh')"
          :custom-placeholder="$t('ingest.field.organOtherPh')"
          :other-label="$t('ingest.field.organOther')"
        />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.tissue')">
        <el-input v-model="vm.editForm.tissue" />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.cellLevel')">
        <el-select
          v-model="vm.editForm.cell_level"
          filterable
          allow-create
          default-first-option
          clearable
          style="width: 100%"
        >
          <el-option
            v-for="c in vm.cellLevelPresets"
            :key="c.code || c"
            :label="c.labelKey ? $t(c.labelKey) : c"
            :value="c.code || c"
          />
        </el-select>
      </el-form-item>
      <el-form-item :label="$t('ingest.field.microscope')">
        <el-select
          v-model="vm.editForm.microscope_code"
          clearable
          filterable
          :placeholder="$t('ingest.field.microscopePh')"
          style="width: 100%"
        >
          <el-option
            v-for="o in vm.dictMicroscope"
            :key="o.code"
            :label="vm.microscopeDictLabel(o)"
            :value="o.code"
          />
        </el-select>
      </el-form-item>
      <el-form-item :label="$t('ingest.field.treatment')">
        <el-input v-model="vm.editForm.treatment" />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.replicateId')">
        <el-input v-model="vm.editForm.replicate_id" :placeholder="$t('ingest.field.replicateIdPh')" />
      </el-form-item>
      <el-form-item
        ref="editGroupingSection"
        :label="$t('ingest.lm.sampleGroups')"
      >
        <div class="lm-group-grid">
          <el-input
            v-model="vm.editForm.sample_time_point"
            :placeholder="$t('ingest.lm.timePointPh')"
          />
          <el-input
            v-model="vm.editForm.sample_batch_tag"
            :placeholder="$t('ingest.lm.batchTagPh')"
          />
        </div>
        <div
          v-for="(row, idx) in vm.editForm.custom_group_rows"
          :key="'ecg-' + idx"
          class="custom-group-row"
        >
          <el-input v-model="row.label" :placeholder="$t('ingest.lm.customGroupLabelPh')" />
          <el-input v-model="row.value" :placeholder="$t('ingest.lm.customGroupValuePh')" />
          <el-button type="danger" link @click="vm.removeEditCustomGroupRow(idx)">
            {{ $t('ingest.lm.removeRow') }}
          </el-button>
        </div>
        <el-button size="small" @click="vm.addEditCustomGroupRow">
          {{ $t('ingest.lm.addCustomGroup') }}
        </el-button>
      </el-form-item>
      <el-form-item :label="$t('ingest.field.uploader')">
        <el-input v-model="vm.editForm.operator" />
      </el-form-item>
      <el-form-item :label="$t('ingest.field.group')">
        <el-select
          v-model="vm.editForm.research_group_id"
          filterable
          clearable
          style="width: 100%"
          @change="vm.onEditResearchGroupChange"
        >
          <el-option
            v-for="g in vm.researchGroups"
            :key="g.group_id"
            :label="g.group_name"
            :value="g.group_id"
          />
        </el-select>
      </el-form-item>
      <el-form-item :label="$t('ingest.field.project')">
        <el-select
          v-model="vm.editForm.project_id"
          :placeholder="$t('ingest.field.projectPh')"
          clearable
          filterable
          style="width: 100%"
        >
          <el-option
            v-for="p in vm.projectOptions"
            :key="p.project_id"
            :label="p.project_name"
            :value="p.project_id"
          />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="vm.editDialog = false">{{ $t('imageDb.cancel') }}</el-button>
      <el-button type="primary" :loading="vm.editSaving" @click="vm.submitEditMeta">{{ $t('imageDb.save') }}</el-button>
    </template>
  </el-dialog>
</template>

<script>
// Register the child components (otherwise the edit dialog / dropdowns render blank)
import DictCreatableSelect from '../../../components/form/DictCreatableSelect.vue'
import OrganSelect from '../../../components/form/OrganSelect.vue'

export default {
  name: 'ImageDetailDialogs',
  components: {
    DictCreatableSelect,
    OrganSelect
  },
  props: {
    vm: { type: Object, required: true }
  }
}
</script>
