
/** @typedef {{ path: string, labelKey: string, icon: string }} NavItemDef */

/** @type {NavItemDef[]} */
export const NAV_COMMON_BEFORE = [
  { path: '/dashboard', labelKey: 'layout.nav.dashboard', icon: 'HomeFilled' }
]

/** Image library sidebar: by instrument category */
export const IMAGE_DB_MODALITY_CATEGORIES = [
  { category: 'all', labelKey: 'layout.nav.imageDbAll', icon: 'Picture' },
  { category: 'sem', labelKey: 'layout.nav.imageDbSem', icon: 'Monitor' },
  { category: 'tem', labelKey: 'layout.nav.imageDbTem', icon: 'View' },
  { category: 'sbfsem', labelKey: 'layout.nav.imageDbSbfsem', icon: 'Grid' },
  { category: 'photo', labelKey: 'layout.nav.imageDbPhoto', icon: 'Camera' },
  { category: 'other', labelKey: 'layout.nav.imageDbOther', icon: 'Collection' }
]

/** Image library in-page tabs: filter by status/purpose (no longer in the sidebar) */
export const IMAGE_DB_STATUS_CATEGORIES = [
  { category: 'pending', labelKey: 'layout.nav.imageDbPending', icon: 'EditPen' },
  { category: 'annotated', labelKey: 'layout.nav.imageDbAnnotated', icon: 'Finished' }
]

/** @deprecated Kept for old references; all categories, instruments plus statuses */
export const IMAGE_DB_CATEGORIES = [
  ...IMAGE_DB_MODALITY_CATEGORIES,
  ...IMAGE_DB_STATUS_CATEGORIES
]

/** Special analysis submenu */
export const NAV_ANALYSIS = [
  { path: '/ai-analysis', labelKey: 'layout.nav.aiAnalysis', icon: 'MagicStick' },
  { path: '/sbfsem-analysis', labelKey: 'layout.nav.sbfsemAnalysis', icon: 'Grid' },
  { path: '/compare', labelKey: 'layout.nav.compare', icon: 'DataAnalysis' }
]

/** Annotation and models */
export const NAV_ANNOTATION = [
  { path: '/annotation', labelKey: 'layout.nav.annotation', icon: 'EditPen' }
]

/** @deprecated Kept for old references */
export const NAV_COMMON_AFTER = [
  ...NAV_ANALYSIS,
  ...NAV_ANNOTATION
]

/** @deprecated Kept for old references, flat list */
export const NAV_COMMON = [
  ...NAV_COMMON_BEFORE,
  { path: '/image-db', labelKey: 'layout.nav.imageDb', icon: 'Picture' },
  ...NAV_COMMON_AFTER
]

/** @type {NavItemDef[]} */
export const NAV_WORKFLOW = [
  { path: '/ingest', labelKey: 'layout.nav.ingest', icon: 'UploadFilled' },
  { path: '/download', labelKey: 'layout.nav.download', icon: 'Download' }
]

/** @type {NavItemDef[]} */
export const NAV_MORE = [
  { path: '/archive', labelKey: 'layout.nav.archive', icon: 'FolderOpened' },
  { path: '/system', labelKey: 'layout.nav.system', icon: 'Setting' }
]

/**
 * Resolve navigation item definitions into objects with display labels
 * @param {NavItemDef} item
 * @param {(key: string) => string} t
 */
export function resolveNavItem (item, t) {
  return {
    path: item.path,
    icon: item.icon,
    labelKey: item.labelKey,
    label: t(item.labelKey)
  }
}

/**
 * Image library sidebar submenu (instrument dimension only)
 * @param {(key: string) => string} t
 */
export function buildImageDbNavItems (t) {
  return IMAGE_DB_MODALITY_CATEGORIES.map(({ category, labelKey, icon }) => {
    const route = category === 'all'
      ? { path: '/image-db' }
      : { path: '/image-db', query: { category } }
    const menuIndex = category === 'all'
      ? '/image-db'
      : `/image-db?category=${category}`
    return {
      category,
      icon,
      labelKey,
      label: t(labelKey),
      route,
      menuIndex
    }
  })
}

/**
 * Special analysis submenu items
 * @param {(key: string) => string} t
 */
export function buildAnalysisNavItems (t) {
  return NAV_ANALYSIS.map((item) => ({
    ...resolveNavItem(item, t),
    menuIndex: item.path
  }))
}

/**
 * Build sidebar groups (depends on the vue-i18n t function)
 * @param {(key: string) => string} t
 */
export function buildNavGroups (t) {
  return [
    {
      key: 'common',
      title: t('layout.nav.group.common'),
      items: NAV_COMMON_BEFORE.map((item) => resolveNavItem(item, t))
    },
    {
      key: 'annotation',
      title: t('layout.nav.group.annotation'),
      items: NAV_ANNOTATION.map((item) => resolveNavItem(item, t))
    },
    {
      key: 'collaboration',
      title: t('layout.nav.group.collaboration'),
      items: NAV_WORKFLOW.map((item) => resolveNavItem(item, t))
    }
  ]
}

/**
 * Resolve the "More" submenu items
 * @param {(key: string) => string} t
 */
export function buildMoreItems (t) {
  return NAV_MORE.map((item) => resolveNavItem(item, t))
}

/**
 * Flatten the main navigation items (for the mobile drawer, without submenu items)
 * @param {(key: string) => string} t
 */
export function buildFlatPrimaryItems (t) {
  return [
    ...NAV_COMMON_BEFORE,
    ...NAV_ANNOTATION,
    ...NAV_WORKFLOW
  ].map((item) => resolveNavItem(item, t))
}

/**
 * Resolve the menu index of the current image library section (instrument sidebar items only)
 * @param {{ path: string, query?: Record<string, string> }} route
 */
export function resolveImageDbMenuIndex (route) {
  if (!route.path.startsWith('/image-db')) {
    return '/image-db'
  }
  const parts = route.path.split('/').filter(Boolean)
  if (parts.length > 1) {
    return '/image-db'
  }
  const cat = (route.query && route.query.category) || 'all'
  const modality = IMAGE_DB_MODALITY_CATEGORIES.map((item) => item.category)
  if (modality.includes(cat)) {
    return cat === 'all' ? '/image-db' : `/image-db?category=${cat}`
  }
  return '/image-db'
}

/**
 * Whether the current route is under the special analysis module
 * @param {string} path
 */
export function isAnalysisRoute (path) {
  return NAV_ANALYSIS.some((item) => path === item.path || path.startsWith(`${item.path}/`))
}

/**
 * Resolve the page title from the current route path
 * @param {string} activeMenu
 * @param {(key: string) => string} t
 * @param {{ path?: string, query?: Record<string, string> }} [route]
 */
export function resolvePageTitle (activeMenu, t, route) {
  if (route && route.path && route.path.startsWith('/image-db')) {
    const cat = (route.query && route.query.category) || 'all'
    const statusTab = route.query && route.query.status_tab
    if (statusTab) {
      const statusHit = IMAGE_DB_STATUS_CATEGORIES.find((item) => item.category === statusTab)
      if (statusHit) {
        return t(statusHit.labelKey)
      }
    }
    const hit = IMAGE_DB_MODALITY_CATEGORIES.find((item) => item.category === cat)
      || IMAGE_DB_STATUS_CATEGORIES.find((item) => item.category === cat)
    if (hit) {
      return t(hit.labelKey)
    }
  }
  const allDefs = [
    ...NAV_COMMON_BEFORE,
    ...NAV_ANALYSIS,
    ...NAV_ANNOTATION,
    ...NAV_WORKFLOW,
    ...NAV_MORE,
    { path: '/image-db', labelKey: 'layout.nav.imageDb' }
  ]
  const match = allDefs.find((item) => item.path === activeMenu)
    || allDefs.find((item) => route && route.path && route.path.startsWith(`${item.path}/`))
  return match ? t(match.labelKey) : t('common.appName')
}
