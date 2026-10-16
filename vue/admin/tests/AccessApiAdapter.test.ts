import { describe, expect, it } from 'vitest'
import { ApiError } from '@wa/api-client'
import { createAccessApiAdapter, type AccessApiAdapterClient } from '../src/features/workspace/accessApiAdapter'

function fakeClient(overrides: Partial<AccessApiAdapterClient> = {}): AccessApiAdapterClient {
  return {
    listRoles: async () => ({ data: [{ id: 'role-1', name: '客服', permission_codes: ['members.read'], enabled: true, version: 1 }], page: { limit: 20, next_cursor: null }, trace_id: 'roles' }),
    listPermissions: async () => ({ data: [{ code: 'members.read', description: '查看成员' }], page: { limit: 20, next_cursor: null }, trace_id: 'permissions' }),
    listMenus: async () => ({ data: [{ code: 'members', parent_code: null, permission_code: 'members.read', route_name: 'members', sort: 1 }], page: { limit: 20, next_cursor: null }, trace_id: 'menus' }),
    createRole: async () => ({ data: { id: 'role-1', name: '客服', permission_codes: ['members.read'], enabled: true, version: 1 }, trace_id: 'role-create' }),
    updateRole: async () => ({ data: { id: 'role-1', name: '客服', permission_codes: ['members.read'], enabled: true, version: 2 }, trace_id: 'role-update' }),
    ...overrides,
  }
}

describe('API03 access adapter', () => {
  it('loads generated role, permission and menu list envelopes', async () => {
    const adapter = createAccessApiAdapter(fakeClient())

    await adapter.load()

    expect(adapter.state).toBe('connected')
    expect(adapter.roles).toHaveLength(1)
    expect(adapter.permissions[0]?.code).toBe('members.read')
    expect(adapter.menus[0]?.route_name).toBe('members')
  })

  it('keeps permission denial explicit', async () => {
    const adapter = createAccessApiAdapter(fakeClient({
      listRoles: async () => { throw new ApiError('FORBIDDEN', '没有角色读取权限', 403) },
    }))

    await adapter.load()

    expect(adapter.state).toBe('permissionDenied')
    expect(adapter.roles).toEqual([])
    expect(adapter.error?.code).toBe('FORBIDDEN')
  })

  it('reports unavailable when the contract method cannot be used', async () => {
    const adapter = createAccessApiAdapter(fakeClient({
      listMenus: async () => { throw new ApiError('SERVICE_UNAVAILABLE', '暂不可用', 503) },
    }))

    await adapter.load()

    expect(adapter.state).toBe('unavailable')
    expect(adapter.error?.status).toBe(503)
  })

  it('updates API roles and keeps a conflict dirty', async () => {
    const adapter = createAccessApiAdapter(fakeClient({
      updateRole: async () => { throw new ApiError('VERSION_CONFLICT', '版本已变化', 409) },
    }))
    await adapter.load()

    adapter.draftDirty = true
    const result = await adapter.updateRole('role-1', { name: '新客服' }, 1, 'role-update-123456')

    expect(result).toBeUndefined()
    expect(adapter.state).toBe('conflict')
    expect(adapter.draftDirty).toBe(true)
  })
})
