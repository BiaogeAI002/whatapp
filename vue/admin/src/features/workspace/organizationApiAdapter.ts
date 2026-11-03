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

  function failure(error: unknown) {
    state.error = error instanceof ApiError ? error : undefined
    state.state = error instanceof ApiError && error.status === 403 ? 'forbidden' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'error'
  }
  function replace<T>(target: T[], rows: T[]) {
    target.splice(0, target.length, ...rows)
  }
  function markRows(rows: number) {
    state.state = rows ? 'ready' : 'empty'
    state.error = undefined
  }

  return Object.assign(state, {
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
      try {
        const result = await client.listOnlineMembers(input)
        replace(state.onlineMembers, result.data)
        state.onlineMembersError = undefined
        return result.data
      } catch (error) {
        replace(state.onlineMembers, [])
        state.onlineMembersError = error instanceof ApiError ? error : undefined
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
