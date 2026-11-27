import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import SupportSessionView from '../src/features/workspace/views/SupportSessionView.vue'
import { supportAuthStore } from '../src/features/auth/supportAuthStore'

const wrappers: ReturnType<typeof mount>[] = []
beforeEach(() => {
  vi.restoreAllMocks()
  sessionStorage.clear()
  Object.assign(supportAuthStore, { status: 'unknown', session: undefined, members: [], organizations: [] })
  vi.spyOn(api, 'getSupportMe').mockResolvedValue({ data: { support_session_id: 'support-1', grant_id: 'grant-1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later' }, trace_id: 'me' })
  vi.spyOn(api, 'getSupportCsrf').mockResolvedValue({ data: { token: 'csrf' }, trace_id: 'csrf' })
  vi.spyOn(api, 'listSupportMembers').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'members' })
  vi.spyOn(api, 'listSupportOrganizations').mockResolvedValue({ data: [], page: { limit: 20, next_cursor: null }, trace_id: 'orgs' })
})
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  // 与其它视图用例一致：toast 挂在 body 上，必须逐条移除，否则下一条用例会读到上一条的提示
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})
function render() {
  const wrapper = mount(SupportSessionView, { global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}
describe('S page direct navigation', () => {
  it('verifies an existing S Cookie when the page has no in-memory session', async () => {
    const wrapper = render()
    await flushPromises()
    expect(api.getSupportCsrf).toHaveBeenCalled()
    expect(wrapper.text()).toContain('S 已建立')
    expect(wrapper.text()).not.toContain('缺少会话信息')
    expect(wrapper.text()).toContain('acme')
    expect(wrapper.findAll('button').find(button => button.text() === '退出 S 会话')?.attributes('disabled')).toBeUndefined()
  })
  it('shows service failures as retryable errors instead of saying S was never created', async () => {
    vi.spyOn(api, 'getSupportCsrf').mockRejectedValue(new ApiError('INTERNAL', '后端读取失败', 500, null, 'trace-s'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('后端读取失败')
    expect(wrapper.text()).toContain('trace-s')
    expect(wrapper.text()).not.toContain('请先由 P 会话')
  })
  it('shows a rejected Cookie as unauthenticated and clears old resource data', async () => {
    vi.spyOn(api, 'getSupportCsrf').mockRejectedValue(new ApiError('AUTH_REQUIRED', '已失效', 401))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('未建立或已失效')
    expect(wrapper.text()).not.toContain('支持范围内成员')
  })
})

describe('S session exit', () => {
  it('exits the S session from the page and returns to the unauthenticated notice', async () => {
    const logout = vi.spyOn(api, 'logoutSupportSession').mockResolvedValue(undefined)
    const wrapper = render()
    await flushPromises()

    const exit = wrapper.findAll('button').find(button => button.text() === '退出 S 会话')
    expect(exit).toBeDefined()
    await exit!.trigger('click')
    await flushPromises()

    // 退出用的是服务器此刻返回的自身 S 会话 ID，不是内存里的旧值
    expect(logout).toHaveBeenCalledWith('support-1')
    expect(supportAuthStore.status).toBe('unauthenticated')
    expect(document.body.textContent).toContain('S 支持会话已退出')
    expect(wrapper.text()).toContain('未建立或已失效')
    expect(wrapper.text()).not.toContain('支持范围内成员')
  })

  it('keeps the S session on screen when the exit call fails and shows the failure', async () => {
    vi.spyOn(api, 'logoutSupportSession').mockRejectedValue(
      new ApiError('INTERNAL', '退出服务不可用', 500),
    )
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('S 已建立')

    const exit = wrapper.findAll('button').find(button => button.text() === '退出 S 会话')
    await exit!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('退出服务不可用')
    // 失败不能假装退出成功：会话仍在、也没有成功提示
    expect(supportAuthStore.status).toBe('authenticated')
    expect(document.body.textContent).not.toContain('S 支持会话已退出')
  })
})
