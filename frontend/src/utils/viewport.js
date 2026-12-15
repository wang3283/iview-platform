
/** Breakpoints (px): kept in sync with MainLayout / site-wide CSS */
export const BREAKPOINTS = {
  mobileMax: 767,
  tabletMax: 1023
}

export const VIEWPORT_CHANGE_EVENT = 'emview-viewport-change'

/**
 * Return the current layout tier for the window width.
 *
 * Parameters:
 *   width: optional width, defaults to window.innerWidth
 *
 * Returns:
 *   'mobile' | 'tablet' | 'desktop'
 */
export function getViewportTier(width) {
  const w = typeof width === 'number' ? width : window.innerWidth
  if (w <= BREAKPOINTS.mobileMax) {
    return 'mobile'
  }
  if (w <= BREAKPOINTS.tabletMax) {
    return 'tablet'
  }
  return 'desktop'
}

/**
 * Write the tier to html[data-viewport] for global CSS.
 *
 * Parameters:
 *   tier: mobile | tablet | desktop
 */
export function applyViewportTierToDocument(tier) {
  if (typeof document === 'undefined') {
    return
  }
  document.documentElement.setAttribute('data-viewport', tier || getViewportTier())
}

/**
 * Listen to resize and sync the document tier; returns an unsubscribe function.
 *
 * Parameters:
 *   none
 */
export function bindViewportTierListener() {
  let rafId = 0
  const onResize = () => {
    if (rafId) {
      return
    }
    rafId = window.requestAnimationFrame(() => {
      rafId = 0
      const tier = getViewportTier()
      applyViewportTierToDocument(tier)
      window.dispatchEvent(new CustomEvent(VIEWPORT_CHANGE_EVENT, { detail: { tier } }))
    })
  }
  applyViewportTierToDocument(getViewportTier())
  window.addEventListener('resize', onResize, { passive: true })
  return () => {
    window.removeEventListener('resize', onResize)
    if (rafId) {
      window.cancelAnimationFrame(rafId)
    }
  }
}

/**
 * Vue Options API mixin: provides computed properties such as viewportTier / isMobileViewport.
 */
export const viewportMixin = {
  data() {
    return {
      viewportTier: getViewportTier()
    }
  },
  computed: {
    isMobileViewport() {
      return this.viewportTier === 'mobile'
    },
    isTabletViewport() {
      return this.viewportTier === 'tablet'
    },
    isDesktopViewport() {
      return this.viewportTier === 'desktop'
    },
    isCompactViewport() {
      return this.viewportTier !== 'desktop'
    }
  },
  mounted() {
    this._onViewportTierChange = (event) => {
      const tier = event && event.detail && event.detail.tier
      this.viewportTier = tier || getViewportTier()
    }
    window.addEventListener(VIEWPORT_CHANGE_EVENT, this._onViewportTierChange)
    this.viewportTier = getViewportTier()
  },
  beforeUnmount() {
    if (this._onViewportTierChange) {
      window.removeEventListener(VIEWPORT_CHANGE_EVENT, this._onViewportTierChange)
    }
  }
}
