export default function (http) {
  return {
    listModels (params) {
      return http.get('/analysis/model/list', { params })
    },
    createTask (payload) {
      return http.post('/analysis/task/create', payload)
    },
    progress (taskId) {
      return http.get(`/analysis/task/${taskId}`)
    },
    summary (taskId) {
      return http.get(`/analysis/task/${taskId}/summary`)
    },
    summaryOptional (taskId) {
      return http.get(`/analysis/task/${taskId}/summary`, { skipErrorToast: true })
    },
    refreshMetrics (taskId) {
      return http.post(`/analysis/task/${taskId}/refresh-metrics`, null, { skipErrorToast: true })
    },
    recalcImageMetrics (taskId, imageId) {
      return http.post(`/analysis/task/${taskId}/image/${imageId}/recalc-metrics`, null, {
        skipErrorToast: true
      })
    },
    taskGroups (taskId) {
      return http.get(`/analysis/task/${taskId}/groups`)
    },
    assignImageGroup (taskId, imageId, groupName) {
      return http.post(`/analysis/task/${taskId}/image/${imageId}/group/update`, {
        group_name: groupName || null
      })
    },
    saveTaskGroups (taskId, payload) {
      return http.post(`/analysis/task/${taskId}/groups/update`, payload)
    },
    createManualObject (taskId, payload) {
      return http.post(`/analysis/task/${taskId}/object/manual`, payload)
    },
    updateObjectGeometry (objectId, payload) {
      // The gateway only allows GET/POST; updates go through /geometry/update
      return http.post(`/analysis/object/${objectId}/geometry/update`, payload)
    },
    trainingReview (taskId) {
      return http.get(`/analysis/task/${taskId}/annotation-link`)
    },
    submitTrainingReview (taskId) {
      return http.post(`/analysis/task/${taskId}/annotation-link/ensure`)
    },
    annotationLink (taskId) {
      return http.get(`/analysis/task/${taskId}/annotation-link`)
    },
    ensureAnnotationLink (taskId) {
      return http.post(`/analysis/task/${taskId}/annotation-link/ensure`)
    },
    importImageToAnnotation (taskId, imageId) {
      return http.post(`/analysis/task/${taskId}/annotation-link/import-image`, {
        image_id: imageId
      })
    },
    results (taskId, params) {
      return http.get(`/analysis/task/${taskId}/result`, { params })
    },
    objects (taskId, params) {
      return http.get(`/analysis/task/${taskId}/objects`, { params })
    },
    reviewObject (objectId, payload) {
      return http.post(`/analysis/object/${objectId}/review/update`, payload)
    },
    reviewProgress (taskId) {
      return http.get(`/analysis/task/${taskId}/review-progress`)
    },
    batchReview (taskId, payload) {
      return http.post(`/analysis/task/${taskId}/review/batch`, payload)
    },
    listTasks (params) {
      return http.get('/analysis/task/list', { params })
    },
    batchDeleteTasks (payload) {
      return http.post('/analysis/task/batch/delete', payload)
    },
    batchDeleteModels (payload) {
      return http.post('/analysis/model/batch/delete', payload)
    },

    // ===== V2 =====
    createBatch (payload) {
      /* payload fields:
         {
           task_name, model_id, target_code,
           project_id?, microscope_code?, sample_type_code?,
           tags?: 'a,b',
           status_in?: ['unorganized', 'qc_passed'],
           calibrated_only?: true,
           quality_status?: 'pass' | 'need_check',
           extra_image_ids?: ['IMG-...'],
           params?: {}
         } */
      return http.post('/analysis/task/batch', payload)
    },
    compareModels (taskA, taskB) {
      return http.get('/analysis/task/compare', {
        params: { task_a: taskA, task_b: taskB }
      })
    },
    updateModel (modelId, payload) {
      return http.post(`/analysis/model/${modelId}/update`, payload)
    }
  }
}
