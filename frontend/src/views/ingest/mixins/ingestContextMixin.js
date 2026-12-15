import { DEFAULT_RESEARCH_GROUP_NAME } from '../../../constants/ingestMetaOptions.js'
import { getCurrentUser, setCurrentUser } from '../../../utils/auth.js'

export default {
  methods: {
    initUploadContext () {
      const user = getCurrentUser()
      const displayName = (user && (user.full_name || user.username)) || ''
      if (displayName && !this.meta.operator) {
        this.meta.operator = displayName
      }
      const routeMicro = String((this.$route && this.$route.query && this.$route.query.microscope) || '').trim()
      if (routeMicro) {
        this.meta.microscope_code = routeMicro
      }
      this.$api.auth.me()
        .then((resp) => {
          const u = (resp && resp.data) || {}
          if (u.full_name && !this.meta.operator) {
            this.meta.operator = u.full_name
          } else if (u.username && !this.meta.operator) {
            this.meta.operator = u.username
          }
          if (u.user_id) {
            setCurrentUser({ ...user, ...u })
          }
        })
        .catch(() => {})
      // Prefer the research groups of this account; if none, fall back to all research groups (platform role)
      this.$api.system.myGroups()
        .then((resp) => {
          const mine = (resp && resp.data) || []
          if (mine.length) {
            this.researchGroups = mine
            this.applyDefaultResearchGroup()
            this.loadProjects({ groupId: this.meta.research_group_id || undefined })
            return
          }
          return this.$api.system.listResearchGroups({ page_size: 200 })
            .then((gr) => {
              const data = (gr && gr.data) || {}
              this.researchGroups = data.items || []
              this.applyDefaultResearchGroup()
              this.loadProjects({ groupId: this.meta.research_group_id || undefined })
            })
        })
        .catch(() => {
          this.$api.system.listResearchGroups({ page_size: 200 })
            .then((gr) => {
              const data = (gr && gr.data) || {}
              this.researchGroups = data.items || []
              this.applyDefaultResearchGroup()
              this.loadProjects({ groupId: this.meta.research_group_id || undefined })
            })
            .catch(() => {
              this.loadProjects({ groupId: this.meta.research_group_id || undefined })
            })
        })
    },
    /**
     * Set the default research group from the loaded list (non-platform groups first, then the EM platform).
     */
    applyDefaultResearchGroup () {
      const platform = this.findPlatformGroup(this.researchGroups)
      if (platform) {
        this.defaultPlatformGroupId = platform.group_id
      }
      if (this.meta.research_group_id) {
        return
      }
      const nonPlatform = (this.researchGroups || []).filter(
        (g) => !platform || g.group_id !== platform.group_id
      )
      if (nonPlatform.length === 1) {
        this.meta.research_group_id = nonPlatform[0].group_id
      } else if (nonPlatform.length > 1) {
        // Multiple research groups: do not default to the platform group, to avoid listing unrelated platform projects
        this.meta.research_group_id = null
      } else if (platform) {
        this.meta.research_group_id = platform.group_id
      }
    },
    findPlatformGroup (groups) {
      const list = groups || []
      let hit = list.find((g) => g.group_name === DEFAULT_RESEARCH_GROUP_NAME)
      if (!hit) {
        hit = list.find((g) => String(g.group_name || '').includes(DEFAULT_RESEARCH_GROUP_NAME))
      }
      return hit || null
    },
    /**
     * Load the project dropdown: a research group is required first, and only its projects are listed (avoids mixing in other groups).
     * Parameters:
     *   opts.groupId: research group ID; if omitted, meta.research_group_id is used
     */
    loadProjects (opts = {}) {
      const groupId = opts.groupId !== undefined
        ? opts.groupId
        : this.meta.research_group_id
      if (!groupId) {
        this.projects = []
        this.meta.project_id = null
        return
      }
      const params = {
        page_size: 200,
        mine_only: true,
        research_group_id: groupId
      }
      this.$api.system.listProject(params)
        .then((resp) => {
          const data = (resp && resp.data) || {}
          this.projects = data.items || []
          if (
            this.meta.project_id
            && !this.projects.some((p) => p.project_id === this.meta.project_id)
          ) {
            this.meta.project_id = null
          }
        })
        .catch(() => {
          this.projects = []
        })
    },
    onProjectChange (projectId) {
      if (!projectId) return
      const proj = (this.projects || []).find((p) => p.project_id === projectId)
      if (proj && proj.research_group_id) {
        this.meta.research_group_id = proj.research_group_id
      }
    },
    onResearchGroupChange () {
      this.meta.project_id = null
      this.loadProjects({ groupId: this.meta.research_group_id || undefined })
    },
    goDetail (imageId) {
      this.$router.push(`/image-db/${imageId}`)
    },
    goImageDb () {
      this.$router.push('/image-db')
    },
  }
}
