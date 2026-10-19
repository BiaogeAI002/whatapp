import { describe, expect, it } from 'vitest'
import { ApiError } from '@wa/api-client'
import { createAuthorizationApiAdapter, createSupportAccessApiAdapter } from '../src/features/workspace/authorizationSupportAdapters'

const grant = { id: 'grant-1', subject_type: 'member' as const, subject_id: 'member-1', resource_type: 'organization', resource_id: 'org-1', actions: ['read'], expires_at: null, version: 1 }
const request = { id: 'request-1', reason: '排障', requested_actions: ['members.read'], requested_resource_scope: { organization_ids: ['org-1'] }, decision: 'pending' as const, expires_at: 'later', version: 2, decided_by: null }

function grantClient() {
  return {
    createResourceGrant: async () => ({ data: grant, trace_id: 'grant' }),
    revokeResourceGrant: async () => undefined,
  }
}

function supportClient() {
  return {
    listSupportAccessRequests: async () => ({ data: [request], page: { limit: 20, next_cursor: null }, trace_id: 'requests' }),
    createSupportAccessRequest: async () => ({ data: request, trace_id: 'create' }),
    approveSupportAccessRequest: async () => ({ data: { id: 'grant-1', allowed_actions: ['members.read'], resource_scope: request.requested_resource_scope, expires_at: 'later', revoked_at: null }, trace_id: 'approve' }),
    revokeSupportAccessGrant: async () => undefined,
    createSupportSession: async () => ({ data: { support_session_id: 'support-1', grant_id: 'grant-1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: request.requested_resource_scope, expires_at: 'later' }, trace_id: 'session' }),
  }
}

describe('API03 authorization and support adapters', () => {
  it('creates and revokes a resource grant', async () => {
    const adapter = createAuthorizationApiAdapter(grantClient())
    expect(await adapter.createGrant({ subject_type: 'member', subject_id: 'member-1', resource_type: 'organization', resource_id: 'org-1', actions: ['read'], expires_at: null }, 'grant-create-123456')).toEqual(grant)
    await adapter.revokeGrant('grant-1')
    expect(adapter.grants).toEqual([])
  })

  it('preserves a stale approval as conflict', async () => {
    const adapter = createSupportAccessApiAdapter({ ...supportClient(), approveSupportAccessRequest: async () => { throw new ApiError('VERSION_CONFLICT', '版本已变化', 409) } })
    await adapter.loadRequests()
    adapter.draftDirty = true
    expect(await adapter.approve('request-1', { allowed_actions: ['members.read'], resource_scope: request.requested_resource_scope, expires_at: 'later' }, 2, 'approve-123456')).toBeUndefined()
    expect(adapter.state).toBe('conflict')
    expect(adapter.draftDirty).toBe(true)
  })

  it('keeps 201 support session separate and exposes only scoped reads', async () => {
    const adapter = createSupportAccessApiAdapter(supportClient())
    const session = await adapter.createSession('tenant-1', 'grant-1')
    expect(session?.support_session_id).toBe('support-1')
    expect(adapter.state).toBe('support-active')
  })
})

