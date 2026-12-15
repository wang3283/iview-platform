
import i18n from '../i18n/index.js'

const CLASS_LABELS_ZH = {
  chloroplast: 'Chloroplast',
  mitochondria: 'Mitochondria',
  mitochondrion: 'Mitochondria',
  nucleus: 'Nucleus',
  thylakoid: 'Granum',
  plant_organelle: 'Plant organelle',
  __all__: 'All targets',
  __all_targets__: 'All classes',
  all: 'All targets'
}

const CLASS_LABELS_EN = {
  chloroplast: 'Chloroplast',
  mitochondria: 'Mitochondria',
  mitochondrion: 'Mitochondria',
  nucleus: 'Nucleus',
  thylakoid: 'Granum',
  plant_organelle: 'Plant organelle',
  __all__: 'All targets',
  __all_targets__: 'All classes',
  all: 'All targets'
}

/**
 * Convert class_name / target_code to a display label
 * @param {string} code
 * @returns {string}
 */
export function classLabel (code) {
  const raw = (code || '').trim()
  if (!raw) return '-'
  if (raw === '__all__' || raw.toLowerCase() === 'all') {
    return resolveClassLabel('__all__')
  }
  if (raw.includes(',')) {
    return raw.split(',').map((s) => classLabel(s.trim())).join(
      i18n.global.locale === 'en-US' ? ', ' : ', '
    )
  }
  return resolveClassLabel(raw)
}

/**
 * @param {string} code
 */
function resolveClassLabel (code) {
  const lower = code.toLowerCase()
  const path = `aiAnalysis.classLabels.${code}`
  const fromI18n = i18n.global.t(path)
  if (fromI18n !== path) return fromI18n
  const pathLower = `aiAnalysis.classLabels.${lower}`
  const fromLower = i18n.global.t(pathLower)
  if (fromLower !== pathLower) return fromLower
  const en = String(i18n.global.locale || '').toLowerCase().startsWith('en')
  if (en) {
    return CLASS_LABELS_EN[code] || CLASS_LABELS_EN[lower] || code
  }
  return CLASS_LABELS_ZH[code] || CLASS_LABELS_ZH[lower] || code
}

/**
 * AI task dropdown / list: show the task name first
 */
export function aiTaskLabel (task) {
  if (!task) return ''
  const name = (task.task_name || '').trim()
  const id = task.task_id || ''
  const sep = i18n.global.locale === 'en-US' ? ' (' : ' ('
  const sepEnd = i18n.global.locale === 'en-US' ? ')' : ')'
  if (name && name !== id) return `${name}${sep}${id}${sepEnd}`
  return id
}
