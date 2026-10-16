import { reactive } from 'vue'
import { ApiError, api, type ChallengeView, type Envelope, type MfaVerifyRequest, type PlatformLoginRequest, type PlatformSessionView } from '@wa/api-client'

export type PlatformAuthStatus = 'unknown' | 'checking' | 'authenticated' | 'unauthenticated'

export interface PlatformAuthApi {
  getMe(): Promise<Envelope<PlatformSessionView>>
  login(body: PlatformLoginRequest): Promise<Envelope<ChallengeView>>
  verifyMfa(body: MfaVerifyRequest): Promise<Envelope<PlatformSessionView>>
  logout(): Promise<void>
}

export interface PlatformAuthStore {
  status: PlatformAuthStatus
  session: PlatformSessionView | undefined
  initialize(): Promise<void>
  login(body: PlatformLoginRequest): Promise<Envelope<ChallengeView>>
  verifyMfa(body: MfaVerifyRequest): Promise<Envelope<PlatformSessionView>>
  logout(): Promise<void>
}

export function createPlatformAuthStore(client: PlatformAuthApi = {
  getMe: () => api.getPlatformMe(),
  login: body => api.loginPlatform(body),
  verifyMfa: body => api.verifyPlatformMfa(body),
  logout: () => api.logoutPlatform(),
}): PlatformAuthStore {
  const state = reactive<{ status: PlatformAuthStatus; session: PlatformSessionView | undefined }>({
    status: 'unknown',
    session: undefined,
  })
  return {
    get status() { return state.status },
    get session() { return state.session },
    async initialize() {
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
      const result = await client.login(body)
      state.session = undefined
      state.status = 'unauthenticated'
      return result
    },
    async verifyMfa(body) {
      const result = await client.verifyMfa(body)
      state.session = result.data
      state.status = 'authenticated'
      return result
    },
    async logout() {
      try { await client.logout() }
      catch (error) { if (!(error instanceof ApiError && error.status === 401)) throw error }
      finally {
        state.session = undefined
        state.status = 'unauthenticated'
      }
    },
  }
}

export const platformAuthStore = createPlatformAuthStore()

