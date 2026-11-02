import { reactive } from 'vue'
export interface RuntimeLog {
  id: string
  occurredAt: string
  level: 'info' | 'warning' | 'error'
  event: string
  component: string
  requestId: string
  summary: string
  metadata: Record<string, string | number | boolean>
}
export interface NotificationLog {
  id: string
  occurredAt: string
  channel: 'email' | 'sms'
  kind: string
  destinationMasked: string
  acceptance: 'accepted' | 'rejected'
  delivery: 'pending' | 'delivered' | 'failed' | 'unknown'
  retryable: boolean
  requestId: string
  providerReference?: string
}
export interface PrivacyRequest {
  id: string
  subjectType: 'contact' | 'visitor' | 'member'
  subjectId: string
  action: 'export' | 'erase'
  reason: string
  decision: 'pending' | 'approved' | 'rejected'
  executionStatus: 'not_started' | 'waiting_for_api'
  reviewer?: string
  version: number
  createdAt: string
}

const runtimeSeeds: RuntimeLog[] = [
  { id: 'runtime-1', occurredAt: '2026-10-15 10:04:12', level: 'info', event: 'request.completed', component: 'identity', requestId: 'req-runtime-001', summary: '请求完成，状态码 200。', metadata: { status_code: 200, duration_ms: 84 } },
  { id: 'runtime-2', occurredAt: '2026-10-15 10:06:40', level: 'warning', event: 'provider.timeout', component: 'notifications', requestId: 'req-runtime-002', summary: '供应商响应超时，结果需要后续核对。', metadata: { timeout_ms: 5000, outcome: 'unknown' } },
  { id: 'runtime-3', occurredAt: '2026-10-15 10:08:03', level: 'error', event: 'job.failed', component: 'files', requestId: 'req-runtime-003', summary: '文件扫描任务失败，已记录安全错误代码。', metadata: { error_code: 'SCAN_UNAVAILABLE', attempt: 2 } },
]
const notificationSeeds: NotificationLog[] = [
  { id: 'notification-1', occurredAt: '2026-10-15 09:15:01', channel: 'email', kind: 'member_invitation', destinationMasked: 'd***@example.test', acceptance: 'accepted', delivery: 'delivered', retryable: false, requestId: 'req-notify-001', providerReference: 'provider-***18' },
  { id: 'notification-2', occurredAt: '2026-10-15 10:06:40', channel: 'sms', kind: 'security_notice', destinationMasked: '+1 *** *** 0188', acceptance: 'accepted', delivery: 'unknown', retryable: false, requestId: 'req-notify-002' },
  { id: 'notification-3', occurredAt: '2026-10-15 10:12:09', channel: 'email', kind: 'report_ready', destinationMasked: 'o***@example.test', acceptance: 'rejected', delivery: 'failed', retryable: true, requestId: 'req-notify-003' },
]
const privacySeeds: PrivacyRequest[] = [
  { id: 'privacy-1', subjectType: 'contact', subjectId: 'contact-demo-12', action: 'export', reason: '主体请求获取平台保存的数据副本', decision: 'pending', executionStatus: 'not_started', version: 1, createdAt: '2026-10-15 09:55' },
]
const recoveryRunbook = [
  { id: 'verify-backup', title: '验证备份清单', description: '核对数据库快照、对象文件哈希和加密备份标识。', readOnly: true },
  { id: 'restore-isolated', title: '在隔离环境恢复', description: '由专用运维身份在独立环境执行，不从网页上传数据库。', readOnly: true },
  { id: 'reconcile', title: '业务对账', description: '核对行数、媒体哈希、权限、额度、账单和通知未知结果。', readOnly: true },
  { id: 'enable-workers', title: '审批后恢复任务', description: '完成验证和审批后再启用任务领取，不盲目重放外发。', readOnly: true },
]

export function createRuntimeAdminDemo() {
  const state = reactive({
    runtimeLogs: runtimeSeeds.map(item => ({ ...item, metadata: { ...item.metadata } })),
    notificationLogs: notificationSeeds.map(item => ({ ...item })),
    privacyRequests: privacySeeds.map(item => ({ ...item })),
    recoveryRunbook: recoveryRunbook.map(item => ({ ...item })),
  })

  const api = Object.assign(state, {
    appendRuntimeLog(input: { level: RuntimeLog['level']; event: string; component: string; requestId: string; summary: string; metadata: Record<string, unknown> }) {
      const log: RuntimeLog = { id: `runtime-${state.runtimeLogs.length + 1}`, occurredAt: '本地演示时间', level: input.level, event: input.event, component: input.component, requestId: input.requestId, summary: sanitizeText(input.summary), metadata: sanitizeMetadata(input.metadata) }
      state.runtimeLogs.unshift(log)
      return state.runtimeLogs[0]!
    },
    canRetryNotification(id: string) {
      const item = state.notificationLogs.find(log => log.id === id)
      if (!item) throw new Error('通知记录不存在')
      return item.acceptance === 'rejected' && item.delivery === 'failed' && item.retryable
    },
    createPrivacyRequest(input: { subjectType: PrivacyRequest['subjectType']; subjectId: string; action: PrivacyRequest['action']; reason: string }) {
      if (!input.subjectId.trim()) throw new Error('请填写隐私请求主体')
      if (input.reason.trim().length < 6) throw new Error('请填写完整申请原因')
      const request: PrivacyRequest = { id: `privacy-${state.privacyRequests.length + 1}`, subjectType: input.subjectType, subjectId: input.subjectId.trim(), action: input.action, reason: input.reason.trim(), decision: 'pending', executionStatus: 'not_started', version: 1, createdAt: '本地演示时间' }
      state.privacyRequests.unshift(request)
      return state.privacyRequests[0]!
    },
    approvePrivacyRequest(id: string, expectedVersion: number) {
      const request = findPrivacyRequest(id)
      if (request.version !== expectedVersion) throw new Error('隐私请求版本已变化')
      if (request.decision !== 'pending') throw new Error('该隐私请求已经完成审批')
      request.decision = 'approved'
      request.executionStatus = 'waiting_for_api'
      request.reviewer = '本地演示审批人'
      request.version += 1
      return request
    },
    rejectPrivacyRequest(id: string, expectedVersion: number, reason: string) {
      const request = findPrivacyRequest(id)
      if (request.version !== expectedVersion) throw new Error('隐私请求版本已变化')
      if (request.decision !== 'pending') throw new Error('该隐私请求已经完成审批')
      if (!reason.trim()) throw new Error('请填写驳回原因')
      request.decision = 'rejected'
      request.reviewer = '本地演示审批人'
      request.version += 1
      return request
    },
    reset() {
      state.runtimeLogs = runtimeSeeds.map(item => ({ ...item, metadata: { ...item.metadata } }))
      state.notificationLogs = notificationSeeds.map(item => ({ ...item }))
      state.privacyRequests = privacySeeds.map(item => ({ ...item }))
      state.recoveryRunbook = recoveryRunbook.map(item => ({ ...item }))
    },
  })

  function findPrivacyRequest(id: string) { const request = state.privacyRequests.find(item => item.id === id); if (!request) throw new Error('隐私请求不存在'); return request }
  return api
}

function sanitizeText(value: string) {
  return value.replace(/Bearer\s+[^\s,;]+/gi, 'Bearer [REDACTED]').replace(/\b(password|token|secret|api[_-]?key|authorization)=([^\s,;]+)/gi, '$1=[REDACTED]')
}
function sanitizeMetadata(metadata: Record<string, unknown>) {
  return Object.fromEntries(Object.entries(metadata).map(([key, value]) => {
    if (/password|token|secret|api[_-]?key|authorization/i.test(key)) return [key, '[REDACTED]']
    if (/body|content|text/i.test(key)) return [key, '[OMITTED]']
    if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return [key, typeof value === 'string' ? sanitizeText(value) : value]
    return [key, '[OMITTED]']
  })) as Record<string, string | number | boolean>
}

export const runtimeAdminDemo = createRuntimeAdminDemo()
