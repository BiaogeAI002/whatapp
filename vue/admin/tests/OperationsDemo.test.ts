import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { createOperationsDemo, safeHttpLink } from '../src/features/workspace/operationsDemo'

describe('controlled egress demo', () => {
  it('creates profiles only from approved endpoints without retaining secret input', () => {
    const store = createOperationsDemo()
    const profile = store.createEgressProfile({ name: '消息出口', approvedEndpointId: 'endpoint-ap-sg', note: '仅企业连接使用', secretInput: 'demo-secret-value' })

    expect(profile.endpointLabel).toBe('新加坡受控出口')
    expect(profile.secretConfigured).toBe(true)
    expect(JSON.stringify(store.egressProfiles)).not.toContain('demo-secret-value')
    expect(() => store.createEgressProfile({ name: '任意地址', approvedEndpointId: 'http://127.0.0.1', note: '', secretInput: '' })).toThrow('批准端点')
  })

  it('runs checks only against approved targets and protects terminal jobs', () => {
    const store = createOperationsDemo()
    const job = store.createEgressCheck('egress-direct', 'target-provider-health')

    expect(job.status).toBe('queued')
    store.advanceEgressCheck(job.id)
    expect(job.status).toBe('running')
    store.advanceEgressCheck(job.id)
    expect(job.status).toBe('completed')
    expect(job.result).toBe('healthy')
    expect(() => store.advanceEgressCheck(job.id)).toThrow('终态')
    expect(() => store.createEgressCheck('egress-direct', 'https://metadata.internal')).toThrow('批准目标')
  })

  it('keeps usage statistics separate from provider revenue', () => {
    const store = createOperationsDemo()

    expect(store.egressSummary()).toEqual({ total: 36, succeeded: 33, failed: 3, successRate: 92 })
  })
})

describe('configuration revision demo', () => {
  it('renders only http or https links in branding previews', () => {
    expect(safeHttpLink('javascript:alert(1)')).toBe('')
    expect(safeHttpLink('https://example.test/footer')).toBe('https://example.test/footer')
  })

  it('creates a candidate without changing active settings', () => {
    const store = createOperationsDemo()
    const before = store.namespace('branding')
    const candidate = store.createCandidate('branding', { system_name: '候选品牌', footer_link: 'https://example.test' }, before.version)

    expect(candidate.validation).toBe('pending')
    expect(store.namespace('branding').entries.system_name).toBe('WA 工作空间')
    expect(store.namespace('branding').activeRevision).toBe(1)
  })

  it('rejects unsafe links, unknown namespaces and unknown keys', () => {
    const store = createOperationsDemo()

    expect(() => store.createCandidate('branding', { footer_link: 'javascript:alert(1)' }, 1)).toThrow('http')
    expect(() => store.createCandidate('unknown', { key: 'value' }, 1)).toThrow('命名空间')
    expect(() => store.createCandidate('branding', { arbitrary_json: 'value' }, 1)).toThrow('字段')
  })

  it('requires passed validation and the current namespace version before activation', () => {
    const store = createOperationsDemo()
    const candidate = store.createCandidate('branding', { system_name: '已验证品牌' }, 1)

    expect(() => store.activateRevision(candidate.id, 1)).toThrow('验证')
    store.validateRevision(candidate.id, 'passed')
    expect(() => store.activateRevision(candidate.id, 0)).toThrow('版本')
    store.activateRevision(candidate.id, 1)

    expect(store.namespace('branding').entries.system_name).toBe('已验证品牌')
    expect(store.namespace('branding').activeRevision).toBe(candidate.revision)
    expect(store.namespace('branding').version).toBe(2)
  })

  it('stores only secret configuration state and never echoes secret input', () => {
    const store = createOperationsDemo()
    const head = store.namespace('email')
    const candidate = store.createCandidate('email', { provider_label: '批准邮件服务', enabled: true }, head.version, { api_key: 'private-demo-key' })

    expect(candidate.secretConfigured.api_key).toBe(true)
    expect(JSON.stringify(candidate)).not.toContain('private-demo-key')
    expect(JSON.stringify(store)).not.toContain('private-demo-key')
  })

  it('creates rollback and defaults as new pending candidates', () => {
    const store = createOperationsDemo()
    const candidate = store.createCandidate('branding', { system_name: '品牌二' }, 1)
    store.validateRevision(candidate.id, 'passed')
    store.activateRevision(candidate.id, 1)

    const rollback = store.rollbackRevision('branding', 1, 2)
    const defaults = store.restoreBrandingDefaults(2)

    expect(rollback.revision).toBeGreaterThan(candidate.revision)
    expect(rollback.validation).toBe('pending')
    expect(defaults.validation).toBe('pending')
    expect(store.namespace('branding').entries.system_name).toBe('品牌二')
  })

  it('resets candidates and profiles reactively', async () => {
    const store = createOperationsDemo()
    const candidateCounts: number[] = []
    const stop = watch(() => store.revisions.length, value => candidateCounts.push(value))

    store.createCandidate('branding', { system_name: '临时候选' }, 1)
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(candidateCounts).toEqual([1, 0])
    expect(store.egressProfiles).toHaveLength(1)
  })
})
