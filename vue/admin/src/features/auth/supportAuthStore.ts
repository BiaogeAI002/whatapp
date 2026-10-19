import { reactive } from 'vue'
import { ApiError, api, type SupportMemberListEnvelope, type SupportOrganizationListEnvelope, type SupportSessionView, type Envelope, type CsrfView } from '@wa/api-client'

export type SupportAuthStatus = 'unknown' | 'checking' | 'authenticated' | 'unauthenticated'

export interface SupportAuthApi {
  getSupportCsrf(): Promise<Envelope<CsrfView>>
  listSupportMembers(): Promise<SupportMemberListEnvelope>
  listSupportOrganizations(): Promise<SupportOrganizationListEnvelope>
  logoutSupportSession(id: string): Promise<void>
}

export function createSupportAuthStore(client: SupportAuthApi = api) {
  const state = reactive({ status: 'unknown' as SupportAuthStatus, session: undefined as SupportSessionView | undefined, members: [] as SupportMemberListEnvelope['data'], organizations: [] as SupportOrganizationListEnvelope['data'] })
  return Object.assign(state, {
    async load() { state.status = 'checking'; try { await client.getSupportCsrf(); const [members, organizations] = await Promise.all([client.listSupportMembers(), client.listSupportOrganizations()]); state.members = members.data; state.organizations = organizations.data; state.status = 'authenticated'; return { members, organizations } } catch (error) { state.status = error instanceof ApiError && error.status === 401 ? 'unauthenticated' : 'unknown'; throw error } },
    setSession(session: SupportSessionView) { state.session = session; state.status = 'authenticated' },
    async logout() { if (state.session) await client.logoutSupportSession(state.session.support_session_id); state.session = undefined; state.status = 'unauthenticated' },
  })
}

export const supportAuthStore = createSupportAuthStore()
