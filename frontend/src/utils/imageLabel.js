
/**
 * Resolve the display name of an image: file name first (if different from image_id), then nameMap, finally image_id
 * @param {string} imageId image ID
 * @param {string} [imageName] existing name
 * @param {Object} [nameMap] image_id -> image_name lookup table
 * @returns {string}
 */
export function imageDisplayLabel (imageId, imageName, nameMap) {
  const id = String(imageId || '').trim()
  if (!id) {
    const only = String(imageName || '').trim()
    return only || '-'
  }
  const mapped = nameMap && nameMap[id] ? String(nameMap[id]).trim() : ''
  if (mapped) return mapped
  const name = String(imageName || '').trim()
  if (name) return name
  return id
}

/**
 * Normalize to a group editor member object
 * @param {string} imageId
 * @param {string} [imageName]
 * @param {Object} [nameMap]
 * @returns {{ image_id: string, image_name: string }|null}
 */
export function normalizeImageMember (imageId, imageName, nameMap) {
  const id = String(imageId || '').trim()
  if (!id) return null
  return {
    image_id: id,
    image_name: imageDisplayLabel(id, imageName, nameMap)
  }
}
