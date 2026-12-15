/**
 * Split out of System.vue.
 * Moved without behavior changes; method names unchanged; aggregated by systemMethodsMixin.
 */
export default {
  methods: {

    loadPendingEdits () {
      this.pendingLoading = true
      this.$api.image.listPendingEdits({ page_size: 200 })
        .then((r) => { this.pendingEdits = (r.data && r.data.items) || [] })
        .catch(() => {})
        .finally(() => { this.pendingLoading = false })
    },
    loadDictPending () {
      this.dictPendingLoading = true
      this.$api.system.listDictProposalsPending({ page_size: 200 })
        .then((r) => { this.dictPending = (r.data && r.data.items) || [] })
        .catch(() => {})
        .finally(() => { this.dictPendingLoading = false })
    },
    onReviewDict (proposalId, approved) {
      this.$api.system.reviewDictProposal(proposalId, { approved })
        .then(() => {
          this.$message.success(approved ? this.$t('system.messages.dictApproved') : this.$t('system.messages.dictRejected'))
          this.loadDictPending()
        })
    },
    /**
     * Batch approve dictionary proposals
     * @param {Array} rows selected rows
     */
    onBatchApproveDict (rows) {
      const list = rows || []
      if (!list.length) return
      this.$confirm(
        this.$t('system.table.batchApproveConfirm', { n: list.length }),
        this.$t('system.confirm.title'),
        { type: 'info' }
      ).then(() => {
        this.batchDictWorking = true
        return Promise.all(list.map((r) => this.$api.system.reviewDictProposal(r.proposal_id, { approved: true })))
      }).then(() => {
        this.$message.success(this.$t('system.messages.dictApproved'))
        this.loadDictPending()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => { this.batchDictWorking = false })
    },
    /**
     * Batch reject dictionary proposals (table delete action)
     * @param {Array} rows selected rows
     */
    onBatchRejectDict (rows) {
      const list = rows || []
      if (!list.length) return
      this.$confirm(
        this.$t('system.table.batchRejectConfirm', { n: list.length }),
        this.$t('system.confirm.title'),
        { type: 'warning' }
      ).then(() => {
        this.batchDictWorking = true
        return Promise.all(list.map((r) => this.$api.system.reviewDictProposal(r.proposal_id, { approved: false })))
      }).then(() => {
        this.$message.success(this.$t('system.messages.dictRejected'))
        this.loadDictPending()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => { this.batchDictWorking = false })
    },
    /**
     * Batch approve metadata reviews
     * @param {Array} rows selected rows
     */
    onBatchApproveMeta (rows) {
      const list = rows || []
      if (!list.length) return
      this.$confirm(
        this.$t('system.table.batchApproveConfirm', { n: list.length }),
        this.$t('system.confirm.reviewTitle'),
        { type: 'info' }
      ).then(() => {
        this.batchMetaWorking = true
        return Promise.all(list.map((r) => this.$api.image.reviewMetadataEdit(r.edit_id, { approve: true })))
      }).then(() => {
        this.$message.success(this.$t('system.messages.reviewDone'))
        this.loadPendingEdits()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => { this.batchMetaWorking = false })
    },
    /**
     * Batch reject metadata reviews (table delete action)
     * @param {Array} rows selected rows
     */
    onBatchRejectMeta (rows) {
      const list = rows || []
      if (!list.length) return
      this.$confirm(
        this.$t('system.table.batchRejectConfirm', { n: list.length }),
        this.$t('system.confirm.reviewTitle'),
        { type: 'warning' }
      ).then(() => {
        this.batchMetaWorking = true
        return Promise.all(list.map((r) => this.$api.image.reviewMetadataEdit(r.edit_id, { approve: false })))
      }).then(() => {
        this.$message.success(this.$t('system.messages.reviewRejected'))
        this.loadPendingEdits()
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => { this.batchMetaWorking = false })
    },
    onReviewEdit (editId, approve) {
      const msg = approve
        ? this.$t('system.confirm.reviewEditApprove')
        : this.$t('system.confirm.reviewEditReject')
      this.$confirm(msg, this.$t('system.confirm.reviewTitle'), { type: approve ? 'info' : 'warning' })
        .then(() => this.$api.image.reviewMetadataEdit(editId, { approve }))
        .then((r) => {
          this.$message.success((r && r.message) || (approve
            ? this.$t('system.messages.reviewDone')
            : this.$t('system.messages.reviewRejected')))
          this.loadPendingEdits()
        })
        .catch(() => {})
    },
    dictTypeLabel (type) {
      return type === 'sample_type'
        ? this.$t('system.dictReview.sampleType')
        : this.$t('system.dictReview.target')
    },
    formatPayload (p) {
      if (!p) return this.$t('system.dash')
      try {
        return JSON.stringify(p)
      } catch (e) {
        return String(p)
      }
    },
    dictOwnerLabel (row) {
      if (!row) return this.$t('system.dash')
      if (row.owner_user_id === 'system') {
        return this.$t('system.dictReview.ownerLegacy')
      }
      if (row.owner_full_name && row.owner_username) {
        return `${row.owner_full_name} (${row.owner_username})`
      }
      return row.owner_username || row.owner_full_name || row.owner_user_id || this.$t('system.dash')
    },
    /**
     * Search text of a dictionary review row
     * @param {Object} row proposal row
     * @returns {string} searchable text
     */
    dictFilterText (row) {
      return [
        row.proposal_id,
        row.code,
        row.name_zh,
        this.dictTypeLabel(row.dict_type),
        this.dictOwnerLabel(row)
      ].join(' ')
    },
    /**
     * Search text of a metadata review row
     * @param {Object} row request row
     * @returns {string} searchable text
     */
    metaFilterText (row) {
      return [row.edit_id, row.image_id, row.user_id, this.formatPayload(row.payload_json)].join(' ')
    },
  }
}
