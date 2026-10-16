import { reactive } from 'vue'

export interface Organization { id: string; name: string; parentId: string; kind: 'department' | 'agency'; enabled: boolean; version?: number }
export interface DemoRole { id: string; name: string; permissions: string[]; enabled: boolean }
export interface Member { id: string; name: string; email: string; organizationId: string; roleIds: string[]; status: '正常' | '已停用'; version?: number }
export interface Invitation { id: string; name: string; email: string; organizationId: string; roleIds: string[]; status: string }
export interface PermissionNode { id: string; label: string; children?: PermissionNode[] }
export const permissionTree: PermissionNode[] = [
  { id: 'group-members', label: '组织与成员', children: [{ id: 'members.read', label: '查看成员' }, { id: 'members.invite', label: '邀请成员' }, { id: 'members.update', label: '编辑/停用成员' }, { id: 'organizations.update', label: '管理组织' }] },
  { id: 'group-contacts', label: '客户资料', children: [{ id: 'contacts.read', label: '查看联系人' }, { id: 'contacts.update', label: '编辑联系人' }] },
  { id: 'group-messages', label: '消息与客服', children: [{ id: 'messages.read', label: '查看消息' }, { id: 'messages.send', label: '发送消息' }] },
  { id: 'group-roles', label: '权限管理', children: [{ id: 'roles.read', label: '查看角色' }, { id: 'roles.update', label: '编辑角色' }] },
]
export const permissionCodes = permissionTree.flatMap(group => group.children?.map(item => item.id) ?? [])
export function createOrganizationDemo() {
  const state = reactive({
    organizations: [] as Organization[], roles: [] as DemoRole[], members: [] as Member[], invitations: [] as Invitation[],
  })
  function reset() {
    state.organizations.splice(0, state.organizations.length,
      { id: 'root', name: '演示企业', parentId: '', kind: 'department', enabled: true },
      { id: 'sales', name: '销售部', parentId: 'root', kind: 'department', enabled: true },
      { id: 'support', name: '客户支持', parentId: 'root', kind: 'department', enabled: true },
      { id: 'agency', name: '华东代理', parentId: 'sales', kind: 'agency', enabled: true })
    state.roles.splice(0, state.roles.length,
      { id: 'operator', name: '客服专员', permissions: ['contacts.read', 'messages.read', 'messages.send'], enabled: true },
      { id: 'viewer', name: '只读成员', permissions: ['contacts.read', 'messages.read'], enabled: true })
    state.members.splice(0, state.members.length,
      { id: 'member-a', name: '示例成员甲', email: 'member-a@example.test', organizationId: 'sales', roleIds: ['operator'], status: '正常' },
      { id: 'member-b', name: '示例成员乙', email: 'member-b@example.test', organizationId: 'support', roleIds: ['viewer'], status: '正常' })
    state.invitations.splice(0)
  }
  reset()
  function scope(organizationId: string, roleIds: string[]) {
    if (!state.organizations.some(item => item.id === organizationId && item.enabled)) throw new Error('请选择有效组织')
    if (!roleIds.length || roleIds.some(id => !state.roles.some(role => role.id === id && role.enabled))) throw new Error('请选择有效角色')
  }
  return {
    ...state, reset,
    saveOrganization(input: Omit<Organization, 'id'> & { id?: string }) {
      if (!input.name.trim()) throw new Error('请填写组织名称')
      const existing = state.organizations.find(item => item.id === input.id)
      if (existing?.id === 'root' && (input.parentId || !input.enabled)) throw new Error('根组织不能移动或停用')
      if (input.id !== 'root' && !state.organizations.some(item => item.id === input.parentId && item.enabled)) throw new Error('请选择有效上级组织')
      const visited = new Set<string>()
      let parent = input.parentId
      while (parent) {
        if (parent === input.id || visited.has(parent)) throw new Error('组织层级不能形成循环')
        visited.add(parent)
        parent = state.organizations.find(item => item.id === parent)?.parentId ?? ''
      }
      if (state.organizations.some(item => item.id !== input.id && item.parentId === input.parentId && item.name === input.name.trim())) throw new Error('同级组织名称不能重复')
      if (!input.enabled && existing && (state.organizations.some(item => item.parentId === existing.id && item.enabled) || state.members.some(item => item.organizationId === existing.id && item.status === '正常'))) throw new Error('组织仍有启用的子组织或成员')
      const row: Organization = { ...input, id: input.id ?? crypto.randomUUID(), name: input.name.trim() }
      if (existing) Object.assign(existing, row)
      else state.organizations.push(row)
      return row
    },
    invite(input: Omit<Invitation, 'id' | 'status'>) {
      const email = input.email.trim().toLowerCase()
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error('请输入有效邮箱')
      if (!input.name.trim()) throw new Error('请填写成员名称')
      scope(input.organizationId, input.roleIds)
      if (state.invitations.some(item => item.email === email && item.status === '待发送')) throw new Error('该邮箱已有待发送邀请')
      const row: Invitation = { ...input, name: input.name.trim(), email, roleIds: [...input.roleIds], id: crypto.randomUUID(), status: '待发送' }
      state.invitations.push(row)
      return row
    },
    saveMember(input: Member) {
      scope(input.organizationId, input.roleIds)
      if (!input.name.trim()) throw new Error('请填写成员名称')
      const existing = state.members.find(item => item.id === input.id)
      if (!existing) throw new Error('成员不存在')
      Object.assign(existing, { ...input, name: input.name.trim(), roleIds: [...input.roleIds] })
    },
    saveRole(input: Omit<DemoRole, 'id'> & { id?: string }) {
      if (!input.name.trim()) throw new Error('请填写角色名称')
      if (state.roles.some(item => item.id !== input.id && item.name === input.name.trim())) throw new Error('角色不能重名')
      if (input.permissions.some(code => !permissionCodes.includes(code))) throw new Error('权限代码无效')
      const row: DemoRole = { ...input, id: input.id ?? crypto.randomUUID(), name: input.name.trim(), permissions: [...new Set(input.permissions)] }
      const existing = state.roles.find(item => item.id === input.id)
      if (existing) Object.assign(existing, row)
      else state.roles.push(row)
      return row
    },
  }
}
export const organizationDemo = createOrganizationDemo()
