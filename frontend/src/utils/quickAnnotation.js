
import {
  normalizeTargetCodes,
  parseTargetCodesHint,
  mergeTargetCodeHints
} from './targetCode.js'
import { getLocale } from './locale.js'

export { normalizeTargetCodes, parseTargetCodesHint, mergeTargetCodeHints }

/** Task statuses in which annotation can still continue */
export const ACTIVE_ANNOTATION_STATUSES = [
  'unassigned',
  'pending_label',
  'labeling',
  'pending_review',
  'need_revision'
]

/** Status priority when continuing annotation (higher goes first) */
const ACTIVE_STATUS_RANK = {
  labeling: 50,
  need_revision: 40,
  pending_review: 30,
  pending_label: 20,
  unassigned: 10
}

/**
 * Generate the default task name
 * @param {string|null} imageName name of the first image
 * @param {number} imageCount number of images
 * @returns {string}
 */
export function defaultQuickTaskName (imageName, imageCount) {
  const stamp = new Date().toISOString().slice(0, 10)
  const en = String(getLocale() || '').toLowerCase().startsWith('en')
  const prefix = en ? 'Annotation' : 'Annotation'
  if (imageCount === 1 && imageName) {
    const short = String(imageName).slice(0, 24)
    return `${prefix}-${short}`
  }
  if (imageCount > 1) {
    return en
      ? `${prefix}-${stamp} (${imageCount} images)`
      : `${prefix}-${stamp} (${imageCount} images)`
  }
  return `${prefix}-${stamp}`
}

/**
 * Query the in-progress annotation tasks linked to a single image
 * @param {object} vm Vue component instance (needs $api)
 * @param {string} imageId image ID
 * @returns {Promise<object[]>}
 */
export function findActiveTasksForImage (vm, imageId) {
  if (!vm || !vm.$api || !imageId) {
    return Promise.resolve([])
  }
  return vm.$api.annotation.listTasks({
    image_id: imageId,
    scope: 'active',
    page: 1,
    page_size: 50
  }).then((r) => {
    const rows = (r && r.data && r.data.items) || []
    return rows.filter((t) => ACTIVE_ANNOTATION_STATUSES.includes(t.status))
  }).catch(() => [])
}

/**
 * Pick the best task to continue annotating from the in-progress tasks
 * Priority: labeling > need_revision > pending_review > pending_label > unassigned,
 * then more objects, then most recently updated first
 * @param {object[]} tasks in-progress task list
 * @returns {object|null}
 */
export function pickBestActiveTask (tasks) {
  const list = Array.isArray(tasks) ? tasks.filter(Boolean) : []
  if (!list.length) return null
  return list.slice().sort((a, b) => {
    const ra = ACTIVE_STATUS_RANK[a.status] || 0
    const rb = ACTIVE_STATUS_RANK[b.status] || 0
    if (rb !== ra) return rb - ra
    const ca = Number(a.object_count || 0)
    const cb = Number(b.object_count || 0)
    if (cb !== ca) return cb - ca
    const ta = Date.parse(a.updated_at || a.created_at || '') || 0
    const tb = Date.parse(b.updated_at || b.created_at || '') || 0
    return tb - ta
  })[0]
}

/**
 * Enter the annotation editor
 * @param {object} vm Vue instance (needs $router)
 * @param {string} taskId task ID
 * @param {string|null} imageId preferred image ID
 */
export function goAnnotationEditor (vm, taskId, imageId) {
  if (!vm || !vm.$router || !taskId) return
  const query = imageId ? { image_id: String(imageId) } : {}
  vm.$router.push({ path: `/annotation/${taskId}`, query })
}
