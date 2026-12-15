export default function (http) {
  return {
    listProjects (params) {
      return http.get('/download/projects', { params })
    },
    listBatches (projectId, params) {
      return http.get(`/download/project/${projectId}/batches`, { params })
    },
    exportImages (payload) {
      return http.post('/download/export', payload, {
        responseType: 'blob',
        timeout: 600000
      })
    }
  }
}
