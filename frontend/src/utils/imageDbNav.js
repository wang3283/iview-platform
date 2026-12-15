
const NAV_KEY = 'emview.imageDb.nav'

/**
 * Save the list context when entering the detail page from the image library
 * @param {object} vm ImageDb component instance
 * @param {string} imageId current image ID
 */
export function saveImageDbNavContext (vm, imageId) {
  if (!vm || !imageId) return
  const ids = (vm.items || []).map((i) => i.image_id).filter(Boolean)
  const index = ids.indexOf(imageId)
  const filters = typeof vm.buildFilterParams === 'function'
    ? vm.buildFilterParams()
    : {}
  const ctx = {
    ids,
    page: vm.page || 1,
    pageSize: vm.pageSize || 30,
    total: vm.total || ids.length,
    filters,
    modalityTab: (vm.$route && vm.$route.query && vm.$route.query.category) || 'all',
    statusTab: (vm.$route && vm.$route.query && vm.$route.query.status_tab) || '',
    /** @deprecated kept for the legacy detail-page back logic */
    categoryTab: (vm.$route && vm.$route.query && vm.$route.query.category) || 'all',
    pickFor: (vm.$route && vm.$route.query && vm.$route.query.pick_for) || '',
    index: index >= 0 ? index : 0
  }
  try {
    sessionStorage.setItem(NAV_KEY, JSON.stringify(ctx))
  } catch (e) {
    /* ignore quota */
  }
}

/**
 * Read the browsing context
 * @returns {object|null}
 */
export function loadImageDbNavContext () {
  try {
    const raw = sessionStorage.getItem(NAV_KEY)
    if (!raw) return null
    const ctx = JSON.parse(raw)
    if (!ctx || !Array.isArray(ctx.ids)) return null
    return ctx
  } catch (e) {
    return null
  }
}

/**
 * Write the updated context back
 * @param {object} ctx
 */
export function persistImageDbNavContext (ctx) {
  if (!ctx) return
  try {
    sessionStorage.setItem(NAV_KEY, JSON.stringify(ctx))
  } catch (e) {
    /* ignore */
  }
}

/**
 * Sync the index of the current image in the context
 * @param {object|null} ctx
 * @param {string} imageId
 * @returns {object|null}
 */
export function syncNavContextIndex (ctx, imageId) {
  if (!ctx || !imageId) return null
  const idx = (ctx.ids || []).indexOf(imageId)
  if (idx < 0) return { ...ctx, index: -1 }
  return { ...ctx, index: idx }
}

/**
 * Global position (1-based) and total count text
 * @param {object|null} ctx
 * @param {string} imageId
 * @returns {{ current: number, total: number }|null}
 */
export function navGlobalPosition (ctx, imageId) {
  if (!ctx || !imageId) return null
  const synced = syncNavContextIndex(ctx, imageId)
  if (!synced || synced.index < 0) return null
  const total = Number(synced.total) || synced.ids.length
  const current = (Number(synced.page) - 1) * Number(synced.pageSize) + synced.index + 1
  return { current, total }
}

/**
 * Whether previous/next browsing is possible (including across pages)
 * @param {object|null} ctx
 * @param {string} imageId
 */
export function navCanPrev (ctx, imageId) {
  if (!ctx || !imageId) return false
  const synced = syncNavContextIndex(ctx, imageId)
  if (!synced || synced.index < 0) return false
  if (synced.index > 0) return true
  return Number(synced.page) > 1
}

export function navCanNext (ctx, imageId) {
  if (!ctx || !imageId) return false
  const synced = syncNavContextIndex(ctx, imageId)
  if (!synced || synced.index < 0) return false
  if (synced.index < synced.ids.length - 1) return true
  const total = Number(synced.total) || 0
  return Number(synced.page) * Number(synced.pageSize) < total
}

/**
 * Resolve the previous/next target ID (fetching the adjacent page if needed)
 * @param {object} vm Vue instance (needs $api.image.list)
 * @param {object} ctx navigation context
 * @param {string} imageId current ID
 * @param {'prev'|'next'} direction
 * @returns {Promise<{ imageId: string, ctx: object }|null>}
 */
export function resolveAdjacentImage (vm, ctx, imageId, direction) {
  if (!vm || !ctx || !imageId) return Promise.resolve(null)
  let synced = syncNavContextIndex(ctx, imageId)
  if (!synced || synced.index < 0) return Promise.resolve(null)

  if (direction === 'prev') {
    if (synced.index > 0) {
      return Promise.resolve({
        imageId: synced.ids[synced.index - 1],
        ctx: { ...synced, index: synced.index - 1 }
      })
    }
    if (Number(synced.page) <= 1) return Promise.resolve(null)
    const prevPage = Number(synced.page) - 1
    return fetchPageIds(vm, synced, prevPage).then((ids) => {
      if (!ids.length) return null
      const nextCtx = { ...synced, ids, page: prevPage, index: ids.length - 1 }
      return { imageId: ids[ids.length - 1], ctx: nextCtx }
    })
  }

  if (synced.index < synced.ids.length - 1) {
    return Promise.resolve({
      imageId: synced.ids[synced.index + 1],
      ctx: { ...synced, index: synced.index + 1 }
    })
  }
  const total = Number(synced.total) || 0
  if (Number(synced.page) * Number(synced.pageSize) >= total) {
    return Promise.resolve(null)
  }
  const nextPage = Number(synced.page) + 1
  return fetchPageIds(vm, synced, nextPage).then((ids) => {
    if (!ids.length) return null
    const nextCtx = { ...synced, ids, page: nextPage, index: 0 }
    return { imageId: ids[0], ctx: nextCtx }
  })
}

function fetchPageIds (vm, ctx, page) {
  const params = {
    ...(ctx.filters || {}),
    page,
    page_size: ctx.pageSize || 30
  }
  return vm.$api.image.list(params)
    .then((r) => {
      const items = (r && r.data && r.data.items) || []
      return items.map((i) => i.image_id).filter(Boolean)
    })
    .catch(() => [])
}
