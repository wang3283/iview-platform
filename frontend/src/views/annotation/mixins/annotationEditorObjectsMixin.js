import { isExemplarObject } from '../../../utils/polygonNormalize.js'
import { isDemoReadonlyUser } from '../../../utils/auth.js'

function isLocalObjectId (id) {
  return String(id || '').startsWith('local-')
}

export default {
  methods: {
    getLocalObjectsForImage (imageId) {
      const key = imageId || this.currentImageId || ''
      const list = (this.localObjectsByImage && this.localObjectsByImage[key]) || []
      return list.map((o) => Object.assign({}, o))
    },
    upsertLocalObject (obj) {
      if (!obj || !obj.object_id) return
      const imageId = obj.image_id || this.currentImageId
      if (!imageId) return
      const prev = this.getLocalObjectsForImage(imageId)
      const idx = prev.findIndex((o) => o.object_id === obj.object_id)
      const nextObj = Object.assign({}, obj, { image_id: imageId, ephemeral: true })
      if (idx >= 0) prev[idx] = nextObj
      else prev.push(nextObj)
      this.localObjectsByImage = Object.assign({}, this.localObjectsByImage, {
        [imageId]: prev
      })
    },
    upsertLocalObjects (objects, options) {
      options = options || {}
      const imageId = options.imageId || this.currentImageId
      if (!imageId) return
      let list = this.getLocalObjectsForImage(imageId)
      if (options.replaceAi) {
        const classFilter = Array.isArray(options.replaceClassNames)
          ? options.replaceClassNames.map((n) => String(n || '').toLowerCase())
          : null
        list = list.filter((obj) => {
          const src = String((obj && obj.source) || '')
          const isAi = src === 'ai_prelabel' || src === 'ai'
          if (!isAi) return true
          if (!classFilter || !classFilter.length) return false
          const cn = String((obj && obj.class_name) || '').toLowerCase()
          return classFilter.indexOf(cn) < 0
        })
      }
      ;(objects || []).forEach((obj) => {
        if (!obj || !obj.object_id) return
        const nextObj = Object.assign({}, obj, { image_id: imageId, ephemeral: true })
        const idx = list.findIndex((o) => o.object_id === nextObj.object_id)
        if (idx >= 0) list[idx] = nextObj
        else list.push(nextObj)
      })
      this.localObjectsByImage = Object.assign({}, this.localObjectsByImage, {
        [imageId]: list
      })
    },
    removeLocalObjects (ids) {
      const idSet = new Set((ids || []).map(String))
      if (!idSet.size) return
      const nextMap = Object.assign({}, this.localObjectsByImage || {})
      Object.keys(nextMap).forEach((imageId) => {
        nextMap[imageId] = (nextMap[imageId] || []).filter(
          (o) => !idSet.has(String(o.object_id))
        )
      })
      this.localObjectsByImage = nextMap
    },
    mergeServerAndLocalObjects (serverItems, imageId) {
      const sid = imageId || this.currentImageId
      const local = this.getLocalObjectsForImage(sid)
      const server = Array.isArray(serverItems) ? serverItems.slice() : []
      if (!local.length) return server
      const serverIds = new Set(server.map((o) => String(o.object_id)))
      local.forEach((o) => {
        if (!serverIds.has(String(o.object_id))) server.push(o)
      })
      return server
    },
    clearLocalAiObjects (imageId) {
      const sid = imageId || this.currentImageId
      if (!sid) return 0
      const prev = this.getLocalObjectsForImage(sid)
      const next = prev.filter((o) => {
        const src = String((o && o.source) || '')
        return src !== 'ai_prelabel' && src !== 'ai'
      })
      const deleted = prev.length - next.length
      this.localObjectsByImage = Object.assign({}, this.localObjectsByImage, {
        [sid]: next
      })
      return deleted
    },
    applyLocalDelete (ids) {
      const idList = (ids || []).slice()
      this.removeLocalObjects(idList)
      if (this.editObject && idList.includes(this.editObject.object_id)) {
        this.editMode = 'pick'
        this.editObject = null
      }
      this.pickedObjectIds = this.pickedObjectIds.filter((id) => !idList.includes(id))
      this.exemplarObjects = this.exemplarObjects.filter((o) => !idList.includes(o.object_id))
      return this.loadTaskObjects().then(() => {
        this.editorKey += 1
      })
    },
    loadTaskObjects () {
      if (!this.taskId || !this.currentImageId) {
        this.taskObjects = []
        this.taskObjectsTotal = 0
        this.objectsLoadTruncated = false
        return Promise.resolve()
      }
      const imageId = this.currentImageId
      const pageSize = 500
      const fetchPage = (page) => {
        return this.$api.annotation.taskObjects(this.taskId, imageId, {
          page,
          page_size: pageSize
        })
      }
      return fetchPage(1)
        .then((r) => {
          const d = (r && r.data) || {}
          const total = Number(d.total) || 0
          let items = d.items || []
          const pages = total > 0 ? Math.ceil(total / pageSize) : 1
          if (pages <= 1) {
            return { items, total }
          }
          const rest = []
          for (let p = 2; p <= pages; p += 1) {
            rest.push(fetchPage(p))
          }
          return Promise.all(rest).then((responses) => {
            responses.forEach((resp) => {
              const block = (resp && resp.data) || {}
              items = items.concat(block.items || [])
            })
            return { items, total }
          })
        })
        .then(({ items, total }) => {
          const merged = this.mergeServerAndLocalObjects(items, imageId)
          this.taskObjects = merged
          this.taskObjectsTotal = Math.max(total || 0, merged.length)
          this.objectsLoadTruncated = (total || 0) > (items || []).length
          if (this.samModeActive) {
            this.ensureTargetClass()
          }
          if (this.editObject) {
            const found = this.taskObjects.find((o) => o.object_id === this.editObject.object_id)
            this.editObject = found || null
            if (!found) this.editMode = 'pick'
          }
          this.pickedObjectIds = this.pickedObjectIds.filter((id) =>
            this.taskObjects.some((o) => o.object_id === id)
          )
          this.syncExemplarObjectsAfterReload()
          this.syncCurrentClassFromOptions()
          if (this.pendingRouteObjectId) {
            const target = this.taskObjects.find(
              (o) => o.object_id === this.pendingRouteObjectId
            )
            if (target) {
              this.editObject = target
              this.editMode = 'edit'
            }
            this.pendingRouteObjectId = ''
          }
        })
        .catch(() => {
          const local = this.getLocalObjectsForImage(imageId)
          this.taskObjects = local
          this.taskObjectsTotal = local.length
          this.objectsLoadTruncated = false
        })
    },
    applyExemplarPickFromCanvas (payload) {
      if (!payload || !payload.object) return
      const obj = payload.object
      if (!isExemplarObject(obj)) {
        this.$message.warning(this.$t('annotation.xalPanel.exemplarNeedPolygon'))
        return
      }
      const id = obj.object_id
      const exists = this.exemplarObjects.some((o) => o.object_id === id)
      if (exists) {
        this.exemplarObjects = this.exemplarObjects.filter((o) => o.object_id !== id)
        return
      }
      if (this.exemplarObjects.length >= 5) {
        this.$message.warning(this.$t('annotation.editorUi.sam3Limit'))
        return
      }
      const cls = this.effectiveClass
      if (cls && obj.class_name && obj.class_name !== cls) {
        this.$message.warning(this.$t('annotation.editorUi.exemplarClassMismatch', {
          expected: this.classLabelText(cls),
          actual: this.classLabelText(obj.class_name)
        }))
      }
      this.exemplarObjects = this.exemplarObjects.concat([obj])
    },
    onExemplarIdsChange (ids) {
      const limited = (ids || []).slice(0, 5)
      if ((ids || []).length > 5) {
        this.$message.warning(this.$t('annotation.editorUi.sam3Limit'))
      }
      const set = new Set(limited)
      const pool = this.exemplarCandidateObjects
      this.exemplarObjects = pool.filter((o) => set.has(o.object_id))
    },
    removeExemplarById (objectId) {
      this.exemplarObjects = this.exemplarObjects.filter((o) => o.object_id !== objectId)
    },
    onToggleExemplarPick (payload) {
      const active = !!(payload && payload.active)
      this.exemplarPickMode = active
      if (active) {
        this.sideTab = 'ai'
        this.editMode = 'pick'
        this.samModeActive = false
        this.resetSamPrompts(false)
        this.clearPicked()
        this.ensureTargetClass()
        const panel = this.resolveShellRef('xalPanel')
        if (panel) panel.activeTab = 'assist'
        this.$message.info(this.$t('annotation.editorUi.exemplarPickOn'))
        return
      }
      this.$message.info(this.$t('annotation.editorUi.exemplarPickOff'))
    },
    syncExemplarObjectsAfterReload () {
      if (!this.exemplarObjects.length) return
      const ids = new Set(this.exemplarObjects.map((o) => o.object_id))
      this.exemplarObjects = this.taskObjects.filter(
        (o) => ids.has(o.object_id) && isExemplarObject(o)
      )
    },
    clearExemplarSelection () {
      this.exemplarObjects = []
    },
    startCreate () {
      if (this.exemplarPickMode) {
        this.exemplarPickMode = false
      }
      if (this.samModeActive) {
        this.samModeActive = false
        this.resetSamPrompts(false)
        const panel = this.resolveShellRef('xalPanel')
        if (panel) panel.activeTab = 'auto'
      }
      this.editMode = 'create'
      this.editObject = null
      if (!this.effectiveClass) {
        this.$message.warning(this.$t('annotation.editor.selectClassFirst'))
      }
    },
    onPeerPick (payload) {
      if (this.exemplarPickMode) {
        this.applyExemplarPickFromCanvas(payload)
        return
      }
      if (!payload || !payload.object) {
        this.clearPicked()
        return
      }
      this.applyPickSelection(payload.object, {
        additive: !!payload.additive,
        shiftKey: !!payload.shiftKey
      })
    },
    /**
     * Keyword search text for the object list
     * @param {Object} row object row
     */
    buildObjectSearchText (row) {
      if (!row) return ''
      return [
        row.class_name,
        this.classLabelText(row.class_name),
        row.source,
        this.sourceLabel(row.source),
        row.annotator,
        row.annotator_username,
        row.annotator_full_name,
        row.object_id,
        this.formatAnnotator(row)
      ].filter(Boolean).join(' ')
    },
    /**
     * Return to the first page when filters change
     */
    onObjectFilterChange () {
      this.objectPage = 1
    },
    /**
     * Custom sorting from the table header
     * @param {{ prop: string, order: string|null }} payload
     */
    onObjectTableSortChange ({ prop, order }) {
      this.objectSortProp = order ? prop : ''
      this.objectSortOrder = order || null
      this.objectPage = 1
    },
    /**
     * Page change
     * @param {number} page page number
     */
    onObjectPageChange (page) {
      this.objectPage = page
    },
    /**
     * Change page size
     * @param {number} size page size
     */
    onObjectPageSizeChange (size) {
      this.objectPageSize = size
      this.objectPage = 1
    },
    /**
     * Table selection -> sync canvas selection (reserve-selection keeps it across pages)
     * @param {Array} rows selected rows
     */
    onObjectTableSelectionChange (rows) {
      if (this.objectSelectionSyncing) return
      const selected = (rows || []).filter((r) => r && r.object_id)
      this.pickedObjectIds = selected.map((r) => r.object_id)
      if (selected.length) {
        const last = selected[selected.length - 1]
        this.editObject = last
        this.editMode = 'pick'
        this.pickAnchorId = last.object_id
      } else if (this.editMode === 'pick') {
        this.editObject = null
        this.pickAnchorId = ''
      }
    },
    /**
     * Write pickedObjectIds back to the table selection state (including cross-page reserve-selection)
     */
    syncObjectTableSelection () {
      const table = this.resolveShellRef('objectTable')
      if (!table || typeof table.clearSelection !== 'function') return
      this.objectSelectionSyncing = true
      const picked = new Set(this.pickedObjectIds || [])
      table.clearSelection()
      ;(this.filteredTaskObjects || []).forEach((row) => {
        if (picked.has(row.object_id)) {
          table.toggleRowSelection(row, true)
        }
      })
      if (this.editObject && table.setCurrentRow) {
        const onPage = (this.pagedTaskObjects || []).find(
          (o) => o.object_id === this.editObject.object_id
        )
        table.setCurrentRow(onPage || null)
      }
      this.$nextTick(() => {
        this.objectSelectionSyncing = false
      })
    },
    applyPickSelection (obj, opts) {
      if (!obj || !obj.object_id) return
      const id = obj.object_id
      const additive = opts && opts.additive
      const shiftKey = opts && opts.shiftKey
      if (shiftKey && this.pickAnchorId) {
        const list = this.filteredTaskObjects
        const ia = list.findIndex((o) => o.object_id === this.pickAnchorId)
        const ib = list.findIndex((o) => o.object_id === id)
        if (ia >= 0 && ib >= 0) {
          const lo = Math.min(ia, ib)
          const hi = Math.max(ia, ib)
          const rangeIds = list.slice(lo, hi + 1).map((o) => o.object_id)
          this.pickedObjectIds = additive
            ? Array.from(new Set(this.pickedObjectIds.concat(rangeIds)))
            : rangeIds
        } else {
          this.pickedObjectIds = [id]
        }
      } else if (additive) {
        if (this.pickedObjectIds.includes(id)) {
          this.pickedObjectIds = this.pickedObjectIds.filter((x) => x !== id)
        } else {
          this.pickedObjectIds = this.pickedObjectIds.concat([id])
        }
      } else {
        this.pickedObjectIds = [id]
      }
      this.pickAnchorId = id
      this.editObject = obj
      this.editMode = 'pick'
      this.$nextTick(() => {
        this.syncObjectTableSelection()
      })
    },
    clearPicked () {
      this.pickedObjectIds = []
      this.pickAnchorId = ''
      this.editObject = null
      this.$nextTick(() => {
        this.syncObjectTableSelection()
      })
    },
    objectRowClassName ({ row }) {
      if (this.pickedObjectIds.includes(row.object_id)) {
        return 'annotation-row-picked'
      }
      return ''
    },
    startEdit (row) {
      if (!row) return
      this.editMode = 'edit'
      this.editObject = row
      this.resetSamPrompts(false)
    },
    onObjectRowClick (row, column, event) {
      // Clicks on the checkbox column do not trigger row selection, avoiding conflicts with selection-change
      if (column && column.type === 'selection') return
      if (this.exemplarPickMode) {
        this.applyExemplarPickFromCanvas({ object: row })
        return
      }
      if (this.editMode === 'pick') {
        this.applyPickSelection(row, {
          additive: !!(event && (event.ctrlKey || event.metaKey)),
          shiftKey: !!(event && event.shiftKey)
        })
        return
      }
      this.startEdit(row)
    },
    onDeletePicked () {
      const ids = this.pickedObjectIds.slice()
      if (!ids.length) return
      this.$confirm(
        this.$t('annotation.editorUi.batchDeleteConfirm', { count: ids.length }),
        this.$t('annotation.editorUi.batchDeleteTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('common.actions.delete'),
          cancelButtonText: this.$t('common.actions.cancel')
        }
      )
        .then(() => {
          const localIds = ids.filter((id) => isLocalObjectId(id))
          const remoteIds = ids.filter((id) => !isLocalObjectId(id))
          if (isDemoReadonlyUser() || (localIds.length && !remoteIds.length)) {
            return this.applyLocalDelete(ids).then(() => {
              this.$message.success(this.$t('annotation.editorUi.deletedMany', {
                count: ids.length
              }))
              this.clearPicked()
            })
          }
          if (localIds.length) {
            this.removeLocalObjects(localIds)
          }
          return this.$api.annotation.batchDeleteObjects(remoteIds, this.taskId)
            .then((r) => {
              if (!r) return
              const d = (r && r.data) || {}
              this.$message.success(this.$t('annotation.editorUi.deletedMany', {
                count: (d.deleted || remoteIds.length) + localIds.length
              }))
              this.clearPicked()
              this.exemplarObjects = this.exemplarObjects.filter((o) => !ids.includes(o.object_id))
              this.loadTaskObjects()
              this.editorKey += 1
            })
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          if (err && err.__demoReadonlyBlocked) return
          const msg = (err && err.message) || this.$t('annotation.editorUi.batchDeleteFailed')
          if (!String(msg).includes('cancel')) {
            this.$message.error(msg)
          }
        })
    },
    onDeleteObject (row) {
      if (!row || !row.object_id) return
      this.$confirm(
        this.$t('annotation.editorUi.deleteObjectConfirm', { name: row.class_name }),
        this.$t('annotation.editorUi.deleteObjectTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('common.actions.delete'),
          cancelButtonText: this.$t('common.actions.cancel')
        }
      )
        .then(() => {
          if (isLocalObjectId(row.object_id) || isDemoReadonlyUser()) {
            return this.applyLocalDelete([row.object_id]).then(() => {
              this.$message.success(this.$t('annotation.editorUi.deletedOne'))
            })
          }
          return this.$api.annotation.deleteObject(row.object_id, this.taskId)
            .then((r) => {
              if (!r) return
              if (this.editObject && this.editObject.object_id === row.object_id) {
                this.editMode = 'pick'
                this.editObject = null
              }
              this.pickedObjectIds = this.pickedObjectIds.filter((id) => id !== row.object_id)
              this.exemplarObjects = this.exemplarObjects.filter((o) => o.object_id !== row.object_id)
              this.$message.success(this.$t('annotation.editorUi.deletedOne'))
              this.loadTaskObjects()
              this.editorKey += 1
            })
        })
        .catch((err) => {
          if (err === 'cancel' || err === 'close') return
          if (err && err.__demoReadonlyBlocked) return
          const msg = (err && err.message) || this.$t('annotation.editorUi.deleteFailed')
          if (!String(msg).includes('cancel')) {
            this.$message.error(msg)
          }
        })
    },
    onEditModeChange () {
      if (this.editMode === 'pick') {
        this.samModeActive = false
      }
      if (this.editMode === 'create') {
        this.clearPicked()
      }
      if (this.editMode === 'edit' && !this.editObject) {
        this.editMode = 'pick'
      }
      this.resetSamPrompts(false)
    },
    onObjectCreated (d) {
      if (d && d.dict_created && d.dict_created.length) {
        this.$api.system.listTargetType().then((res) => {
          this.dictTarget = res.data || []
          this.enrichClassColorMapFromDict()
        })
      }
      if (d && d.target_codes) {
        this.taskTargetCodes = String(d.target_codes).split(',').map((s) => s.trim()).filter(Boolean)
      }
      if (d && isLocalObjectId(d.object_id)) {
        this.upsertLocalObject(d)
        this.$message.success(this.$t('annotation.editor.savedLocalContinue'))
      } else {
        this.$message.success(this.$t('annotation.editor.savedContinue'))
      }
      this.loadTaskObjects()
    },
    onObjectSaved (d) {
      if (d && isLocalObjectId(d.object_id)) {
        this.upsertLocalObject(d)
      }
      this.$message.success(this.$t('annotation.editor.contourUpdated'))
      this.loadTaskObjects()
    },
  }
}
