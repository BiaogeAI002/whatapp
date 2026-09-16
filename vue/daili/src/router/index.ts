import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('../views/LoginView.vue') },
  { path: '/', name: 'layout', component: () => import('../views/LayoutView.vue') },
]

export default createRouter({ history: createWebHistory(), routes })
