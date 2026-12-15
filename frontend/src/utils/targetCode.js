
/**
 * AI / task-level placeholder code, cannot be used as a single-object annotation class
 */
const META_TARGET_CODES = new Set([
  '__all__',
  '__all_targets__',
  'all',
  'auto',
  '*',
  'multi',
  'plant_organelle'
])

/**
 * Whether the target code can be used for single-object annotation
 * @param {string|null|undefined} raw
 * @returns {boolean}
 */
export function isAnnotatableTargetCode (raw) {
  const code = sanitizeTargetCode(raw)
  if (!code) return false
  const lower = code.toLowerCase()
  return !META_TARGET_CODES.has(code) && !META_TARGET_CODES.has(lower)
}

/**
 * Filter the list of annotatable classes (deduplicated, order kept)
 * @param {string[]|null} arr
 * @returns {string[]}
 */
export function filterAnnotatableTargetCodes (arr) {
  const seen = new Set()
  const out = []
  ;(arr || []).forEach((raw) => {
    const code = sanitizeTargetCode(raw)
    if (!isAnnotatableTargetCode(code)) return
    const key = code.toLowerCase()
    if (seen.has(key)) return
    seen.add(key)
    out.push(code)
  })
  return out
}

/**
 * Normalize a single class code
 * @param {string|null|undefined} raw User input or dictionary code
 * @returns {string}
 */
export function sanitizeTargetCode (raw) {
  let s = String(raw || '').trim()
  if (!s) return ''
  s = s.replace(/\s+/g, '_')
  // Same as Python re.sub(r"[^\w\-]", "", s): \w includes Unicode letters (including Chinese)
  s = s.replace(/[^\p{L}\p{N}_-]/gu, '')
  return s.slice(0, 60)
}

/**
 * Normalize a list of classes in batch
 * @param {string[]|null} arr
 * @returns {string[]}
 */
export function normalizeTargetCodes (arr) {
  return (arr || []).map((item) => sanitizeTargetCode(item)).filter(Boolean)
}

/**
 * Parse classes from a comma-separated string
 * @param {string|null|undefined} text
 * @returns {string[]}
 */
export function parseTargetCodesHint (text) {
  if (!text) return []
  return normalizeTargetCodes(String(text).split(','))
}

/**
 * Merge target_codes hints of multiple images (deduplicated, order kept)
 * @param {string[]|null} hints
 * @returns {string[]}
 */
export function mergeTargetCodeHints (hints) {
  const seen = new Set()
  const out = []
  ;(hints || []).forEach((raw) => {
    parseTargetCodesHint(raw).forEach((code) => {
      if (!seen.has(code)) {
        seen.add(code)
        out.push(code)
      }
    })
  })
  return out
}
