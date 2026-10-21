import { beforeEach, describe, expect, it } from 'vitest'
import { createSupportAuthStore } from '../src/features/auth/supportAuthStore'
import { ApiError } from '@wa/api-client'

const session = { support_session_id: 'support-1', grant_id: 'grant-1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later' }
const client = {
  getSupportMe: async () => ({ data: session, trace_id: 's-me' }),
  getSupportCsrf: async () => ({ data: { token: 's-csrf' }, trace_id: 'csrf' }),
  listSupportMembers: async () => ({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' }),
  listSupportOrganizations: async () => ({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'orgs' }),
  logoutSupportSession: async () => undefined,
}

beforeEach(() => sessionStorage.clear())

describe('S support auth store', () => {
  it('restores session metadata after a reload but still revalidates its Cookie', async () => {
    sessionStorage.clear()
    createSupportAuthStore(client).setSession(session)
    let checked = false
    const restored = createSupportAuthStore({ ...client, getSupportCsrf: async () => { checked = true; return client.getSupportCsrf() } })
    expect(restored.status).toBe('unknown')
    await restored.load()
    expect(checked).toBe(true)
    expect(restored.session?.support_session_id).toBe('support-1')
    await restored.logout()
    expect(createSupportAuthStore(client).session).toBeUndefined()
  })

  it('removes stale session metadata and rows when the S Cookie is rejected', async () => {
    const store = createSupportAuthStore({ ...client, getSupportCsrf: async () => { throw new ApiError('AUTH_REQUIRED', '会话失效', 401) } })
    store.setSession(session)
    store.members = [{ id: 'old', display_name: '旧数据', organization_id: null, status: 'active', role_ids: [] }]
    await expect(store.load()).rejects.toThrow('会话失效')
    expect(store.session).toBeUndefined()
    expect(store.members).toEqual([])
    expect(store.status).toBe('unauthenticated')
  })

  it('does not query organizations when only members.read was granted', async () => {
    let orgCalls = 0
    const store = createSupportAuthStore({ ...client, listSupportOrganizations: async () => { orgCalls++; throw new ApiError('FORBIDDEN', '无组织权限', 403) } })
    store.setSession(session)
    await store.load()
    expect(orgCalls).toBe(0)
    expect(store.status).toBe('authenticated')
  })

  it('recovers the logout ID from the server with no browser metadata', async () => {
    sessionStorage.clear()
    const store = createSupportAuthStore(client)
    await store.load()
    expect(store.session?.support_session_id).toBe('support-1')
    await store.logout()
    expect(store.status).toBe('unauthenticated')
  })

  it('keeps a valid S identity when one read action is forbidden and metadata is absent', async () => {
    const store = createSupportAuthStore({ ...client, listSupportOrganizations: async () => { throw new ApiError('FORBIDDEN', '未批准', 403) } })
    await store.load()
    expect(store.status).toBe('authenticated')
    expect(store.organizations).toEqual([])
  })

  it('does not restore authenticated state from malformed browser metadata', async () => {
    sessionStorage.setItem('wa.support-session.metadata.v1', '{broken')
    const store = createSupportAuthStore(client)
    expect(store.status).toBe('unknown')
    await store.load()
    expect(store.session?.support_session_id).toBe('support-1')
    expect(store.status).toBe('authenticated')
  })

  it('uses current server actions and IDs instead of stale local metadata', async () => {
    sessionStorage.setItem('wa.support-session.metadata.v1', JSON.stringify({ ...session, support_session_id: 'wrong', allowed_actions: [] }))
    let revoked = ''
    const store = createSupportAuthStore({ ...client, logoutSupportSession: async id => { revoked = id } })
    store.setSession({ ...session, support_session_id: 'stale', allowed_actions: [] })
    await store.load()
    expect(store.session).toEqual(session)
    await store.logout()
    expect(revoked).toBe('support-1')
    expect(sessionStorage.getItem('wa.support-session.metadata.v1')).toBeNull()
  })

  it('does not let a late read restore data after logout', async () => {
    let finish!: (value: Awaited<ReturnType<typeof client.listSupportMembers>>) => void
    const late = new Promise<Awaited<ReturnType<typeof client.listSupportMembers>>>(resolve => { finish = resolve })
    const store = createSupportAuthStore({ ...client, listSupportMembers: () => late })
    store.setSession(session)
    const loading = store.load()
    await Promise.resolve()
    await store.logout()
    finish(await client.listSupportMembers())
    await loading
    expect(store.status).toBe('unauthenticated')
    expect(store.members).toEqual([])
    expect(store.session).toBeUndefined()
  })

  it('does not clear the local session when a real logout fails', async () => {
    const store = createSupportAuthStore({ ...client, logoutSupportSession: async () => { throw new ApiError('INTERNAL', '退出服务失败', 500) } })
    store.setSession(session)
    await expect(store.logout()).rejects.toThrow('退出服务失败')
    expect(store.session?.support_session_id).toBe('support-1')
    expect(store.status).toBe('authenticated')
  })

  it('loads read-only scoped data after support CSRF', async () => {
    const store = createSupportAuthStore(client)
    store.setSession(session)
    await store.load()
    expect(store.status).toBe('authenticated')
    expect(store.members).toEqual([])
  })

  it('logs out the dedicated support session', async () => {
    const calls: string[] = []
    const store = createSupportAuthStore({ ...client, logoutSupportSession: async (id: string) => { calls.push(id) } })
    store.setSession(session)
    await store.logout()
    expect(calls).toEqual(['support-1'])
    expect(store.status).toBe('unauthenticated')
  })
})
