import { reactive } from 'vue'
import { ApiError, api, type MenuListEnvelope, type PermissionListEnvelope, type RoleListEnvelope } from '@wa/api-client'

export interface AccessApiAdapterClient {
  listRoles(): Promise<RoleListEnvelope>
  listPermissions(): Promise<PermissionListEnvelope>
  listMenus(): Promise<MenuListEnvelope>
}

export type AccessApiState = 'idle' | 'loading' | 'connected' | 'permissionDenied' | 'unavailable' | 'demo'

export function createAccessApiAdapter(client: AccessApiAdapterClient) {
  const state = reactive({
    roles: [] as RoleListEnvelope['data'],
    permissions: [] as PermissionListEnvelope['data'],
    menus: [] as MenuListEnvelope['data'],
    state: 'idle' as AccessApiState,
    error: undefined as ApiError | undefined,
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
  })
}

export const accessApiAdapter = createAccessApiAdapter(api)

