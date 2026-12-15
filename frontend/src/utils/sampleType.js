
/**
 * Merge sample_type_code up through parent_code to the top-level group
 * @param {string|null|undefined} code sample type code
 * @param {Array<{code:string,parent_code?:string}>} options dictionary options (including parent_code)
 * @returns {string|null}
 */
export function resolveSampleGroup (code, options) {
  const parentMap = {}
  ;(options || []).forEach((o) => {
    if (o && o.code) parentMap[o.code] = o.parent_code || null
  })
  let cur = String(code || '').trim()
  if (!cur) return null
  const seen = new Set()
  while (cur && !seen.has(cur)) {
    seen.add(cur)
    const parent = parentMap[cur]
    if (!parent) return cur
    cur = parent
  }
  return cur || null
}

/**
 * Dictionary code → display name
 * @param {string|null|undefined} code
 * @param {Array<{code:string,name_zh?:string}>} options
 * @returns {string}
 */
export function sampleTypeDisplayName (code, options) {
  const val = String(code || '').trim()
  if (!val) return ''
  const hit = (options || []).find((o) => o.code === val)
  return (hit && hit.name_zh) ? hit.name_zh : val
}
