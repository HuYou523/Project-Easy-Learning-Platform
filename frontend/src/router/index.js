import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    component: () => import('../components/AppLayout.vue'),
    children: [
      {
        path: '',
        name: 'ProjectList',
        component: () => import('../views/ProjectListView.vue'),
        meta: { title: '项目列表' },
      },
      {
        path: 'progress/:projectId',
        name: 'Progress',
        component: () => import('../views/ProgressView.vue'),
        meta: { title: '解析进度' },
      },
      {
        path: 'workspace/:projectId',
        name: 'Workspace',
        component: () => import('../views/ProjectWorkspaceView.vue'),
        meta: { title: '项目工作区' },
      },
      {
        path: 'chat/:projectId',
        name: 'Chat',
        component: () => import('../views/ChatView.vue'),
        meta: { title: '智能问答' },
      },
    ],
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

router.beforeEach((to) => {
  const title = to.meta.title
  if (title) {
    document.title = `${title} - AI 源码学习平台`
  }
})

export default router
