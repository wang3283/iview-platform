
/** The nginx default body limit is about 1m; chunks must leave room for multipart overhead, so use 512KB */
const UPLOAD_CHUNK_BYTES = 512 * 1024
/** Use chunked upload when the total size or any single file exceeds this */
const UPLOAD_GATEWAY_BODY_LIMIT = 700 * 1024

/**
 * Generate a short file_key (alphanumeric only)
 */
function makeFileKey (index) {
  const rand = Math.random().toString(36).slice(2, 10)
  return `f${index}${rand}`
}

/**
 * Decide whether chunked upload is needed (avoids gateway 413)
 * @param {File[]} files
 */
function needsChunkedUpload (files) {
  let total = 0
  for (let i = 0; i < files.length; i++) {
    const size = Number(files[i] && files[i].size) || 0
    total += size
    if (size > UPLOAD_GATEWAY_BODY_LIMIT) return true
  }
  return total > UPLOAD_GATEWAY_BODY_LIMIT
}

export default function (http) {
  return {
    /**
     * Batch upload images (auto-chunked when over the limit)
     * @param {File[]} files image file list
     * @param {object} metadata default metadata (used when filled in uniformly)
     * @param {File|null} metadataCsv optional CSV, filled in per image by the filename column
     * @param {Function} [onProgress] axios onUploadProgress
     */
    upload (files, metadata, metadataCsv, onProgress) {
      const list = (files || []).filter(Boolean)
      if (!list.length) {
        return Promise.reject(new Error('no files'))
      }
      if (!needsChunkedUpload(list)) {
        const form = new FormData()
        list.forEach((f) => form.append('files', f))
        form.append('metadata_json', JSON.stringify(metadata || {}))
        if (metadataCsv) {
          form.append('metadata_csv', metadataCsv)
        }
        return http.post('/ingest/upload', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 600000,
          onUploadProgress: onProgress || undefined
        })
      }
      return this.uploadChunked(list, metadata, metadataCsv, onProgress)
    },

    /**
     * Chunked upload: POST /ingest/upload/chunk piece by piece, then /ingest/upload/finish
     * @param {File[]} files
     * @param {object} metadata
     * @param {File|null} metadataCsv
     * @param {Function} [onProgress]
     */
    uploadChunked (files, metadata, metadataCsv, onProgress) {
      const list = (files || []).filter(Boolean)
      const totalBytes = list.reduce((s, f) => s + (Number(f.size) || 0), 0)
      let uploadedBytes = 0
      let sessionId = ''
      const filesMeta = []

      const reportProgress = () => {
        if (!onProgress) return
        onProgress({
          loaded: uploadedBytes,
          total: totalBytes || 1,
          lengthComputable: true
        })
      }

      const uploadOneFile = (file, fileIndex) => {
        const fileKey = makeFileKey(fileIndex)
        const size = Number(file.size) || 0
        const chunkTotal = Math.max(1, Math.ceil(size / UPLOAD_CHUNK_BYTES) || 1)
        filesMeta.push({
          file_key: fileKey,
          filename: file.name || `upload_${fileIndex}`,
          chunk_total: chunkTotal
        })

        const sendChunk = (chunkIndex) => {
          const start = chunkIndex * UPLOAD_CHUNK_BYTES
          const end = Math.min(size, start + UPLOAD_CHUNK_BYTES)
          const blob = file.slice(start, end)
          const form = new FormData()
          if (sessionId) form.append('session_id', sessionId)
          form.append('file_key', fileKey)
          form.append('filename', file.name || `upload_${fileIndex}`)
          form.append('chunk_index', String(chunkIndex))
          form.append('chunk_total', String(chunkTotal))
          form.append('chunk', blob, `${file.name || 'part'}.part${chunkIndex}`)
          return http.post('/ingest/upload/chunk', form, {
            headers: { 'Content-Type': 'multipart/form-data' },
            timeout: 600000,
            skipErrorToast: false
          }).then((resp) => {
            const data = (resp && resp.data) || resp || {}
            const payload = data.data || data
            if (payload && payload.session_id) {
              sessionId = payload.session_id
            }
            uploadedBytes += (end - start)
            reportProgress()
            if (chunkIndex + 1 < chunkTotal) {
              return sendChunk(chunkIndex + 1)
            }
            return null
          })
        }

        return sendChunk(0)
      }

      let chain = Promise.resolve()
      list.forEach((file, idx) => {
        chain = chain.then(() => uploadOneFile(file, idx))
      })

      return chain.then(() => {
        if (!sessionId) {
          return Promise.reject(new Error('Chunk session not established'))
        }
        const form = new FormData()
        form.append('session_id', sessionId)
        form.append('files_json', JSON.stringify(filesMeta))
        form.append('metadata_json', JSON.stringify(metadata || {}))
        if (metadataCsv) {
          form.append('metadata_csv', metadataCsv)
        }
        return http.post('/ingest/upload/finish', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 600000
        })
      })
    },

    batchProgress (imageIds, celeryTaskId) {
      return http.post('/ingest/batch-progress', {
        image_ids: imageIds || [],
        celery_task_id: celeryTaskId || null
      })
    },
    downloadMetadataTemplate () {
      return http.get('/ingest/metadata/template', { responseType: 'blob' })
    },
    runQc (imageId) {
      return http.post(`/ingest/qc/run/${imageId}`)
    },
    manualScale (imageId, payload) {
      return http.post(`/ingest/scale/${imageId}/manual`, payload, {
        timeout: 120000
      })
    },
    /**
     * Auto-detect the scale bar
     * @param {string} imageId image ID
     * @param {boolean} force when true, overrides existing manual two-point / manual pixel length
     */
    autoScale (imageId, force) {
      return http.post(`/ingest/scale/${imageId}/auto`, null, {
        params: force ? { force: 1 } : {}
      })
    },
    decodeRaw (imageId) {
      return http.post(`/ingest/decode/${imageId}`)
    },
    rawDecodeStatus () {
      return http.get('/ingest/raw/decode/status')
    },
    qcReport (imageIds) {
      return http.post('/ingest/qc/report', imageIds)
    },
    qcReportExport (imageIds) {
      return http.post('/ingest/qc/report/export', imageIds)
    },

    // ===== V2 =====
    duplicates (imageId, threshold) {
      return http.get(`/ingest/duplicates/${imageId}`, {
        params: threshold == null ? {} : { threshold }
      })
    },
    runIqa (imageId) {
      return http.post(`/ingest/iqa/${imageId}`)
    },
    /**
     * Import LabelMe / ZIP annotations after upload
     * @param {File} file annotation file
     * @param {object} imageMap filename -> image_id
     * @param {object} opts task_id / task_name / target_codes
     */
    importLabels (file, imageMap, opts = {}) {
      const form = new FormData()
      form.append('file', file)
      form.append('image_map_json', JSON.stringify(imageMap || {}))
      if (opts.task_id) form.append('task_id', opts.task_id)
      if (opts.task_name) form.append('task_name', opts.task_name)
      if (opts.target_codes) form.append('target_codes', opts.target_codes)
      if (opts.upload_batch_id) form.append('upload_batch_id', opts.upload_batch_id)
      return http.post('/ingest/labels/import', form, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },
    listHistory (params = {}) {
      return http.get('/ingest/history', { params })
    },
    historyDetail (batchId) {
      return http.get(`/ingest/history/${batchId}`)
    },
    /**
     * Import annotations separately for already-uploaded batches (no need to re-upload images)
     * @param {File} file JSON or ZIP
     * @param {string[]} batchIds list of historical upload batch IDs
     * @param {object} opts task_name / target_codes / task_id
     */
    importLabelsForBatch (file, batchIds, opts = {}) {
      const form = new FormData()
      form.append('file', file)
      form.append('batch_ids_json', JSON.stringify(batchIds || []))
      if (opts.task_id) form.append('task_id', opts.task_id)
      if (opts.task_name) form.append('task_name', opts.task_name)
      if (opts.target_codes) form.append('target_codes', opts.target_codes)
      return http.post('/ingest/labels/import-for-batch', form, {
        headers: { 'Content-Type': 'multipart/form-data' },
        timeout: 600000
      })
    },
    deleteHistory (batchIds) {
      return http.post('/ingest/history/delete', { batch_ids: batchIds || [] })
    }
  }
}
