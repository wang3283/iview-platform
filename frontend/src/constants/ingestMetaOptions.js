// Preset options for the metadata fields of the upload page

/** Organ presets (free input allowed; dict_organ is used when available) */
export const ORGAN_PRESETS = [
  'root', 'nodule', 'stem', 'leaf', 'flower', 'fruit', 'seed'
]

/** Cell-level presets (stored code; label from i18n) */
export const CELL_LEVEL_PRESETS = [
  { code: 'cell', labelKey: 'ingest.field.cellLevelOptions.cell' },
  { code: 'organelle', labelKey: 'ingest.field.cellLevelOptions.organelle' }
]

/** i18n key for a stored cell-level code; empty for unknown values */
export function cellLevelLabelKey (code) {
  const key = String(code || '').trim()
  const hit = CELL_LEVEL_PRESETS.find((p) => p.code === key)
  return hit ? hit.labelKey : ''
}

/** Common scale-bar readings (um, free input allowed) */
export const SCALE_UM_PRESETS = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]

/** Default research group name for uploads (same as the back end) */
export const DEFAULT_RESEARCH_GROUP_NAME = 'EM Platform'
