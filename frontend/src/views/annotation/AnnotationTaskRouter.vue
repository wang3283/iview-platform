<template>
  <div v-if="loading" class="task-router-loading">
    <el-skeleton :rows="6" animated />
  </div>
  <ClassificationEditor v-else-if="isClassification" :task-id="taskId" />
  <AnnotationEditor v-else />
</template>

<script>
import AnnotationEditor from './AnnotationEditor.vue'
import ClassificationEditor from './ClassificationEditor.vue'

export default {
  name: 'AnnotationTaskRouter',
  components: {
    AnnotationEditor,
    ClassificationEditor
  },
  data () {
    return {
      loading: true,
      isClassification: false
    }
  },
  computed: {
    taskId () {
      return String(this.$route.params.taskId || '').trim()
    }
  },
  mounted () {
    this.resolveEditor()
  },
  watch: {
    taskId () {
      this.resolveEditor()
    }
  },
  methods: {
    /**
     * Load the task type and decide which annotation UI to use
     */
    resolveEditor () {
      if (!this.taskId) {
        this.loading = false
        return
      }
      this.loading = true
      this.$api.annotation.taskDetail(this.taskId)
        .then((r) => {
          const d = (r && r.data) || {}
          const t = String(d.annotation_type || '').toLowerCase()
          this.isClassification = t === 'classification'
        })
        .catch(() => {
          this.isClassification = false
        })
        .finally(() => {
          this.loading = false
        })
    }
  }
}
</script>

<style scoped>
.task-router-loading {
  padding: 24px;
  max-width: 960px;
  margin: 0 auto;
}
</style>
