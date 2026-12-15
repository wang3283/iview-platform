/**
 */

/**
 * Resolve the mesh URL the web preview should load from the manifest files.
 * Load order: previewGlb (web copy of the final reconstruction) -> meshGlb (main mesh decimated by quality)
 * -> previewDecimatedGlb (coarser fallback) -> meshPly
 *
 * @param {object|null} files - manifest file map
 * @returns {string}
 */
export function resolveMeshAssetUrl (files) {
  if (!files) {
    return ''
  }
  return (
    files.previewGlb ||
    files.meshGlb ||
    files.previewDecimatedGlb ||
    files.meshPly ||
    ''
  )
}

/**
 * Resolve the PLY fallback address (used when GLB loading fails).
 *
 * @param {object|null} files - manifest file map
 * @returns {string}
 */
export function resolveMeshFallbackUrl (files) {
  if (!files) {
    return ''
  }
  return files.meshPly || ''
}

/**
 * Determine the mesh format from the URL.
 *
 * @param {string} url - mesh URL
 * @returns {'glb'|'ply'|''}
 */
export function resolveMeshAssetFormat (url) {
  const value = String(url || '').split('?')[0].toLowerCase()
  if (value.endsWith('.glb') || value.endsWith('.gltf')) {
    return 'glb'
  }
  if (value.endsWith('.ply')) {
    return 'ply'
  }
  return ''
}

/**
 * Whether the manifest contains a displayable mesh.
 *
 * @param {object|null} manifest - reconstruction manifest
 * @returns {boolean}
 */
export function manifestHasDisplayableMesh (manifest) {
  if (!manifest) {
    return false
  }
  if (Array.isArray(manifest.meshes) && manifest.meshes.length) {
    return manifest.meshes.some((item) => resolveMeshAssetUrl(item && item.files))
  }
  return Boolean(resolveMeshAssetUrl(manifest.files))
}
