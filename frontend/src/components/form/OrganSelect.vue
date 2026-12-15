<!-- Organ selector: dictionary items + custom "Other", registered via ensure -->
<template>
  <div class="organ-select">
    <el-select
      :model-value="selectValue"
      filterable
      clearable
      :placeholder="placeholder"
      :style="{ width: width }"
      @update:model-value="onSelect"
    >
      <el-option
        v-for="o in options"
        :key="o.code"
        :label="formatLabel(o)"
        :value="o.code"
      />
      <el-option
        :label="otherLabel"
        :value="OTHER_VALUE"
      />
    </el-select>
    <el-input
      v-if="showCustom"
      v-model="customText"
      class="organ-custom-input"
      :placeholder="customPlaceholder"
      maxlength="80"
      clearable
      @keyup.enter="commitCustom"
      @blur="commitCustom"
    />
  </div>
</template>

<script>
/** Sentinel value distinct from other options; never written to image.organ */
const OTHER_VALUE = '__OTHER__'

export default {
  name: 'OrganSelect',
  props: {
    modelValue: { type: String, default: '' },
    placeholder: { type: String, default: '' },
    customPlaceholder: { type: String, default: '' },
    otherLabel: { type: String, default: 'Other' },
    width: { type: String, default: '100%' }
  },
  emits: ['update:modelValue'],
  data () {
    return {
      OTHER_VALUE,
      options: [],
      showCustom: false,
      customText: '',
      committing: false
    }
  },
  computed: {
    /**
     * Dropdown value: shown directly if in the dictionary; otherwise "Other" when custom text exists.
     */
    selectValue () {
      const val = (this.modelValue || '').trim()
      if (!val) {
        return this.showCustom ? OTHER_VALUE : null
      }
      if (this.knownCodes().has(val)) {
        return val
      }
      return OTHER_VALUE
    }
  },
  watch: {
    modelValue: {
      immediate: true,
      handler (val) {
        const name = (val || '').trim()
        if (!name) {
          return
        }
        if (!this.knownCodes().has(name)) {
          this.showCustom = true
          this.customText = name
        }
      }
    }
  },
  mounted () {
    this.loadOptions()
  },
  methods: {
    /**
     * Load the organ dictionary from the backend.
     */
    loadOptions () {
      return this.$api.system.listOrgan()
        .then((r) => {
          this.options = (r && r.data) || []
        })
        .catch(() => {
          this.options = []
        })
    },
    formatLabel (o) {
      if (!o) return ''
      const locale = this.$i18n && this.$i18n.locale
      const en = String(locale || '').toLowerCase().startsWith('en')
      if (en) {
        return String(o.name_en || o.name_zh || o.code || '').trim()
      }
      return String(o.name_zh || o.name_en || o.code || '').trim()
    },
    knownCodes () {
      return new Set((this.options || []).map((o) => o.code))
    },
    /**
     * Dropdown change: a preset is submitted directly; "Other" opens the input box.
     */
    onSelect (val) {
      if (!val) {
        this.showCustom = false
        this.customText = ''
        this.$emit('update:modelValue', '')
        return
      }
      if (val === OTHER_VALUE) {
        this.showCustom = true
        if (!this.customText) {
          this.$emit('update:modelValue', '')
        }
        return
      }
      this.showCustom = false
      this.customText = ''
      this.$emit('update:modelValue', val)
    },
    /**
     * Submit a custom organ: ensure writes it to the system dictionary and fills modelValue back.
     */
    commitCustom () {
      if (this.committing) {
        return
      }
      const name = (this.customText || '').trim()
      if (!name) {
        return
      }
      if (name === this.otherLabel) {
        this.$message.warning(this.$t('ingest.field.organOtherNeedDetail'))
        return
      }
      if (name === (this.modelValue || '').trim() && this.knownCodes().has(name)) {
        return
      }
      this.committing = true
      this.$api.system.ensureOrgan({ name_zh: name })
        .then((r) => {
          const data = (r && r.data) || {}
          const saved = data.name_zh || data.code || name
          this.$emit('update:modelValue', saved)
          return this.loadOptions().then(() => {
            this.showCustom = !this.knownCodes().has(saved)
            if (!this.showCustom) {
              this.customText = ''
            }
            if (data.created) {
              this.$message.success(this.$t('ingest.field.organRegistered', { name: saved }))
            }
          })
        })
        .catch(() => {})
        .finally(() => {
          this.committing = false
        })
    }
  }
}
</script>

<style scoped>
.organ-select {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
}
.organ-custom-input {
  width: 100%;
}
</style>
