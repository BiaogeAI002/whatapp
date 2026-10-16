import { describe, expect, it } from 'vitest'
import { ApiError, type ChallengeView, type Envelope, type MfaVerifyRequest, type PlatformLoginRequest, type PlatformSessionView } from '@wa/api-client'
import { createPlatformAuthStore, type PlatformAuthApi } from '../src/features/auth/platformAuthStore'

const session: PlatformSessionView = {
  platform_member_id: 'platform-1',
  display_name: '平台管理员',
  permissions: ['platform.tenant.read'],
  authz_version: 2,
  expires_at: 'later',
}
const challenge: ChallengeView = { challenge_kind: 'mfa', challenge_id: 'p-challenge', enrollment_challenge_id: null, expires_at: 'later' }

function fakeApi(overrides: Partial<PlatformAuthApi> = {}): PlatformAuthApi {
  return {
    getMe: async () => ({ data: session, trace_id: 'me' }),
    login: async () => ({ data: challenge, trace_id: 'login' }),
    verifyMfa: async () => ({ data: session, trace_id: 'mfa' }),
    logout: async () => undefined,
    ...overrides,
  }
}

describe('platform P auth store', () => {
  it('initializes from platform me JSON envelope', async () => {
    const store = createPlatformAuthStore(fakeApi())
    await store.initialize()
    expect(store.status).toBe('authenticated')
    expect(store.session?.platform_member_id).toBe('platform-1')
  })

  it('keeps platform MFA challenge unauthenticated until verification', async () => {
    const store = createPlatformAuthStore(fakeApi({
      login: async (_body: PlatformLoginRequest) => ({ data: challenge, trace_id: 'challenge' }),
    }))
    const result = await store.login({ email: 'platform@example.test', password: 'secret' })
    expect(result.data).toEqual(challenge)
    expect(store.status).toBe('unauthenticated')
    await store.verifyMfa({ challenge_id: 'p-challenge', code: '123456' })
    expect(store.status).toBe('authenticated')
  })

  it('clears platform state on 401 and logout', async () => {
    const store = createPlatformAuthStore(fakeApi({
      getMe: async () => { throw new ApiError('AUTH_REQUIRED', '请先登录', 401) },
    }))
    await store.initialize()
    expect(store.status).toBe('unauthenticated')
    await store.logout()
    expect(store.session).toBeUndefined()
  })
})
