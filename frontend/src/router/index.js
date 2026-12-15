import { createRouter, createWebHistory } from 'vue-router'

import config from '../api/config.js'
import { getToken } from '../utils/auth.js'

const routes = [
  {
    path: '/',
    redirect: '/dashboard'
  },
  {
    path: '/login',
    component: () => import('../views/Login.vue'),
    meta: { public: true }
  },
  {
    path: '/register',
    component: () => import('../views/Register.vue'),
    meta: { public: true }
  },
  {
    path: '/',
    component: () => import('../views/MainLayout.vue'),
    children: [
      { path: 'dashboard', component: () => import('../views/Dashboard.vue') },
      { path: 'image-db', component: () => import('../views/image-db/ImageDb.vue') },
      { path: 'image-db/:imageId', component: () => import('../views/image-db/ImageDetail.vue') },
      { path: 'archive', component: () => import('../views/archive/Archive.vue') },
      { path: 'ingest', component: () => import('../views/ingest/Ingest.vue') },
      { path: 'download', component: () => import('../views/download/Download.vue') },
      { path: 'ai-analysis', component: () => import('../views/ai-analysis/AiAnalysis.vue') },
      { path: 'sbfsem-analysis', component: () => import('../views/sbfsem-analysis/Index.vue') },
      { path: 'sbfsem-analysis/:stackId', component: () => import('../views/sbfsem-analysis/Index.vue') },
      // Standalone 3D page merged into the stack analysis "3D" tab; old links redirect, deep links use query (job / cv)
      { path: 'sbfsem-3d', redirect: '/sbfsem-analysis' },
      { path: 'sbfsem-3d/:stackId', redirect: (to) => ({ path: `/sbfsem-analysis/${to.params.stackId}`, query: { ...to.query, tab: 'reconstruction' } }) },
      { path: 'sbfsem-3d/:stackId/jobs/:jobId', redirect: (to) => ({ path: `/sbfsem-analysis/${to.params.stackId}`, query: { tab: 'reconstruction', job: to.params.jobId } }) },
      { path: 'ai-analysis/task/:taskId', redirect: (to) => ({ path: `/ai-analysis/${to.params.taskId}` }) },
      { path: 'ai-analysis/:taskId', component: () => import('../views/ai-analysis/TaskDetail.vue') },
      { path: 'annotation', component: () => import('../views/annotation/Annotation.vue') },
      { path: 'annotation/:taskId', component: () => import('../views/annotation/AnnotationTaskRouter.vue'), meta: { fullHeight: true } },
      { path: 'statistics', redirect: (to) => ({
        path: 'compare',
        query: {
          ...to.query,
          tab: to.query.tab === 'analysis' ? 'summary' : (to.query.tab || 'summary')
        }
      }) },
      { path: 'compare', component: () => import('../views/compare/Compare.vue') },
      { path: 'system', component: () => import('../views/system/System.vue') }
    ]
  }
]

const router = createRouter({
  history: createWebHistory(config.ROUTER_URL),
  routes
})

router.beforeEach((to, from, next) => {
  if (to.meta && to.meta.public) {
    next()
    return
  }
  if (!getToken()) {
    window.location.href = config.LOGIN_PATH
    return
  }
  next()
})

export default router
