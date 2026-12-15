
export default function (http) {
  return {
    list (params) {
      // Backend project_ids / tags accept comma-separated strings; arrays from the front end are also supported here
      const p = { ...params }
      if (Array.isArray(p.project_ids)) p.project_ids = p.project_ids.join(',')
      if (Array.isArray(p.tags)) p.tags = p.tags.join(',')
      return http.get('/image/list', { params: p })
    },
    detail (imageId) {
      return http.get(`/image/${imageId}`)
    },
    annotations (imageId) {
      return http.get(`/image/${imageId}/annotations`)
    },
    classificationSummary (imageId) {
      return http.get(`/image/${imageId}/classification-summary`)
    },
    update (imageId, payload) {
      // Some external gateways block PUT, so metadata is saved with POST
      return http.post(`/image/${imageId}/update`, payload)
    },
    updateStatus (imageId, status) {
      return http.post(`/image/${imageId}/status/update`, { status })
    },
    remove (imageId) {
      return http.post(`/image/${imageId}/delete`)
    },

    // ===== V2 batch operations =====
    batchTags (payload) {
      // payload: { image_ids: [], add: ['tag1','tag2'], remove: ['tagX'] }
      return http.post('/image/batch/tags', payload)
    },
    batchProject (payload) {
      // payload: { image_ids: [], project_id: 'P-...' }
      return http.post('/image/batch/project', payload)
    },
    batchStatus (payload) {
      // payload: { image_ids: [], status: 'archived' }
      return http.post('/image/batch/status', payload)
    },
    batchDelete (payload) {
      // payload: { image_ids: [] }
      return http.post('/image/batch/delete', payload)
    },

    // ===== Experiment groups =====
    listGroupSets (params) {
      return http.get('/image/group-set/list', { params })
    },
    getGroupSet (setId) {
      return http.get(`/image/group-set/${setId}`)
    },
    createGroupSet (payload) {
      return http.post('/image/group-set/create', payload)
    },
    updateGroupSet (setId, payload) {
      return http.post(`/image/group-set/${setId}/update`, payload)
    },
    deleteGroupSet (setId) {
      return http.post(`/image/group-set/${setId}/delete`)
    },
    batchDeleteGroupSets (payload) {
      return http.post('/image/group-set/batch-delete', payload)
    },
    setScaleLabel (imageId, payload) {
      // Some external gateways block PUT, so the scale bar is saved with POST
      return http.post(`/image/${imageId}/scale-label`, payload, {
        timeout: 120000
      })
    },
    verifyScale (imageId, verified = true) {
      return http.post(`/image/${imageId}/scale-verify`, { verified })
    },

    listArchives (params) {
      return http.get('/image/archive/list', { params })
    },
    purgeArchive (archiveId) {
      return http.post(`/image/archive/${archiveId}/purge`)
    },
    /**
     * Restore an archived image (soft delete)
     * @param {string} archiveId archive record ID
     */
    restoreArchive (archiveId) {
      return http.post(`/image/archive/${archiveId}/restore`)
    },
    listPendingEdits (params) {
      return http.get('/image/metadata-edit/pending', { params })
    },
    reviewMetadataEdit (editId, payload) {
      return http.post(`/image/metadata-edit/${editId}/review`, payload)
    },
    listNotifications (params) {
      return http.get('/image/notification/list', { params })
    },
    listPartitions () {
      return http.get('/image/partitions')
    },
    batchPartition (payload) {
      return http.post('/image/batch/partition', payload)
    },
    // payload: { image_ids?: string[], project_id?, research_group_id?,
    //            format: 'labelme'|'coco'|'yolo', include_images: boolean }
    exportAnnotations (payload) {
      return http.post('/image/export-annotations', payload, {
        responseType: 'blob'
      })
    }
  }
}
