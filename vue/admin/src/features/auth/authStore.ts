import { reactive } from 'vue'
import { ApiError, api, type AcceptInvitationRequest, type ChallengeView, type Envelope, type LoginRequest, type MfaVerifyRequest, type SessionView } from '@wa/api-client'

export type AuthStatus = 'unknown' | 'checking' | 'authenticated' | 'unauthenticated'

export interface AuthApi {
  getMe(): Promise<Envelope<SessionView>>
  loginTenant(body: LoginRequest): Promise<Envelope<SessionView | ChallengeView>>
  verifyTenantMfa(body: MfaVerifyRequest): Promise<Envelope<SessionView>>
  acceptInvitation?(body: AcceptInvitationRequest): Promise<unknown>
  logout(): Promise<void>
}

export interface AuthStore {
  status: AuthStatus
  session: SessionView | undefined
  initialize(): Promise<void>
  login(body: LoginRequest): Promise<Envelope<SessionView | ChallengeView>>
  verifyMfa(body: MfaVerifyRequest): Promise<Envelope<SessionView>>
  refresh(): Promise<Envelope<SessionView>>
  logout(): Promise<void>
}

function isSession(data: SessionView | ChallengeView): data is SessionView {
  return 'tenant_code' in data
}

export function createAuthStore(client: AuthApi = api): AuthStore {
  const state = reactive<{ status: AuthStatus; session: SessionView | undefined }>({
    status: 'unknown',
    session: undefined,
  })

  const store: AuthStore = {
    get status() { return state.status },
    get session() { return state.session },
    async initialize() {
      if (state.status === 'checking') return
      state.status = 'checking'
      try {
        const result = await client.getMe()
        state.session = result.data
        state.status = 'authenticated'
      } catch (error) {
        state.session = undefined
        if (error instanceof ApiError && error.status === 401) {
          state.status = 'unauthenticated'
          return
        }
        state.status = 'unknown'
        throw error
      }
    },
    async login(body) {
      try {
        const result = await client.loginTenant(body)
        if (isSession(result.data)) {
          state.session = result.data
          state.status = 'authenticated'
        } else {
          state.session = undefined
          state.status = 'unauthenticated'
        }
        return result
      } catch (error) {
        state.session = undefined
        state.status = 'unauthenticated'
        throw error
      }
    },
    async verifyMfa(body) {
      const result = await client.verifyTenantMfa(body)
      state.session = result.data
      state.status = 'authenticated'
      return result
    },
    async refresh() {
      const result = await client.getMe()
      state.session = result.data
      state.status = 'authenticated'
      return result
    },
    async logout() {
      try {
        await client.logout()
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) throw error
      } finally {
        state.session = undefined
        state.status = 'unauthenticated'
      }
    },
  }
  return store
}

export const authStore = createAuthStore()

