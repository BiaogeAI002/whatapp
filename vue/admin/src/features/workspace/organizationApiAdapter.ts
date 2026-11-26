import { reactive } from 'vue'
import { ApiError, api } from '@wa/api-client'
import type {
  CreateOrganizationRequest,
  Envelope,
  InvitationIssueEnvelope,
  MemberInvitationRequest,
  MemberListEnvelope,
  MemberView,
  OnlineMemberView,
  OrganizationListEnvelope,
  OrganizationView,
  PatchMemberRequest,
  PatchOrganizationRequest,
} from '@wa/api-client'

export interface OrganizationApiAdapterClient {
  listOrganizations(input?: { limit?: number; cursor?: string }): Promise<OrganizationListEnvelope>
  createOrganization(body: CreateOrganizationRequest, idempotencyKey: string): Promise<Envelope<OrganizationView>>
  updateOrganization(id: string, body: PatchOrganizationRequest, version: number, idempotencyKey: string): Promise<Envelope<OrganizationView>>
  disableOrganization(id: string, idempotencyKey: string): Promise<Envelope<OrganizationView>>
  listMembers(input?: { limit?: number; cursor?: string }): Promise<MemberListEnvelope>
  listOnlineMembers(input?: { limit?: number }): Promise<Envelope<OnlineMemberView[]>>
  updateMember(id: string, body: PatchMemberRequest, version: number, idempotencyKey: string): Promise<Envelope<MemberView>>
  issueInvitation(body: MemberInvitationRequest, idempotencyKey: string): Promise<InvitationIssueEnvelope>
}

export type OrganizationApiState = 'idle' | 'loading' | 'ready' | 'empty' | 'error' | 'forbidden' | 'conflict'

export function createOrganizationApiAdapter(client: OrganizationApiAdapterClient) {
  const state = reactive({
    organizations: [] as OrganizationView[],
    members: [] as MemberView[],
    onlineMembers: [] as OnlineMemberView[],
    onlineMembersError: undefined as ApiError | undefined,
    organizationCursor: null as string | null,
    memberCursor: null as string | null,
    state: 'idle' as OrganizationApiState,
    error: undefined as ApiError | undefined,
    draftDirty: false,
    invitationToken: undefined as string | undefined,
  })

  function normalizeError(error: unknown, fallback: string): ApiError {
    if (error instanceof ApiError) return error
    const message = error instanceof Error && error.message ? error.message : fallback
    return new ApiError('NETWORK', message, 0)
  }
  function failure(error: unknown) {
    const normalized = normalizeError(error, '成员 API 请求失败')
    state.error = normalized
    state.state = normalized.status === 403 ? 'forbidden' : [409, 428].includes(normalized.status) ? 'conflict' : 'error'
  }
  function replace<T>(target: T[], rows: T[]) {
    target.splice(0, target.length, ...rows)
  }
  function markRows(rows: number) {
    state.state = rows ? 'ready' : 'empty'
    state.error = undefined
  }

  // Bumped by reset() so a request started for the previous identity cannot
  // commit its rows or error after the switch.
  let generation = 0
  function reset() {
    generation += 1
    replace(state.organizations, [])
    replace(state.members, [])
    replace(state.onlineMembers, [])
    state.organizationCursor = null
    state.memberCursor = null
    state.onlineMembersError = undefined
    state.error = undefined
    state.state = 'idle'
    state.draftDirty = false
    state.invitationToken = undefined
  }

  return Object.assign(state, {
    reset,
    async loadOrganizations(input: { limit?: number; cursor?: string } = {}) {
      state.state = 'loading'
      try {
        const result = await client.listOrganizations(input)
        replace(state.organizations, result.data)
        state.organizationCursor = result.page.next_cursor ?? null
        markRows(result.data.length)
        return result
      } catch (error) {
        replace(state.organizations, [])
        state.organizationCursor = null
        failure(error)
        return undefined
      }
    },
    async loadMembers(input: { limit?: number; cursor?: string } = {}) {
      state.state = 'loading'
      try {
        const result = await client.listMembers(input)
        replace(state.members, result.data)
        state.memberCursor = result.page.next_cursor ?? null
        markRows(result.data.length)
        return result
      } catch (error) {
        replace(state.members, [])
        state.memberCursor = null
        failure(error)
        return undefined
      }
    },
    async loadOnlineMembers(input: { limit?: number } = {}) {
      const startedAt = generation
      try {
        const result = await client.listOnlineMembers(input)
        if (startedAt !== generation) return undefined
        replace(state.onlineMembers, result.data)
        state.onlineMembersError = undefined
        return result.data
      } catch (error) {
        if (startedAt !== generation) return undefined
        replace(state.onlineMembers, [])
        state.onlineMembersError = normalizeError(error, '在线成员读取失败')
        return undefined
      }
    },
    async createOrganization(body: CreateOrganizationRequest, idempotencyKey: string) {
      try {
        const result = await client.createOrganization(body, idempotencyKey)
        const index = state.organizations.findIndex(item => item.id === result.data.id)
        if (index >= 0) state.organizations[index] = result.data
        else state.organizations.push(result.data)
        state.draftDirty = false
        markRows(state.organizations.length)
        return result.data
      } catch (error) {
        failure(error)
        return undefined
      }
    },
    async updateOrganization(id: string, body: PatchOrganizationRequest, version: number, idempotencyKey: string) {
      try {
        const result = await client.updateOrganization(id, body, version, idempotencyKey)
        const index = state.organizations.findIndex(item => item.id === result.data.id)
        if (index >= 0) state.organizations[index] = result.data
        else state.organizations.push(result.data)
        state.draftDirty = false
        markRows(state.organizations.length)
        return result.data
      } catch (error) {
        failure(error)
        return undefined
      }
    },
    async disableOrganization(id: string, idempotencyKey: string) {
      try {
        const result = await client.disableOrganization(id, idempotencyKey)
        const index = state.organizations.findIndex(item => item.id === result.data.id)
        if (index >= 0) state.organizations[index] = result.data
        markRows(state.organizations.length)
        return result.data
      } catch (error) {
        failure(error)
        return undefined
      }
    },
    async updateMember(id: string, body: PatchMemberRequest, version: number, idempotencyKey: string) {
      try {
        const result = await client.updateMember(id, body, version, idempotencyKey)
        const index = state.members.findIndex(item => item.id === result.data.id)
        if (index >= 0) state.members[index] = result.data
        else state.members.push(result.data)
        state.draftDirty = false
        markRows(state.members.length)
        return result.data
      } catch (error) {
        failure(error)
        return undefined
      }
    },
    async invite(body: MemberInvitationRequest, idempotencyKey: string) {
      try {
        const result = await client.issueInvitation(body, idempotencyKey)
        state.invitationToken = result.invitation_token
        state.error = undefined
        state.state = 'ready'
        return result
      } catch (error) {
        failure(error)
        return undefined
      }
    },
  })
}

export const organizationApiAdapter = createOrganizationApiAdapter(api)
