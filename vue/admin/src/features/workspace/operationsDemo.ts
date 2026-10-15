import { reactive } from 'vue'

export interface ApprovedEndpoint {
  id: string
  label: string
  kind: 'direct' | 'http' | 'socks5'
  provider: string
  country: string
  requiresSecret: boolean
}

export interface ApprovedTarget { id: string; label: string; purpose: string }
export interface EgressProfile {
  id: string
  name: string
  approvedEndpointId: string
  endpointLabel: string
  kind: ApprovedEndpoint['kind']
  provider: string
  country: string
  note: string
  enabled: boolean
  secretConfigured: boolean
  version: number
}
export interface EgressCheckJob {
  id: string
  profileId: string
  targetId: string
  targetLabel: string
  status: 'queued' | 'running' | 'completed'
  result?: 'healthy' | 'unhealthy'
  durationMs?: number
  createdAt: string
}

export type SettingsNamespace = 'branding' | 'security' | 'messaging' | 'translation' | 'email' | 'sms' | 'storage'
export interface NamespaceHead {
  namespace: SettingsNamespace
  label: string
  version: number
  activeRevision: number
  entries: Record<string, string | number | boolean>
  secretConfigured: Record<string, boolean>
}
export interface ConfigurationRevision {
  id: string
  namespace: SettingsNamespace
  revision: number
  baseVersion: number
  values: Record<string, string | number | boolean>
  secretConfigured: Record<string, boolean>
  validation: 'pending' | 'passed' | 'failed'
  active: boolean
  origin: 'candidate' | 'rollback' | 'defaults'
  createdAt: string
}

const endpointSeeds: ApprovedEndpoint[] = [
  { id: 'endpoint-direct', label: '默认直接连接', kind: 'direct', provider: '平台网络', country: '—', requiresSecret: false },
  { id: 'endpoint-ap-sg', label: '新加坡受控出口', kind: 'http', provider: '批准供应商 A', country: 'SG', requiresSecret: true },
  { id: 'endpoint-eu-de', label: '德国受控出口', kind: 'socks5', provider: '批准供应商 B', country: 'DE', requiresSecret: true },
]
const targetSeeds: ApprovedTarget[] = [
  { id: 'target-provider-health', label: '企业提供商健康端点', purpose: '固定健康检查' },
  { id: 'target-public-page', label: '公开页面可用性端点', purpose: '固定发布检查' },
]
const profileSeeds: EgressProfile[] = [
  { id: 'egress-direct', name: '默认直接连接', approvedEndpointId: 'endpoint-direct', endpointLabel: '默认直接连接', kind: 'direct', provider: '平台网络', country: '—', note: '未启用外部受控出口时使用', enabled: true, secretConfigured: false, version: 1 },
]
const usageSeeds = Array.from({ length: 36 }, (_, index) => ({ id: `egress-usage-${index + 1}`, success: index < 33 }))

const namespaceSeeds: NamespaceHead[] = [
  { namespace: 'branding', label: '品牌', version: 1, activeRevision: 1, entries: { system_name: 'WA 工作空间', description: '企业客户运营工作台', footer_text: '联系我们', footer_link: 'https://example.test', copyright: '© 2026 WA', filing_number: '' }, secretConfigured: {} },
  { namespace: 'security', label: '安全与登录', version: 1, activeRevision: 1, entries: { mfa_required: true, session_timeout_minutes: 60 }, secretConfigured: {} },
  { namespace: 'messaging', label: '消息渠道', version: 1, activeRevision: 1, entries: { provider_label: '未配置', enabled: false }, secretConfigured: { webhook_secret: false } },
  { namespace: 'translation', label: '翻译', version: 1, activeRevision: 1, entries: { provider_label: '未配置', enabled: false }, secretConfigured: { api_key: false } },
  { namespace: 'email', label: '邮件', version: 1, activeRevision: 1, entries: { provider_label: '未配置', enabled: false, sender_label: '' }, secretConfigured: { api_key: false } },
  { namespace: 'sms', label: '短信', version: 1, activeRevision: 1, entries: { provider_label: '未配置', enabled: false }, secretConfigured: { api_key: false } },
  { namespace: 'storage', label: '存储', version: 1, activeRevision: 1, entries: { provider_label: '本地候选', enabled: false, region_label: '' }, secretConfigured: { access_key: false } },
]

const schemas: Record<SettingsNamespace, { keys: string[]; secrets: string[] }> = {
  branding: { keys: ['system_name', 'description', 'logo_file_id', 'favicon_file_id', 'footer_text', 'footer_link', 'copyright', 'filing_number'], secrets: [] },
  security: { keys: ['mfa_required', 'session_timeout_minutes'], secrets: [] },
  messaging: { keys: ['provider_label', 'enabled'], secrets: ['webhook_secret'] },
  translation: { keys: ['provider_label', 'enabled'], secrets: ['api_key'] },
  email: { keys: ['provider_label', 'enabled', 'sender_label'], secrets: ['api_key'] },
  sms: { keys: ['provider_label', 'enabled'], secrets: ['api_key'] },
  storage: { keys: ['provider_label', 'enabled', 'region_label'], secrets: ['access_key'] },
}

const brandingDefaults = { system_name: 'WA 工作空间', description: '企业客户运营工作台', footer_text: '联系我们', footer_link: '', copyright: '', filing_number: '' }

export function createOperationsDemo() {
  const state = reactive({
    approvedEndpoints: endpointSeeds.map(item => ({ ...item })),
    approvedTargets: targetSeeds.map(item => ({ ...item })),
    egressProfiles: profileSeeds.map(item => ({ ...item })),
    egressChecks: [] as EgressCheckJob[],
    egressUsage: usageSeeds.map(item => ({ ...item })),
    namespaces: cloneHeads(namespaceSeeds),
    revisions: [] as ConfigurationRevision[],
  })

  const api = Object.assign(state, {
    createEgressProfile(input: { name: string; approvedEndpointId: string; note: string; secretInput: string }) {
      const endpoint = state.approvedEndpoints.find(item => item.id === input.approvedEndpointId)
      if (!endpoint) throw new Error('请选择批准端点，不能填写任意地址')
      if (!input.name.trim()) throw new Error('请填写出口名称')
      if (endpoint.requiresSecret && !input.secretInput) throw new Error('该批准端点需要写入秘密')
      const profile: EgressProfile = { id: `egress-${state.egressProfiles.length + 1}`, name: input.name.trim(), approvedEndpointId: endpoint.id, endpointLabel: endpoint.label, kind: endpoint.kind, provider: endpoint.provider, country: endpoint.country, note: input.note.trim(), enabled: false, secretConfigured: Boolean(input.secretInput), version: 1 }
      state.egressProfiles.push(profile)
      return state.egressProfiles.at(-1)!
    },
    toggleEgressProfile(profileId: string, enabled: boolean, expectedVersion: number) {
      const profile = findProfile(profileId)
      if (profile.version !== expectedVersion) throw new Error('出口版本已变化')
      const endpoint = state.approvedEndpoints.find(item => item.id === profile.approvedEndpointId)!
      if (enabled && endpoint.requiresSecret && !profile.secretConfigured) throw new Error('秘密未配置，不能启用')
      profile.enabled = enabled
      profile.version += 1
      return profile
    },
    createEgressCheck(profileId: string, targetId: string) {
      findProfile(profileId)
      const target = state.approvedTargets.find(item => item.id === targetId)
      if (!target) throw new Error('请选择批准目标，不能检查任意 URL')
      const job: EgressCheckJob = { id: `egress-check-${state.egressChecks.length + 1}`, profileId, targetId, targetLabel: target.label, status: 'queued', createdAt: '本地演示时间' }
      state.egressChecks.unshift(job)
      return state.egressChecks[0]!
    },
    advanceEgressCheck(jobId: string) {
      const job = state.egressChecks.find(item => item.id === jobId)
      if (!job) throw new Error('健康检查任务不存在')
      if (job.status === 'completed') throw new Error('终态任务不能再次推进')
      if (job.status === 'queued') job.status = 'running'
      else { job.status = 'completed'; job.result = 'healthy'; job.durationMs = 184 }
      return job
    },
    egressSummary() {
      const total = state.egressUsage.length
      const succeeded = state.egressUsage.filter(item => item.success).length
      const failed = total - succeeded
      return { total, succeeded, failed, successRate: total ? Math.round((succeeded / total) * 100) : 0 }
    },
    namespace(namespace: string) {
      return findNamespace(namespace)
    },
    createCandidate(namespace: string, changes: Record<string, string | number | boolean>, expectedVersion: number, secretInputs: Record<string, string> = {}) {
      return createRevision(namespace, changes, expectedVersion, secretInputs, 'candidate')
    },
    validateRevision(revisionId: string, result: 'passed' | 'failed') {
      const revision = findRevision(revisionId)
      if (revision.validation !== 'pending') throw new Error('该候选已经完成验证')
      revision.validation = result
      return revision
    },
    activateRevision(revisionId: string, expectedVersion: number) {
      const revision = findRevision(revisionId)
      const head = findNamespace(revision.namespace)
      if (revision.validation !== 'passed') throw new Error('候选必须通过验证后才能激活')
      if (head.version !== expectedVersion || revision.baseVersion !== head.version) throw new Error('配置版本已变化，请刷新后重试')
      state.revisions.filter(item => item.namespace === revision.namespace).forEach(item => { item.active = false })
      revision.active = true
      head.entries = { ...revision.values }
      head.secretConfigured = { ...revision.secretConfigured }
      head.activeRevision = revision.revision
      head.version += 1
      return head
    },
    rollbackRevision(namespace: string, targetRevision: number, expectedVersion: number) {
      const head = findNamespace(namespace)
      if (head.version !== expectedVersion) throw new Error('配置版本已变化，请刷新后重试')
      const target = targetRevision === 1 ? namespaceSeeds.find(item => item.namespace === namespace) : state.revisions.find(item => item.namespace === namespace && item.revision === targetRevision)
      if (!target) throw new Error('目标历史版本不存在')
      const values = 'entries' in target ? target.entries : target.values
      return createRevision(namespace, { ...values }, expectedVersion, {}, 'rollback', target.secretConfigured)
    },
    restoreBrandingDefaults(expectedVersion: number) {
      return createRevision('branding', brandingDefaults, expectedVersion, {}, 'defaults')
    },
    reset() {
      state.approvedEndpoints = endpointSeeds.map(item => ({ ...item }))
      state.approvedTargets = targetSeeds.map(item => ({ ...item }))
      state.egressProfiles = profileSeeds.map(item => ({ ...item }))
      state.egressChecks = []
      state.egressUsage = usageSeeds.map(item => ({ ...item }))
      state.namespaces = cloneHeads(namespaceSeeds)
      state.revisions = []
    },
  })

  function createRevision(namespace: string, changes: Record<string, string | number | boolean>, expectedVersion: number, secretInputs: Record<string, string>, origin: ConfigurationRevision['origin'], inheritedSecrets?: Record<string, boolean>) {
    const head = findNamespace(namespace)
    const schema = schemas[head.namespace]
    if (head.version !== expectedVersion) throw new Error('配置版本已变化，请刷新后重试')
    const unknownKey = Object.keys(changes).find(key => !schema.keys.includes(key))
    if (unknownKey) throw new Error(`字段 ${unknownKey} 不在允许白名单`)
    const unknownSecret = Object.keys(secretInputs).find(key => !schema.secrets.includes(key))
    if (unknownSecret) throw new Error(`秘密字段 ${unknownSecret} 不在允许白名单`)
    if (head.namespace === 'branding' && typeof changes.footer_link === 'string' && changes.footer_link && !/^https?:\/\//i.test(changes.footer_link)) throw new Error('页脚链接只允许 http 或 https')
    const revision = Math.max(head.activeRevision, ...state.revisions.filter(item => item.namespace === head.namespace).map(item => item.revision), 0) + 1
    const secretConfigured = { ...(inheritedSecrets ?? head.secretConfigured) }
    Object.entries(secretInputs).forEach(([key, value]) => { if (value) secretConfigured[key] = true })
    const candidate: ConfigurationRevision = { id: `${head.namespace}-revision-${revision}`, namespace: head.namespace, revision, baseVersion: head.version, values: { ...head.entries, ...changes }, secretConfigured, validation: 'pending', active: false, origin, createdAt: '本地演示时间' }
    state.revisions.push(candidate)
    return state.revisions.at(-1)!
  }
  function findProfile(profileId: string) {
    const profile = state.egressProfiles.find(item => item.id === profileId)
    if (!profile) throw new Error('出口配置不存在')
    return profile
  }
  function findNamespace(namespace: string) {
    const head = state.namespaces.find(item => item.namespace === namespace)
    if (!head) throw new Error('不允许的配置命名空间')
    return head
  }
  function findRevision(revisionId: string) {
    const revision = state.revisions.find(item => item.id === revisionId)
    if (!revision) throw new Error('候选版本不存在')
    return revision
  }
  return api
}

function cloneHeads(heads: NamespaceHead[]) { return heads.map(head => ({ ...head, entries: { ...head.entries }, secretConfigured: { ...head.secretConfigured } })) }

export function safeHttpLink(value: unknown) {
  return typeof value === 'string' && /^https?:\/\//i.test(value) ? value : ''
}

export const operationsDemo = createOperationsDemo()
