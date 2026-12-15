
/**
 * Convert group-set detail groups into the editor structure
 * @param {object} data data returned by getGroupSet
 */
export function mapGroupSetToEditor (data) {
  const groups = (data && data.groups) || []
  return groups.map((g) => ({
    group_name: g.group_name,
    image_ids: g.image_ids || [],
    images: (g.images || []).map((i) => ({
      image_id: i.image_id,
      image_name: i.image_name || i.image_id
    }))
  }))
}

/**
 * Resolve the recommended source task ID from the group-set detail (AI or annotation task)
 * @param {object} data data returned by getGroupSet
 */
export function pickSourceTaskId (data) {
  if (!data) return ''
  if (data.suggested_source_task_id) {
    return String(data.suggested_source_task_id).trim()
  }
  const cands = data.source_task_candidates || []
  const ai = cands.find((c) => c.task_kind === 'ai')
  const ann = cands.find((c) => c.task_kind === 'annotation')
  const pick = ai || ann || cands[0]
  return pick && pick.task_id ? String(pick.task_id).trim() : ''
}

/**
 * Jump to the group comparison / summary config (Compare embedded in Statistics)
 * @param {import('vue-router').Router} router
 * @param {object} opts
 * @param {string} opts.groupSetId group set ID
 * @param {string} [opts.sourceTaskId] source AI/annotation task ID
 * @param {string} [opts.tab] setup | detail | result
 * @param {boolean} [opts.openGroups] whether to expand the group editor
 * @param {boolean} [opts.ensureSummary] try to auto-create a summary on entry (needs a source task and classes)
 */
export function goCompareWithGroupSet (router, opts) {
  const setId = (opts.groupSetId || '').trim()
  if (!setId) return
  const query = {
    tab: opts.tab || 'setup',
    group_set_id: setId,
    open_groups: opts.openGroups === false ? undefined : '1'
  }
  if (opts.ensureSummary) {
    query.ensure_summary = '1'
  }
  const src = (opts.sourceTaskId || '').trim()
  if (src) {
    if (src.startsWith('AN-')) {
      query.annotation_task_id = src
    } else {
      query.analysis_task_id = src
    }
  }
  router.push({ path: '/compare', query })
}
