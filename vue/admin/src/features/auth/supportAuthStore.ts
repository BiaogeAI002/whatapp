import { reactive } from 'vue'
import { ApiError, api, type SupportMemberListEnvelope, type SupportOrganizationListEnvelope, type SupportSessionView, type Envelope, type CsrfView } from '@wa/api-client'

export type SupportAuthStatus = 'unknown' | 'checking' | 'authenticated' | 'unauthenticated'

export interface SupportAuthApi {
  getSupportMe(): Promise<Envelope<SupportSessionView>>
  getSupportCsrf(): Promise<Envelope<CsrfView>>
  listSupportMembers(): Promise<SupportMemberListEnvelope>
  listSupportOrganizations(): Promise<SupportOrganizationListEnvelope>
  logoutSupportSession(id: string): Promise<void>
}

function clearLegacyMetadata() {
  // 旧版缓存不再用于恢复身份或退出 ID；浏览器禁用存储也不影响服务端 Cookie 恢复。
  try { sessionStorage.removeItem('wa.support-session.metadata.v1') } catch { /* 无需本地存储。 */ }
}

export function createSupportAuthStore(client: SupportAuthApi = api) {
  const state = reactive({ status: 'unknown' as SupportAuthStatus, session: undefined as SupportSessionView | undefined, members: [] as SupportMemberListEnvelope['data'], organizations: [] as SupportOrganizationListEnvelope['data'] })
  let generation = 0
  function clear() {
    state.session = undefined
    state.members = []
    state.organizations = []
    clearLegacyMetadata()
  }
  return Object.assign(state, {
    async load() {
      const current = ++generation
      state.status = 'checking'
      state.session = undefined
      state.members = []
      state.organizations = []
      clearLegacyMetadata()
      try {
        // 当前视图由 S Cookie 对应的服务端记录恢复，每次重验 grant/P 绑定，
        // 退出 ID 和获批动作从同一响应取得，不信任内存或浏览器缓存中的旧会话。
        const { data: session } = await client.getSupportMe()
        await client.getSupportCsrf()
        async function readAllowed<T>(action: string, read: () => Promise<Envelope<T[]>>): Promise<T[]> {
          if (!session.allowed_actions.includes(action)) return []
          return (await read()).data
        }
        const [members, organizations] = await Promise.all([
          readAllowed('members.read', () => client.listSupportMembers()),
          readAllowed('organizations.read', () => client.listSupportOrganizations()),
        ])
        if (current !== generation) return
        state.session = session
        state.members = members
        state.organizations = organizations
        state.status = 'authenticated'
        return { members, organizations }
      } catch (error) {
        if (current !== generation) return
        clear()
        state.status = error instanceof ApiError && error.status === 401 ? 'unauthenticated' : 'unknown'
        throw error
      }
    },
    setSession(session: SupportSessionView) {
      generation++
      state.session = session
      state.members = []
      state.organizations = []
      clearLegacyMetadata()
      state.status = 'authenticated'
    },
    async logout() {
      generation++
      try {
        // Cookie 可能已在其他标签页换成新 S，会话退出始终使用服务器此刻返回的自身 ID。
        const { data: session } = await client.getSupportMe()
        await client.getSupportCsrf()
        await client.logoutSupportSession(session.support_session_id)
      } catch (error) { if (!(error instanceof ApiError && error.status === 401)) throw error }
      clear()
      state.status = 'unauthenticated'
    },
  })
}

export const supportAuthStore = createSupportAuthStore()
