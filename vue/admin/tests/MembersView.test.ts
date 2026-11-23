import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import MembersView from '../src/features/workspace/views/MembersView.vue'
import { authStore } from '../src/features/auth/authStore'
import { organizationApiAdapter } from '../src/features/workspace/organizationApiAdapter'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})
const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(MembersView, { global: { plugins: [ElementPlus], stubs: { RouterLink: true } } })
  wrappers.push(wrapper)
  return wrapper
}
beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  Object.assign(organizationApiAdapter, { members: [], organizations: [], onlineMembers: [], onlineMembersError: undefined, state: 'idle', error: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'authenticated', session: { permissions: ['support.approve', 'support.requests.read'] } }) })
  vi.spyOn(api, 'listMembers').mockRejectedValue(new ApiError('FORBIDDEN', '权限不足', 403, null, 'member-denied-trace'))
  vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({ data: [], trace_id: 'online' })
  vi.spyOn(api, 'listOrganizations').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'orgs' })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('member page authorization after S logout', () => {
  it('restores M Cookie and displays the actual 403 without demo rows or write buttons', async () => {
    const wrapper = render()
    await flushPromises()
    expect(authStore.initialize).toHaveBeenCalled()
    expect(api.listMembers).toHaveBeenCalled()
    expect(wrapper.text()).toContain('权限不足')
    expect(wrapper.text()).toContain('HTTP 403')
    expect(wrapper.text()).toContain('member-denied-trace')
    expect(wrapper.text()).not.toContain('示例成员甲')
    expect(wrapper.findAll('button').some(button => button.text() === '邀请成员')).toBe(false)
  })

  it('does not silently enter demo mode when M is not authenticated', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'unauthenticated' }) })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('请先登录租户 M 账号')
    expect(wrapper.text()).not.toContain('示例成员甲')
    expect(api.listMembers).not.toHaveBeenCalled()
  })

  it('shows backend failures instead of falling back to successful demo data', async () => {
    vi.spyOn(api, 'listMembers').mockRejectedValue(new ApiError('INTERNAL', '读取服务失败', 500, null, 'member-error'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('读取服务失败')
    expect(wrapper.text()).toContain('HTTP 500')
    expect(wrapper.text()).not.toContain('示例成员甲')
  })

  it('renders real members for a read-only member without offering write actions', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'authenticated', session: { permissions: ['members.read'] } }) })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [{ id: 'member-1', display_name: '真实读取成员', organization_id: null, role_ids: [], status: 'active', version: 1 }], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('真实读取成员')
    expect(wrapper.findAll('button').some(button => ['邀请成员', '编辑', '停用'].includes(button.text()))).toBe(false)
  })

  it('renders a read-only online member card when members.read is present', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'authenticated', session: { permissions: ['members.read'] } }) })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({ data: [{ id: 'member-1', display_name: '在线成员甲', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 2 }], trace_id: 'online' })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('在线成员')
    expect(wrapper.text()).toContain('在线成员甲')
    expect(wrapper.text()).not.toContain('member-1-token')
  })

  it('shows an online-member failure without replacing the member read result', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'authenticated', session: { permissions: ['members.read'] } }) })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [{ id: 'member-1', display_name: '成员读取成功', organization_id: null, role_ids: [], status: 'active', version: 1 }], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    vi.spyOn(api, 'listOnlineMembers').mockRejectedValue(new ApiError('UNAVAILABLE', '在线成员读取失败', 503, null, 'online-trace'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('成员读取成功')
    expect(wrapper.text()).toContain('在线成员读取失败')
    expect(wrapper.text()).toContain('HTTP 503')
    expect(wrapper.text()).toContain('online-trace')
  })
})
