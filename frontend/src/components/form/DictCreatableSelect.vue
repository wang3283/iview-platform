<template>
  <el-select
    :model-value="modelValue"
    :multiple="multiple"
    :collapse-tags="multiple"
    :collapse-tags-tooltip="multiple"
    filterable
    allow-create
    default-first-option
    clearable
    :placeholder="placeholder"
    :style="{ width: width }"
    @update:model-value="onInput"
  >
    <el-option
      v-for="o in options"
      :key="o.code"
      :label="formatLabel(o)"
      :value="o.code"
    />
  </el-select>
</template>

<script>
export default {
  name: 'DictCreatableSelect',
  props: {
    modelValue: { type: [String, Array], default: null },
    dictType: { type: String, required: true },
    multiple: { type: Boolean, default: false },
    placeholder: { type: String, default: 'Select or type' },
    width: { type: String, default: '200px' },
    microscopeCode: { type: String, default: null },
    sampleTypeCode: { type: String, default: null }
  },
  emits: ['update:modelValue'],
  data () {
    return {
      options: []
    }
  },
  watch: {
    microscopeCode () { this.loadOptions() },
    sampleTypeCode () { this.loadOptions() }
  },
  mounted () {
    this.loadOptions()
  },
  methods: {
    loadOptions () {
      if (this.dictType === 'sample_type') {
        this.$api.system.listSampleType()
          .then((r) => { this.options = r.data || [] })
          .catch(() => {})
        return
      }
      const params = {}
      if (this.microscopeCode) params.microscope_code = this.microscopeCode
      if (this.sampleTypeCode) params.sample_type_code = this.sampleTypeCode
      this.$api.system.listTargetType(params)
        .then((r) => { this.options = r.data || [] })
        .catch(() => {})
    },
    formatLabel (o) {
      const locale = this.$i18n && this.$i18n.locale
      const en = String(locale || '').toLowerCase().startsWith('en')
      const name = en
        ? (o.name_en || o.name_zh || o.code)
        : (o.name_zh || o.name_en || o.code)
      let suffix = ''
      if (o.status === 'pending') {
        suffix = en ? ' (pending)' : ' (pending)'
      } else if (o.scope === 'user') {
        suffix = en ? ' (mine)' : ' (mine)'
      }
      // English: official English name only; Chinese: name · code (to tell items apart)
      if (en) return `${name}${suffix}`
      return `${name} · ${o.code}${suffix}`
    },
    knownCodes () {
      return new Set((this.options || []).map((o) => o.code))
    },
    onInput (val) {
      const codes = this.multiple
        ? (Array.isArray(val) ? val : [])
        : (val ? [val] : [])
      const novel = codes.filter((c) => c && !this.knownCodes().has(c))
      if (novel.length) {
        const chain = this.dictType === 'sample_type'
          ? novel.reduce((p, code) => {
            return p.then(() => this.$api.system.proposeSampleType({ code, name_zh: code }))
          }, Promise.resolve())
          : this.$api.system.proposeTargetTypes({ codes: novel })
        chain
          .then(() => {
            if (novel.length) {
              this.$message.info('Saved as your custom item; an administrator must approve it in System Settings before it becomes visible globally')
            }
            this.loadOptions()
          })
          .catch(() => {})
      }
      this.$emit('update:modelValue', val)
    }
  }
}
</script>
