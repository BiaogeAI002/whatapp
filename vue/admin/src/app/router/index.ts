import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import { pages } from '../../features/workspace/catalog'
import { authStore } from '../../features/auth/authStore'

export const workspaceViews = {
  organizations: () => import('../../features/workspace/views/OrganizationsView.vue'),
  members: () => import('../../features/workspace/views/MembersView.vue'),
  roles: () => import('../../features/workspace/views/RolesView.vue'),
  products: () => import('../../features/workspace/views/ProductsView.vue'),
  'provider-configs': () => import('../../features/workspace/views/ProviderConfigsView.vue'),
  'api-keys': () => import('../../features/workspace/views/ApiKeysView.vue'),
  'api-requests': () => import('../../features/workspace/views/ApiRequestsView.vue'),
  developer: () => import('../../features/workspace/views/DeveloperView.vue'),
  connections: () => import('../../features/workspace/views/ConnectionsView.vue'),
  conversations: () => import('../../features/workspace/views/ConversationsView.vue'),
  contacts: () => import('../../features/workspace/views/ContactsView.vue'),
  consents: () => import('../../features/workspace/views/ConsentsView.vue'),
  'quick-replies': () => import('../../features/workspace/views/QuickRepliesView.vue'),
  'keyword-rules': () => import('../../features/workspace/views/KeywordRulesView.vue'),
  'keyword-hits': () => import('../../features/workspace/views/KeywordHitsView.vue'),
  'contact-import': () => import('../../features/workspace/views/ContactImportView.vue'),
  'template-market': () => import('../../features/workspace/views/TemplateMarketView.vue'),
  publications: () => import('../../features/workspace/views/PublicationsView.vue'),
  analytics: () => import('../../features/workspace/views/AnalyticsView.vue'),
  visitors: () => import('../../features/workspace/views/VisitorsView.vue'),
  plans: () => import('../../features/workspace/views/PlansView.vue'),
  subscription: () => import('../../features/workspace/views/SubscriptionView.vue'),
  billing: () => import('../../features/workspace/views/BillingView.vue'),
  egress: () => import('../../features/workspace/views/EgressView.vue'),
  files: () => import('../../features/workspace/views/FilesView.vue'),
  announcements: () => import('../../features/workspace/views/AnnouncementsView.vue'),
  dictionaries: () => import('../../features/workspace/views/DictionariesView.vue'),
  'audit-logs': () => import('../../features/workspace/views/AuditLogsView.vue'),
  'platform-audit-logs': () => import('../../features/workspace/views/PlatformAuditLogsView.vue'),
  'platform-jobs': () => import('../../features/workspace/views/PlatformJobsView.vue'),
  'runtime-logs': () => import('../../features/workspace/views/RuntimeLogsView.vue'),
  'notification-logs': () => import('../../features/workspace/views/NotificationLogsView.vue'),
  jobs: () => import('../../features/workspace/views/JobsView.vue'),
  privacy: () => import('../../features/workspace/views/PrivacyView.vue'),
  resource: () => import('../../features/workspace/views/ResourceView.vue'),
  conversation: () => import('../../features/workspace/views/ConversationView.vue'),
  campaign: () => import('../../features/workspace/views/CampaignView.vue'),
  'message-templates': () => import('../../features/workspace/views/MessageTemplatesView.vue'),
  settings: () => import('../../features/workspace/views/SettingsView.vue'),
  public: () => import('../../features/workspace/views/PublicView.vue'),
  'demo-shop': () => import('../../features/workspace/views/CommerceView.vue'),
  tenants: () => import('../../features/workspace/views/TenantsView.vue'),
  domains: () => import('../../features/workspace/views/DomainsView.vue'),
  menus: () => import('../../features/workspace/views/MenusView.vue'),
  'resource-grants': () => import('../../features/workspace/views/ResourceGrantsView.vue'),
  'support-access': () => import('../../features/workspace/views/SupportAccessView.vue'),
  'support-session': () => import('../../features/workspace/views/SupportSessionView.vue'),
  auth: () => import('../../features/workspace/views/AuthPlaceholderView.vue'),
}

const routes: RouteRecordRaw[] = [
  { path: '/login', name: 'login', component: () => import('../../features/auth/views/LoginView.vue') },
  { path: '/register', name: 'register', component: () => import('../../features/auth/views/RegisterView.vue') },
  { path: '/forgot-password', name: 'forgot-password', component: () => import('../../features/auth/views/ForgotPasswordView.vue') },
  { path: '/reset-password', name: 'reset-password', component: () => import('../../features/auth/views/ResetPasswordView.vue') },
  {
    path: '/',
    component: () => import('../layout/LayoutView.vue'),
    children: [
      { path: '', name: 'dashboard', component: () => import('../layout/DashboardView.vue') },
      {
        path: 'admin/analytics',
        name: 'analytics-dashboard',
        component: () => import('../../features/analytics/views/AnalyticsDashboardView.vue'),
        meta: { feature: 'F15', title: '分析看板', requiresAuth: true },
      },
      ...pages.map(page => ({ path: page.id, name: page.id, component: workspaceViews[page.kind], meta: { feature: page.feature, title: page.title, requiresAuth: ['security', 'sessions'].includes(page.id) } })),
    ],
  },
  { path: '/:pathMatch(.*)*', component: () => import('../../features/workspace/views/NotFoundView.vue') },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async to => {
  if (!to.meta.requiresAuth) return true
  if (authStore.status === 'unknown') await authStore.initialize()
  if (authStore.status === 'authenticated') return true
  return { path: '/login', query: { redirect: to.fullPath } }
})

export default router
