<template>
  <div class="system-container">
    <div class="em-page-title">{{ $t('system.title') }}</div>

    <el-tabs v-model="mainTab" class="main-tabs em-page-tabs">
      <el-tab-pane :label="$t('system.tabs.account')" name="account">
        <UserAccountPanel v-if="mainTab === 'account'" />
      </el-tab-pane>

      <el-tab-pane :label="$t('system.tabs.project')" name="project">
        <el-card class="em-card" shadow="never">
          <el-alert
            v-if="!canManageProjects"
            type="warning"
            show-icon
            :closable="false"
            class="mb"
          >
            {{ $t('system.project.noGroupHint') }}
          </el-alert>
          <el-form
            v-else
            :model="form"
            inline
            label-width="80px"
            size="small"
          >
            <el-form-item :label="$t('system.project.name')">
              <el-input v-model="form.project_name" style="width: 220px" :placeholder="$t('system.project.namePlaceholder')" />
            </el-form-item>
            <el-form-item
              v-if="researchGroups.length"
              :label="$t('system.project.researchGroup')"
              :required="researchGroups.length > 1 && !isPlatformOperator"
            >
              <el-select
                v-model="form.research_group_id"
                :clearable="isPlatformOperator"
                :placeholder="researchGroups.length > 1 ? $t('system.project.selectGroup') : $t('system.project.optional')"
                style="width: 160px"
              >
                <el-option v-for="g in researchGroups" :key="g.group_id"
                           :label="g.group_name" :value="g.group_id" />
              </el-select>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="onCreateProject">{{ $t('system.project.create') }}</el-button>
            </el-form-item>
          </el-form>
          <EmClientTable
            ref="projectTable"
            :rows="projects"
            row-key="project_id"
            :filter-keys="['project_name', 'research_group_name', 'principal_investigator']"
            :row-selectable="canDeleteProject"
            :delete-loading="batchProjectDeleting"
            table-style="margin-top: 12px"
            @batch-delete="onBatchDeleteProjects"
          >
            <el-table-column prop="project_name" :label="$t('system.project.colName')" min-width="180" sortable="custom" show-overflow-tooltip />
            <el-table-column prop="research_group_name" :label="$t('system.project.colGroup')" min-width="140" sortable="custom" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                {{ scope.row.research_group_name || $t('system.dash') }}
              </template>
            </el-table-column>
            <el-table-column prop="principal_investigator" :label="$t('system.project.colPi')" width="120" sortable="custom" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column prop="created_at" :label="$t('system.project.colCreated')" width="170" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                {{ formatDatetime(scope.row.created_at) }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('system.project.actions')" width="140" fixed="right">
              <template #default="scope">
                <el-button
                  v-if="canEditProject(scope.row)"
                  size="small"
                  type="primary"
                  text
                  @click="openEditProject(scope.row)"
                >
                  {{ $t('system.project.edit') }}
                </el-button>
                <el-button
                  v-if="canDeleteProject(scope.row)"
                  size="small"
                  type="danger"
                  text
                  @click="onDeleteProject(scope.row.project_id)"
                >
                  {{ $t('system.project.delete') }}
                </el-button>
              </template>
            </el-table-column>
          </EmClientTable>
          <el-dialog
            v-model="editProjectDialog"
            :title="$t('system.project.editTitle')"
            width="420px"
            destroy-on-close
          >
            <el-form label-width="88px" size="small">
              <el-form-item :label="$t('system.project.name')" required>
                <el-input
                  v-model="editProjectForm.project_name"
                  maxlength="200"
                  show-word-limit
                  :placeholder="$t('system.project.namePlaceholder')"
                />
              </el-form-item>
              <el-form-item :label="$t('system.project.pi')">
                <el-input v-model="editProjectForm.principal_investigator" maxlength="100" />
              </el-form-item>
              <el-form-item :label="$t('system.group.desc')">
                <el-input
                  v-model="editProjectForm.description"
                  type="textarea"
                  :rows="3"
                  maxlength="500"
                />
              </el-form-item>
            </el-form>
            <template #footer>
              <el-button @click="editProjectDialog = false">{{ $t('common.actions.cancel') }}</el-button>
              <el-button type="primary" :loading="editProjectSaving" @click="onUpdateProject">
                {{ $t('common.actions.save') }}
              </el-button>
            </template>
          </el-dialog>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" :label="$t('system.tabs.group')" name="group">
        <el-card class="em-card" shadow="never">
          <el-form :model="groupForm" inline size="small">
            <el-form-item :label="$t('system.group.name')">
              <el-input v-model="groupForm.group_name" style="width: 200px" />
            </el-form-item>
            <el-form-item :label="$t('system.group.desc')">
              <el-input v-model="groupForm.description" style="width: 240px" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" @click="onCreateGroup">{{ $t('system.group.create') }}</el-button>
            </el-form-item>
          </el-form>
          <EmClientTable
            ref="groupTable"
            :rows="researchGroups"
            row-key="group_id"
            :filter-keys="['group_name', 'description', 'group_id']"
            :delete-loading="batchGroupDeleting"
            table-style="margin-top: 12px"
            @batch-delete="onBatchDeleteGroups"
          >
            <el-table-column prop="group_name" :label="$t('system.group.colName')" min-width="180" sortable="custom" show-overflow-tooltip />
            <el-table-column prop="description" :label="$t('system.group.colDesc')" min-width="220" sortable="custom" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column :label="$t('system.group.actions')" width="260">
              <template #default="scope">
                <el-button size="small" type="primary" text @click="openEditGroup(scope.row)">
                  {{ $t('system.group.edit') }}
                </el-button>
                <el-button size="small" @click="openMembers(scope.row)">{{ $t('system.group.members') }}</el-button>
                <el-button size="small" type="danger" text
                           @click="onDeleteGroup(scope.row.group_id)">{{ $t('system.group.delete') }}</el-button>
              </template>
            </el-table-column>
          </EmClientTable>
          <el-dialog
            v-model="editGroupDialog"
            :title="$t('system.group.editTitle')"
            width="420px"
            destroy-on-close
          >
            <el-form label-width="72px" size="small">
              <el-form-item :label="$t('system.group.name')" required>
                <el-input
                  v-model="editGroupForm.group_name"
                  maxlength="200"
                  show-word-limit
                />
              </el-form-item>
              <el-form-item :label="$t('system.group.desc')">
                <el-input
                  v-model="editGroupForm.description"
                  type="textarea"
                  :rows="3"
                  maxlength="500"
                />
              </el-form-item>
            </el-form>
            <template #footer>
              <el-button @click="editGroupDialog = false">{{ $t('common.actions.cancel') }}</el-button>
              <el-button type="primary" :loading="editGroupSaving" @click="onUpdateGroup">
                {{ $t('common.actions.save') }}
              </el-button>
            </template>
          </el-dialog>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" :label="$t('system.tabs.dictReview')" name="dictReview">
        <el-card class="em-card" shadow="never">
          <el-alert type="info" :closable="false" show-icon class="mb">
            {{ $t('system.dictReview.hint') }}
          </el-alert>
          <EmClientTable
            ref="dictTable"
            :rows="dictPending"
            row-key="proposal_id"
            :loading="dictPendingLoading"
            :get-filter-text="dictFilterText"
            :keyword-placeholder="$t('system.dictReview.keywordPlaceholder')"
            :deletable="true"
            :delete-label="$t('system.table.batchReject')"
            :delete-loading="batchDictWorking"
            @batch-delete="onBatchRejectDict"
          >
            <template #toolbar-extra="{ selected }">
              <el-button
                v-if="selected.length"
                size="small"
                type="success"
                plain
                :loading="batchDictWorking"
                @click="onBatchApproveDict(selected)"
              >
                {{ $t('system.table.batchApprove', { n: selected.length }) }}
              </el-button>
            </template>
            <el-table-column prop="proposal_id" :label="$t('system.dictReview.colProposalId')" width="150" sortable="custom" show-overflow-tooltip />
            <el-table-column prop="dict_type" :label="$t('system.dictReview.colType')" width="110" sortable="custom">
              <template #default="scope">
                {{ dictTypeLabel(scope.row.dict_type) }}
              </template>
            </el-table-column>
            <el-table-column prop="code" :label="$t('system.dictReview.colCode')" width="140" sortable="custom" />
            <el-table-column prop="name_zh" :label="$t('system.dictReview.colNameZh')" width="140" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column :label="$t('system.dictReview.colOwner')" width="160" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                {{ dictOwnerLabel(scope.row) }}
              </template>
            </el-table-column>
            <el-table-column prop="created_at" :label="$t('system.dictReview.colCreated')" width="170" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column :label="$t('system.group.actions')" width="200" fixed="right">
              <template #default="scope">
                <el-button size="small" type="success" @click="onReviewDict(scope.row.proposal_id, true)">
                  {{ $t('system.dictReview.approve') }}
                </el-button>
                <el-button size="small" type="danger" plain
                           @click="onReviewDict(scope.row.proposal_id, false)">{{ $t('system.dictReview.reject') }}</el-button>
              </template>
            </el-table-column>
          </EmClientTable>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" :label="$t('system.tabs.metaReview')" name="metaReview">
        <el-card class="em-card" shadow="never">
          <el-alert type="warning" :closable="false" show-icon class="mb">
            {{ $t('system.metaReview.hint') }}
          </el-alert>
          <EmClientTable
            ref="metaTable"
            :rows="pendingEdits"
            row-key="edit_id"
            :loading="pendingLoading"
            :get-filter-text="metaFilterText"
            :keyword-placeholder="$t('system.metaReview.keywordPlaceholder')"
            :delete-label="$t('system.table.batchReject')"
            :delete-loading="batchMetaWorking"
            @batch-delete="onBatchRejectMeta"
          >
            <template #toolbar-extra="{ selected }">
              <el-button
                v-if="selected.length"
                size="small"
                type="success"
                plain
                :loading="batchMetaWorking"
                @click="onBatchApproveMeta(selected)"
              >
                {{ $t('system.table.batchApprove', { n: selected.length }) }}
              </el-button>
            </template>
            <el-table-column prop="edit_id" :label="$t('system.metaReview.colEditId')" width="140" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column prop="image_id" :label="$t('system.metaReview.colImageId')" width="140" sortable="custom" />
            <el-table-column prop="user_id" :label="$t('system.metaReview.colApplicant')" width="120" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column :label="$t('system.metaReview.colPayload')" min-width="200" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                <code class="payload">{{ formatPayload(scope.row.payload_json) }}</code>
              </template>
            </el-table-column>
            <el-table-column :label="$t('system.group.actions')" width="200" fixed="right">
              <template #default="scope">
                <el-button size="small" type="success" @click="onReviewEdit(scope.row.edit_id, true)">{{ $t('system.metaReview.approve') }}</el-button>
                <el-button size="small" type="danger" plain
                           @click="onReviewEdit(scope.row.edit_id, false)">{{ $t('system.metaReview.reject') }}</el-button>
              </template>
            </el-table-column>
          </EmClientTable>
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" :label="$t('system.tabs.usersPerm')" name="usersPerm">
        <el-card class="em-card" shadow="never">
          <UserPermissionPanel />
        </el-card>
      </el-tab-pane>

      <el-tab-pane v-if="isAdmin" :label="$t('system.tabs.xalServer')" name="xalServer">
        <el-card class="em-card" shadow="never" v-loading="xalServerLoading">
          <div class="em-section-title">{{ $t('system.xal.title') }}</div>
          <p v-if="xalServerStatus" class="em-muted hint xal-line">
            <span :class="xalServerStatus.reachable ? 'status-ok' : 'status-warn'">
              {{ xalServerStatus.reachable ? $t('system.xal.lineReachable') : $t('system.xal.lineUnreachable') }}
            </span>
            · {{ $t('system.xal.modelsLoaded') }} {{ xalServerStatus.models_loaded || 0 }}
            <span v-if="xalModelIdsText">({{ xalModelIdsText }})</span>
          </p>
          <p v-else class="em-muted hint">{{ $t('system.dash') }}</p>
          <el-button size="small" class="xal-actions" @click="refreshInferenceTab">
            {{ $t('system.xal.refresh') }}
          </el-button>
        </el-card>

        <el-card class="em-card" shadow="never" v-loading="sam3AdminLoading" style="margin-top: 16px">
          <div class="em-section-title">{{ $t('system.xal.sam3Title') }}</div>
          <p v-if="sam3Status" class="em-muted hint xal-line">{{ sam3StatusLine }}</p>
          <div class="registry-actions">
            <el-button
              size="small"
              type="primary"
              :loading="sam3AdminApplying"
              :disabled="sam3IsRunning"
              @click="onStartSam3"
            >
              {{ $t('system.xal.sam3Start') }}
            </el-button>
            <el-button
              size="small"
              type="danger"
              plain
              :loading="sam3AdminApplying"
              :disabled="!sam3CanStop"
              @click="onStopSam3"
            >
              {{ $t('system.xal.sam3Stop') }}
            </el-button>
          </div>
        </el-card>

        <el-card class="em-card" shadow="never" v-loading="sam2AdminLoading" style="margin-top: 16px">
          <div class="em-section-title">{{ $t('system.xal.sam2Title') }}</div>
          <EmClientTable
            v-if="sam2VariantRows.length"
            :rows="sam2VariantRows"
            row-key="key"
            :filter-keys="['display_name', 'key']"
            :selectable="true"
            :deletable="false"
            :default-page-size="10"
          >
            <el-table-column prop="display_name" :label="$t('system.xal.colScale')" min-width="120" sortable="custom" />
            <el-table-column :label="$t('system.xal.colEnabled')" width="80">
              <template #default="scope">
                <el-switch
                  v-model="sam2SwitchMap[scope.row.key]"
                  :disabled="sam2AdminApplying"
                  @change="onSam2SwitchChange(scope.row.key)"
                />
              </template>
            </el-table-column>
            <el-table-column prop="loaded_on_server" :label="$t('system.xal.colXalLoaded')" width="90" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                {{ scope.row.loaded_on_server ? $t('system.yes') : $t('system.no') }}
              </template>
            </el-table-column>
          </EmClientTable>
          <div class="registry-actions" style="margin-top: 12px">
            <el-button
              size="small"
              type="primary"
              :loading="sam2AdminApplying"
              @click="onApplySam2Variants(true)"
            >
              {{ $t('system.xal.applyRestart') }}
            </el-button>
          </div>
        </el-card>

        <el-card class="em-card" shadow="never" v-loading="xalRegistryLoading" style="margin-top: 16px">
          <div class="em-section-title">{{ $t('system.xal.registryTitle') }}</div>
          <div class="registry-actions">
            <el-button size="small" type="primary" :loading="xalRegistrySyncing" @click="onSyncAllModels(false)">
              {{ $t('system.xal.syncPublished') }}
            </el-button>
          </div>
          <EmClientTable
            v-if="xalRegistryItems.length"
            ref="xalRegistryTable"
            :rows="xalRegistryItems"
            row-key="model_id"
            :filter-keys="['model_id', 'xal_server_model_id']"
            :deletable="false"
            table-style="margin-top: 12px"
            @selection-change="onXalRegistrySelectionChange"
          >
            <template #toolbar-extra="{ selected }">
              <el-button
                v-if="selected.length"
                size="small"
                type="primary"
                plain
                :loading="xalRegistrySyncing"
                @click="onBatchSyncModels(selected)"
              >
                {{ $t('system.table.batchSync', { n: selected.length }) }}
              </el-button>
            </template>
            <el-table-column prop="model_id" :label="$t('system.xal.colEmviewModel')" min-width="180" sortable="custom" />
            <el-table-column prop="xal_server_model_id" :label="$t('system.xal.colXalId')" width="180" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
            <el-table-column prop="loaded_on_server" :label="$t('system.xal.colServerLoaded')" width="100" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
              <template #default="scope">
                {{ scope.row.loaded_on_server ? $t('system.yes') : $t('system.no') }}
              </template>
            </el-table-column>
            <el-table-column :label="$t('system.group.actions')" width="120">
              <template #default="scope">
                <el-button
                  size="small"
                  link
                  type="primary"
                  :disabled="!scope.row.sync_ready"
                  @click="onSyncOneModel(scope.row.model_id)"
                >
                  {{ $t('system.xal.sync') }}
                </el-button>
              </template>
            </el-table-column>
          </EmClientTable>
          <p v-else class="em-muted hint">{{ $t('system.xal.noModels') }}</p>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="memberDialog" :title="memberDialogTitle" width="560px">
      <el-form inline size="small">
        <el-form-item :label="$t('system.member.user')">
          <el-select
            v-model="memberUserId"
            filterable
            :placeholder="$t('system.member.selectUser')"
            style="width: 260px"
          >
            <el-option
              v-for="u in memberUserOptions"
              :key="u.user_id"
              :label="(u.full_name ? `${u.full_name} (${u.username})` : u.username)"
              :value="u.user_id"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="onAddMember">{{ $t('system.member.add') }}</el-button>
        </el-form-item>
      </el-form>
      <EmClientTable
        :rows="groupMembers"
        row-key="user_id"
        :filter-keys="['username', 'full_name', 'display_name', 'member_role']"
        :selectable="true"
        :deletable="false"
        :default-page-size="10"
      >
        <el-table-column prop="display_name" :label="$t('system.member.colName')" min-width="120" sortable="custom" show-overflow-tooltip>
          <template #default="scope">
            {{ scope.row.display_name || scope.row.full_name || scope.row.username || scope.row.user_id }}
          </template>
        </el-table-column>
        <el-table-column prop="username" :label="$t('system.member.colUsername')" width="120" sortable="custom" show-overflow-tooltip class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile" />
        <el-table-column prop="member_role" :label="$t('system.member.colRole')" width="100" sortable="custom" class-name="em-col-hide-mobile" label-class-name="em-col-hide-mobile">
          <template #default="scope">
            {{ memberRoleLabel(scope.row.member_role) }}
          </template>
        </el-table-column>
      </EmClientTable>
    </el-dialog>
  </div>
</template>
<script>
/**
 * Methods are split into mixins; this file keeps template/style/data/computed/watch/lifecycle.
 */
import { getCurrentUser } from '../../utils/auth.js'
import UserPermissionPanel from '../../components/system/UserPermissionPanel.vue'
import UserAccountPanel from '../../components/system/UserAccountPanel.vue'
import EmClientTable from '../../components/common/EmClientTable.vue'

import systemMethodsMixin from './mixins/systemMethodsMixin.js'

export default {
  name: 'System',
  components: { UserPermissionPanel, UserAccountPanel, EmClientTable },
  mixins: [systemMethodsMixin],
  data () {
    return {
      mainTab: 'account',
      isAdmin: false,
      isPlatformOperator: false,
      userGroupIds: [],
      projects: [],
      researchGroups: [],
      form: {
        project_name: '',
        research_group_id: null
      },
      editProjectDialog: false,
      editProjectSaving: false,
      editProjectForm: {
        project_id: '',
        project_name: '',
        principal_investigator: '',
        description: ''
      },
      groupForm: { group_name: '', description: '' },
      editGroupDialog: false,
      editGroupSaving: false,
      editGroupForm: {
        group_id: '',
        group_name: '',
        description: ''
      },
      pendingEdits: [],
      pendingLoading: false,
      dictPending: [],
      dictPendingLoading: false,
      memberDialog: false,
      memberDialogTitle: '',
      activeGroupId: '',
      memberUserId: '',
      groupMembers: [],
      memberUserOptions: [],
      xalServerLoading: false,
      xalServerStatus: null,
      xalServerGpus: [],
      xalRegistryLoading: false,
      xalRegistrySyncing: false,
      xalRegistryItems: [],
      xalRegistrySelected: [],
      sam2AdminLoading: false,
      sam2AdminApplying: false,
      sam2VariantRows: [],
      sam3AdminLoading: false,
      sam3AdminApplying: false,
      sam3Status: null,
      sam2SwitchMap: {},
      sam2Presets: [],
      sam2EconomyTip: '',
      sam2EstimatedVram: null,
      batchProjectDeleting: false,
      batchGroupDeleting: false,
      batchDictWorking: false,
      batchMetaWorking: false
    }
  },
  computed: {
    xalModelIdsText () {
      const ids = (this.xalServerStatus && this.xalServerStatus.model_ids) || []
      return ids.join(', ')
    },
    sam3StatusLine () {
      const s = this.sam3Status
      if (!s) return ''
      const weights = s.weights_downloaded
        ? `${s.weights_size_mb} MB`
        : this.$t('system.xal.weightsMissing')
      const enabled = s.in_enabled_list ? this.$t('system.yes') : this.$t('system.no')
      const loaded = s.loaded_on_server ? this.$t('system.yes') : this.$t('system.no')
      return this.$t('system.xal.sam3StatusLine', { weights, enabled, loaded })
    },
    sam3IsRunning () {
      const st = this.sam3Status
      if (!st) return false
      return !!(st.in_enabled_list || st.loaded_on_server)
    },
    sam3CanStop () {
      return this.sam3IsRunning && !this.sam3AdminApplying
    },
    canManageProjects () {
      return this.isPlatformOperator || (this.researchGroups && this.researchGroups.length > 0)
    }
  },
  mounted () {
    const u = getCurrentUser()
    this.isAdmin = u && u.role === 'admin'
    this.isPlatformOperator = u && ['admin', 'engineer', 'tech'].includes(u.role)
    this.applyRouteTab()
    this.loadGroups().then(() => {
      this.refreshProjects()
    })
    if (this.isAdmin) {
      this.loadPendingEdits()
      this.loadDictPending()
      this.loadXalServer()
      this.loadXalRegistry()
      this.loadSam2Variants()
      this.loadSam3Status()
    }
  },
  watch: {
    '$route.query.tab' () {
      this.applyRouteTab()
    },
    mainTab (val) {
      if (val === 'dictReview' && this.isAdmin) {
        this.loadDictPending()
      }
      if (val === 'metaReview' && this.isAdmin) {
        this.loadPendingEdits()
      }
    }
  },
}
</script>

<style scoped>
.system-container {
  display: flex;
  flex-direction: column;
  gap: var(--em-space-md);
}
.main-tabs { margin-top: 8px; max-width: 100%; }
.main-tabs :deep(.el-tabs__header) { max-width: 100%; }
.mb { margin-bottom: 12px; }
.status-ok { color: var(--em-color-success); }
.status-warn { color: var(--em-color-warning); }
.hint { margin-top: 10px; font-size: 13px; }
.dict-toolbar { margin-bottom: 12px; display: flex; gap: 8px; }
.payload { font-size: 11px; word-break: break-all; }
.hint { margin-top: 12px; font-size: 12px; }
.registry-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.sam2-preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.batch-bar.mb {
  margin-bottom: 8px;
}

@media (max-width: 767px) {
  .dict-toolbar {
    flex-wrap: wrap;
  }

  .registry-actions,
  .sam2-preset-row {
    flex-direction: column;
    align-items: stretch;
  }

  .main-tabs :deep(.el-form--inline) {
    display: flex;
    flex-direction: column;
    align-items: stretch;
  }

  .main-tabs :deep(.el-form--inline .el-form-item) {
    margin-right: 0;
    width: 100%;
  }

  .batch-bar {
    flex-wrap: wrap;
  }
}
</style>
