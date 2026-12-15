export default function (http) {
  return {
    createTask (payload) {
      return http.post('/compare/task/create', payload)
    },
    listTasks (params) {
      return http.get('/compare/task/list', { params })
    },
    batchDeleteTasks (payload) {
      return http.post('/compare/task/batch/delete', payload)
    },
    visualizations (taskId) {
      return http.get(`/compare/task/${taskId}/visualizations`)
    },
    tests (taskId) {
      return http.get(`/compare/task/${taskId}/tests`)
    },
    exportResult (taskId, format) {
      return http.post(`/compare/task/${taskId}/export`, null, {
        params: { fmt: format || 'xlsx' }
      })
    },
    listTargets (taskId, params) {
      return http.get(`/compare/task/${taskId}/targets`, { params: params || {} })
    },
    aggregate (taskId, payload) {
      return http.post(`/compare/task/${taskId}/aggregate`, payload || {})
    },
    exportGalleryPdf (taskId, payload) {
      return http.post(`/compare/task/${taskId}/export-gallery-pdf`, payload || {})
    },

    // ===== V2 =====
    generateChart (taskId, payload) {
      // payload: { chart_type, metric?, level?, target_code?, stat_method?, adjust_method? }
      return http.post(`/compare/task/${taskId}/chart`, payload)
    },
    recommendRepresentative (taskId, payload) {
      // payload: { top_k?, min_quality? }
      return http.post(`/compare/task/${taskId}/representative`, payload || {})
    },
    listRepresentative (taskId) {
      return http.get(`/compare/task/${taskId}/representative`)
    },
    saveTemplate (payload) {
      /* payload:
         { template_name, chart_config,
           layout_config?, target_code?, microscope_code?, description? } */
      return http.post('/compare/template', payload)
    },
    listTemplates (params) {
      // params: { target_code?, microscope_code? }
      return http.get('/compare/template/list', { params: params || {} })
    }
  }
}
