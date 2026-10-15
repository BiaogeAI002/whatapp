import { describe, expect, it } from 'vitest'
import { createOrganizationDemo } from '../src/features/workspace/organizationDemo'

describe('organization demo workflows', () => {
  it('rejects moving an organization under a descendant without changing it', () => {
    const store = createOrganizationDemo()
    const branch = store.organizations.find(item => item.id === 'sales')!
    store.saveOrganization({ name: '华东团队', parentId: branch.id, kind: 'agency', enabled: true })
    const child = store.organizations.at(-1)!
    expect(() => store.saveOrganization({ ...branch, parentId: child.id })).toThrow('循环')
    expect(branch.parentId).toBe('root')
  })
  it('keeps one root and rejects duplicate siblings and missing parents', () => {
    const store = createOrganizationDemo()
    expect(() => store.saveOrganization({ name: '另一根', parentId: '', kind: 'department', enabled: true })).toThrow('上级')
    expect(() => store.saveOrganization({ name: '销售部', parentId: 'root', kind: 'department', enabled: true })).toThrow('同级')
    expect(() => store.saveOrganization({ name: '新部门', parentId: 'missing', kind: 'department', enabled: true })).toThrow('上级')
    expect(() => store.saveOrganization({ ...store.organizations[0]!, parentId: 'sales' })).toThrow('根组织')
  })
  it('rejects disabling an organization that still has enabled children or active members', () => {
    const store = createOrganizationDemo()
    expect(() => store.saveOrganization({ ...store.organizations.find(item => item.id === 'sales')!, enabled: false })).toThrow('成员')
    expect(() => store.saveOrganization({ ...store.organizations[0]!, enabled: false })).toThrow('根组织')
  })
  it('validates invitation email, organization and roles before adding a pending invitation', () => {
    const store = createOrganizationDemo()
    const input = { email: 'new@example.test', name: '新成员', organizationId: 'sales', roleIds: ['operator'] }
    expect(() => store.invite({ ...input, email: 'invalid' })).toThrow('邮箱')
    expect(() => store.invite({ ...input, organizationId: 'missing' })).toThrow('组织')
    expect(() => store.invite({ ...input, roleIds: ['missing'] })).toThrow('角色')
    const result = store.invite(input)
    expect(result.status).toBe('待发送')
    expect(store.members).toHaveLength(2)
    expect(store.invitations).toContainEqual(result)
    expect(() => store.invite({ ...input, email: ' NEW@EXAMPLE.TEST ' })).toThrow('待发送')
  })
  it('keeps existing-account invitations separate from membership activation', () => {
    const store = createOrganizationDemo()
    const result = store.invite({ name: '本人接受', email: store.members[0]!.email, organizationId: 'support', roleIds: ['viewer'] })
    expect(result.status).toBe('待发送')
    expect(store.members[0]!.organizationId).toBe('sales')
  })
  it('validates member changes and supports disabling without deleting identity', () => {
    const store = createOrganizationDemo()
    const member = store.members[0]!
    expect(() => store.saveMember({ ...member, organizationId: 'unknown' })).toThrow('组织')
    store.saveMember({ ...member, status: '已停用' })
    expect(store.members[0]!.status).toBe('已停用')
    expect(store.members[0]!.email).toBe(member.email)
  })
  it('rejects unknown permissions and duplicate roles and copies permission selections', () => {
    const store = createOrganizationDemo()
    expect(() => store.saveRole({ name: '越界', permissions: ['unknown'], enabled: true })).toThrow('权限')
    expect(() => store.saveRole({ name: '客服专员', permissions: [], enabled: true })).toThrow('重名')
    const permissions = ['contacts.read']
    const result = store.saveRole({ name: '联系人查看', permissions, enabled: true })
    permissions.push('members.invite')
    expect(result.permissions).toEqual(['contacts.read'])
    expect(store.roles.find(item => item.id === 'operator')!.permissions).toContain('contacts.read')
  })
  it('isolates store instances and resets all local drafts', () => {
    const store = createOrganizationDemo()
    const other = createOrganizationDemo()
    store.saveRole({ name: '本地角色', permissions: [], enabled: true })
    expect(other.roles.some(item => item.name === '本地角色')).toBe(false)
    store.reset()
    expect(store.roles.some(item => item.name === '本地角色')).toBe(false)
  })
})
