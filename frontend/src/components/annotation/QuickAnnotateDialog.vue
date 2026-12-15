<template>
  <el-dialog
    v-model="visible"
    :title="dialogTitle"
    :width="mode === 'resume' ? '560px' : '480px'"
    destroy-on-close
    @closed="onClosed"
  >
    <template v-if="mode === 'resume'">
      <p class="quick-hint em-muted">
        {{ $t('annotation.quickAnnotate.resumeHint', { count: resumeTasks.length }) }}
      </p>
      <el-radio-group v-model="selectedTaskId" class="resume-task-list">
        <div
          v-for="t in resumeTasks"
          :key="t.task_id"
          class="resume-task-row"
        >
          <el-radio
            :value="t.task_id"
            class="resume-task-item"
          >
            <span class="resume-task-name">{{ t.task_name || t.task_id }}</span>
            <span class="em-muted resume-task-meta">
              {{ t.status }} · {{ formatTaskPeople(t) }} · {{ $t('annotation.quickAnnotate.objectCount', { n: t.object_count || 0 }) }}
            </span>
            <span class="em-muted resume-task-id">{{ t.task_id }}</span>
          </el-radio>
          <el-button
            v-if="t.can_delete"
            link
            type="danger"
            size="small"
            :loading="deletingTaskId === t.task_id"
            @click.stop.prevent="onDeleteTask(t)"
          >{{ $t('common.actions.delete') }}</el-button>
          <el-tooltip
            v-else-if="t.delete_block_reason"
            :content="deleteBlockHint(t)"
            placement="top"
          >
            <span class="resume-task-lock em-muted">{{ $t('annotation.quickAnnotate.deleteLocked') }}</span>
          </el-tooltip>
        </div>
      </el-radio-group>
    </template>
    <template v-else>
      <p class="quick-hint em-muted">
        {{ $t('annotation.quickAnnotate.hint') }}
        <span v-if="payload.imageIds.length > 1">{{ $t('annotation.quickAnnotate.imageCount', { count: payload.imageIds.length }) }}</span>
      </p>
      <el-form label-width="88px" size="default">
        <el-form-item :label="$t('annotation.quickAnnotate.taskName')">
          <el-input v-model="form.task_name" maxlength="120" show-word-limit />
        </el-form-item>
        <el-form-item :label="$t('annotation.quickAnnotate.targetClass')">
          <el-select
            v-model="form.target_codes_arr"
            multiple
            filterable
            allow-create
            default-first-option
            collapse-tags
            collapse-tags-tooltip
            :placeholder="$t('annotation.quickAnnotate.targetPlaceholder')"
            style="width: 100%"
          >
            <el-option
              v-for="o in dictTargetOptions"
              :key="o.code"
              :label="o.label"
              :value="o.code"
            />
          </el-select>
          <p class="field-hint em-muted">{{ $t('annotation.quickAnnotate.targetOptionalHint') }}</p>
        </el-form-item>
      </el-form>
    </template>
    <template #footer>
      <el-button @click="visible = false">{{ $t('common.actions.cancel') }}</el-button>
      <el-button
        v-if="mode === 'resume'"
        @click="switchToCreate"
      >{{ $t('annotation.quickAnnotate.newTask') }}</el-button>
      <el-button
        v-if="mode === 'resume'"
        type="primary"
        :disabled="!selectedTaskId"
        @click="onContinueSelected"
      >
        {{ $t('annotation.quickAnnotate.continueAnnotate') }}
      </el-button>
      <el-button
        v-else
        type="primary"
        :loading="submitting"
        @click="onSubmit"
      >
        {{ $t('annotation.quickAnnotate.start') }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script>
import {
  normalizeTargetCodes,
  defaultQuickTaskName,
  findActiveTasksForImage,
  pickBestActiveTask,
  goAnnotationEditor
} from '../../utils/quickAnnotation.js'
import { dictLabelWithCode } from '../../utils/dictLabel.js'

export default {
  name: 'QuickAnnotateDialog',
  data () {
    return {
      visible: false,
      submitting: false,
      deletingTaskId: '',
      mode: 'create',
      dictTarget: [],
      resumeTasks: [],
      selectedTaskId: '',
      /** Number of in-progress tasks found for the current single image; if >0, creating a new one needs a second confirmation */
      knownActiveCount: 0,
      /** Confirmed via "Create anyway", so the form submit does not ask again */
      createDespiteExistingConfirmed: false,
      payload: {
        imageIds: [],
        targetCodesHint: [],
        imageName: ''
      },
      form: {
        task_name: '',
        target_codes_arr: []
      }
    }
  },
  computed: {
    dialogTitle () {
      if (this.mode === 'resume') {
        return this.$t('annotation.quickAnnotate.existingTaskTitle')
      }
      return this.$t('annotation.quickAnnotate.title')
    },
    dictTargetOptions () {
      const locale = this.$i18n && this.$i18n.locale
      return (this.dictTarget || []).map((o) => ({
        code: o.code,
        label: dictLabelWithCode(o, locale, { withCode: true }) || o.code
      }))
    }
  },
  methods: {
    /**
     * Open the quick annotation flow (for a single image, first checks for existing in-progress tasks)
     * @param {object} options
     * @param {string[]} options.imageIds Image ID list
     * @param {string[]} [options.targetCodesHint] Prefilled target classes (optional)
     * @param {string} [options.imageName] Name of the first image (used for the default task name)
     */
    start (options) {
      const imageIds = (options && options.imageIds || [])
        .map((id) => String(id || '').trim())
        .filter(Boolean)
      if (!imageIds.length) {
        this.$message.warning(this.$t('annotation.quickAnnotate.selectImages'))
        return Promise.resolve()
      }
      this.payload = {
        imageIds,
        targetCodesHint: (options && options.targetCodesHint) || [],
        imageName: (options && options.imageName) || ''
      }
      this.knownActiveCount = 0
      this.createDespiteExistingConfirmed = false
      if (imageIds.length === 1) {
        return this.startSingleImage(imageIds[0])
      }
      return this.openCreateDialog()
    },
    startSingleImage (imageId) {
      return findActiveTasksForImage(this, imageId)
        .then((tasks) => {
          this.knownActiveCount = tasks.length
          this.createDespiteExistingConfirmed = false
          if (!tasks.length) {
            return this.createTaskDirectly()
          }
          // One or more tasks both use the list: shows annotator/count, and allows deletion by permission
          return this.openResumeDialog(tasks)
        })
    },
    /**
     * When an in-progress task exists, confirm again before creating a new one
     * @returns {Promise<boolean>}
     */
    confirmCreateDespiteExisting () {
      if (!this.knownActiveCount || this.createDespiteExistingConfirmed) {
        return Promise.resolve(true)
      }
      return this.$confirm(
        this.$t('annotation.quickAnnotate.newTaskConfirm', {
          count: this.knownActiveCount
        }),
        this.$t('annotation.quickAnnotate.newTaskConfirmTitle'),
        {
          confirmButtonText: this.$t('annotation.quickAnnotate.newTaskConfirmOk'),
          cancelButtonText: this.$t('common.actions.cancel'),
          type: 'warning',
          distinguishCancelAndClose: true
        }
      ).then(() => {
        this.createDespiteExistingConfirmed = true
        return true
      }).catch(() => false)
    },
    /** With no in-progress task for a single image, create directly and open the editor */
    createTaskDirectly () {
      const hints = normalizeTargetCodes(this.payload.targetCodesHint || [])
      const name = defaultQuickTaskName(this.payload.imageName, 1)
      return this.createTaskAndGo(hints, name)
    },
    openResumeDialog (tasks) {
      const preferred = pickBestActiveTask(tasks)
      this.mode = 'resume'
      this.resumeTasks = tasks.slice()
      this.knownActiveCount = tasks.length
      this.selectedTaskId = (preferred && preferred.task_id) || (tasks[0] && tasks[0].task_id) || ''
      this.visible = true
      return Promise.resolve()
    },
    openCreateDialog () {
      this.mode = 'create'
      this.form.task_name = defaultQuickTaskName(
        this.payload.imageName,
        this.payload.imageIds.length
      )
      const hinted = normalizeTargetCodes(this.payload.targetCodesHint || [])
      this.form.target_codes_arr = hinted.length ? hinted : []
      this.visible = true
      if (!this.dictTarget.length) {
        this.$api.system.listTargetType()
          .then((r) => { this.dictTarget = r.data || [] })
          .catch(() => {})
      }
      return Promise.resolve()
    },
    switchToCreate () {
      return this.confirmCreateDespiteExisting().then((ok) => {
        if (!ok) return
        this.visible = false
        this.$nextTick(() => this.openCreateDialog())
      })
    },
    formatPerson (row) {
      if (!row) return ''
      const full = (row.full_name || row.annotator_full_name || '').trim()
      const user = (row.username || row.annotator_username || '').trim()
      if (full && user) return `${full} (${user})`
      return full || user || row.user_id || row.annotator_id || '-'
    },
    formatTaskPeople (task) {
      const contribs = (task && task.contributors) || []
      if (contribs.length) {
        return contribs.map((c) => {
          const name = this.formatPerson(c)
          const n = Number(c.object_count || 0)
          return this.$t('annotation.quickAnnotate.personCount', { name, n })
        }).join('; ')
      }
      const owner = this.formatPerson({
        full_name: task.annotator_full_name || task.creator_full_name,
        username: task.annotator_username || task.creator_username,
        user_id: task.annotator_id || task.creator_id
      })
      return owner || this.$t('annotation.quickAnnotate.noAnnotator')
    },
    deleteBlockHint (task) {
      const reason = (task && task.delete_block_reason) || ''
      if (reason === 'multi_annotator') {
        return this.$t('annotation.quickAnnotate.deleteBlockedMulti')
      }
      if (reason === 'frozen') {
        return this.$t('annotation.quickAnnotate.deleteBlockedFrozen')
      }
      if (reason === 'not_owner') {
        return this.$t('annotation.quickAnnotate.deleteBlockedOwner')
      }
      return this.$t('annotation.quickAnnotate.deleteBlockedDenied')
    },
    onDeleteTask (task) {
      if (!task || !task.task_id || !task.can_delete) return
      const imageId = this.payload.imageIds[0]
      this.$confirm(
        this.$t('annotation.quickAnnotate.deleteConfirm', {
          name: task.task_name || task.task_id
        }),
        this.$t('annotation.quickAnnotate.deleteConfirmTitle'),
        {
          type: 'warning',
          confirmButtonText: this.$t('common.actions.delete'),
          cancelButtonText: this.$t('common.actions.cancel')
        }
      ).then(() => {
        this.deletingTaskId = task.task_id
        return this.$api.annotation.batchDeleteTasks({ task_ids: [task.task_id] })
      }).then((r) => {
        const d = (r && r.data) || {}
        if ((d.affected || 0) < 1) {
          const denied = (d.denied || []).length
          this.$message.warning(
            denied
              ? this.$t('annotation.quickAnnotate.deleteDenied')
              : this.$t('annotation.quickAnnotate.deleteFailed')
          )
          return findActiveTasksForImage(this, imageId)
        }
        this.$message.success(this.$t('annotation.quickAnnotate.deleteDone'))
        return findActiveTasksForImage(this, imageId)
      }).then((tasks) => {
        if (!tasks) return
        this.knownActiveCount = tasks.length
        if (!tasks.length) {
          this.visible = false
          return
        }
        this.resumeTasks = tasks.slice()
        if (!tasks.some((t) => t.task_id === this.selectedTaskId)) {
          const preferred = pickBestActiveTask(tasks)
          this.selectedTaskId = (preferred && preferred.task_id) || tasks[0].task_id
        }
      }).catch((err) => {
        if (err === 'cancel' || err === 'close') return
      }).finally(() => {
        this.deletingTaskId = ''
      })
    },
    onContinueSelected () {
      const taskId = (this.selectedTaskId || '').trim()
      if (!taskId) return
      const imageId = this.payload.imageIds[0]
      this.visible = false
      goAnnotationEditor(this, taskId, imageId)
    },
    onSubmit () {
      const codes = normalizeTargetCodes(this.form.target_codes_arr)
      const name = (this.form.task_name || '').trim()
      if (!name) {
        this.$message.warning(this.$t('annotation.quickAnnotate.taskNameRequired'))
        return
      }
      const go = () => this.createTaskAndGo(codes, name)
      if (!this.knownActiveCount) {
        go()
        return
      }
      this.confirmCreateDespiteExisting().then((ok) => {
        if (ok) go()
      })
    },
    createTaskAndGo (codes, taskName) {
      this.submitting = true
      const ids = this.payload.imageIds
      const name = taskName || this.form.task_name || defaultQuickTaskName(
        this.payload.imageName,
        ids.length
      )
      const codeList = normalizeTargetCodes(codes || [])
      return this.$api.annotation.createTask({
        task_name: name,
        image_ids: ids,
        target_codes: codeList.length ? codeList.join(',') : '',
        annotation_type: 'polygon',
        enable_ai_prelabel: false
      }).then((r) => {
        const taskId = (r && r.data && r.data.task_id) || ''
        if (!taskId) {
          this.$message.error(this.$t('annotation.quickAnnotate.createFailed'))
          return
        }
        const known = new Set((this.dictTarget || []).map((o) => o.code))
        const novel = codeList.filter((c) => !known.has(c))
        const registerChain = novel.length
          ? this.$api.system.proposeTargetTypes({ codes: novel }).catch(() => {})
          : Promise.resolve()
        return registerChain.then(() => {
          if (codeList.length) {
            this.$api.system.ensureTargetTypes(codeList).catch(() => {})
          }
          this.visible = false
          this.$message.success(this.$t('annotation.quickAnnotate.creating'))
          goAnnotationEditor(this, taskId, ids[0])
        })
      }).catch(() => {}).finally(() => { this.submitting = false })
    },
    onClosed () {
      this.submitting = false
      this.deletingTaskId = ''
      this.mode = 'create'
      this.resumeTasks = []
      this.selectedTaskId = ''
      this.knownActiveCount = 0
      this.createDespiteExistingConfirmed = false
      this.form = { task_name: '', target_codes_arr: [] }
    }
  }
}
</script>

<style scoped>
.quick-hint {
  margin: 0 0 14px;
  font-size: 13px;
  line-height: 1.5;
}

.field-hint {
  margin: 6px 0 0;
  font-size: 12px;
  line-height: 1.45;
}

.resume-task-list {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
  width: 100%;
}

.resume-task-row {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.resume-task-item {
  flex: 1;
  display: flex;
  align-items: flex-start;
  margin: 0;
  height: auto;
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
  white-space: normal;
}

.resume-task-name {
  display: block;
  font-weight: 500;
  line-height: 1.4;
}

.resume-task-meta,
.resume-task-id {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  line-height: 1.4;
}

.resume-task-lock {
  flex-shrink: 0;
  margin-top: 10px;
  font-size: 12px;
}
</style>
