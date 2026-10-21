import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import SupportAccessView from '../src/features/workspace/views/SupportAccessView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'
import { authStore } from '../src/features/auth/authStore'
import { supportAccessApiAdapter } from '../src/features/workspace/authorizationSupportAdapters'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return { platformAuthStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn(), login: vi.fn(), verifyMfa: vi.fn(), logout: vi.fn() }) }
})
vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const pending = { id: 'request-1', reason: '排障验收', requested_actions: ['members.read'], requested_resource_scope: {}, decision: 'pending' as const, expires_at: 'later', version: 1, decided_by: null }
const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(SupportAccessView, { global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}
function button(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find(item => item.text() === text)!
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(platformAuthStore, { status: 'unknown', session: undefined })
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(platformAuthStore.initialize).mockImplementation(async () => { Object.assign(platformAuthStore, { status: 'authenticated', session: { permissions: ['platform.support.request'] } }) })
  vi.mocked(authStore.initialize).mockImplementation(async () => { Object.assign(authStore, { status: 'authenticated', session: { permissions: ['support.approve', 'support.requests.read'] } }) })
  Object.assign(supportAccessApiAdapter, { requests: [], error: undefined, state: 'idle', latestGrantId: undefined, session: undefined })
  vi.spyOn(api, 'listSupportAccessRequests').mockResolvedValue({ data: [pending], page: { limit: 20, next_cursor: null }, trace_id: 'list-trace' })
})
afterEach(() => { wrappers.splice(0).forEach(wrapper => wrapper.unmount()) })

describe('support access page session recovery', () => {
  it('restores a P Cookie on direct navigation and shows the request form', async () => {
    const wrapper = render()
    await flushPromises()
    expect(platformAuthStore.initialize).toHaveBeenCalled()
    expect(button(wrapper, '提交支持申请')).toBeDefined()
    expect(wrapper.find('#support-tenant-id').exists()).toBe(true)
    expect(authStore.initialize).toHaveBeenCalled()
  })

  it('offers platform login on this page when only M is authenticated', async () => {
    vi.mocked(platformAuthStore.initialize).mockImplementation(async () => { Object.assign(platformAuthStore, { status: 'unauthenticated' }) })
    const wrapper = render()
    await flushPromises()
    expect(button(wrapper, '平台登录')).toBeDefined()
    expect(button(wrapper, '批准')).toBeDefined()
    expect(button(wrapper, '提交支持申请')).toBeUndefined()
  })

  it('shows API failures instead of presenting an empty successful list', async () => {
    vi.spyOn(api, 'listSupportAccessRequests').mockRejectedValue(new ApiError('INTERNAL', '后端测试错误', 500, null, 'trace-failure'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('后端测试错误')
    expect(wrapper.text()).toContain('trace-failure')
    expect(button(wrapper, '刷新审批列表')).toBeDefined()
  })

  it('accepts an explicit tenant and grant to create S without an in-memory approval', async () => {
    const create = vi.spyOn(api, 'createSupportSession').mockResolvedValue({ data: { support_session_id: 's-1', grant_id: 'grant-1', tenant_code: 'acme', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later' }, trace_id: 'session' })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('#support-grant-id').exists()).toBe(true)
    await wrapper.find('#support-tenant-id').setValue('tenant-1')
    await wrapper.find('#support-grant-id').setValue('grant-1')
    await wrapper.findAll('form').at(-1)!.trigger('submit')
    await flushPromises()
    expect(create).toHaveBeenCalledWith('tenant-1', { grant_id: 'grant-1' })
  })

  it('submits a request, approves it, reloads its decision and exposes the returned grant', async () => {
    const create = vi.spyOn(api, 'createSupportAccessRequest').mockResolvedValue({ data: pending, trace_id: 'created' })
    const approve = vi.spyOn(api, 'approveSupportAccessRequest').mockResolvedValue({ data: { id: 'grant-approved', allowed_actions: ['members.read'], resource_scope: {}, expires_at: 'later', revoked_at: null }, trace_id: 'approved' })
    const wrapper = render()
    await flushPromises()
    await wrapper.find('#support-tenant-id').setValue('tenant-1')
    await wrapper.find('#support-reason').setValue('人工验收')
    await wrapper.find('#support-actions').setValue('members.read')
    await wrapper.findAll('form')[0]!.trigger('submit')
    await flushPromises()
    expect(create).toHaveBeenCalledWith('tenant-1', expect.objectContaining({ reason: '人工验收', requested_actions: ['members.read'], requested_resource_scope: {} }), expect.stringContaining('support-request-'))
    vi.spyOn(api, 'listSupportAccessRequests').mockResolvedValue({ data: [{ ...pending, decision: 'approved', version: 2 }], page: { limit: 20, next_cursor: null }, trace_id: 'updated' })
    await button(wrapper, '批准').trigger('click')
    await flushPromises()
    expect(approve).toHaveBeenCalledWith('request-1', expect.objectContaining({ allowed_actions: ['members.read'] }), 1, expect.stringContaining('support-approve-'))
    expect((wrapper.find('#support-grant-id').element as HTMLInputElement).value).toBe('grant-approved')
    expect(button(wrapper, '批准')).toBeUndefined()
  })

  it('blocks malformed resource JSON locally and shows the validation error', async () => {
    const create = vi.spyOn(api, 'createSupportAccessRequest')
    const wrapper = render()
    await flushPromises()
    await wrapper.find('#support-tenant-id').setValue('tenant-1')
    await wrapper.find('#support-reason').setValue('人工验收')
    await wrapper.find('#support-scope').setValue('{bad')
    await wrapper.findAll('form')[0]!.trigger('submit')
    await flushPromises()
    expect(create).not.toHaveBeenCalled()
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
  })

  it('recovers from a list error after the user retries', async () => {
    vi.spyOn(api, 'listSupportAccessRequests').mockRejectedValueOnce(new ApiError('INTERNAL', '暂不可用', 500)).mockResolvedValue({ data: [pending], page: { limit: 20, next_cursor: null }, trace_id: 'retry' })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('暂不可用')
    await button(wrapper, '刷新审批列表').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('暂不可用')
    expect(wrapper.text()).toContain('排障验收')
  })
})
