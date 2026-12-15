/**
 * Normalize to #RRGGBB; return fallback if invalid.
 */
export function normalizeHexColor (raw, fallback = '#64748B') {
  let text = String(raw || '').trim()
  if (!text) return fallback
  if (!text.startsWith('#')) text = `#${text}`
  if (!/^#[0-9A-Fa-f]{6}$/.test(text)) return fallback
  return `#${text.slice(1).toUpperCase()}`
}

const FALLBACK_PALETTE = [
  '#10B981',
  '#3B82F6',
  '#F59E0B',
  '#EF4444',
  '#8B5CF6',
  '#14B8A6',
  '#F97316',
  '#06B6D4',
  '#84CC16',
  '#EC4899',
  '#64748B',
  '#0EA5E9'
]

/**
 * Without a dictionary color, derive a stable fallback color from a hash of the code.
 */
export function fallbackColorForCode (code) {
  const key = String(code || '').trim()
  if (!key) return FALLBACK_PALETTE[FALLBACK_PALETTE.length - 1]
  let acc = 0
  for (let i = 0; i < key.length; i += 1) {
    acc = (acc * 31 + key.charCodeAt(i)) >>> 0
  }
  return FALLBACK_PALETTE[acc % FALLBACK_PALETTE.length]
}

/**
 * Resolve the final display color of a class from the task color map / dictionary rows.
 * @param {string} code
 * @param {Record<string,string>} classColorMap resolved task color map
 * @param {Array<{code:string,color?:string}>} dictTarget global dictionary (optional)
 */
export function resolveClassDisplayColor (code, classColorMap, dictTarget) {
  const key = String(code || '').trim()
  if (!key) return FALLBACK_PALETTE[FALLBACK_PALETTE.length - 1]
  const map = classColorMap || {}
  if (map[key]) return normalizeHexColor(map[key], fallbackColorForCode(key))
  const row = (dictTarget || []).find((d) => d && d.code === key)
  if (row && row.color) return normalizeHexColor(row.color, fallbackColorForCode(key))
  return fallbackColorForCode(key)
}

/**
 * #RRGGBB → rgba(r,g,b,a)
 */
export function hexToRgba (hex, alpha = 1) {
  const h = normalizeHexColor(hex, '#64748B')
  const r = parseInt(h.slice(1, 3), 16)
  const g = parseInt(h.slice(3, 5), 16)
  const b = parseInt(h.slice(5, 7), 16)
  const a = Number.isFinite(alpha) ? alpha : 1
  return `rgba(${r}, ${g}, ${b}, ${a})`
}
