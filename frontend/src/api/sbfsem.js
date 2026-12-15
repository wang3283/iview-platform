import config from './config.js'
import { getToken } from '../utils/auth.js'

/** Gateway limits a single request to about 1 MB; chunks include multipart overhead, so use 512 KB (same as ingest.js) */
const SLICE_CHUNK_BYTES = 512 * 1024
/** Files larger than this are uploaded in chunks */
const SLICE_GATEWAY_BODY_LIMIT = 700 * 1024

function authQuery () {
  const token = getToken()
  return token ? `&access_token=${encodeURIComponent(token)}` : ''
}

/** Matches backend preview_cache.DEFAULT_*; used to decide whether the L1 static JPEG can be used */
const STATIC_PREVIEW_DEFAULTS = {
  low: 0.5,
  high: 99.5,
  gamma: 0.95,
  sharpen: 0.1,
  mode: 'local'
}

/**
 * Whether preview params hit the L1 disk cache (unaligned, default enhancement).
 *
 * Params:
 *   params: preview params dict
 *   cacheWidth: pre-generated cache width, default 1024
 */
function canUseStaticPreview (params, cacheWidth = 1024) {
  if (!params) {
    return false
  }
  if (params.aligned) {
    return false
  }
  const width = Number(params.maxWidth)
  if (!Number.isFinite(width) || width > cacheWidth) {
    return false
  }
  if (String(params.mode || '').toLowerCase() !== STATIC_PREVIEW_DEFAULTS.mode) {
    return false
  }
  return (
    Math.abs(Number(params.low) - STATIC_PREVIEW_DEFAULTS.low) < 0.01
    && Math.abs(Number(params.high) - STATIC_PREVIEW_DEFAULTS.high) < 0.01
    && Math.abs(Number(params.gamma) - STATIC_PREVIEW_DEFAULTS.gamma) < 0.02
    && Math.abs(Number(params.sharpen) - STATIC_PREVIEW_DEFAULTS.sharpen) < 0.02
  )
}

function createStackApi (http, stackId) {
  const base = `/sbfsem/stacks/${encodeURIComponent(stackId)}`
  return {
    getStack () {
      return http.get(base, { skipErrorToast: true })
    },
    getMetadata () {
      return http.get(`${base}/metadata`, { skipErrorToast: true })
    },
    updateMetadata (payload) {
      return http.post(`${base}/metadata`, payload)
    },
    uploadScaleImage (file) {
      const formData = new FormData()
      formData.append('file', file)
      return http.post(`${base}/scale-image`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },
    applyScaleCalibration (payload) {
      return http.post(`${base}/scale-calibration`, payload)
    },
    buildScalePreviewUrl (params = {}) {
      const searchParams = new URLSearchParams({
        max_width: params.maxWidth != null ? params.maxWidth : 1200,
        low: params.low != null ? params.low : 0.5,
        high: params.high != null ? params.high : 99.5,
        gamma: params.gamma != null ? params.gamma : 0.95,
        sharpen: params.sharpen != null ? params.sharpen : 0.1,
        mode: params.mode || 'local',
        t: Date.now()
      })
      return `${config.API_BASE_URL}${base}/scale-image/preview?${searchParams.toString()}${authQuery()}`
    },
    /**
     * Upload one slice; split into chunks when above the gateway single-request limit (/slices/chunk + /slices/finish)
     * @param {File} file slice file (TIFF)
     */
    uploadSlice (file) {
      const size = Number(file && file.size) || 0
      if (size > SLICE_GATEWAY_BODY_LIMIT) {
        return this.uploadSliceChunked(file)
      }
      const formData = new FormData()
      formData.append('file', file)
      return http.post(`${base}/slices`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },
    /**
     * Chunked slice upload: POST chunk by chunk, then finish to assemble into the stack
     * @param {File} file slice file
     */
    uploadSliceChunked (file) {
      const size = Number(file.size) || 0
      const chunkTotal = Math.max(1, Math.ceil(size / SLICE_CHUNK_BYTES))
      const fileKey = `s${Math.random().toString(36).slice(2, 12)}`
      const fileName = file.name || 'slice.tif'
      let sessionId = ''
      const sendChunk = (chunkIndex) => {
        const start = chunkIndex * SLICE_CHUNK_BYTES
        const end = Math.min(size, start + SLICE_CHUNK_BYTES)
        const form = new FormData()
        if (sessionId) form.append('session_id', sessionId)
        form.append('file_key', fileKey)
        form.append('filename', fileName)
        form.append('chunk_index', String(chunkIndex))
        form.append('chunk_total', String(chunkTotal))
        form.append('chunk', file.slice(start, end), `${fileName}.part${chunkIndex}`)
        return http.post(`${base}/slices/chunk`, form, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 600000
        }).then((resp) => {
          const payload = (resp && resp.data) || resp || {}
          if (payload.session_id) sessionId = payload.session_id
          if (chunkIndex + 1 < chunkTotal) return sendChunk(chunkIndex + 1)
          return null
        })
      }
      return sendChunk(0).then(() => {
        const form = new FormData()
        form.append('session_id', sessionId)
        form.append('file_key', fileKey)
        form.append('filename', fileName)
        form.append('chunk_total', String(chunkTotal))
        return http.post(`${base}/slices/finish`, form, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 600000
        })
      })
    },
    deleteSlice (fileName) {
      return http.post(`${base}/slices/${encodeURIComponent(fileName)}/delete`)
    },
    getAlignment () {
      return http.get(`${base}/alignment`)
    },
    computeAlignment (targetWidth, roi, method) {
      const searchParams = new URLSearchParams({ target_width: targetWidth, method: method || 'smart' })
      if (roi) {
        searchParams.set('x', roi.x)
        searchParams.set('y', roi.y)
        searchParams.set('width', roi.width)
        searchParams.set('height', roi.height)
      }
      return http.post(`${base}/alignment/compute?${searchParams.toString()}`)
    },
    startAlignmentJob (targetWidth, roi, method) {
      const searchParams = new URLSearchParams({ target_width: targetWidth, method: method || 'smart' })
      if (roi) {
        searchParams.set('x', roi.x)
        searchParams.set('y', roi.y)
        searchParams.set('width', roi.width)
        searchParams.set('height', roi.height)
      }
      return http.post(`${base}/alignment/jobs?${searchParams.toString()}`)
    },
    listAlignmentJobs (limit = 5) {
      return http.get(`${base}/alignment/jobs`, {
        params: { limit },
        skipErrorToast: true
      })
    },
    getAlignmentJob (jobId) {
      return http.get(`${base}/alignment/jobs/${jobId}`, { skipErrorToast: true })
    },
    setAlignmentEnabled (enabled) {
      return http.post(`${base}/alignment/enabled?enabled=${enabled}`)
    },
    resetAlignment () {
      return http.post(`${base}/alignment/delete`)
    },
    updateSliceAlignmentShift (sliceIndex, shiftX, shiftY) {
      const searchParams = new URLSearchParams({ shift_x: shiftX, shift_y: shiftY })
      return http.post(`${base}/alignment/transforms/${sliceIndex}/update?${searchParams.toString()}`)
    },
    applyAlignmentOffset (offsetX, offsetY) {
      const searchParams = new URLSearchParams({ offset_x: offsetX, offset_y: offsetY })
      return http.post(`${base}/alignment/transforms/offset?${searchParams.toString()}`)
    },
    /**
     * Query the alignment preview L1 cache and background build progress.
     *
     * Params:
     *   autoSchedule: whether to queue background generation automatically when incomplete
     */
    getAlignedPreviewCacheStatus (autoSchedule = true) {
      return http.get(`${base}/previews/aligned-cache`, {
        params: { auto_schedule: autoSchedule },
        skipErrorToast: true
      })
    },
    /**
     * Manually trigger batch generation of the alignment preview L1 cache.
     *
     * Params:
     *   force: whether to force a rebuild when already complete
     */
    buildAlignedPreviewCache (force = false) {
      return http.post(`${base}/previews/build-aligned`, null, {
        params: { force },
        skipErrorToast: true
      })
    },
    /**
     * Direct link to the L1 disk-cache JPEG (/emview/media/..., no TIFF decoding, browser-cacheable).
     *
     * Params:
     *   sliceIndex: slice index
     *   cacheWidth: pre-generated width, default 1024
     */
    buildStaticPreviewUrl (sliceIndex, cacheWidth = 1024, aligned = false) {
      const pad = String(sliceIndex).padStart(5, '0')
      const width = Number(cacheWidth) || 1024
      const suffix = aligned ? 'aln' : 'def'
      return `${config.MEDIA_BASE_URL}/sbfsem/${encodeURIComponent(stackId)}/previews/slice_${pad}_w${width}_${suffix}.jpg`
    },
    /**
     * Build the slice preview URL: static L1 for default params, otherwise the dynamic API.
     *
     * Params:
     *   sliceIndex: slice index
     *   params: preview params
     *   options: { useStatic, cacheWidth, bustCache }
     */
    buildPreviewUrl (sliceIndex, params, options = {}) {
      const cacheWidth = options.cacheWidth || 1024
      const preferStatic = options.useStatic !== false
      if (preferStatic && canUseStaticPreview(params, cacheWidth)) {
        return this.buildStaticPreviewUrl(sliceIndex, cacheWidth, Boolean(params.aligned))
      }
      const searchParams = new URLSearchParams({
        max_width: params.maxWidth,
        low: params.low,
        high: params.high,
        gamma: params.gamma,
        sharpen: params.sharpen,
        mode: params.mode,
        aligned: params.aligned ? 'true' : 'false'
      })
      if (options.bustCache) {
        searchParams.set('t', String(Date.now()))
      }
      return `${config.API_BASE_URL}${base}/slices/${sliceIndex}/preview?${searchParams.toString()}${authQuery()}`
    },
    buildOrthogonalPreviewUrl (axis, params, roi, position) {
      const searchParams = new URLSearchParams({
        axis,
        position,
        max_width: params.maxWidth,
        low: params.low,
        high: params.high,
        gamma: params.gamma,
        sharpen: params.sharpen,
        mode: params.mode,
        aligned: params.aligned ? 'true' : 'false',
        max_slices: params.maxSlices || 36,
        x: roi.x,
        y: roi.y,
        width: roi.width,
        height: roi.height,
        t: Date.now()
      })
      return `${config.API_BASE_URL}${base}/orthogonal-preview?${searchParams.toString()}${authQuery()}`
    }
  }
}

function createSegmentationApi (http, stackId) {
  const base = `/sbfsem/stacks/${encodeURIComponent(stackId)}`
  const seg = `${base}/segmentation`
  return {
    getSegmentation () {
      return http.get(seg, { skipErrorToast: true })
    },
    initSegmentation (sliceIndex = 0) {
      return http.post(`${seg}/init?slice_index=${sliceIndex}`, null, { skipErrorToast: true })
    },
    buildMaskUrl (sliceIndex, options = {}) {
      const aligned = options.aligned ? 'true' : 'false'
      return `${config.API_BASE_URL}${seg}/slices/${sliceIndex}/mask?aligned=${aligned}&t=${Date.now()}${authQuery()}`
    },
    saveMask (sliceIndex, pngBlob, options = {}) {
      const aligned = options.aligned ? 'true' : 'false'
      // Gateways often block PUT; use POST like mask/clear
      return http.post(`${seg}/slices/${sliceIndex}/mask/save?aligned=${aligned}`, pngBlob, {
        headers: { 'Content-Type': 'image/png' }
      })
    },
    clearMask (sliceIndex, options = {}) {
      const params = {}
      if (options.labelId !== undefined && options.labelId !== null && options.labelId !== 0) {
        params.label_id = options.labelId
      }
      // Gateways often block DELETE; use the POST clear endpoint
      return http.post(`${seg}/slices/${sliceIndex}/mask/clear`, null, {
        params,
        skipErrorToast: true
      })
    },
    restoreMaskFromBackup (sliceIndex) {
      return http.post(`${seg}/slices/${sliceIndex}/mask/restore`, null, { skipErrorToast: true })
    },
    buildOverlayUrl (sliceIndex, params) {
      const searchParams = new URLSearchParams({
        max_width: params.maxWidth,
        low: params.low,
        high: params.high,
        gamma: params.gamma,
        sharpen: params.sharpen,
        mode: params.mode,
        aligned: params.aligned,
        display_mode: params.displayMode || 'contour',
        t: Date.now()
      })
      if (params.labelId !== undefined && params.labelId !== null && params.labelId !== '') {
        searchParams.set('label_id', String(params.labelId))
      }
      return `${config.API_BASE_URL}${seg}/slices/${sliceIndex}/overlay?${searchParams.toString()}${authQuery()}`
    },
    getSam2Status () {
      return http.get(`${seg}/sam2/status`, { skipErrorToast: true })
    },
    getMaskStats (sliceIndex) {
      return http.get(`${seg}/slices/${sliceIndex}/mask-stats`, { skipErrorToast: true })
    },
    listMaskObjects (sliceIndex, options = {}) {
      const params = {}
      if (options.coordWidth) {
        params.coord_width = options.coordWidth
      }
      if (options.coordHeight) {
        params.coord_height = options.coordHeight
      }
      if (options.maxObjectsPerLabel) {
        params.max_objects_per_label = options.maxObjectsPerLabel
      }
      return http.get(`${seg}/slices/${sliceIndex}/objects`, {
        params,
        skipErrorToast: true
      })
    },
    addMaskObjectPolygon (sliceIndex, payload) {
      return http.post(`${seg}/slices/${sliceIndex}/objects`, payload)
    },
    deleteMaskObject (sliceIndex, labelId, componentId) {
      return http.post(`${seg}/slices/${sliceIndex}/objects/delete`, null, {
        params: {
          label_id: labelId,
          component_id: componentId
        }
      })
    },
    relabelMaskObject (sliceIndex, payload) {
      return http.post(`${seg}/slices/${sliceIndex}/objects/relabel`, payload)
    },
    batchDeleteMaskObjects (sliceIndex, items, options = {}) {
      const aligned = options.aligned ? 'true' : 'false'
      return http.post(`${seg}/slices/${sliceIndex}/objects/batch-delete?aligned=${aligned}`, { items })
    },
    buildMaskPreviewUrl (sliceIndex, options = {}) {
      const searchParams = new URLSearchParams({
        t: Date.now(),
        aligned: options.aligned === true || options.aligned === 'true' ? 'true' : 'false',
        max_width: options.maxWidth || 720,
        display_mode: options.displayMode || 'contour'
      })
      return `${config.API_BASE_URL}${seg}/slices/${sliceIndex}/mask-preview?${searchParams.toString()}${authQuery()}`
    },
    runSam2 (sliceIndex, payload) {
      return http.post(`${seg}/slices/${sliceIndex}/sam2`, payload)
    },
    getSam3Status () {
      return http.get(`${seg}/sam3/status`, { skipErrorToast: true })
    },
    runSam3Exemplar (sliceIndex, payload) {
      return http.post(`${seg}/slices/${sliceIndex}/sam3-exemplar`, payload)
    },
    setSam3Roi (roi) {
      // Gateways often block PUT; use POST like mask/clear
      return http.post(`${seg}/sam3-roi`, { roi })
    },
    getLabels () {
      return http.get(`${seg}/labels`)
    },
    createLabel (name) {
      return http.post(`${seg}/labels`, { name })
    },
    setActiveLabel (labelId) {
      // Gateways often block PUT; use POST like sam3-roi
      return http.post(`${seg}/labels/active`, { label_id: labelId })
    },
    updateLabel (labelId, payload) {
      // Gateways often block PUT; use POST like labels/active and mask/save
      return http.post(`${seg}/labels/${labelId}/update`, payload)
    },
    deleteLabel (labelId) {
      return http.post(`${seg}/labels/${labelId}/delete`)
    },
    listMaskVersions () {
      return http.get(`${seg}/versions`, { skipErrorToast: true })
    },
    createMaskVersion (payload) {
      return http.post(`${seg}/versions`, payload)
    },
    getMaskVersion (versionId) {
      return http.get(`${seg}/versions/${encodeURIComponent(versionId)}`, { skipErrorToast: true })
    },
    activateMaskVersion (versionId) {
      return http.post(`${seg}/versions/${encodeURIComponent(versionId)}/activate`)
    }
  }
}

function createReconstructionApi (http, stackId) {
  const base = `/sbfsem/stacks/${encodeURIComponent(stackId)}/reconstruction`
  return {
    getSpacing () {
      return http.get(`${base}/spacing`)
    },
    listJobs (params = {}) {
      return http.get(`${base}/jobs`, { params })
    },
    getJobManifest (jobName, options = {}) {
      return http.get(`${base}/jobs/${encodeURIComponent(jobName)}/manifest`, options)
    },
    deleteJobs (jobNames) {
      return http.post(`${base}/jobs/batch-delete`, { job_names: jobNames })
    },
    exportJobs (jobNames) {
      return http.post(`${base}/jobs/export`, { job_names: jobNames }, {
        responseType: 'blob',
        timeout: 300000
      })
    },
    exportJob (jobName) {
      return http.post(`${base}/jobs/${encodeURIComponent(jobName)}/export`, {}, {
        responseType: 'blob',
        timeout: 300000
      })
    },
    exportJobLabels (jobName) {
      return http.post(`${base}/jobs/${encodeURIComponent(jobName)}/export-labels`, {}, {
        timeout: 300000
      })
    },
    exportNapariPackage (jobName) {
      return http.post(`${base}/jobs/${encodeURIComponent(jobName)}/export-napari`, {}, {
        responseType: 'blob',
        timeout: 300000
      })
    },
    exportExternalTools (jobName) {
      return http.post(`${base}/jobs/${encodeURIComponent(jobName)}/export-external`, {}, {
        responseType: 'blob',
        timeout: 300000
      })
    },
    compareJobs (jobNames) {
      return http.post(`${base}/jobs/compare`, { job_names: jobNames })
    },
    startJob (payload) {
      return http.post(`${base}/jobs`, payload)
    },
    getJob (jobId) {
      return http.get(`${base}/jobs/${jobId}`)
    },
    cancelJob (jobId) {
      return http.post(`${base}/jobs/${encodeURIComponent(jobId)}/cancel`)
    },
    analyzeComponents (payload) {
      return http.post(`${base}/analyze-components`, payload, { timeout: 300000 })
    },
    savePreview (payload) {
      return http.post(`${base}/save-preview`, payload, { timeout: 120000 })
    },
    preview (payload) {
      return http.post(`${base}/preview`, payload, { timeout: 300000 })
    },
    getLayerStack (payload) {
      return http.post(`${base}/layer-stack`, payload)
    },
    getRoi () {
      return http.get(`${base}/roi`, { skipErrorToast: true })
    },
    setRoi (roi) {
      return http.post(`${base}/roi`, { roi })
    },
    getVolumeBrick (params = {}) {
      return http.get(`${base}/volume-brick`, { params, timeout: 300000 })
    },
    // Fully clear 3D: delete all mesh jobs/_preview and restore volume bricks (dedicated endpoint)
    purge3dResults (payload = {}) {
      return http.post(`${base}/purge-3d`, payload, { timeout: 600000 })
    }
  }
}

export default function sbfsemApi (http) {
  return {
    canUseStaticPreview,
    forStack (stackId) {
      const sid = String(stackId || '').trim()
      return {
        stack: createStackApi(http, sid),
        segmentation: createSegmentationApi(http, sid),
        reconstruction: createReconstructionApi(http, sid)
      }
    }
  }
}
