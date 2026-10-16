import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { createRuntimeAdminDemo } from '../src/features/workspace/runtimeAdminDemo'

describe('read-only operations logs', () => {
  it('filters append-only audit events without exposing mutation commands', () => {
    const store = createRuntimeAdminDemo()
    const results = store.filterAuditLogs({ query: 'role.update', result: 'success' })

    expect(results).toHaveLength(1)
    expect(results[0]?.requestId).toBe('req-audit-002')
    expect('deleteAuditLog' in store).toBe(false)
    expect('clearAuditLogs' in store).toBe(false)
  })

  it('redacts secrets and message bodies from runtime metadata', () => {
    const store = createRuntimeAdminDemo()
    const log = store.appendRuntimeLog({ level: 'error', event: 'provider.failed', component: 'messaging', requestId: 'req-runtime-new', summary: 'authorization=Bearer private-token password=hunter2', metadata: { api_key: 'private-key', message_body: 'customer content', retry_after: 30 } })
    const serialized = JSON.stringify(log)

    expect(serialized).not.toContain('private-token')
    expect(serialized).not.toContain('hunter2')
    expect(serialized).not.toContain('private-key')
    expect(serialized).not.toContain('customer content')
    expect(log.metadata.retry_after).toBe(30)
  })

  it('keeps notification acceptance separate from delivery and blocks unknown retry', () => {
    const store = createRuntimeAdminDemo()
    const unknown = store.notificationLogs.find(item => item.delivery === 'unknown')!

    expect(unknown.acceptance).toBe('accepted')
    expect(unknown.destinationMasked).toContain('***')
    expect(store.canRetryNotification(unknown.id)).toBe(false)
    expect(JSON.stringify(store.notificationLogs)).not.toContain('验证码')
    expect(JSON.stringify(store.notificationLogs)).not.toContain('body')
  })
})

describe('job state demo', () => {
  it('supports versioned cancel and safe retry without reviving terminal success', () => {
    const store = createRuntimeAdminDemo()
    const pending = store.jobs.find(job => job.status === 'pending')!
    const failed = store.jobs.find(job => job.status === 'failed' && job.retrySafe)!
    const succeeded = store.jobs.find(job => job.status === 'succeeded')!

    expect(() => store.cancelJob(pending.id, 0)).toThrow('版本')
    store.cancelJob(pending.id, pending.version)
    expect(pending.status).toBe('cancelled')
    store.retryJob(failed.id, failed.version)
    expect(failed.status).toBe('retrying')
    expect(() => store.retryJob(succeeded.id, succeeded.version)).toThrow('重试')
  })

  it('blocks generic retries for jobs with unknown external outcomes', () => {
    const store = createRuntimeAdminDemo()
    const unknown = store.jobs.find(job => job.externalOutcome === 'unknown')!

    expect(() => store.retryJob(unknown.id, unknown.version)).toThrow('unknown')
  })

  it('advances only legal non-terminal job states', () => {
    const store = createRuntimeAdminDemo()
    const job = store.jobs.find(item => item.status === 'pending')!

    store.advanceJob(job.id, job.version)
    expect(job.status).toBe('running')
    store.advanceJob(job.id, job.version, 'succeeded')
    expect(job.status).toBe('succeeded')
    expect(() => store.advanceJob(job.id, job.version)).toThrow('终态')
  })
})

describe('privacy and recovery demo', () => {
  it('requires approval before execution and never creates a real job', () => {
    const store = createRuntimeAdminDemo()
    expect(() => store.createPrivacyRequest({ subjectType: 'contact', subjectId: '', action: 'erase', reason: '请求删除' })).toThrow('主体')
    const request = store.createPrivacyRequest({ subjectType: 'contact', subjectId: 'contact-demo-88', action: 'erase', reason: '客户提出删除请求' })
    const jobCount = store.jobs.length

    store.approvePrivacyRequest(request.id, request.version)

    expect(request.decision).toBe('approved')
    expect(request.executionStatus).toBe('waiting_for_api')
    expect(store.jobs).toHaveLength(jobCount)
  })

  it('exposes a read-only recovery checklist without shell or credential recovery', () => {
    const store = createRuntimeAdminDemo()
    const serialized = JSON.stringify(store.recoveryRunbook).toLowerCase()

    expect(store.recoveryRunbook.every(step => step.readOnly)).toBe(true)
    expect(serialized).not.toContain('shell')
    expect(serialized).not.toContain('password')
    expect(serialized).not.toContain('credential')
  })

  it('resets requests and runtime additions reactively', async () => {
    const store = createRuntimeAdminDemo()
    const counts: number[] = []
    const stop = watch(() => store.privacyRequests.length, value => counts.push(value))

    store.createPrivacyRequest({ subjectType: 'contact', subjectId: 'contact-temp', action: 'export', reason: '主体数据导出' })
    store.appendRuntimeLog({ level: 'info', event: 'demo.event', component: 'demo', requestId: 'req-temp', summary: 'safe summary', metadata: {} })
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(counts).toEqual([2, 1])
    expect(store.runtimeLogs.some(log => log.requestId === 'req-temp')).toBe(false)
  })
})
