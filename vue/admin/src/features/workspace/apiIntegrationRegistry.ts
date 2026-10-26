export type IntegrationState = 'connected' | 'adapter-ready' | 'demo-only'

export interface IntegrationRecord {
  feature: string
  apiGroup: string
  state: IntegrationState
  pageIds: string[]
  demoStore?: string
  apiMethods: string[]
  reason: string
}

export const frontendIntegrationRegistry: readonly IntegrationRecord[] = [
  {
    feature: 'F01',
    apiGroup: 'API01',
    state: 'connected',
    pageIds: ['security', 'sessions'],
    apiMethods: ['getMe', 'getCsrf', 'logout', 'listSessions', 'revokeSession'],
    reason: '认证、CSRF、会话和退出接口已有后端实现及 JSON 契约。',
  },
  {
    feature: 'F02',
    apiGroup: 'API02',
    state: 'connected',
    pageIds: ['members', 'organizations'],
    demoStore: 'organizationDemo.ts',
    apiMethods: ['listOrganizations', 'createOrganization', 'updateOrganization', 'disableOrganization', 'listMembers', 'updateMember', 'issueInvitation', 'getInvitation'],
    reason: '组织、成员和邀请页面已具备 API02 适配器；租户/域名页面仍为本地占位。',
  },
  {
    feature: 'F02',
    apiGroup: 'API02',
    state: 'connected',
    pageIds: ['tenants', 'domains'],
    demoStore: 'organizationDemo.ts',
    apiMethods: ['loginPlatform', 'verifyPlatformMfa', 'getPlatformMe', 'getPlatformCsrf', 'logoutPlatform', 'listTenants', 'createTenant', 'updateTenant', 'listTenantDomains', 'createDomain', 'verifyDomain'],
    reason: '平台 P 认证、租户/域名 Client、页面适配器和 202 Job 边界已接入。',
  },
  {
    feature: 'F03',
    apiGroup: 'API03',
    state: 'connected',
    pageIds: ['roles', 'menus', 'resource-grants'],
    demoStore: 'organizationDemo.ts',
    apiMethods: ['listRoles', 'listPermissions', 'listMenus', 'createRole', 'updateRole', 'createResourceGrant', 'revokeResourceGrant'],
    reason: '角色创建/更新、权限/菜单读取、资源授权创建/撤销已接入；支持访问仍需独立前端集成。',
  },
  {
    feature: 'F03',
    apiGroup: 'API03',
    state: 'connected',
    pageIds: ['support-access', 'support-session'],
    demoStore: 'organizationDemo.ts',
    apiMethods: ['getSupportMe', 'createSupportAccessRequest', 'approveSupportAccessRequest', 'createSupportSession', 'getSupportCsrf', 'listSupportMembers', 'listSupportOrganizations', 'logoutSupportSession'],
    reason: '支持请求/审批、独立 S 会话已接入，浏览器人工流程（MAN01–MAN09）已通过验收并正式转正。',
  },
  {
    feature: 'F04',
    apiGroup: 'API04',
    state: 'connected',
    pageIds: ['products'],
    apiMethods: ['getDashboard', 'listProducts'],
    reason: '工作台 partial 聚合与产品目录已接入；KPI 数据源按 T10 接入前服务端显式返回 partial。',
  },
  {
    feature: 'F05',
    apiGroup: 'API05',
    state: 'connected',
    pageIds: ['connections', 'provider-configs'],
    apiMethods: ['listProviderConfigs', 'createProviderConfig', 'deleteProviderConfig', 'listConnections', 'createConnection', 'updateConnection', 'startConnectionOnboarding', 'assignConnection', 'checkConnection', 'revokeConnection', 'archiveConnection', 'getConnectionCapabilities', 'listConnectionEvents'],
    reason: 'Evolution 连接、扫码、能力、组织分配、健康检查、撤销和归档已完成真实浏览器验收；F05 正式 connected。',
  },
  {
    feature: 'F06',
    apiGroup: 'API06',
    state: 'connected',
    pageIds: ['conversations'],
    apiMethods: ['listConversations', 'getConversation', 'listConversationMessages', 'getConversationReplyBases', 'sendConversationText', 'updateConversation', 'assignConversation', 'markConversationRead'],
    reason: 'F06.01 M 读取和 T05-C K `messages.read` 范围读取已通过验收；F06.02A 文本回复、独立 worker、幂等、额度与真实回执已通过浏览器验收。',
  },
  {
    feature: 'F07',
    apiGroup: 'API07',
    state: 'connected',
    pageIds: ['quick-replies'],
    apiMethods: ['listQuickReplies', 'getQuickReply', 'createQuickReply', 'updateQuickReply', 'disableQuickReply'],
    reason: 'F07.02 话术 CRUD、组织范围和会话草稿插入已接入。',
  },
  {
    feature: 'F07',
    apiGroup: 'API07',
    state: 'connected',
    pageIds: ['customer-service'],
    apiMethods: [
      'listVisitorConversations',
      'getVisitorConversation',
      'claimVisitorConversation',
      'transferVisitorConversation',
      'waitVisitorConversation',
      'resolveVisitorConversation',
      'closeVisitorConversation',
      'listVisitorMessages',
      'sendVisitorMessage',
      'markVisitorConversationRead',
      'hideVisitorMessages',
    ],
    reason: 'F07.01-A 管理端会话内核已接入；公开访客入口和邀请仍待 F07.01-B/T09。',
  },
  { feature: 'F07', apiGroup: 'API07', state: 'demo-only', pageIds: ['translations'], apiMethods: [], reason: '翻译 API 未完成并受 DEC07 限制。' },
  { feature: 'F08', apiGroup: 'API08', state: 'connected', pageIds: ['api-keys'], apiMethods: ['listApiKeys', 'createApiKey', 'rotateApiKey', 'revokeApiKey'], reason: 'F08.01A key 生命周期及 K 连接/消息只读 scope 已通过真实浏览器验收。' },
  { feature: 'F08', apiGroup: 'API08', state: 'connected', pageIds: ['api-requests'], apiMethods: ['listApiRequests', 'getApiUsage'], reason: 'F08.02A 调用记录与请求观测已通过真实 K 流量和浏览器验收。' },
  { feature: 'F08', apiGroup: 'API08', state: 'demo-only', pageIds: ['developer'], apiMethods: [], reason: '开发者文档与沙箱尚未完成。' },
  { feature: 'F09', apiGroup: 'API09', state: 'connected', pageIds: ['keyword-rules', 'keyword-hits'], apiMethods: ['listKeywordRules', 'getKeywordRule', 'createKeywordRule', 'updateKeywordRule', 'disableKeywordRule', 'getKeywordMonitorSummary', 'listKeywordHits', 'captureKeywordBaseline', 'createKeywordScan', 'getKeywordScan'], reason: 'T06-A2F 关键词规则、成员新增基准和有限范围扫描已接入。' },
  { feature: 'F10', apiGroup: 'API10', state: 'demo-only', pageIds: ['contacts', 'contact-imports', 'consents'], demoStore: 'contactImportDemo.ts', apiMethods: [], reason: '联系人、导入和同意 API 未完成。' },
  { feature: 'F11', apiGroup: 'API11', state: 'demo-only', pageIds: ['campaigns', 'message-templates'], apiMethods: [], reason: '活动和消息模板 API 未完成。' },
  { feature: 'F12', apiGroup: 'API12', state: 'demo-only', pageIds: ['template-market', 'template-review'], demoStore: 'pagePublishingDemo.ts', apiMethods: [], reason: '模板市场和审核 API 未完成。' },
  { feature: 'F13', apiGroup: 'API13', state: 'demo-only', pageIds: ['page-configs', 'publications'], demoStore: 'pagePublishingDemo.ts', apiMethods: [], reason: '页面配置和发布 API 未完成。' },
  { feature: 'F14', apiGroup: 'API14', state: 'demo-only', pageIds: ['public-preview'], apiMethods: [], reason: '公开站点 API 未完成。' },
  { feature: 'F15', apiGroup: 'API15', state: 'demo-only', pageIds: ['analytics', 'visit-records', 'pivot'], demoStore: 'analyticsDemo.ts', apiMethods: [], reason: '分析 API 未完成。' },
  { feature: 'F16', apiGroup: 'API16', state: 'demo-only', pageIds: ['visitors'], demoStore: 'visitorDemo.ts', apiMethods: [], reason: '实时访客 API 未完成。' },
  { feature: 'F17', apiGroup: 'API17', state: 'demo-only', pageIds: ['plans', 'subscription', 'billing'], demoStore: 'commerceDemo.ts', apiMethods: [], reason: '套餐、订阅和账单 API 未完成。' },
  { feature: 'F18', apiGroup: 'API18', state: 'demo-only', pageIds: ['egress'], demoStore: 'operationsDemo.ts', apiMethods: [], reason: '受控出口仍受 DEC07 和后端执行能力约束。' },
  { feature: 'F19', apiGroup: 'API19', state: 'demo-only', pageIds: ['settings'], demoStore: 'operationsDemo.ts', apiMethods: [], reason: '系统设置 API 未完成。' },
  { feature: 'F20', apiGroup: 'API20', state: 'demo-only', pageIds: ['files', 'announcements', 'dictionaries'], demoStore: 'contentAdminDemo.ts', apiMethods: [], reason: '文件、公告和字典 API 未完成。' },
  { feature: 'F21', apiGroup: 'API21', state: 'demo-only', pageIds: ['audit-logs', 'runtime-logs', 'notification-logs', 'jobs', 'privacy'], demoStore: 'runtimeAdminDemo.ts', apiMethods: [], reason: '日志文件和 wa-logs 不等于 API21 查询、任务和隐私接口。' },
  { feature: 'F22', apiGroup: 'API22', state: 'demo-only', pageIds: ['demo-shop'], demoStore: 'shopDemo.ts', apiMethods: [], reason: '沙箱商店页面已完成；服务端订单和可信模拟事件未完成。' },
]
