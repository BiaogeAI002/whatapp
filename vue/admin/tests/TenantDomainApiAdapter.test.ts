import { describe, expect, it } from 'vitest'
import { ApiError } from '@wa/api-client'
import { createTenantDomainApiAdapter, type TenantDomainApiClient } from '../src/features/workspace/tenantDomainApiAdapter'

const tenant = { id: 'tenant-1', code: 'acme', name: 'Acme', status: 'active' as const, timezone: 'UTC', expires_at: null, version: 3 }
const domain = { id: 'domain-1', host: 'example.test', enabled: false, verified_at: null, version: 1 }

function fakeClient(overrides: Partial<TenantDomainApiClient> = {}): TenantDomainApiClient {
  return {
    listTenants: async () => ({ data: [tenant], page: { limit: 20, next_cursor: null }, trace_id: 'tenants' }),
    createTenant: async () => ({ data: tenant, trace_id: 'tenant-create' }),
    updateTenant: async () => ({ data: tenant, trace_id: 'tenant-update' }),
    listTenantDomains: async () => ({ data: [domain], page: { limit: 20, next_cursor: null }, trace_id: 'domains' }),
    createDomain: async () => ({ data: { ...domain, dns_verification_target: 'txt-value' }, trace_id: 'domain-create' }),
    verifyDomain: async () => ({
      data: {
        id: 'job-1',
        kind: 'domain.verify',
        status: 'pending',
        processed: 0,
        succeeded: 0,
        failed: 0,
        created_at: 'now',
        status_url: '/api/v1/jobs/job-1',
        version: 1,
        resource: { type: 'domain', id: 'domain-1', url: '/api/v1/tenants/tenant-1/domains' },
      },
      trace_id: 'verify',
    }),
    ...overrides,
  }
}

describe('tenant and domain API adapter', () => {
  it('replaces tenant and domain rows with JSON DTOs', async () => {
    const adapter = createTenantDomainApiAdapter(fakeClient())

    await adapter.loadTenants()
    await adapter.loadDomains('tenant-1')

    expect(adapter.tenants).toEqual([tenant])
    expect(adapter.domains).toEqual([domain])
    expect(adapter.state).toBe('ready')
  })

  it('preserves permission and conflict states without demo fallback', async () => {
    const adapter = createTenantDomainApiAdapter(fakeClient({
      listTenants: async () => { throw new ApiError('FORBIDDEN', '无权限', 403) },
    }))

    await adapter.loadTenants()

    expect(adapter.state).toBe('forbidden')
    expect(adapter.tenants).toEqual([])
    expect(adapter.error?.code).toBe('FORBIDDEN')
  })

  it('keeps 202 verification as a pending job result', async () => {
    const adapter = createTenantDomainApiAdapter(fakeClient())

    const result = await adapter.verifyDomain('tenant-1', 'domain-1', 'verify-123456')

    expect(result?.data.id).toBe('job-1')
    expect(adapter.state).toBe('pending')
  })
})
