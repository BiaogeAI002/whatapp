import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('../../features/auth/views/LoginView.vue') },
  { path: '/', name: 'layout', component: () => import('../layout/LayoutView.vue') },
]

export default createRouter({ history: createWebHistory(), routes })
