<template>
  <section class="sbfsem-tab-section" :class="{ 'is-compact': compact, 'is-plain': plain, 'is-collapsible': collapsible }">
    <header
      v-if="title || subtitle || $slots.header"
      class="sbfsem-tab-section-head"
      @click="toggleOpen"
    >
      <slot name="header">
        <div class="sbfsem-tab-section-title-row">
          <h4 v-if="title" class="sbfsem-tab-section-title">{{ title }}</h4>
          <el-button
            v-if="collapsible"
            class="sbfsem-tab-section-toggle"
            size="small"
            link
            @click.stop="toggleOpen"
          >
            {{ innerOpen ? $t('sbfsem.tabSection.collapse') : $t('sbfsem.tabSection.expand') }}
          </el-button>
        </div>
        <p v-if="subtitle" class="sbfsem-tab-section-subtitle">{{ subtitle }}</p>
      </slot>
    </header>
    <div v-show="innerOpen" class="sbfsem-tab-section-body">
      <slot />
    </div>
  </section>
</template>

<script>
export default {
  name: 'SbfsemTabSection',
  props: {
    title: {
      type: String,
      default: ''
    },
    subtitle: {
      type: String,
      default: ''
    },
    compact: {
      type: Boolean,
      default: false
    },
    plain: {
      type: Boolean,
      default: false
    },
    collapsible: {
      type: Boolean,
      default: false
    },
    defaultCollapsed: {
      type: Boolean,
      default: false
    }
  },
  data () {
    return {
      innerOpen: !this.defaultCollapsed
    }
  },
  methods: {
    toggleOpen () {
      if (!this.collapsible) {
        return
      }
      this.innerOpen = !this.innerOpen
    }
  }
}
</script>
