// System and dictionary API
export default function (http) {
  return {
    health () {
      return http.get('/system/health')
    },
    readiness () {
      return http.get('/system/readiness')
    },
    overview () {
      return http.get('/system/overview')
    },
    deps () {
      return http.get('/system/deps')
    },
    listMicroscope () {
      return http.get('/system/dict/microscope')
    },
    listSampleType () {
      return http.get('/system/dict/sample-type')
    },
    listTargetType (params) {
      return http.get('/system/dict/target-type', { params })
    },
    listOrgan () {
      return http.get('/system/dict/organ')
    },
    ensureOrgan (payload) {
      return http.post('/system/dict/organ/ensure', payload)
    },
    proposeSampleType (payload) {
      return http.post('/system/dict/sample-type/propose', payload)
    },
    proposeTargetTypes (payload) {
      return http.post('/system/dict/target-type/propose', payload)
    },
    listDictProposalsPending (params) {
      return http.get('/system/dict/proposals/pending', { params })
    },
    reviewDictProposal (proposalId, payload) {
      return http.post(`/system/dict/proposals/${proposalId}/review`, payload)
    },
    ensureTargetTypes (codes) {
      return http.post('/system/dict/target-type/ensure', { codes: codes || [] })
    },
    listProject (params) {
      return http.get('/system/project/list', { params })
    },
    createProject (payload) {
      return http.post('/system/project/create', payload)
    },
    /**
     * Update a project (name, etc.); the gateway only allows POST
     * @param {string} projectId
     * @param {Object} payload
     */
    updateProject (projectId, payload) {
      return http.post(`/system/project/${projectId}/update`, payload)
    },
    deleteProject (projectId) {
      return http.post(`/system/project/${projectId}/delete`)
    },
    listResearchGroups (params) {
      return http.get('/system/research-group/list', { params })
    },
    createResearchGroup (payload) {
      return http.post('/system/research-group/create', payload)
    },
    /**
     * Update research group name/description
     * @param {string} groupId
     * @param {Object} payload
     */
    updateResearchGroup (groupId, payload) {
      return http.post(`/system/research-group/${groupId}/update`, payload)
    },
    deleteResearchGroup (groupId) {
      return http.post(`/system/research-group/${groupId}/delete`)
    },
    addGroupMember (groupId, payload) {
      return http.post(`/system/research-group/${groupId}/member`, payload)
    },
    listGroupMembers (groupId) {
      return http.get(`/system/research-group/${groupId}/members`)
    },
    myGroups () {
      return http.get('/system/my-groups')
    },
    exportDict () {
      return http.get('/system/dict/export')
    },
    importDict (payload) {
      return http.post('/system/dict/import', payload)
    },
    listUsers (params) {
      return http.get('/system/users', { params })
    },
    listPendingUsers (params) {
      return http.get('/system/users/pending', { params })
    },
    adminCreateUser (payload) {
      return http.post('/system/users/create', payload)
    },
    reviewUserRegistration (userId, payload) {
      return http.post(`/system/users/${userId}/review`, payload)
    },
    updateUserRole (userId, payload) {
      // Use POST: some networks/firewalls block HTTP PUT
      return http.post(`/system/users/${userId}/set-role`, payload)
    },
    updateUserStatus (userId, payload) {
      return http.post(`/system/users/${userId}/set-status`, payload)
    },
    resetUserPassword (userId, payload) {
      return http.post(`/system/users/${userId}/reset-password`, payload)
    },
    getUserGroups (userId) {
      return http.get(`/system/users/${userId}/groups`)
    },
    setUserGroups (userId, payload) {
      return http.post(`/system/users/${userId}/set-groups`, payload)
    },
    getUserMicroscopeScopes (userId) {
      return http.get(`/system/users/${userId}/microscope-scopes`)
    },
    setUserMicroscopeScopes (userId, payload) {
      return http.post(`/system/users/${userId}/set-microscope-scopes`, payload)
    },
    getMicroscopeScopeCatalog () {
      return http.get('/system/microscope-scopes/catalog')
    },
    batchImportUsers (payload) {
      return http.post('/system/users/batch-import', payload)
    },
    batchDeleteUsers (payload) {
      return http.post('/system/users/batch-delete', payload)
    },
    getPermissionMatrix () {
      return http.get('/system/permissions/matrix')
    },
    updateRolePermissions (roleCode, payload) {
      return http.post(`/system/permissions/role/${roleCode}/save`, payload)
    }
  }
}
