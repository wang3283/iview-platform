/**
 * Split out of System.vue.
 * Moved without behavior change; method names are unchanged, aggregated by systemMethodsMixin.
 */
export default {
  methods: {

    refreshInferenceTab () {
      this.loadXalServer()
      this.loadSam3Status()
      this.loadSam2Variants()
      this.loadXalRegistry()
    },
    loadXalServer () {
      this.xalServerLoading = true
      this.$api.annotation.xalServerStatus()
        .then((r) => {
          const d = (r && r.data) || {}
          this.xalServerStatus = d
          this.xalServerGpus = d.gpus || []
        })
        .catch(() => {
          this.xalServerStatus = null
          this.xalServerGpus = []
        })
        .finally(() => { this.xalServerLoading = false })
    },
    loadSam3Status () {
      this.sam3AdminLoading = true
      this.$api.annotation.xalSam3Status()
        .then((r) => {
          this.sam3Status = (r && r.data) || null
        })
        .catch(() => { this.sam3Status = null })
        .finally(() => { this.sam3AdminLoading = false })
    },
    onStartSam3 () {
      const st = this.sam3Status || {}
      const needDownload = !st.weights_downloaded
      this.$confirm(
        needDownload
          ? this.$t('system.messages.sam3StartConfirm')
          : this.$t('system.messages.sam3StartNoDlConfirm'),
        this.$t('system.messages.sam3StartTitle'),
        { type: 'warning' }
      ).then(() => {
        this.sam3AdminApplying = true
        return this.$api.annotation.xalSam3Enable({
          download_weights: needDownload,
          restart_server: true,
          gpu_tier: 'C'
        })
      }).then((r) => {
        const d = (r && r.data) || {}
        if (d.status) this.sam3Status = d.status
        this.$message.success(this.$t('system.messages.sam3StartDone'))
        this.loadXalServer()
        this.loadSam2Variants()
      }).catch((err) => {
        if (err === 'cancel' || (err && err.message === 'cancel')) return
        const msg = (err && err.response && err.response.data && err.response.data.detail)
          || (err && err.message)
          || this.$t('system.messages.applyFailed')
        this.$message.error(msg)
      }).finally(() => { this.sam3AdminApplying = false })
    },
    onStopSam3 () {
      this.$confirm(
        this.$t('system.messages.sam3StopConfirm'),
        this.$t('system.messages.sam3StopTitle'),
        { type: 'warning' }
      ).then(() => {
        this.sam3AdminApplying = true
        return this.$api.annotation.xalSam3Disable({ restart_server: true })
      }).then((r) => {
        const d = (r && r.data) || {}
        if (d.status) this.sam3Status = d.status
        this.$message.success(this.$t('system.messages.sam3StopDone'))
        this.loadXalServer()
        this.loadSam2Variants()
      }).catch((err) => {
        if (err === 'cancel' || (err && err.message === 'cancel')) return
        const msg = (err && err.response && err.response.data && err.response.data.detail)
          || (err && err.message)
          || this.$t('system.messages.applyFailed')
        this.$message.error(msg)
      }).finally(() => { this.sam3AdminApplying = false })
    },
    loadSam2Variants () {
      this.sam2AdminLoading = true
      this.$api.annotation.xalSam2VariantsStatus()
        .then((r) => {
          const d = (r && r.data) || {}
          this.sam2VariantRows = d.variants || []
          this.sam2Presets = d.economy_presets || []
          this.sam2EconomyTip = d.economy_tip || ''
          this.sam2EstimatedVram = d.estimated_sam2_vram_gb
          const switches = {}
          const enabled = d.enabled_keys || []
          this.sam2VariantRows.forEach((row) => {
            switches[row.key] = enabled.includes(row.key)
          })
          this.sam2SwitchMap = switches
        })
        .catch(() => {
          this.sam2VariantRows = []
          this.sam2SwitchMap = {}
        })
        .finally(() => { this.sam2AdminLoading = false })
    },
    collectSam2EnabledKeys () {
      return Object.keys(this.sam2SwitchMap || {}).filter((k) => this.sam2SwitchMap[k])
    },
    onSam2SwitchChange (key) {
      if (this.sam2SwitchMap[key]) {
        return
      }
      const enabledCount = this.collectSam2EnabledKeys().length
      if (enabledCount === 0) {
        this.sam2SwitchMap[key] = true
        this.$message.warning(this.$t('system.messages.sam2KeepOne'))
      }
    },
    onApplySam2Preset (preset) {
      const keys = (preset && preset.keys) || ['tiny']
      const next = {}
      this.sam2VariantRows.forEach((row) => {
        next[row.key] = keys.includes(row.key)
      })
      if (!Object.values(next).some(Boolean)) {
        next.tiny = true
      }
      this.sam2SwitchMap = next
      if (preset && preset.note) {
        this.$message.info(preset.note)
      }
    },
    onApplySam2Variants (restart) {
      const keys = this.collectSam2EnabledKeys()
      if (!keys.length) {
        this.$message.warning(this.$t('system.messages.sam2EnableOne'))
        return
      }
      const keyStr = keys.join(', ')
      const msg = restart
        ? this.$t('system.confirm.sam2Restart', { keys: keyStr })
        : this.$t('system.confirm.sam2ConfigOnly', { keys: keyStr })
      this.$confirm(msg, this.$t('system.confirm.sam2Title'), { type: 'warning' })
        .then(() => {
          this.sam2AdminApplying = true
          return this.$api.annotation.xalSam2VariantsApply({
            variant_keys: keys,
            download_missing: true,
            restart_server: !!restart
          })
        })
        .then((r) => {
          const d = (r && r.data) || {}
          const reloaded = d.reloaded
          this.$message.success(
            reloaded ? this.$t('system.messages.sam2AppliedRestart') : this.$t('system.messages.sam2AppliedManual')
          )
          this.loadSam2Variants()
          this.loadXalServer()
          this.loadXalRegistry()
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          const detail = err && err.response && err.response.data && err.response.data.detail
          this.$message.error(detail || (err && err.message) || this.$t('system.messages.applyFailed'))
        })
        .finally(() => { this.sam2AdminApplying = false })
    },
    loadXalRegistry () {
      this.xalRegistryLoading = true
      this.$api.annotation.xalModelRegistry()
        .then((r) => {
          const d = (r && r.data) || {}
          this.xalRegistryItems = d.items || []
        })
        .catch(() => { this.xalRegistryItems = [] })
        .finally(() => { this.xalRegistryLoading = false })
    },
    onSyncAllModels (reload) {
      this.xalRegistrySyncing = true
      this.$api.annotation.xalModelRegistrySyncAll(reload)
        .then((r) => {
          const d = (r && r.data) || {}
          const n = (d.synced || []).length
          this.$message.success(reload
            ? this.$t('system.messages.modelsSyncedRestart', { n })
            : this.$t('system.messages.modelsSynced', { n }))
          this.loadXalRegistry()
          this.loadXalServer()
        })
        .finally(() => { this.xalRegistrySyncing = false })
    },
    onSyncOneModel (modelId) {
      this.xalRegistrySyncing = true
      this.$api.annotation.xalModelRegistrySyncOne(modelId, false)
        .then(() => {
          this.$message.success(this.$t('system.messages.configWritten'))
          this.loadXalRegistry()
        })
        .finally(() => { this.xalRegistrySyncing = false })
    },
    onXalRegistrySelectionChange (rows) {
      this.xalRegistrySelected = rows || []
    },
    /**
     * Batch sync the selected model configurations
     * @param {Array} rows selected rows
     */
    onBatchSyncModels (rows) {
      const list = (rows || []).filter((r) => r && r.model_id && r.sync_ready)
      if (!list.length) {
        this.$message.warning(this.$t('system.xal.noModels'))
        return
      }
      this.xalRegistrySyncing = true
      Promise.all(list.map((r) => this.$api.annotation.xalModelRegistrySyncOne(r.model_id, false)))
        .then(() => {
          this.$message.success(this.$t('system.messages.configWritten'))
          this.loadXalRegistry()
        })
        .finally(() => { this.xalRegistrySyncing = false })
    },
  }
}
