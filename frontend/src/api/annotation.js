// Annotation and training API
export default function (http) {
  return {
    createTask (payload) {
      return http.post('/annotation/task/create', payload)
    },
    listTasks (params) {
      return http.get('/annotation/task/list', { params })
    },
    batchDeleteTasks (payload) {
      return http.post('/annotation/task/batch-delete', payload)
    },
    taskProgress (taskId) {
      return http.get(`/annotation/task/${taskId}/progress`)
    },
    taskDetail (taskId) {
      return http.get(`/annotation/task/${taskId}/detail`)
    },
    /** Update task-level class colors (overrides global dictionary defaults) */
    updateTaskClassColor (taskId, payload) {
      return http.post(`/annotation/task/${taskId}/class-color/update`, payload)
    },
    taskClassLabels (taskId) {
      return http.get(`/annotation/task/${taskId}/class-labels`)
    },
    saveClassLabel (taskId, payload) {
      return http.post(`/annotation/task/${taskId}/class-label`, payload)
    },
    clearClassLabel (taskId, imageId) {
      return http.post(`/annotation/task/${taskId}/class-label/${imageId}/delete`)
    },
    syncTaskProgress (taskId) {
      return http.post(`/annotation/task/${taskId}/progress/sync`)
    },
    activeLearningSuggest (taskId, limit) {
      return http.get(`/annotation/task/${taskId}/active-learning`, {
        params: limit ? { limit } : {}
      })
    },
    taskConflicts (taskId, iouThreshold) {
      return http.get(`/annotation/task/${taskId}/conflicts`, {
        params: iouThreshold != null ? { iou_threshold: iouThreshold } : {}
      })
    },
    mergeConflicts (taskId, payload) {
      return http.post(`/annotation/task/${taskId}/conflicts/merge`, payload)
    },
    updateStatus (taskId, status) {
      return http.post(`/annotation/task/${taskId}/status/update`, { status })
    },
    approveTraining (taskId, approved) {
      return http.post(`/annotation/task/${taskId}/training-approve`, { approved: !!approved })
    },
    save (payload) {
      return http.post('/annotation/save', payload)
    },
    deleteObject (objectId, annotationTaskId) {
      return http.post('/annotation/object/delete', {
        object_id: objectId,
        annotation_task_id: annotationTaskId || null
      })
    },
    batchDeleteObjects (objectIds, annotationTaskId) {
      return http.post('/annotation/object/batch-delete', {
        object_ids: objectIds || [],
        annotation_task_id: annotationTaskId || null
      })
    },
    review (payload) {
      return http.post('/annotation/review', payload)
    },
    xalImport (payload) {
      return http.post('/annotation/xal/import', payload)
    },
    xalImportFile (taskId, file) {
      const form = new FormData()
      form.append('task_id', taskId)
      form.append('file', file)
      return http.post('/annotation/xal/import-file', form, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },
    // COCO annotation import/export
    cocoExport (taskId) {
      return http.get(`/annotation/coco/export/${taskId}`, { responseType: 'blob' })
    },
    cocoImportFile (taskId, file) {
      const form = new FormData()
      form.append('task_id', taskId)
      form.append('file', file)
      return http.post('/annotation/coco/import-file', form, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },
    xalStatus () {
      return http.get('/annotation/xal/status')
    },
    xalServerStatus () {
      return http.get('/annotation/xal-server/status')
    },
    xalServerModels () {
      return http.get('/annotation/xal-server/models')
    },
    xalServerPredict (payload, options) {
      const cfg = {
        timeout: (options && options.timeout) || 300000
      }
      return http.post('/annotation/xal-server/predict', payload, cfg)
    },
    xalApplyPredict (payload, options) {
      // SAM3 whole-image inference often exceeds 60s; default matches backend XANYLABELING_SERVER_TIMEOUT (300s) with margin
      const cfg = {
        timeout: (options && options.timeout) || 300000
      }
      return http.post('/annotation/xal-server/apply-predict', payload, cfg)
    },
    emviewPrelabelModels (params) {
      return http.get('/annotation/emview-models', { params: params || {} })
    },
    emviewApplyPredict (payload, options) {
      const cfg = {
        timeout: (options && options.timeout) || 300000
      }
      return http.post('/annotation/emview/apply-predict', payload, cfg)
    },
    /** Demo / compute only: local platform model inference, nothing written to the database */
    emviewPredict (payload, options) {
      const cfg = {
        timeout: (options && options.timeout) || 300000
      }
      return http.post('/annotation/emview/predict', payload, cfg)
    },
    xalClearPrelabel (taskId, imageId) {
      return http.post('/annotation/xal-server/clear-prelabel', {
        annotation_task_id: taskId,
        image_id: imageId || null
      }, { timeout: 120000 })
    },
    xalModelRegistry () {
      return http.get('/annotation/xal-server/model-registry')
    },
    xalModelRegistrySyncAll (reloadServer) {
      return http.post('/annotation/xal-server/model-registry/sync', {
        reload_server: !!reloadServer
      })
    },
    xalModelRegistrySyncOne (modelId, reloadServer) {
      return http.post(`/annotation/xal-server/model-registry/sync/${modelId}`, {
        reload_server: !!reloadServer
      })
    },
    xalSam2VariantsStatus () {
      return http.get('/annotation/xal-server/sam2-variants')
    },
    xalSam2VariantsApply (payload) {
      return http.post('/annotation/xal-server/sam2-variants/apply', payload, {
        timeout: 600000
      })
    },
    xalSam3Status () {
      return http.get('/annotation/xal-server/sam3')
    },
    xalSam3Enable (payload) {
      return http.post('/annotation/xal-server/sam3/enable', payload || {}, {
        timeout: 3600000
      })
    },
    xalSam3Disable (payload) {
      return http.post('/annotation/xal-server/sam3/disable', payload || {}, {
        timeout: 600000
      })
    },
    taskObjects (taskId, imageId, extraParams) {
      const params = Object.assign({}, extraParams || {})
      if (imageId) {
        params.image_id = imageId
      }
      return http.get(`/annotation/task/${taskId}/objects`, { params })
    },
    prelabel (payload) {
      return http.post('/annotation/prelabel', payload)
    },
    listDatasets (params) {
      return http.get('/annotation/dataset/list', { params })
    },
    // Large-batch training set validation may exceed the default 60s; relax the timeout separately
    validateImagesForTraining (imageIds, annotationTaskId, labelSource) {
      return http.post('/annotation/dataset/validate-images', {
        image_ids: imageIds,
        annotation_task_id: annotationTaskId || null,
        label_source: labelSource || null
      }, { timeout: 600000 })
    },
    listDatasetLabelSources () {
      return http.get('/annotation/dataset/label-sources')
    },
    previewMetadataLabels (imageIds, labelSource) {
      return http.post('/annotation/dataset/preview-metadata-labels', {
        image_ids: imageIds,
        label_source: labelSource
      })
    },
    validateDatasetForTraining (datasetId) {
      return http.get(`/annotation/dataset/${datasetId}/validate`)
    },
    datasetDetail (datasetId) {
      return http.get(`/annotation/dataset/${datasetId}`)
    },
    batchDeleteDatasets (payload) {
      return http.post('/annotation/dataset/batch-delete', payload)
    },
    // Training set insertion and second validation may take long; relax the timeout separately
    createDataset (payload) {
      return http.post('/annotation/dataset/create', payload, { timeout: 600000 })
    },
    registerModel (payload) {
      return http.post('/annotation/model/register', payload)
    },
    uploadModel (file) {
      const form = new FormData()
      form.append('file', file)
      return http.post('/annotation/model/upload', form, {
        headers: { 'Content-Type': 'multipart/form-data' }
      })
    },

    // ===== Online training + evaluation + publish =====
    startTraining (payload) {
      /* payload:
         {
           dataset_id, model_name,
           model_type?: 'yolo_seg' | 'sam2' | ...,
           base_model?,
           parameter_config?: { epochs, batch_size, lr, ... },
           gpu_id?, target_code?, microscope_code?
         } */
      return http.post('/annotation/training/start', payload)
    },
    trainingStatus (trainingId) {
      return http.get(`/annotation/training/${trainingId}`)
    },
    trainingLogs (trainingId) {
      return http.get(`/annotation/training/${trainingId}/logs`)
    },
    listTrainings (params) {
      return http.get('/annotation/training/list', { params })
    },
    cancelTraining (trainingId) {
      return http.post(`/annotation/training/${trainingId}/cancel`)
    },
    approveTrainingJob (trainingId, payload) {
      return http.post(`/annotation/training/${trainingId}/approve`, payload || {})
    },
    rejectTrainingJob (trainingId, reason) {
      return http.post(`/annotation/training/${trainingId}/reject`, { reason })
    },
    batchDeleteTrainings (payload) {
      return http.post('/annotation/training/batch-delete', payload)
    },
    trainingCatalog () {
      return http.get('/annotation/training/catalog')
    },
    trainingCatalogAll () {
      return http.get('/annotation/training/catalog', { params: { framework: 'all' } })
    },
    nnunetv2Catalog () {
      return http.get('/annotation/training/catalog', { params: { framework: 'nnunetv2' } })
    },
    nnunetv2Status () {
      return http.get('/annotation/training/nnunetv2/status')
    },
    ensureTrainingWeights (taskCode, size) {
      return http.post('/annotation/training/ensure-weights', null, {
        params: { task_code: taskCode, size: size || undefined }
      })
    },
    trainingWeightStatus (taskCode, size) {
      return http.get('/annotation/training/weight-status', {
        params: { task_code: taskCode, size: size || undefined }
      })
    },
    evaluateModel (modelId, datasetId) {
      // backend GET /model/{id}/evaluate?dataset_id=
      return http.get(`/annotation/model/${modelId}/evaluate`, {
        params: datasetId ? { dataset_id: datasetId } : {}
      })
    },
    /**
     * Re-evaluate the model on all images of the dataset snapshot test split (GPU inference, slow)
     * @param {string} modelId model ID
     * @param {string} datasetId evaluation dataset (if empty, use the dataset registered with the model)
     */
    runModelEvaluation (modelId, datasetId) {
      return http.post(`/annotation/model/${modelId}/evaluate`, null, {
        params: datasetId ? { dataset_id: datasetId } : {},
        timeout: 1800000
      })
    },
    publishModel (modelId, published, description) {
      const body = { published: published !== false }
      if (description) body.description = description
      return http.post(`/annotation/model/${modelId}/publish`, body)
    }
  }
}
