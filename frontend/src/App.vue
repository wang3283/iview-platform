<template>
  <el-config-provider :locale="elementLocale">
    <router-view />
  </el-config-provider>
</template>

<script>
import { getElementPlusLocale } from './i18n/index.js'
import { getLocale, LOCALE_CHANGE_EVENT } from './utils/locale.js'
import { bindViewportTierListener } from './utils/viewport.js'

export default {
  name: 'App',
  data () {
    return {
      currentLocale: getLocale()
    }
  },
  computed: {
    elementLocale () {
      return getElementPlusLocale(this.currentLocale)
    }
  },
  mounted () {
    document.documentElement.lang = this.currentLocale
    this._unbindViewportTier = bindViewportTierListener()
    window.addEventListener(LOCALE_CHANGE_EVENT, this.onLocaleChange)
  },
  beforeUnmount () {
    if (this._unbindViewportTier) {
      this._unbindViewportTier()
      this._unbindViewportTier = null
    }
    window.removeEventListener(LOCALE_CHANGE_EVENT, this.onLocaleChange)
  },
  methods: {
    onLocaleChange (event) {
      const next = (event && event.detail && event.detail.locale) || getLocale()
      this.currentLocale = next
      document.documentElement.lang = next
    }
  }
}
</script>

<style>
#app {
  font-family: var(--em-font-family); /* font comes from theme variable */
  color: var(--em-text-primary);
  background-color: var(--em-bg-app);
  min-height: 100vh;
}
</style>
