import { describe, expect, it } from 'vitest'
import { ApiError, type ChallengeView, type LoginRequest, type SessionView } from '@wa/api-client'
import { createAuthStore, type AuthApi } from '../src/features/auth/authStore'

const session: SessionView = {
  member: { id: 'member-1', display_name: '管理员', organization_id: null, status: 'active', role_ids: [], version: 1 },
  tenant_code: 'acme',
  permissions: [],
  menus: [],
  expires_at: 'later',
  access_mode: 'normal',
  authz_version: 1,
}

const challenge: ChallengeView = {
  challenge_kind: 'mfa',
  challenge_id: 'challenge-1',
  enrollment_challenge_id: null,
  expires_at: 'later',
}

function fakeApi(overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    getMe: async () => ({ data: session, trace_id: 'me-1' }),
    loginTenant: async (_body: LoginRequest) => ({ data: session, trace_id: 'login-1' }),
    verifyTenantMfa: async () => ({ data: session, trace_id: 'mfa-1' }),
    logout: async () => undefined,
    ...overrides,
  }
}

describe('admin auth store', () => {
  it('initializes from the current-session JSON envelope', async () => {
    const store = createAuthStore(fakeApi())

    await store.initialize()

    expect(store.status).toBe('authenticated')
    expect(store.session?.tenant_code).toBe('acme')
  })

  it('turns a 401 from auth/me into unauthenticated without fake session data', async () => {
    const store = createAuthStore(fakeApi({
      getMe: async () => { throw new ApiError('AUTH_REQUIRED', '请先登录', 401) },
    }))

    await store.initialize()

    expect(store.status).toBe('unauthenticated')
    expect(store.session).toBeUndefined()
  })

  it('keeps MFA login unauthenticated until the challenge is verified', async () => {
    let loginBody: LoginRequest | undefined
    const store = createAuthStore(fakeApi({
      loginTenant: async body => {
        loginBody = body
        return { data: challenge, trace_id: 'challenge-1' }
      },
    }))

    const result = await store.login({ tenant_code: 'acme', username: 'owner', password: 'secret', remember: false })

    expect(result.data).toEqual(challenge)
    expect(loginBody?.tenant_code).toBe('acme')
    expect(store.status).toBe('unauthenticated')
    expect(store.session).toBeUndefined()
    await store.verifyMfa({ challenge_id: 'challenge-1', code: '123456' })
    expect(store.status).toBe('authenticated')
  })

  it('clears the session after logout', async () => {
    const store = createAuthStore(fakeApi())
    await store.initialize()

    await store.logout()

    expect(store.status).toBe('unauthenticated')
    expect(store.session).toBeUndefined()
  })

  it('does not create an authenticated session when login fails', async () => {
    const store = createAuthStore(fakeApi({
      loginTenant: async () => { throw new ApiError('AUTH_REQUIRED', '登录失败', 401) },
    }))

    await expect(store.login({ tenant_code: 'acme', username: 'owner', password: 'bad', remember: false })).rejects.toBeInstanceOf(ApiError)
    expect(store.status).toBe('unauthenticated')
    expect(store.session).toBeUndefined()
  })
})
