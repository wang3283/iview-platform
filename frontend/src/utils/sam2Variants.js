import { isEnglishLocale } from './dictLabel.js'

export const SAM2_DEFAULT_MODEL_ID = 'sam2_hiera_tiny'
export const INTERACTIVE_DEFAULT_MODEL_ID = SAM2_DEFAULT_MODEL_ID

const SAM2_VARIANT_META = {
  sam2_hiera_tiny: {
    label: 'SAM2 Tiny',
    hint_zh: 'Default, general interactive',
    hint_en: 'Default, general interactive',
    rank: 10
  },
  sam2_hiera_small: {
    label: 'Small',
    hint_zh: 'Finer detail',
    hint_en: 'Finer detail',
    rank: 20
  },
  sam2_hiera_base_plus: {
    label: 'Base+',
    hint_zh: 'Higher accuracy',
    hint_en: 'Higher accuracy',
    rank: 30
  },
  sam2_hiera_large: {
    label: 'Large',
    hint_zh: 'Highest accuracy, slower',
    hint_en: 'Highest accuracy, slower',
    rank: 40
  }
}

const MICRO_SAM_META = {
  micro_sam_vit_b_em_organelles: {
    label: 'μSAM EM (ViT-B)',
    hint_zh: 'TEM/SEM organelles',
    hint_en: 'TEM/SEM organelles',
    rank: 110
  },
  micro_sam_vit_t_em_organelles: {
    label: 'μSAM EM (Tiny)',
    hint_zh: 'TEM/SEM, lower VRAM',
    hint_en: 'TEM/SEM, lower VRAM',
    rank: 105
  },
  micro_sam_vit_b_lm: {
    label: 'μSAM LM (ViT-B)',
    hint_zh: 'Fluorescence general',
    hint_en: 'Fluorescence general',
    rank: 120
  }
}

/**
 * Strip SAM branding from display text (the front end does not expose the underlying model name)
 * @param {string} text
 */
function stripSamBranding (text) {
  return String(text || '')
    .replace(/SAM\s*[23]\.?\d*/gi, '')
    .replace(/\bsam\s*[23]\b/gi, '')
    .replace(/\(\s*sam[^)]*\)/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

/**
 * @param {{ hint_zh?: string, hint_en?: string }} preset
 * @param {string} [locale]
 */
function presetHint (preset, locale) {
  if (!preset) return ''
  return isEnglishLocale(locale)
    ? (preset.hint_en || preset.hint_zh || '')
    : (preset.hint_zh || preset.hint_en || '')
}

/**
 * Whether this is a SAM2 Hiera interactive model
 * @param {string} modelId
 */
export function isSam2InteractiveModel (modelId) {
  const mid = String(modelId || '').toLowerCase()
  return Object.prototype.hasOwnProperty.call(SAM2_VARIANT_META, mid)
    || mid.includes('sam2_hiera')
}

/**
 * Whether this is a μSAM interactive model
 * @param {string} modelId
 */
export function isMicroSamInteractiveModel (modelId) {
  const mid = String(modelId || '').toLowerCase()
  return Object.prototype.hasOwnProperty.call(MICRO_SAM_META, mid)
    || mid.startsWith('micro_sam_')
}

/**
 * Display label of a SAM2 model
 * @param {string} modelId
 * @param {object} meta XAL model meta
 * @param {string} [locale]
 */
export function sam2ModelLabel (modelId, meta, locale) {
  const mid = String(modelId || '')
  const en = isEnglishLocale(locale)
  const preset = SAM2_VARIANT_META[mid]
  if (preset) {
    const suffix = mid === SAM2_DEFAULT_MODEL_ID
      ? (en ? ' (default)' : ' (default)')
      : ''
    const hint = presetHint(preset, locale)
    return hint ? `${preset.label}${suffix} — ${hint}` : `${preset.label}${suffix}`
  }
  if (meta && meta.display_name) {
    const name = stripSamBranding(meta.display_name)
    if (name) return name
  }
  const lower = mid.toLowerCase()
  if (lower.includes('tiny')) return 'SAM2 Tiny'
  if (lower.includes('small')) return 'Small'
  if (lower.includes('base')) return 'Base+'
  if (lower.includes('large')) return 'Large'
  return en ? 'Standard' : 'Standard'
}

/**
 * Display label of an interactive segmentation model (SAM2 Tiny / μSAM)
 * @param {string} modelId
 * @param {object} meta
 * @param {string} [locale]
 */
export function interactiveSegModelLabel (modelId, meta, locale) {
  const mid = String(modelId || '')
  if (isSam2InteractiveModel(mid)) {
    return sam2ModelLabel(mid, meta, locale)
  }
  const preset = MICRO_SAM_META[mid]
  if (preset) {
    const hint = presetHint(preset, locale)
    return hint ? `${preset.label} — ${hint}` : preset.label
  }
  if (meta && meta.display_name) {
    return String(meta.display_name)
  }
  if (isMicroSamInteractiveModel(mid)) {
    return 'μSAM'
  }
  return mid || '—'
}

/**
 * Interactive model order: SAM2 Tiny first, then other SAM2, then μSAM
 * @param {string[]} modelIds
 */
export function sortInteractiveModelIds (modelIds) {
  const ids = (modelIds || []).slice()
  const rankOf = (mid) => {
    const sam2 = SAM2_VARIANT_META[mid]
    if (sam2) return sam2.rank
    const ms = MICRO_SAM_META[mid]
    if (ms) return ms.rank
    if (isSam2InteractiveModel(mid)) return 500
    if (isMicroSamInteractiveModel(mid)) return 600
    return 1000
  }
  return ids.sort((a, b) => {
    const ra = rankOf(a)
    const rb = rankOf(b)
    if (ra !== rb) return ra - rb
    return String(a).localeCompare(String(b))
  })
}

/**
 * Default is SAM2 Tiny; default_interactive_model_id from the API takes precedence
 * @param {string[]} modelIds
 * @param {string} apiDefault default_interactive_model_id returned by the backend
 */
export function preferInteractiveModelId (modelIds, apiDefault) {
  const ids = modelIds || []
  const preferred = apiDefault || INTERACTIVE_DEFAULT_MODEL_ID
  if (preferred && ids.includes(preferred)) {
    return preferred
  }
  if (ids.includes(INTERACTIVE_DEFAULT_MODEL_ID)) {
    return INTERACTIVE_DEFAULT_MODEL_ID
  }
  const sorted = sortInteractiveModelIds(ids)
  return sorted[0] || ''
}
