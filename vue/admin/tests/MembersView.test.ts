import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import MembersView from '../src/features/workspace/views/MembersView.vue'
import { authStore } from '../src/features/auth/authStore'
import { organizationApiAdapter } from '../src/features/workspace/organizationApiAdapter'
import { organizationDemo } from '../src/features/workspace/organizationDemo'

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
    // fixture 只有 display_name/last_seen_at/session_count，无 token 字段；
    // 原 `not.toContain('member-1-token')` 恒真（全仓库该串只出现在断言里），已删，勿加回。
  })
})

describe('online-member cache boundaries across identity and mode switches', () => {
  it('reloads the online card once after the session changes, without leaving the page', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } },
      })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    const online = vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({
      data: [{ id: 'member-a', display_name: '身份A在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 }],
      trace_id: 'online-a',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('身份A在线成员')
    expect(online).toHaveBeenCalledTimes(1)

    let releaseOnline!: (value: unknown) => void
    online.mockReturnValueOnce(
      new Promise(resolve => {
        releaseOnline = resolve
      }) as never,
    )
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['members.read'], tenant_code: 'tenant-b', member: { id: 'member-b' } },
    })
    await flushPromises()

    // The card is still on screen and the refresh button shows a loading state
    // while the new identity loads.
    const refreshButton = wrapper.findAll('button').find(button => button.text().includes('重新检查成员权限'))!
    expect(online).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('在线成员')
    expect(refreshButton.classes()).toContain('is-loading')
    expect(wrapper.text()).not.toContain('身份A在线成员')

    releaseOnline({
      data: [{ id: 'member-b', display_name: '身份B在线成员', last_seen_at: '2026-11-02T10:05:00.000000Z', session_count: 2 }],
      trace_id: 'online-b',
    })
    await flushPromises()
    expect(wrapper.text()).toContain('身份B在线成员')
    expect(refreshButton.classes()).not.toContain('is-loading')
  })

  it('never lets a late response from the previous identity overwrite the current one', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } },
      })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    const online = vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({
      data: [{ id: 'member-a', display_name: '身份A在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 }],
      trace_id: 'online-a',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('身份A在线成员')

    // Identity B request stays in flight while the page already moves to A again.
    let releaseB!: (value: unknown) => void
    online.mockReturnValueOnce(
      new Promise(resolve => {
        releaseB = resolve
      }) as never,
    )
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['members.read'], tenant_code: 'tenant-b', member: { id: 'member-b' } },
    })
    await flushPromises()

    let releaseA2!: (value: unknown) => void
    online.mockReturnValueOnce(
      new Promise(resolve => {
        releaseA2 = resolve
      }) as never,
    )
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } },
    })
    await flushPromises()

    releaseA2({
      data: [{ id: 'member-a2', display_name: '身份A第二版在线成员', last_seen_at: '2026-11-02T10:10:00.000000Z', session_count: 3 }],
      trace_id: 'online-a2',
    })
    await flushPromises()
    expect(wrapper.text()).toContain('身份A第二版在线成员')

    // B resolves last: it must be discarded, not painted over A.
    releaseB({
      data: [{ id: 'member-b', display_name: '身份B迟到在线成员', last_seen_at: '2026-11-02T10:05:00.000000Z', session_count: 2 }],
      trace_id: 'online-b',
    })
    await flushPromises()
    expect(wrapper.text()).toContain('身份A第二版在线成员')
    expect(wrapper.text()).not.toContain('身份B迟到在线成员')
    const refreshButton = wrapper.findAll('button').find(button => button.text().includes('重新检查成员权限'))!
    expect(refreshButton.classes()).not.toContain('is-loading')
  })

  it('still fetches for the new identity when the identity changes during the initial online request', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } },
      })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    let releaseInitial!: (value: unknown) => void
    const online = vi.spyOn(api, 'listOnlineMembers').mockReturnValueOnce(
      new Promise(resolve => {
        releaseInitial = resolve
      }) as never,
    )
    const wrapper = render()
    await flushPromises()

    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['members.read'], tenant_code: 'tenant-b', member: { id: 'member-b' } },
    })
    await flushPromises()

    online.mockResolvedValue({
      data: [{ id: 'member-b', display_name: '身份B在线成员', last_seen_at: '2026-11-02T10:05:00.000000Z', session_count: 2 }],
      trace_id: 'online-b',
    })
    releaseInitial({
      data: [{ id: 'member-a', display_name: '身份A迟到在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 }],
      trace_id: 'online-a',
    })
    await flushPromises()

    expect(online).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('身份B在线成员')
    expect(wrapper.text()).not.toContain('身份A迟到在线成员')
  })

  it('sends no online-member request when the page switches to demo mode', async () => {
    Object.assign(organizationApiAdapter, {
      onlineMembers: [
        { id: 'member-a', display_name: '上一身份在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 },
      ],
    })
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    const online = vi.spyOn(api, 'listOnlineMembers')
    const wrapper = render()
    await flushPromises()
    const demoButton = wrapper.findAll('button').find(button => button.text() === '查看本地演示')
    expect(demoButton).toBeTruthy()
    await demoButton!.trigger('click')
    await flushPromises()

    expect(online).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('在线成员')
    expect(organizationApiAdapter.onlineMembers).toEqual([])
  })

  it('does not display a previous identity real online cache in demo mode', async () => {
    Object.assign(organizationApiAdapter, {
      onlineMembers: [
        { id: 'member-a', display_name: '上一身份在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 },
      ],
    })
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    const wrapper = render()
    await flushPromises()
    const demoButton = wrapper.findAll('button').find(button => button.text() === '查看本地演示')
    expect(demoButton).toBeTruthy()
    await demoButton!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('上一身份在线成员')
    expect(organizationApiAdapter.onlineMembers).toEqual([])
  })

  it('clears the previous identity online cache when the session changes', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } },
      })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({
      data: [{ id: 'member-a', display_name: '身份A在线成员', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 1 }],
      trace_id: 'online',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('身份A在线成员')
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    await flushPromises()
    expect(organizationApiAdapter.onlineMembers).toEqual([])
    expect(wrapper.text()).not.toContain('身份A在线成员')
  })
})

describe('online-member sub-read errors and local time', () => {
  it('shows the recent activity in local time while preserving the raw value', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'authenticated', session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } } })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
    vi.spyOn(api, 'listOnlineMembers').mockResolvedValue({
      data: [{ id: 'member-1', display_name: '在线成员乙', last_seen_at: '2026-11-02T10:00:00.000000Z', session_count: 2 }],
      trace_id: 'online',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('在线成员乙')
    expect(wrapper.text()).not.toContain('2026-11-02T10:00:00.000000Z')
    expect(wrapper.html()).toContain('title="2026-11-02T10:00:00.000000Z"')
  })

  it('normalizes a plain online-members failure and shows it without hiding the member list', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'authenticated', session: { permissions: ['members.read'], tenant_code: 'tenant-a', member: { id: 'member-a' } } })
    })
    vi.spyOn(api, 'listMembers').mockResolvedValue({
      data: [{ id: 'member-1', display_name: '主列表成员', organization_id: null, role_ids: [], status: 'active', version: 1 }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'members',
    })
    vi.spyOn(api, 'listOnlineMembers').mockRejectedValue(new TypeError('在线成员网络失败'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('主列表成员')
    expect(wrapper.text()).toContain('在线成员网络失败')
    expect(wrapper.text()).toContain('HTTP 0')
    expect(wrapper.text()).not.toContain('示例成员甲')
  })
})

function buttonByText(wrapper: ReturnType<typeof mount>, text: string, index = 0) {
  return wrapper.findAll('button').filter(button => button.text() === text)[index]
}
function apiModeWith(permissions: string[]) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions, member: { id: 'member-self' } } })
  })
}
function seedMember(overrides: Record<string, unknown> = {}) {
  vi.mocked(api.listMembers).mockResolvedValue({
    data: [{ id: 'member-1', display_name: '真实成员甲', organization_id: 'sales', role_ids: ['operator'], status: 'active', version: 1, ...overrides }],
    page: { limit: 20, next_cursor: null },
    trace_id: 'members',
  } as never)
}
function dialogError(wrapper: ReturnType<typeof mount>) {
  const alert = wrapper.find('.page-notice .el-alert__title')
  return alert.exists() ? alert.text() : ''
}
function fieldValue(wrapper: ReturnType<typeof mount>, label: string) {
  const input = wrapper.find(`[aria-label="${label}"]`)
  return input.exists() ? (input.element as HTMLInputElement).value : undefined
}

describe('写入操作权限闸', () => {
  beforeEach(() => { organizationDemo.reset() })

  it('renders neither write button nor dialog without members.invite/members.update', async () => {
    apiModeWith(['members.read'])
    seedMember()
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('真实成员甲')
    expect(buttonByText(wrapper, '邀请成员')).toBeUndefined()
    expect(buttonByText(wrapper, '编辑')).toBeUndefined()
    expect(buttonByText(wrapper, '停用')).toBeUndefined()
    expect(wrapper.find('[aria-label="成员名称"]').exists()).toBe(false)
  })

  it('offers invites but no edit or disable with members.invite only', async () => {
    apiModeWith(['members.read', 'members.invite'])
    seedMember()
    const wrapper = render()
    await flushPromises()

    expect(buttonByText(wrapper, '邀请成员')).toBeTruthy()
    expect(buttonByText(wrapper, '编辑')).toBeUndefined()
    expect(buttonByText(wrapper, '停用')).toBeUndefined()
  })

  it('offers edit and disable but no invite with members.update only', async () => {
    apiModeWith(['members.read', 'members.update'])
    seedMember()
    const wrapper = render()
    await flushPromises()

    expect(buttonByText(wrapper, '邀请成员')).toBeUndefined()
    expect(buttonByText(wrapper, '编辑')).toBeTruthy()
    expect(buttonByText(wrapper, '停用')).toBeTruthy()
  })
})

describe('API02 邀请与更新', () => {
  beforeEach(() => { organizationDemo.reset() })

  it('submits an invitation with the login name and the one-time key', async () => {
    apiModeWith(['members.read', 'members.invite'])
    seedMember()
    const invite = vi.spyOn(api, 'issueInvitation').mockResolvedValue({
      data: { id: 'invitation-1', status: 'pending' },
      invitation_token: 'invite-token-1',
      trace_id: 'invite',
    } as never)
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '邀请成员')!.trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="成员名称"]').setValue('新同事')
    await wrapper.find('[aria-label="成员邮箱"]').setValue('new@example.test')
    await wrapper.find('[aria-label="邀请登录名"]').setValue('new.login')
    await buttonByText(wrapper, '提交到 API02')!.trigger('click')
    await flushPromises()

    expect(invite).toHaveBeenCalledTimes(1)
    const [body, key] = invite.mock.calls[0] as [Record<string, unknown>, string]
    expect(body).toEqual({ email: 'new@example.test', login_name: 'new.login', organization_id: 'sales', role_ids: [] })
    expect(key).toMatch(/^member-invite-/)
    expect(dialogError(wrapper)).toBe('')
    expect(wrapper.find('[aria-label="邀请登录名"]').isVisible()).toBe(false)
    expect(wrapper.text()).toContain('邀请记录（0）')
    expect(wrapper.text()).toContain('API02 邀请详情不会回显令牌')
  })

  it('surfaces a 409 on invitation and keeps the dialog values', async () => {
    apiModeWith(['members.read', 'members.invite'])
    seedMember()
    const invite = vi.spyOn(api, 'issueInvitation').mockRejectedValue(
      new ApiError('LOGIN_NAME_TAKEN', '该登录名已被占用', 409),
    )
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '邀请成员')!.trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="成员名称"]').setValue('重复同事')
    await wrapper.find('[aria-label="成员邮箱"]').setValue('dup@example.test')
    await wrapper.find('[aria-label="邀请登录名"]').setValue('dup.login')
    await buttonByText(wrapper, '提交到 API02')!.trigger('click')
    await flushPromises()

    expect(invite).toHaveBeenCalledTimes(1)
    expect(dialogError(wrapper)).toBe('该登录名已被占用')
    expect(fieldValue(wrapper, '邀请登录名')).toBe('dup.login')
    expect(fieldValue(wrapper, '成员邮箱')).toBe('dup@example.test')
    expect(wrapper.text()).toContain('邀请记录（0）')
  })

  it('updates a member with its current version and shows the new row', async () => {
    apiModeWith(['members.read', 'members.update'])
    seedMember()
    const update = vi.spyOn(api, 'updateMember').mockResolvedValue({
      data: { id: 'member-1', display_name: '真实成员乙', organization_id: 'sales', role_ids: ['operator'], status: 'active', version: 2 },
      trace_id: 'update',
    } as never)
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '编辑')!.trigger('click')
    await flushPromises()
    expect(fieldValue(wrapper, '成员名称')).toBe('真实成员甲')
    await wrapper.find('[aria-label="成员名称"]').setValue('真实成员乙')
    await buttonByText(wrapper, '提交到 API02')!.trigger('click')
    await flushPromises()

    expect(update).toHaveBeenCalledWith(
      'member-1',
      { display_name: '真实成员乙', organization_id: 'sales', role_ids: ['operator'] },
      1,
      expect.stringMatching(/^member-update-/),
    )
    expect(wrapper.find('[aria-label="成员名称"]').isVisible()).toBe(false)
    expect(wrapper.text()).toContain('真实成员乙')
    expect(dialogError(wrapper)).toBe('')
  })

  it('keeps the edited value and reports a 422 field error', async () => {
    apiModeWith(['members.read', 'members.update'])
    seedMember()
    vi.spyOn(api, 'updateMember').mockRejectedValue(
      new ApiError('DISPLAY_NAME_TAKEN', '显示名称已被占用', 422),
    )
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '编辑')!.trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="成员名称"]').setValue('被占用的名字')
    await buttonByText(wrapper, '提交到 API02')!.trigger('click')
    await flushPromises()

    expect(dialogError(wrapper)).toBe('显示名称已被占用')
    expect(fieldValue(wrapper, '成员名称')).toBe('被占用的名字')
    expect(wrapper.text()).toContain('编辑成员')
  })
})

describe('停用与启用切换版本', () => {
  beforeEach(() => { organizationDemo.reset() })

  it('sends the row version and flips the row to disabled then back', async () => {
    apiModeWith(['members.read', 'members.update'])
    seedMember()
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const update = vi.spyOn(api, 'updateMember')
      .mockResolvedValueOnce({
        data: { id: 'member-1', display_name: '真实成员甲', organization_id: 'sales', role_ids: ['operator'], status: 'disabled', version: 2 },
        trace_id: 'disable',
      } as never)
      .mockResolvedValueOnce({
        data: { id: 'member-1', display_name: '真实成员甲', organization_id: 'sales', role_ids: ['operator'], status: 'active', version: 3 },
        trace_id: 'enable',
      } as never)
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '停用')!.trigger('click')
    await flushPromises()
    expect(update).toHaveBeenNthCalledWith(1, 'member-1', { status: 'disabled' }, 1, expect.stringMatching(/^member-status-/))
    expect(wrapper.text()).toContain('已停用')

    await buttonByText(wrapper, '启用')!.trigger('click')
    await flushPromises()
    expect(update).toHaveBeenNthCalledWith(2, 'member-1', { status: 'active' }, 2, expect.stringMatching(/^member-status-/))
    expect(buttonByText(wrapper, '停用')).toBeTruthy()
  })

  it('sends nothing when the operator cancels the confirmation', async () => {
    apiModeWith(['members.read', 'members.update'])
    seedMember()
    vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel' as never)
    const update = vi.spyOn(api, 'updateMember')
    const wrapper = render()
    await flushPromises()

    await buttonByText(wrapper, '停用')!.trigger('click')
    await flushPromises()
    expect(update).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('已停用')
  })
})

describe('本地演示写入分支', () => {
  beforeEach(() => { organizationDemo.reset() })

  it('edits and disables demo members without calling the API', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const update = vi.spyOn(api, 'updateMember')
    const invite = vi.spyOn(api, 'issueInvitation')
    const wrapper = render()
    await flushPromises()
    await buttonByText(wrapper, '查看本地演示')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('示例成员甲')
    await buttonByText(wrapper, '编辑')!.trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="成员名称"]').setValue('演示改名成员')
    await buttonByText(wrapper, '保存本地成员')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('演示改名成员')
    expect(update).not.toHaveBeenCalled()

    await buttonByText(wrapper, '停用')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('已停用')
    expect(update).not.toHaveBeenCalled()
    expect(invite).not.toHaveBeenCalled()
  })

  it('reports the demo invite validation error without touching the API', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    const invite = vi.spyOn(api, 'issueInvitation')
    const wrapper = render()
    await flushPromises()
    await buttonByText(wrapper, '查看本地演示')!.trigger('click')
    await flushPromises()

    await buttonByText(wrapper, '邀请成员')!.trigger('click')
    await flushPromises()
    await wrapper.find('[aria-label="成员名称"]').setValue('缺角色邀请')
    await wrapper.find('[aria-label="成员邮箱"]').setValue('norole@example.test')
    await wrapper.find('[aria-label="邀请登录名"]').setValue('norole.login')
    await buttonByText(wrapper, '保存邀请草稿')!.trigger('click')
    await flushPromises()

    expect(dialogError(wrapper)).toBe('请选择有效角色')
    expect(invite).not.toHaveBeenCalled()
    expect(fieldValue(wrapper, '邀请登录名')).toBe('norole.login')
  })
})
