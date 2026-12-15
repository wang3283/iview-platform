<template>
  <div class="main-layout-root">
  <el-container class="main-layout" :class="{ 'is-collapsed': layoutSidebarCollapsed, 'is-tablet': isTablet }">
    <el-aside v-if="!isMobile" :width="asideWidth" class="aside">
      <div class="brand-block">
        <router-link to="/dashboard" class="brand-link">
          <img v-if="layoutSidebarCollapsed" class="brand-mark" :src="brandMarkSrc" :alt="$t('common.appName')" />
          <img v-else class="brand-logo" :src="brandLogoSrc" :alt="$t('common.appName')" />
        </router-link>
        <el-button
          class="collapse-btn"
          text
          :title="layoutSidebarCollapsed ? $t('layout.sidebar.expand') : $t('layout.sidebar.collapse')"
          @click="toggleSidebar"
        >
          <el-icon><Expand v-if="layoutSidebarCollapsed" /><Fold v-else /></el-icon>
        </el-button>
      </div>

      <nav class="nav-scroll">
        <div v-for="group in visibleGroups" :key="group.key" class="nav-group">
          <div v-if="!layoutSidebarCollapsed" class="nav-group-title">{{ group.title }}</div>
          <el-menu
            :default-active="activeMenu"
            :collapse="layoutSidebarCollapsed"
            :default-openeds="group.key === 'common' ? defaultOpenedGroups : []"
            router
            background-color="transparent"
            text-color="var(--em-text-regular)"
            active-text-color="var(--em-active-text)"
          >
            <template v-if="group.key === 'common'">
              <el-menu-item v-for="item in groupBeforeImageDb" :key="item.path" :index="item.path">
                <el-icon><component :is="item.icon" /></el-icon>
                <template #title>{{ item.label }}</template>
              </el-menu-item>
              <el-sub-menu index="image-db">
                <template #title>
                  <el-icon><Picture /></el-icon>
                  <span>{{ $t('layout.nav.imageDb') }}</span>
                </template>
                <el-menu-item
                  v-for="item in imageDbNavItems"
                  :key="item.menuIndex"
                  :index="item.menuIndex"
                  :route="item.route"
                >
                  <el-icon><component :is="item.icon" /></el-icon>
                  <template #title>{{ item.label }}</template>
                </el-menu-item>
              </el-sub-menu>
              <el-sub-menu index="analysis">
                <template #title>
                  <el-icon><DataAnalysis /></el-icon>
                  <span>{{ $t('layout.nav.analysisGroup') }}</span>
                </template>
                <el-menu-item
                  v-for="item in analysisNavItems"
                  :key="item.menuIndex"
                  :index="item.menuIndex"
                  :route="{ path: item.path }"
                >
                  <el-icon><component :is="item.icon" /></el-icon>
                  <template #title>{{ item.label }}</template>
                </el-menu-item>
              </el-sub-menu>
            </template>
            <template v-else>
              <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">
                <el-badge
                  :value="navBadgeValue(item.path)"
                  :hidden="!navBadgeValue(item.path)"
                  :max="99"
                  class="nav-item-badge"
                >
                  <el-icon><component :is="item.icon" /></el-icon>
                </el-badge>
                <template #title>{{ item.label }}</template>
              </el-menu-item>
            </template>
          </el-menu>
        </div>

        <el-menu
          class="more-menu"
          :default-active="activeMenu"
          :collapse="layoutSidebarCollapsed"
          router
          background-color="transparent"
          text-color="var(--em-text-regular)"
          active-text-color="var(--em-active-text)"
          :default-openeds="defaultOpenedGroups"
        >
          <el-sub-menu index="more">
            <template #title>
              <el-icon><MoreFilled /></el-icon>
              <span>{{ $t('layout.nav.group.more') }}</span>
            </template>
            <el-menu-item v-for="item in moreItems" :key="item.path" :index="item.path">
              <el-icon><component :is="item.icon" /></el-icon>
              <template #title>{{ item.label }}</template>
            </el-menu-item>
          </el-sub-menu>
        </el-menu>
      </nav>

      <div class="layout-footer">
        <div class="layout-theme-switch" :class="{ 'is-collapsed': layoutSidebarCollapsed }">
          <span v-if="!layoutSidebarCollapsed" class="theme-switch-label">{{ $t('common.theme.label') }}</span>
          <el-radio-group
            v-model="themePreference"
            size="small"
            class="theme-radio-group"
            @change="onThemePreferenceChange"
          >
            <el-radio-button value="system" :title="layoutSidebarCollapsed ? $t('common.theme.system') : ''">
              <span v-if="layoutSidebarCollapsed" class="theme-icon-only">{{ $t('common.theme.systemShort') }}</span>
              <span v-else>{{ $t('common.theme.system') }}</span>
            </el-radio-button>
            <el-radio-button value="dark" :title="layoutSidebarCollapsed ? $t('common.theme.dark') : ''">
              <span v-if="layoutSidebarCollapsed" class="theme-icon-only">{{ $t('common.theme.darkShort') }}</span>
              <span v-else>{{ $t('common.theme.dark') }}</span>
            </el-radio-button>
            <el-radio-button value="light" :title="layoutSidebarCollapsed ? $t('common.theme.light') : ''">
              <span v-if="layoutSidebarCollapsed" class="theme-icon-only">{{ $t('common.theme.lightShort') }}</span>
              <span v-else>{{ $t('common.theme.light') }}</span>
            </el-radio-button>
          </el-radio-group>
        </div>
        <div v-if="!layoutSidebarCollapsed" class="layout-copyright">
          <div>{{ $t('common.copyright.line1') }}</div>
        </div>
      </div>
    </el-aside>

    <el-container class="content-shell">
      <el-header height="56px" class="header">
        <div class="header-left">
          <el-button v-if="isMobile" class="hamburger" text @click="mobileNavOpen = true">
            <el-icon><Menu /></el-icon>
          </el-button>
          <img v-if="isMobile" class="header-mark" :src="brandMarkSrc" alt="" />
          <div class="title">{{ pageTitle }}</div>
        </div>
        <div class="user">
          <span class="username" :title="userChipTitle">{{ username }}</span>
          <span
            v-if="researchGroupLabel"
            class="user-group"
            :title="researchGroupLabel"
          >{{ researchGroupLabel }}</span>
          <el-button link @click="onLogout">{{ $t('common.logout') }}</el-button>
        </div>
      </el-header>
      <div
        v-if="isDemoReadonly"
        class="demo-readonly-banner"
        :title="demoReadonlyTip"
      >
        {{ demoReadonlyBanner }}
      </div>
      <el-main class="main" :class="{ 'main--full-height': isFullHeightRoute }">
        <router-view />
      </el-main>
    </el-container>

    <el-drawer
      v-model="mobileNavOpen"
      size="286px"
      direction="ltr"
      class="mobile-nav-drawer"
      :with-header="false"
    >
      <div class="mobile-brand">
        <img class="brand-logo" :src="brandLogoSrc" :alt="$t('common.appName')" />
      </div>
      <el-menu
        :default-active="activeMenu"
        router
        background-color="transparent"
        text-color="var(--em-text-regular)"
        active-text-color="var(--em-active-text)"
        :default-openeds="defaultOpenedGroups"
        @select="mobileNavOpen = false"
      >
        <el-menu-item v-for="item in flatPrimaryItems" :key="item.path" :index="item.path">
          <el-badge
            :value="navBadgeValue(item.path)"
            :hidden="!navBadgeValue(item.path)"
            :max="99"
            class="nav-item-badge"
          >
            <el-icon><component :is="item.icon" /></el-icon>
          </el-badge>
          <template #title>{{ item.label }}</template>
        </el-menu-item>
        <el-sub-menu index="image-db">
          <template #title>
            <el-icon><Picture /></el-icon>
            <span>{{ $t('layout.nav.imageDb') }}</span>
          </template>
          <el-menu-item
            v-for="item in imageDbNavItems"
            :key="item.menuIndex"
            :index="item.menuIndex"
            :route="item.route"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.label }}</template>
          </el-menu-item>
        </el-sub-menu>
        <el-sub-menu index="analysis">
          <template #title>
            <el-icon><DataAnalysis /></el-icon>
            <span>{{ $t('layout.nav.analysisGroup') }}</span>
          </template>
          <el-menu-item
            v-for="item in analysisNavItems"
            :key="item.menuIndex"
            :index="item.menuIndex"
            :route="{ path: item.path }"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.label }}</template>
          </el-menu-item>
        </el-sub-menu>
        <el-sub-menu index="more">
          <template #title>
            <el-icon><MoreFilled /></el-icon>
            <span>{{ $t('layout.nav.group.more') }}</span>
          </template>
          <el-menu-item v-for="item in moreItems" :key="item.path" :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <template #title>{{ item.label }}</template>
          </el-menu-item>
        </el-sub-menu>
      </el-menu>
      <div class="mobile-theme-switch">
        <span class="theme-switch-label">{{ $t('common.theme.label') }}</span>
        <el-radio-group
          v-model="themePreference"
          size="small"
          class="theme-radio-group"
          @change="onThemePreferenceChange"
        >
          <el-radio-button value="system">{{ $t('common.theme.system') }}</el-radio-button>
          <el-radio-button value="dark">{{ $t('common.theme.dark') }}</el-radio-button>
          <el-radio-button value="light">{{ $t('common.theme.light') }}</el-radio-button>
        </el-radio-group>
      </div>
      <div class="mobile-copyright">
        <div>{{ $t('common.copyright.line1') }}</div>
        <div>{{ $t('common.copyright.line2') }}</div>
      </div>
    </el-drawer>
  </el-container>
  </div>
</template>

<script>
import {
  clearAuth,
  getCurrentUser,
  goLogin,
  isDemoReadonlyUser,
  setCurrentUser
} from '../utils/auth.js'
import {
  getAppliedTheme,
  getThemePreference,
  setThemePreference
} from '../utils/theme.js'
import { LOCALE_CHANGE_EVENT } from '../utils/locale.js'
import { BREAKPOINTS } from '../utils/viewport.js'
import {
  buildNavGroups,
  buildMoreItems,
  buildFlatPrimaryItems,
  buildImageDbNavItems,
  buildAnalysisNavItems,
  resolvePageTitle,
  resolveImageDbMenuIndex,
  isAnalysisRoute,
  NAV_COMMON_BEFORE,
  NAV_MORE,
  NAV_ANALYSIS
} from '../config/navigation.js'
import logoDark from '../assets/logo/emview-logo.svg'
import logoLight from '../assets/logo/emview-logo-light.svg'
import markDark from '../assets/logo/emview-mark.svg'
import markLight from '../assets/logo/emview-mark-light.svg'

export default {
  name: 'MainLayout',
  components: {},
  data () {
    return {
      username: '',
      researchGroups: [],
      isDemoReadonly: false,
      sidebarCollapsed: localStorage.getItem('emview.sidebarCollapsed') == null
        ? window.innerWidth < 1440
        : localStorage.getItem('emview.sidebarCollapsed') === '1',
      mobileNavOpen: false,
      isMobile: window.innerWidth <= BREAKPOINTS.mobileMax,
      isTablet: window.innerWidth > BREAKPOINTS.mobileMax
        && window.innerWidth <= BREAKPOINTS.tabletMax,
      themePreference: getThemePreference(),
      appliedTheme: getAppliedTheme(),
      localeVersion: 0,
      tabletSidebarExpanded: false
    }
  },
  computed: {
    /** Research group names shown in the top bar (joined with commas) */
    researchGroupLabel () {
      const names = (this.researchGroups || [])
        .map((g) => (g && (g.group_name || g.group_id)) || '')
        .map((s) => String(s).trim())
        .filter(Boolean)
      return names.join(', ')
    },
    userChipTitle () {
      const parts = [this.username, this.researchGroupLabel].filter(Boolean)
      return parts.join(' · ')
    },
    layoutSidebarCollapsed () {
      if (this.isTablet) {
        return !this.tabletSidebarExpanded
      }
      return this.sidebarCollapsed
    },
    visibleGroups () {
      this.localeVersion
      return buildNavGroups((key) => this.$t(key))
    },
    groupBeforeImageDb () {
      this.localeVersion
      return NAV_COMMON_BEFORE.map((item) => ({
        path: item.path,
        icon: item.icon,
        label: this.$t(item.labelKey)
      }))
    },
    groupAfterImageDb () {
      return []
    },
    imageDbNavItems () {
      this.localeVersion
      return buildImageDbNavItems((key) => this.$t(key))
    },
    analysisNavItems () {
      this.localeVersion
      return buildAnalysisNavItems((key) => this.$t(key))
    },
    moreItems () {
      this.localeVersion
      return buildMoreItems((key) => this.$t(key))
    },
    brandLogoSrc () {
      return this.appliedTheme === 'light' ? logoLight : logoDark
    },
    brandMarkSrc () {
      return this.appliedTheme === 'light' ? markLight : markDark
    },
    asideWidth () {
      return this.layoutSidebarCollapsed ? '68px' : '220px'
    },
    flatPrimaryItems () {
      this.localeVersion
      return buildFlatPrimaryItems((key) => this.$t(key))
    },
    activeMenu () {
      const parts = this.$route.path.split('/').filter(Boolean)
      const root = parts.length ? `/${parts[0]}` : '/dashboard'
      if (root === '/statistics') {
        return '/compare'
      }
      if (root === '/image-db') {
        return resolveImageDbMenuIndex(this.$route)
      }
      const analysisHit = NAV_ANALYSIS.find(
        (item) => this.$route.path === item.path || this.$route.path.startsWith(`${item.path}/`)
      )
      if (analysisHit) {
        return analysisHit.path
      }
      return root
    },
    defaultOpenedGroups () {
      const opened = []
      if (NAV_MORE.some((item) => item.path === this.activeMenu)) {
        opened.push('more')
      }
      if (this.$route.path.startsWith('/image-db')) {
        opened.push('image-db')
      }
      if (isAnalysisRoute(this.$route.path)) {
        opened.push('analysis')
      }
      return opened
    },
    pageTitle () {
      this.localeVersion
      return resolvePageTitle(this.activeMenu, (key) => this.$t(key), this.$route)
    },
    isFullHeightRoute () {
      return !!(this.$route.meta && this.$route.meta.fullHeight)
    },
    isAnnotationRoute () {
      const p = String((this.$route && this.$route.path) || '')
      return p.includes('/annotation')
    },
    demoReadonlyBanner () {
      this.localeVersion
      return this.isAnnotationRoute
        ? this.$t('common.demoReadonly.annotationBanner')
        : this.$t('common.demoReadonly.banner')
    },
    demoReadonlyTip () {
      this.localeVersion
      return this.isAnnotationRoute
        ? this.$t('common.demoReadonly.annotationTip')
        : this.$t('common.demoReadonly.tip')
    }
  },
  watch: {},
  mounted () {
    const user = getCurrentUser()
    this.applyUserProfile(user)
    // Refresh /me so the top bar gets the latest research group membership
    this.$api.auth.me()
      .then((resp) => {
        const u = (resp && resp.data) || {}
        this.applyUserProfile(u)
        if (u && u.user_id) {
          setCurrentUser({
            ...(getCurrentUser() || {}),
            ...u
          })
        }
      })
      .catch(() => {})
    window.addEventListener('resize', this.onResize)
    window.addEventListener('emview-theme-change', this.onThemeChange)
    window.addEventListener(LOCALE_CHANGE_EVENT, this.onLocaleChange)
    this.onResize()
  },
  beforeUnmount () {
    window.removeEventListener('resize', this.onResize)
    window.removeEventListener('emview-theme-change', this.onThemeChange)
    window.removeEventListener(LOCALE_CHANGE_EVENT, this.onLocaleChange)
  },
  methods: {
    /**
     * Fill the top bar name and research group from the login cache or /me data
     * @param {object|null} user
     */
    applyUserProfile (user) {
      if (!user) {
        this.username = ''
        this.researchGroups = []
        this.isDemoReadonly = false
        return
      }
      this.username = user.full_name || user.username || user.user_id || ''
      this.researchGroups = Array.isArray(user.research_groups)
        ? user.research_groups
        : []
      this.isDemoReadonly = isDemoReadonlyUser(user)
    },
    onLocaleChange () {
      this.localeVersion += 1
    },
    onThemeChange (event) {
      const detail = event && event.detail
      this.appliedTheme = (detail && detail.applied) || getAppliedTheme()
      if (detail && detail.preference) {
        this.themePreference = detail.preference
      }
    },
    onThemePreferenceChange (value) {
      setThemePreference(value)
      this.themePreference = value
      this.appliedTheme = getAppliedTheme()
    },
    toggleSidebar () {
      if (this.isTablet) {
        this.tabletSidebarExpanded = !this.tabletSidebarExpanded
        return
      }
      this.sidebarCollapsed = !this.sidebarCollapsed
      localStorage.setItem('emview.sidebarCollapsed', this.sidebarCollapsed ? '1' : '0')
    },
    onResize () {
      this.isMobile = window.innerWidth <= BREAKPOINTS.mobileMax
      this.isTablet = window.innerWidth > BREAKPOINTS.mobileMax
        && window.innerWidth <= BREAKPOINTS.tabletMax
      if (window.innerWidth > BREAKPOINTS.mobileMax && this.mobileNavOpen) {
        this.mobileNavOpen = false
      }
      if (!this.isTablet) {
        this.tabletSidebarExpanded = false
      }
    },
    onLogout () {
      clearAuth()
      goLogin()
    },
    navBadgeValue (path) {
      return 0
    }
  }
}
</script>

<style scoped>
.main-layout-root {
  height: 100vh;
  max-height: 100vh;
  overflow: hidden;
  background: var(--em-bg-app);
}

.main-layout {
  height: 100%;
  max-height: 100%;
  overflow: hidden;
  background: var(--em-bg-app);
}

.aside {
  height: 100vh;
  max-height: 100vh;
  flex-shrink: 0;
  background: var(--em-aside-linear), var(--em-bg-panel);
  border-right: 1px solid var(--em-border-base);
  display: flex;
  flex-direction: column;
  transition: width 0.2s ease, background 0.2s ease;
  overflow: hidden;
}

.brand-block {
  min-height: 70px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 12px 12px 16px;
  border-bottom: 1px solid var(--em-border-base);
  background: var(--em-bg-brand);
}

.brand-link {
  min-width: 0;
  flex: 1;
  display: flex;
  align-items: center;
  text-decoration: none;
}

.brand-logo {
  width: 170px;
  height: auto;
}

.brand-mark {
  width: 36px;
  height: 36px;
  margin: 0 auto;
}

.collapse-btn {
  width: 32px;
  height: 32px;
  color: var(--em-text-secondary);
}

.is-collapsed .brand-block {
  padding: 12px 10px;
  justify-content: center;
}

.is-collapsed .collapse-btn {
  position: absolute;
  top: 48px;
  left: 18px;
  width: 30px;
  height: 24px;
}

.nav-scroll {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 8px;
}

.nav-group {
  margin-bottom: 10px;
}

.nav-group-title {
  padding: 8px 10px 5px;
  color: var(--em-text-placeholder);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
}

.more-menu {
  margin-top: 4px;
}

.aside :deep(.el-menu) {
  --el-menu-item-height: 40px;
  --el-menu-sub-item-height: 38px;
}

.aside :deep(.el-menu-item),
.aside :deep(.el-sub-menu__title) {
  border-radius: var(--em-radius-md);
  margin: 2px 0;
}

.aside :deep(.el-menu-item.is-active) {
  border-left: 3px solid var(--em-color-accent);
}

.is-collapsed .aside :deep(.el-menu-item),
.is-collapsed .aside :deep(.el-sub-menu__title) {
  justify-content: center;
}

.layout-footer {
  flex-shrink: 0;
  border-top: 1px solid var(--em-border-base);
}



.layout-theme-switch {
  padding: 10px 12px 8px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.layout-theme-switch.is-collapsed {
  padding: 8px 6px;
  align-items: center;
}




.theme-switch-label {
  color: var(--em-text-placeholder);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.06em;
}

.theme-radio-group {
  width: 100%;
  display: flex;
}

.theme-radio-group :deep(.el-radio-button) {
  flex: 1;
}

.theme-radio-group :deep(.el-radio-button__inner) {
  width: 100%;
  padding: 6px 4px;
  font-size: 11px;
  background: var(--em-bg-field);
  color: var(--em-text-secondary);
  border-color: var(--em-border-base) !important;
  box-shadow: none !important;
}

.theme-radio-group :deep(.el-radio-button__original-radio:checked + .el-radio-button__inner) {
  background: var(--em-menu-active-bg);
  color: var(--em-active-text);
  border-color: var(--em-border-light) !important;
}

.layout-theme-switch.is-collapsed .theme-radio-group :deep(.el-radio-button__inner) {
  padding: 6px 0;
}

.theme-icon-only {
  font-size: 11px;
  font-weight: 700;
}

.layout-copyright {
  padding: 0 14px 14px;
  color: var(--em-text-placeholder);
  font-size: 10px;
  line-height: 1.45;
}

.content-shell {
  flex: 1;
  min-width: 0;
  height: 100vh;
  max-height: 100vh;
  overflow: hidden;
}

.header {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  background: var(--em-bg-header);
  border-bottom: 1px solid var(--em-border-base);
  padding: 0 20px;
  backdrop-filter: blur(18px);
  transition: background 0.2s ease;
}

.demo-readonly-banner {
  flex-shrink: 0;
  padding: 6px 20px;
  font-size: 13px;
  line-height: 1.4;
  text-align: center;
  color: var(--em-text-primary);
  background: color-mix(in srgb, var(--em-warning, #b45309) 16%, var(--em-bg-header));
  border-bottom: 1px solid var(--em-border-base);
}

.header-left {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
}

.hamburger {
  width: var(--em-touch-target-min);
  height: var(--em-touch-target-min);
  min-width: var(--em-touch-target-min);
  min-height: var(--em-touch-target-min);
  color: var(--em-text-primary);
}

.header-right .el-button.is-link {
  min-height: var(--em-touch-target-min);
  padding: 8px 10px;
}

.header-mark {
  width: 30px;
  height: 30px;
}

.title {
  min-width: 0;
  color: var(--em-text-primary);
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 10px;
}

.username {
  max-width: 140px;
  color: var(--em-text-regular);
  font-weight: 600;
  font-size: var(--em-font-sm);
  background-color: var(--em-user-chip-bg);
  padding: 4px 9px;
  border-radius: var(--em-radius-sm);
  border: 1px solid var(--em-border-base);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-group {
  max-width: 220px;
  color: var(--em-text-secondary, var(--em-text-regular));
  font-size: var(--em-font-sm);
  font-weight: 500;
  padding: 4px 9px;
  border-radius: var(--em-radius-sm);
  border: 1px solid var(--em-border-base);
  background: transparent;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.main {
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: auto;
  background: var(--em-main-radial), var(--em-bg-app);
  padding: var(--em-page-padding-desktop);
  transition: background 0.2s ease;
}

.main--full-height {
  overflow: hidden;
  display: flex;
  flex-direction: column;
}

.main--full-height > * {
  flex: 1;
  min-height: 0;
}

.mobile-brand {
  padding: 16px 12px 10px;
}


.mobile-theme-switch {
  margin: 12px 12px 0;
  padding: 10px 12px;
  border: 1px solid var(--em-border-base);
  border-radius: var(--em-radius-md);
  background: var(--em-bg-card);
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* Keep the badge inside the current menu item so it does not overlap the previous row (e.g. "Data download") */
.nav-item-badge {
  display: inline-flex;
  overflow: visible;
  vertical-align: middle;
}

.aside :deep(.el-menu-item) {
  overflow: visible;
}

.nav-item-badge :deep(.el-badge__content) {
  border: none;
  font-size: 10px;
  height: 16px;
  line-height: 16px;
  padding: 0 5px;
  z-index: 2;
}

.main-layout.is-collapsed .nav-item-badge :deep(.el-badge__content) {
  top: 4px;
  right: 2px;
}

.mobile-copyright {
  margin-top: 18px;
  padding: 14px 12px;
  border-top: 1px solid var(--em-border-base);
  color: var(--em-text-placeholder);
  font-size: 10px;
  line-height: 1.5;
}

.mobile-nav-drawer :deep(.el-drawer__body) {
  padding: 0;
}

@media (max-width: 1023px) {
  .main {
    padding: var(--em-page-padding-tablet);
  }
}

@media (max-width: 767px) {
  .header {
    padding: 0 10px;
  }

  .main {
    padding: var(--em-page-padding-mobile);
  }

  .username,
  .user-group {
    display: none;
  }
}
</style>
