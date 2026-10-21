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
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))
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
