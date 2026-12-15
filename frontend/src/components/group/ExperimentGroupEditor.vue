<!-- Experiment group editor (N groups, group names, multi-select images; reused in three places) -->
<template>
  <div class="experiment-group-editor">
    <div v-if="showSetMeta" class="set-meta">
      <el-input v-if="editableSetName && !pickOnly" v-model="localSetName" size="small"
                :placeholder="$t('groupEditor.setNamePlaceholder')" style="width: 220px" />
      <span v-else-if="localSetName" class="set-name">{{ localSetName }}</span>
      <span v-if="localSetId" class="set-id-hint">ID: {{ localSetId }}</span>
      <div class="set-actions">
        <el-select v-if="allowLoadSaved" v-model="loadSetId" clearable filterable
                   size="small" :placeholder="$t('groupEditor.loadSavedPlaceholder')" style="width: 200px"
                   :no-data-text="savedSets.length ? $t('groupEditor.noMatch') : $t('groupEditor.noSavedSets')"
                   @change="onLoadSet">
          <el-option v-for="s in savedSets" :key="s.set_id"
                     :label="$t('groupEditor.savedSetLabel', { name: s.set_name, count: s.group_count })"
                     :value="s.set_id" />
        </el-select>
        <el-button v-if="pickOnly" size="small" link type="primary" @click="goLibrary">
          {{ localSetId ? $t('groupEditor.editInLibrary') : $t('groupEditor.newInLibrary') }}
        </el-button>
        <el-button v-if="allowSave && !pickOnly" size="small" type="primary" plain
                   :loading="saving" @click="onSave">
          {{ $t('groupEditor.saveSet') }}
        </el-button>
        <el-button v-if="allowSave && !pickOnly && localSetId" size="small" type="danger" plain
                   :loading="deleting" @click="onDeleteSet">
          {{ $t('groupEditor.deleteSet') }}
        </el-button>
      </div>
    </div>

    <p v-if="pickOnly && !shownGroups.length" class="empty-hint">{{ $t('groupEditor.pickOnlyHint') }}</p>
    <div v-for="(g, idx) in shownGroups" :key="g._key" class="group-row"
         :style="showColors ? { borderLeft: '3px solid ' + groupColor(idx) } : null">
      <div class="group-head">
        <span class="group-index"
              :style="showColors ? { background: groupColor(idx), color: '#fff' } : null">{{ idx + 1 }}</span>
        <el-input v-model="g.group_name" size="small" :disabled="isReadonly"
                  :placeholder="$t('groupEditor.groupNamePlaceholder')" style="width: 140px"
                  @change="emitChange" />
        <span v-if="showColors || pickOnly" class="group-count">{{ $t('groupEditor.imageCount', { n: g.images.length }) }}</span>
        <el-button v-if="!isReadonly && allowLibraryPick" size="small" link type="primary"
                   @click="openPicker(idx)">{{ $t('groupEditor.pickFromLibrary') }}</el-button>
        <el-button v-if="!isReadonly && seedMoves" size="small" type="primary" plain
                   :disabled="!seedImageIds.length"
                   @click="addSeedToGroup(idx)">{{ $t('groupEditor.addSelectedN', { n: seedImageIds.length }) }}</el-button>
        <el-button v-else-if="!isReadonly && seedImageIds.length" size="small" link
                   @click="addSeedToGroup(idx)">{{ $t('groupEditor.addCurrentSelection') }}</el-button>
        <el-button v-if="!isReadonly && localGroups.length > 1" size="small" link
                   type="danger" @click="removeGroup(idx)">{{ $t('groupEditor.removeGroup') }}</el-button>
      </div>
      <div class="group-members">
        <el-tag v-for="img in g.images" :key="img.image_id" size="small" :closable="!isReadonly"
                :disable-transitions="false" class="member-tag"
                @close="onRemoveMember(idx, img.image_id)">
          {{ memberLabel(img) }}
        </el-tag>
        <span v-if="!g.images.length" class="empty-hint">{{ $t('groupEditor.noImagesYet') }}</span>
      </div>
    </div>

    <div v-if="!isReadonly" class="editor-foot">
      <el-button size="small" @click="addGroup">{{ $t('groupEditor.addGroup') }}</el-button>
      <span class="summary-hint">{{ $t('groupEditor.summary', { groups: localGroups.length, images: totalImages }) }}</span>
    </div>

    <ImageMultiPicker v-if="allowLibraryPick && !isReadonly" :visible="pickerVisible" :initial-ids="pickerInitialIds"
                      :disabled-ids="pickerDisabledIds" :image-name-map="imageNameMap"
                      @update:visible="pickerVisible = $event"
                      @confirm="onPickerConfirm" />
  </div>
</template>

<script>
import ImageMultiPicker from './ImageMultiPicker.vue'
import { imageDisplayLabel, normalizeImageMember } from '../../utils/imageLabel.js'
import { groupColor } from '../../utils/groupColors.js'

let _keySeq = 1

export default {
  name: 'ExperimentGroupEditor',
  components: { ImageMultiPicker },
  props: {
    /** [{ group_name, image_ids?, images? }] */
    groups: { type: Array, default: () => [] },
    setName: { type: String, default: '' },
    setId: { type: String, default: '' },
    projectId: { type: String, default: '' },
    readonly: { type: Boolean, default: false },
    showSetMeta: { type: Boolean, default: true },
    editableSetName: { type: Boolean, default: true },
    allowLoadSaved: { type: Boolean, default: true },
    allowSave: { type: Boolean, default: true },
    /** image_ids passed in for assignment (e.g. multi-select from the image library) */
    seedImageIds: { type: Array, default: () => [] },
    /** Automatically add seed images to the first group on open (LM grouping) */
    autoApplySeed: { type: Boolean, default: false },
    defaultGroupCount: { type: Number, default: 2 },
    /** image_id -> image_name, for consistent label display names */
    imageNameMap: { type: Object, default: () => ({}) },
    // Pick saved group sets only (statistics, AI pages); groups and members are read-only, editing jumps back to the image library
    pickOnly: { type: Boolean, default: false },
    /** Show "Select from library" (picker table without preview); turned off inside the image library page */
    allowLibraryPick: { type: Boolean, default: true },
    /** On "Add selected", move images already in other groups into this group (image library page) */
    seedMoves: { type: Boolean, default: false },
    /** Group index uses the group color (matches the library card badge) */
    showColors: { type: Boolean, default: false },
    /** Route for "Edit groups in the image library" when pickOnly */
    libraryRoute: { type: String, default: '/image-db' }
  },
  emits: ['update:groups', 'update:setName', 'update:setId', 'saved', 'deleted', 'seed-applied'],
  data () {
    return {
      localGroups: [],
      localSetName: '',
      localSetId: '',
      savedSets: [],
      loadSetId: '',
      saving: false,
      deleting: false,
      pickerVisible: false,
      pickerGroupIndex: 0,
      pickerInitialIds: [],
      pickerDisabledIds: []
    }
  },
  computed: {
    isReadonly () {
      return this.readonly || this.pickOnly
    },
    /** With pickOnly, do not show the default empty group when no set is selected and no group has images */
    shownGroups () {
      return (this.pickOnly && !this.localSetId && !this.totalImages) ? [] : this.localGroups
    },
    totalImages () {
      const ids = new Set()
      this.localGroups.forEach((g) => {
        (g.images || []).forEach((img) => ids.add(img.image_id))
      })
      return ids.size
    }
  },
  watch: {
    groups: {
      immediate: true,
      deep: true,
      handler (val) {
        this.syncFromProps(val)
      }
    },
    // immediate: the drawer destroy-on-close rebuilds the editor each time, so set name/ID must sync at creation,
    //                      otherwise a set loaded from the URL shows groups but no set name, and the button wrongly reads "Create in image library"
    setName: {
      immediate: true,
      handler (val) {
        this.localSetName = val || ''
      }
    },
    setId: {
      immediate: true,
      handler (val) {
        this.localSetId = val || ''
        this.loadSetId = val || ''
      }
    },
    seedImageIds: {
      deep: true,
      handler () {
        if (this.autoApplySeed) {
          this.$nextTick(() => this.autoApplySeedIfNeeded())
        }
      }
    },
    projectId () {
      if (this.allowLoadSaved) {
        this.fetchSavedSets()
      }
    },
    imageNameMap: {
      deep: true,
      handler () {
        this.refreshMemberLabels()
      }
    }
  },
  mounted () {
    if (this.allowLoadSaved) {
      this.fetchSavedSets()
    }
    if (!this.localGroups.length && !this.pickOnly) {
      this.initDefaultGroups()
    }
  },
  methods: {
    groupColor,
    /** pickOnly: edit the current set in the image library (create a new one there if none) */
    goLibrary () {
      const query = { open_groups: '1' }
      if (this.localSetId) query.group_set_id = this.localSetId
      this.$router.push({ path: this.libraryRoute, query })
    },
    memberLabel (img) {
      return imageDisplayLabel(img && img.image_id, img && img.image_name, this.imageNameMap)
    },
    toMember (imageId, imageName) {
      return normalizeImageMember(imageId, imageName, this.imageNameMap)
    },
    refreshMemberLabels () {
      if (!this.localGroups.length) return
      this.localGroups.forEach((g) => {
        g.images = (g.images || [])
          .map((i) => this.toMember(i.image_id, i.image_name))
          .filter(Boolean)
      })
    },
    defaultGroupNames () {
      return [
        this.$t('groupEditor.defaultNames.control'),
        this.$t('groupEditor.defaultNames.treatment'),
        this.$t('groupEditor.defaultNames.treatment2'),
        this.$t('groupEditor.defaultNames.treatment3'),
        this.$t('groupEditor.defaultNames.treatment4')
      ]
    },
    syncFromProps (val) {
      const src = val && val.length ? val : []
      if (!src.length && !this.localGroups.length) return
      this.localGroups = src.map((g) => ({
        _key: g._key || `g-${_keySeq++}`,
        group_name: g.group_name || '',
        images: (g.images && g.images.length)
          ? g.images.map((i) => this.toMember(i.image_id, i.image_name)).filter(Boolean)
          : (g.image_ids || []).map((id) => this.toMember(id, null)).filter(Boolean)
      }))
    },
    initDefaultGroups () {
      const n = Math.max(2, this.defaultGroupCount || 2)
      const names = this.defaultGroupNames()
      this.localGroups = Array.from({ length: n }, (_, i) => ({
        _key: `g-${_keySeq++}`,
        group_name: names[i] || this.$t('groupEditor.groupN', { n: i + 1 }),
        images: []
      }))
      this.emitChange()
    },
    emitChange () {
      const payload = this.localGroups.map((g) => ({
        group_name: g.group_name,
        image_ids: (g.images || []).map((i) => i.image_id),
        images: g.images || []
      }))
      this.$emit('update:groups', payload)
      this.$emit('update:setName', this.localSetName)
      this.$emit('update:setId', this.localSetId)
    },
    addGroup () {
      this.localGroups.push({
        _key: `g-${_keySeq++}`,
        group_name: this.$t('groupEditor.groupN', { n: this.localGroups.length + 1 }),
        images: []
      })
      this.emitChange()
    },
    removeGroup (idx) {
      this.localGroups.splice(idx, 1)
      this.emitChange()
    },
    onRemoveMember (idx, imageId) {
      const g = this.localGroups[idx]
      if (!g) return
      g.images = (g.images || []).filter((i) => i.image_id !== imageId)
      this.emitChange()
    },
    addSeedToGroup (idx) {
      const g = this.localGroups[idx]
      if (!g || !this.seedImageIds.length) return
      if (this.seedMoves) {
        this.moveSeedToGroup(idx)
        return
      }
      const blocked = new Set(this.allIdsExcept(idx))
      const exist = new Set((g.images || []).map((i) => i.image_id))
      let added = 0
      this.seedImageIds.forEach((id) => {
        if (!id || exist.has(id) || blocked.has(id)) return
        const member = this.toMember(id, null)
        if (!member) return
        g.images.push(member)
        exist.add(id)
        added += 1
      })
      if (!added) {
        this.$message.warning(this.$t('groupEditor.seedDuplicate'))
        return
      }
      this.emitChange()
    },
    /** Add images checked in the library to this group; move those already in other groups (an image belongs to one group per set) */
    moveSeedToGroup (idx) {
      const g = this.localGroups[idx]
      const seed = Array.from(new Set(this.seedImageIds.filter(Boolean)))
      const seedSet = new Set(seed)
      let moved = 0
      this.localGroups.forEach((other, i) => {
        if (i === idx) return
        const before = (other.images || []).length
        other.images = (other.images || []).filter((img) => !seedSet.has(img.image_id))
        moved += before - other.images.length
      })
      const exist = new Set((g.images || []).map((i) => i.image_id))
      const applied = []
      seed.forEach((id) => {
        if (exist.has(id)) return
        const member = this.toMember(id, null)
        if (!member) return
        g.images.push(member)
        exist.add(id)
        applied.push(id)
      })
      if (!applied.length) {
        this.$message.info(this.$t('groupEditor.seedAlreadyIn', { name: g.group_name || idx + 1 }))
        this.$emit('seed-applied', seed)
        return
      }
      this.emitChange()
      this.$message.success(moved
        ? this.$t('groupEditor.seedMoved', { n: applied.length, m: moved, name: g.group_name || idx + 1 })
        : this.$t('groupEditor.seedAdded', { n: applied.length, name: g.group_name || idx + 1 }))
      this.$emit('seed-applied', seed)
    },
    /** Assign seed images to groups (existing grouping first, otherwise the first group) */
    autoApplySeedIfNeeded () {
      if (!this.autoApplySeed || !this.seedImageIds.length || !this.localGroups.length) return
      const assigned = new Set(this.getAssignedImageIds())
      const pending = this.seedImageIds.filter((id) => id && !assigned.has(id))
      if (!pending.length) return
      pending.forEach((id, i) => {
        const gi = this.localGroups.length === 1 ? 0 : i % this.localGroups.length
        const g = this.localGroups[gi]
        if (!g) return
        const blocked = new Set(this.allIdsExcept(gi))
        if (blocked.has(id)) return
        const exist = new Set((g.images || []).map((img) => img.image_id))
        if (exist.has(id)) return
        const member = this.toMember(id, null)
        if (!member) return
        g.images.push(member)
      })
      this.emitChange()
    },
    openPicker (idx) {
      this.pickerGroupIndex = idx
      const g = this.localGroups[idx]
      this.pickerInitialIds = (g.images || []).map((i) => i.image_id)
      this.pickerDisabledIds = this.allIdsExcept(idx)
      this.pickerVisible = true
    },
    allIdsExcept (skipIdx) {
      const ids = []
      this.localGroups.forEach((g, i) => {
        if (i === skipIdx) return
        ;(g.images || []).forEach((img) => ids.push(img.image_id))
      })
      return ids
    },
    onPickerConfirm (items) {
      const g = this.localGroups[this.pickerGroupIndex]
      if (!g) return
      const blocked = new Set(this.allIdsExcept(this.pickerGroupIndex))
      g.images = (items || []).map((i) => {
        if (typeof i === 'string') {
          return this.toMember(i, null)
        }
        return this.toMember(i && i.image_id, i && i.image_name)
      }).filter((i) => i && i.image_id && !blocked.has(i.image_id))
      this.emitChange()
    },
    fetchSavedSets () {
      const params = { page: 1, page_size: 200 }
      this.$api.image.listGroupSets(params).then((r) => {
        this.savedSets = (r && r.data && r.data.items) || []
      }).catch(() => {})
    },
    onLoadSet (setId) {
      if (!setId) {
        // pickOnly: clearing the selection means no grouping
        if (this.pickOnly && this.localSetId) {
          this.localSetId = ''
          this.localSetName = ''
          this.localGroups = []
          this.emitChange()
        }
        return
      }
      this.$api.image.getGroupSet(setId).then((r) => {
        const data = (r && r.data) || {}
        this.localSetId = data.set_id || ''
        this.localSetName = data.set_name || ''
        this.syncFromProps(data.groups || [])
        this.emitChange()
      }).catch((err) => {
        const msg = (err && err.response && err.response.data && err.response.data.message)
          || (err && err.message)
          || this.$t('groupEditor.loadFailed')
        this.$message.error(msg)
      })
    },
    onSave () {
      const name = (this.localSetName || '').trim()
      if (!name) {
        this.$message.warning(this.$t('groupEditor.setNameRequired'))
        return
      }
      const groups = this.localGroups.map((g, idx) => ({
        group_name: (g.group_name || '').trim() || this.$t('groupEditor.groupN', { n: idx + 1 }),
        image_ids: (g.images || []).map((i) => i.image_id),
        sort_order: idx
      }))
      if (!groups.length) {
        this.$message.warning(this.$t('groupEditor.minOneGroup'))
        return
      }
      this.saving = true
      const req = this.localSetId
        ? this.$api.image.updateGroupSet(this.localSetId, {
          set_name: name,
          groups,
          project_id: this.projectId || null
        })
        : this.$api.image.createGroupSet({
          set_name: name,
          groups,
          project_id: this.projectId || null
        })
      req.then((r) => {
        const data = (r && r.data) || {}
        this.localSetId = data.set_id || this.localSetId
        this.loadSetId = this.localSetId
        this.$message.success(this.$t('groupEditor.setSaved'))
        this.fetchSavedSets()
        this.emitChange()
        this.$emit('saved', data)
      }).catch((err) => {
        const msg = (err && err.response && err.response.data && err.response.data.message)
          || (err && err.message)
          || this.$t('groupEditor.saveFailed')
        this.$message.error(msg)
      }).finally(() => { this.saving = false })
    },
    onDeleteSet () {
      const sid = (this.localSetId || '').trim()
      if (!sid) return
      this.$confirm(
        this.$t('groupEditor.confirmDeleteSet', { name: this.localSetName || sid }),
        this.$t('groupEditor.deleteSetTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('groupEditor.confirmDelete'),
          cancelButtonText: this.$t('groupEditor.cancel')
        }
      ).then(() => {
        this.deleting = true
        return this.$api.image.deleteGroupSet(sid)
      }).then(() => {
        this.$message.success(this.$t('groupEditor.setDeleted'))
        this.localSetId = ''
        this.localSetName = ''
        this.loadSetId = ''
        this.initDefaultGroups()
        this.fetchSavedSets()
        this.emitChange()
        this.$emit('deleted', sid)
      }).catch((err) => {
        if (err === 'cancel' || (err && err.message === 'cancel')) return
      }).finally(() => { this.deleting = false })
    },
    /** For the parent to read group_config used by compare / statistics */
    getGroupConfig () {
      const cfg = {}
      this.localGroups.forEach((g) => {
        const name = (g.group_name || '').trim()
        if (!name) return
        cfg[name] = (g.images || []).map((i) => i.image_id)
      })
      return cfg
    },
    /** Merge image_ids of all groups (deduplicated) */
    getAllImageIds () {
      const ids = []
      this.localGroups.forEach((g) => {
        (g.images || []).forEach((i) => ids.push(i.image_id))
      })
      return Array.from(new Set(ids))
    },
    /** image_ids already in any group */
    getAssignedImageIds () {
      return this.getAllImageIds()
    },
    /** For submitting grouping in LM tasks etc. (no need to save a set) */
    getGroupsPayload () {
      return this.localGroups.map((g, idx) => ({
        group_name: (g.group_name || '').trim()
          || this.$t('groupEditor.groupN', { n: idx + 1 }),
        image_ids: (g.images || []).map((i) => i.image_id).filter(Boolean)
      })).filter((g) => g.group_name && g.image_ids.length)
    }
  }
}
</script>

<style scoped>
.experiment-group-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.set-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}
.set-name {
  font-weight: 600;
  font-size: 13px;
}
.set-id-hint {
  font-size: 11px;
  color: var(--em-text-muted);
  font-family: var(--em-font-mono);
}
.set-actions {
  margin-left: auto;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.group-row {
  border: 1px solid var(--em-border);
  border-radius: 6px;
  padding: 8px 10px;
  background: var(--em-bg-subtle);
}
.group-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}
.group-index {
  width: 20px;
  height: 20px;
  border-radius: 4px;
  background: var(--em-primary-soft);
  color: var(--em-primary);
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.group-count {
  font-size: 12px;
  color: var(--em-text-muted);
}
.group-members {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 28px;
}
.member-tag {
  max-width: 200px;
}
.empty-hint {
  font-size: 12px;
  color: var(--em-text-muted);
}
.editor-foot {
  display: flex;
  align-items: center;
  gap: 12px;
}
.summary-hint {
  font-size: 12px;
  color: var(--em-text-muted);
}
</style>
