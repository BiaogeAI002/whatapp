import { describe, expect, it } from 'vitest'
import { ApiError, type InvitationIssueEnvelope } from '@wa/api-client'
import { createOrganizationApiAdapter, type OrganizationApiAdapterClient } from '../src/features/workspace/organizationApiAdapter'

const organization = { id: 'org-1', name: '销售部', parent_id: null, kind: 'department' as const, enabled: true, version: 4 }
const member = { id: 'member-1', display_name: '成员甲', organization_id: 'org-1', status: 'active' as const, role_ids: [], version: 2 }

function fakeClient(overrides: Partial<OrganizationApiAdapterClient> = {}): OrganizationApiAdapterClient {
  return {
    listOrganizations: async () => ({ data: [organization], page: { limit: 20, next_cursor: 'next-1' }, trace_id: 'org-list' }),
    listMembers: async () => ({ data: [member], page: { limit: 20, next_cursor: null }, trace_id: 'member-list' }),
    listOnlineMembers: async () => ({ data: [{ id: 'member-1', display_name: '成员甲', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 }], trace_id: 'online' }),
    createOrganization: async () => ({ data: organization, trace_id: 'org-create' }),
    updateOrganization: async () => ({ data: organization, trace_id: 'org-update' }),
    disableOrganization: async () => ({ data: { ...organization, enabled: false }, trace_id: 'org-disable' }),
    updateMember: async () => ({ data: member, trace_id: 'member-update' }),
    issueInvitation: async () => ({ data: { id: 'job-1' }, invitation_token: 'once-token', trace_id: 'invite' } as InvitationIssueEnvelope),
    ...overrides,
  }
}

describe('organization and member API adapter', () => {
  it('replaces local rows with API DTOs and preserves the cursor', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient())

    await adapter.loadOrganizations()
    await adapter.loadMembers()

    expect(adapter.organizations).toEqual([organization])
    expect(adapter.members).toEqual([member])
    expect(adapter.organizationCursor).toBe('next-1')
    expect(adapter.memberCursor).toBeNull()
    expect(adapter.state).toBe('ready')
  })

  it('keeps permission denial explicit instead of falling back to demo rows', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient({
      listOrganizations: async () => { throw new ApiError('FORBIDDEN', '没有组织读取权限', 403) },
    }))

    await adapter.loadOrganizations()

    expect(adapter.state).toBe('forbidden')
    expect(adapter.organizations).toEqual([])
    expect(adapter.error?.code).toBe('FORBIDDEN')
  })

  it('keeps a dirty editor when the server reports a version conflict', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient({
      updateOrganization: async () => { throw new ApiError('VERSION_CONFLICT', '资源版本已变化', 409) },
    }))
    adapter.draftDirty = true

    await adapter.updateOrganization('org-1', { name: '新名称' }, 4, 'org-update-123456')

    expect(adapter.state).toBe('conflict')
    expect(adapter.draftDirty).toBe(true)
    expect(adapter.organizations).toEqual([])
  })

  it('keeps an online-members failure out of the main page state', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient({
      listOnlineMembers: async () => { throw new ApiError('UNAVAILABLE', '在线成员读取失败', 503) },
    }))

    await adapter.loadOnlineMembers()

    expect(adapter.onlineMembers).toEqual([])
    expect(adapter.onlineMembersError?.code).toBe('UNAVAILABLE')
    expect(adapter.state).toBe('idle')
    expect(adapter.error).toBeUndefined()
  })

  it('uses a new cursor only when explicitly requested and exposes the one-time invitation token', async () => {
    const calls: Array<{ limit?: number; cursor?: string }> = []
    const adapter = createOrganizationApiAdapter(fakeClient({
      listOrganizations: async (input = {}) => {
        calls.push(input)
        return { data: [], page: { limit: input.limit ?? 20, next_cursor: null }, trace_id: 'empty' }
      },
    }))

    await adapter.loadOrganizations({ limit: 20 })
    expect(adapter.organizations).toEqual([])
    expect(adapter.state).toBe('empty')
    expect(calls).toEqual([{ limit: 20 }])
    await expect(adapter.invite({ email: 'member@example.test', login_name: 'member', organization_id: null, role_ids: [] }, 'invite-123456')).resolves.toMatchObject({ invitation_token: 'once-token' })
  })
})

describe('online-member cache reset and plain-error normalization', () => {
  it('normalizes a plain online-members failure into an independent error', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient({
      listOnlineMembers: async () => { throw new TypeError('network down') },
    }))
    await adapter.loadOnlineMembers()
    expect(adapter.onlineMembers).toEqual([])
    expect(adapter.onlineMembersError?.code).toBe('NETWORK')
    expect(adapter.onlineMembersError?.message).toBe('network down')
    expect(adapter.state).toBe('idle')
    expect(adapter.error).toBeUndefined()
  })

  it('normalizes a plain member-list failure instead of dropping it', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient({
      listMembers: async () => { throw new TypeError('parse failed') },
    }))
    await adapter.loadMembers()
    expect(adapter.members).toEqual([])
    expect(adapter.state).toBe('error')
    expect(adapter.error?.code).toBe('NETWORK')
    expect(adapter.error?.message).toBe('parse failed')
  })

  it('clears cached organizations, members and online members on reset', async () => {
    const adapter = createOrganizationApiAdapter(fakeClient())
    await adapter.loadOrganizations()
    await adapter.loadMembers()
    await adapter.loadOnlineMembers()
    adapter.reset()
    expect(adapter.organizations).toEqual([])
    expect(adapter.members).toEqual([])
    expect(adapter.onlineMembers).toEqual([])
    expect(adapter.onlineMembersError).toBeUndefined()
    expect(adapter.state).toBe('idle')
  })
})
