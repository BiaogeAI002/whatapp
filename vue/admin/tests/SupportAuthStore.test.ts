import { describe, expect, it } from 'vitest'
import { createSupportAuthStore } from '../src/features/auth/supportAuthStore'

const session = { support_session_id: 'support-1', grant_id: 'grant-1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later' }
const client = {
  getSupportCsrf: async () => ({ data: { token: 's-csrf' }, trace_id: 'csrf' }),
  listSupportMembers: async () => ({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' }),
  listSupportOrganizations: async () => ({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'orgs' }),
  logoutSupportSession: async () => undefined,
}

describe('S support auth store', () => {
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

