import { reactive } from 'vue'
import { ApiError, api, type ApproveSupportAccessRequest, type CreateResourceGrantRequest, type CreateSupportAccessRequest, type ResourceGrantView, type SupportAccessRequestView, type SupportSessionView } from '@wa/api-client'

export function createAuthorizationApiAdapter(client: Pick<typeof api, 'createResourceGrant' | 'revokeResourceGrant'>) {
  const state = reactive({ grants: [] as ResourceGrantView[], state: 'idle' as 'idle' | 'ready' | 'forbidden' | 'conflict' | 'error', error: undefined as ApiError | undefined })
  return Object.assign(state, {
    async createGrant(body: CreateResourceGrantRequest, key: string) {
      try { const result = await client.createResourceGrant(body, key); state.grants.push(result.data); state.state = 'ready'; state.error = undefined; return result.data }
      catch (error) { state.error = error instanceof ApiError ? error : undefined; state.state = error instanceof ApiError && error.status === 403 ? 'forbidden' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'error'; return undefined }
    },
    async revokeGrant(id: string) {
      try { await client.revokeResourceGrant(id); state.grants = state.grants.filter(item => item.id !== id); state.state = 'ready' }
      catch (error) { state.error = error instanceof ApiError ? error : undefined; state.state = error instanceof ApiError && error.status === 403 ? 'forbidden' : 'error' }
    },
  })
}

export function createSupportAccessApiAdapter(client: Pick<typeof api, 'listSupportAccessRequests' | 'createSupportAccessRequest' | 'approveSupportAccessRequest' | 'revokeSupportAccessGrant' | 'createSupportSession'>) {
  const state = reactive({ requests: [] as SupportAccessRequestView[], state: 'idle' as 'idle' | 'ready' | 'pending' | 'support-active' | 'forbidden' | 'conflict' | 'error', error: undefined as ApiError | undefined, draftDirty: false, session: undefined as SupportSessionView | undefined, latestGrantId: undefined as string | undefined })
  function fail(error: unknown) { state.error = error instanceof ApiError ? error : undefined; state.state = error instanceof ApiError && error.status === 403 ? 'forbidden' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'error' }
  return Object.assign(state, {
    async loadRequests() { try { const result = await client.listSupportAccessRequests(); state.requests = result.data; state.error = undefined; state.state = result.data.length ? 'ready' : 'pending'; return result } catch (error) { state.requests = []; fail(error); return undefined } },
    async createRequest(tenantId: string, body: CreateSupportAccessRequest, key: string) { try { const result = await client.createSupportAccessRequest(tenantId, body, key); state.requests = [result.data, ...state.requests]; state.state = 'pending'; return result.data } catch (error) { fail(error); return undefined } },
    async approve(id: string, body: ApproveSupportAccessRequest, version: number, key: string) { try { const result = await client.approveSupportAccessRequest(id, body, version, key); state.latestGrantId = result.data.id; state.state = 'ready'; state.draftDirty = false; return result.data } catch (error) { fail(error); return undefined } },
    async revokeGrant(id: string) { try { await client.revokeSupportAccessGrant(id); state.state = 'ready' } catch (error) { fail(error) } },
    async createSession(tenantId: string, grantId: string) { try { const result = await client.createSupportSession(tenantId, { grant_id: grantId }); state.session = result.data; state.state = 'support-active'; return result.data } catch (error) { fail(error); return undefined } },
  })
}

export const authorizationApiAdapter = createAuthorizationApiAdapter(api)
export const supportAccessApiAdapter = createSupportAccessApiAdapter(api)
