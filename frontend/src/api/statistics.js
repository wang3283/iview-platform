export default function (http) {
  return {
    sourceHints (taskId) {
      return http.get(`/statistics/source-task/${taskId}/hints`)
    },
    createTask (payload) {
      return http.post('/statistics/task/create', payload)
    },
    listTasks (params) {
      return http.get('/statistics/task/list', { params })
    },
    batchDeleteTasks (payload) {
      return http.post('/statistics/task/batch/delete', payload)
    },
    objects (taskId, params) {
      return http.get(`/statistics/task/${taskId}/object`, { params })
    },
    imageSummary (taskId) {
      return http.get(`/statistics/task/${taskId}/image-summary`)
    },
    sampleSummary (taskId) {
      return http.get(`/statistics/task/${taskId}/sample-summary`)
    },
    groupSummary (taskId) {
      return http.get(`/statistics/task/${taskId}/group-summary`)
    },
    outliers (taskId, z) {
      return http.get(`/statistics/task/${taskId}/outliers`, { params: { z } })
    },
    exportExcel (taskId, level, sync) {
      return http.post(`/statistics/task/${taskId}/export`, null, {
        params: { level, sync: sync !== false }
      })
    },
    exportCsv (taskId, level) {
      return http.post(`/statistics/task/${taskId}/export/csv`, null, {
        params: { level: level || 'all' }
      })
    },

    // ===== V2 =====
    runTests (taskId, payload) {
      /* payload:
         {
           metric_name: 'area_real_um2',
           methods?: ['t_test','mann_whitney','anova','kruskal','tukey','dunn'],
           group_filter?: { group_name: ['IMG-...'] },
           adjust_method?: 'holm'|'bonferroni'|'fdr_bh'|'none',
           class_name?: string,
           level?: 'auto'|'image'|'object',
           summary_stat?: 'mean'|'median'
         } */
      return http.post(`/statistics/task/${taskId}/tests`, payload)
    },
    pcaCluster (taskId, params) {
      return http.get(`/statistics/task/${taskId}/pca-cluster`, { params: params || {} })
    },
    submitAsync (payload) {
      // payload is the same as createTask, but goes to the Celery stats queue
      return http.post('/statistics/task/async', payload)
    }
  }
}
