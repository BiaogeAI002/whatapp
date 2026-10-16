import { reactive } from 'vue'
import { ApiError, api, type CreateDomainRequest, type CreateTenantRequest, type DomainCreateView, type DomainListEnvelope, type DomainView, type Envelope, type JobView, type PatchTenantRequest, type TenantListEnvelope, type TenantView } from '@wa/api-client'

export interface TenantDomainApiClient {
  listTenants(input?: { limit?: number; cursor?: string }): Promise<TenantListEnvelope>
  createTenant(body: CreateTenantRequest, idempotencyKey: string): Promise<Envelope<TenantView>>
  updateTenant(id: string, body: PatchTenantRequest, version: number, idempotencyKey: string): Promise<Envelope<TenantView>>
  listTenantDomains(tenantId: string, input?: { limit?: number; cursor?: string }): Promise<DomainListEnvelope>
  createDomain(tenantId: string, body: CreateDomainRequest, idempotencyKey: string): Promise<Envelope<DomainCreateView>>
  verifyDomain(tenantId: string, domainId: string, idempotencyKey: string): Promise<Envelope<JobView>>
}

export type TenantDomainApiState = 'idle' | 'loading' | 'ready' | 'empty' | 'pending' | 'forbidden' | 'conflict' | 'error'

export function createTenantDomainApiAdapter(client: TenantDomainApiClient) {
  const state = reactive({
    tenants: [] as TenantView[],
    domains: [] as DomainView[],
    tenantCursor: null as string | null,
    domainCursor: null as string | null,
    state: 'idle' as TenantDomainApiState,
    error: undefined as ApiError | undefined,
    selectedTenantId: undefined as string | undefined,
    verificationJob: undefined as JobView | undefined,
  })

  function fail(error: unknown) {
    state.error = error instanceof ApiError ? error : undefined
    state.state = error instanceof ApiError && error.status === 403 ? 'forbidden' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'error'
  }
  function done(count: number) {
    state.error = undefined
    state.state = count ? 'ready' : 'empty'
  }

  return Object.assign(state, {
    async loadTenants(input: { limit?: number; cursor?: string } = {}) {
      state.state = 'loading'
      try {
        const result = await client.listTenants(input)
        state.tenants.splice(0, state.tenants.length, ...result.data)
        state.tenantCursor = result.page.next_cursor ?? null
        done(result.data.length)
        return result
      } catch (error) {
        state.tenants.splice(0)
        state.tenantCursor = null
        fail(error)
        return undefined
      }
    },
    async loadDomains(tenantId: string, input: { limit?: number; cursor?: string } = {}) {
      state.state = 'loading'
      state.selectedTenantId = tenantId
      try {
        const result = await client.listTenantDomains(tenantId, input)
        state.domains.splice(0, state.domains.length, ...result.data)
        state.domainCursor = result.page.next_cursor ?? null
        done(result.data.length)
        return result
      } catch (error) {
        state.domains.splice(0)
        state.domainCursor = null
        fail(error)
        return undefined
      }
    },
    async createTenant(body: CreateTenantRequest, idempotencyKey: string) {
      try {
        const result = await client.createTenant(body, idempotencyKey)
        state.tenants.push(result.data)
        done(state.tenants.length)
        return result.data
      } catch (error) {
        fail(error)
        return undefined
      }
    },
    async updateTenant(id: string, body: PatchTenantRequest, version: number, idempotencyKey: string) {
      try {
        const result = await client.updateTenant(id, body, version, idempotencyKey)
        const index = state.tenants.findIndex(item => item.id === id)
        if (index >= 0) state.tenants[index] = result.data
        done(state.tenants.length)
        return result.data
      } catch (error) {
        fail(error)
        return undefined
      }
    },
    async createDomain(tenantId: string, body: CreateDomainRequest, idempotencyKey: string) {
      try {
        const result = await client.createDomain(tenantId, body, idempotencyKey)
        state.state = 'pending'
        return result.data
      } catch (error) {
        fail(error)
        return undefined
      }
    },
    async verifyDomain(tenantId: string, domainId: string, idempotencyKey: string) {
      try {
        const result = await client.verifyDomain(tenantId, domainId, idempotencyKey)
        state.verificationJob = result.data
        state.state = 'pending'
        return result
      } catch (error) {
        fail(error)
        return undefined
      }
    },
  })
}

export const tenantDomainApiAdapter = createTenantDomainApiAdapter(api)

