
const STATUS_KEY_MAP = {
  'done': 'done',
  'in_training_set': 'inTrainingSet',
  'need_revision': 'needRevision',
  'pending_review': 'pendingReview',
  'labeling': 'labeling',
  'in_progress': 'inProgress',
  'unassigned': 'unassigned',
  'pending_label': 'pendingLabel'
}

/**
 * @param {(key: string) => string} t
 * @param {string|null|undefined} status
 */
export function annotationTaskStatusLabel (t, status) {
  const raw = (status || '').trim()
  if (!raw) return '-'
  const keyId = STATUS_KEY_MAP[raw]
  if (keyId) {
    const path = `annotation.taskStatus.${keyId}`
    const text = t(path)
    if (text !== path) return text
  }
  return raw
}
