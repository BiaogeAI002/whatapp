import { reactive } from 'vue'
import { ApiError, api, type CreateRoleRequest, type Envelope, type MenuListEnvelope, type PatchRoleRequest, type PermissionListEnvelope, type RoleListEnvelope, type RoleView } from '@wa/api-client'

export interface AccessApiAdapterClient {
  listRoles(): Promise<RoleListEnvelope>
  listPermissions(): Promise<PermissionListEnvelope>
  listMenus(): Promise<MenuListEnvelope>
  createRole(body: CreateRoleRequest, idempotencyKey: string): Promise<Envelope<RoleView>>
  updateRole(id: string, body: PatchRoleRequest, version: number, idempotencyKey: string): Promise<Envelope<RoleView>>
}

export type AccessApiState = 'idle' | 'loading' | 'connected' | 'permissionDenied' | 'unavailable' | 'conflict' | 'demo'

export function createAccessApiAdapter(client: AccessApiAdapterClient) {
  const state = reactive({
    roles: [] as RoleListEnvelope['data'],
    permissions: [] as PermissionListEnvelope['data'],
    menus: [] as MenuListEnvelope['data'],
    state: 'idle' as AccessApiState,
    error: undefined as ApiError | undefined,
    draftDirty: false,
  })

  return Object.assign(state, {
    async load() {
      state.state = 'loading'
      try {
        const [roles, permissions, menus] = await Promise.all([
          client.listRoles(),
          client.listPermissions(),
          client.listMenus(),
        ])
        state.roles = roles.data
        state.permissions = permissions.data
        state.menus = menus.data
        state.error = undefined
        state.state = 'connected'
      } catch (error) {
        state.roles = []
        state.permissions = []
        state.menus = []
        state.error = error instanceof ApiError ? error : undefined
        state.state = error instanceof ApiError && error.status === 403 ? 'permissionDenied' : 'unavailable'
      }
    },
    async createRole(body: CreateRoleRequest, idempotencyKey: string) {
      try {
        const result = await client.createRole(body, idempotencyKey)
        state.roles = [...state.roles, result.data]
        state.state = 'connected'
        state.draftDirty = false
        return result.data
      } catch (error) {
        state.error = error instanceof ApiError ? error : undefined
        state.state = error instanceof ApiError && error.status === 403 ? 'permissionDenied' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'unavailable'
        return undefined
      }
    },
    async updateRole(id: string, body: PatchRoleRequest, version: number, idempotencyKey: string) {
      try {
        const result = await client.updateRole(id, body, version, idempotencyKey)
        const index = state.roles.findIndex(role => role.id === id)
        if (index >= 0) state.roles[index] = result.data
        state.state = 'connected'
        state.draftDirty = false
        return result.data
      } catch (error) {
        state.error = error instanceof ApiError ? error : undefined
        state.state = error instanceof ApiError && error.status === 403 ? 'permissionDenied' : error instanceof ApiError && [409, 428].includes(error.status) ? 'conflict' : 'unavailable'
        return undefined
      }
    },
  })
}

export const accessApiAdapter = createAccessApiAdapter(api)
