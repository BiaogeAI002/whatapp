import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type ApiRequestView,
  type ApiUsageView,
} from '@wa/api-client'
import ApiRequestsView from '../src/features/workspace/views/ApiRequestsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const requests: ApiRequestView[] = [{
  id: 'request-1',
  api_key_id: 'key-1',
  actor_id: 'key-1',
  route: '/api/v1/connections',
  method: 'GET',
  status_code: 200,
  duration_ms: 12,
  trace_id: 'trace-ok',
  created_at: '2026-10-23T08:00:00Z',
}, {
  id: 'request-2',
  api_key_id: 'key-1',
  actor_id: 'key-1',
  route: '/api/v1/connections',
  method: 'GET',
  status_code: 500,
  duration_ms: 48,
  trace_id: 'trace-failed',
  created_at: '2026-10-23T08:01:00Z',
}]

const usage: ApiUsageView = {
  from: '2026-10-23T00:00:00Z',
  to: '2026-10-23T23:59:59Z',
  group_by: 'route',
  totals: {
    request_count: 2,
    success_count: 1,
    client_error_count: 0,
    server_error_count: 1,
    other_count: 0,
    success_rate: 0.5,
    average_duration_ms: 30,
    max_duration_ms: 48,
  },
  groups: [{
    group_key: '/api/v1/connections',
    request_count: 2,
    success_count: 1,
    client_error_count: 0,
    server_error_count: 1,
    other_count: 0,
    success_rate: 0.5,
    average_duration_ms: 30,
    max_duration_ms: 48,
  }],
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ApiRequestsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: ['api_requests.read', 'api_usage.read', 'api_keys.read'],
      },
    })
  })
  vi.spyOn(api, 'listApiRequests').mockResolvedValue({
    data: requests,
    page: { limit: 20, next_cursor: 'next-page' },
    trace_id: 'request-list',
  })
  vi.spyOn(api, 'getApiUsage').mockResolvedValue({
    data: usage,
    trace_id: 'usage',
  })
  vi.spyOn(api, 'listApiKeys').mockResolvedValue({
    data: [],
    page: { limit: 100, next_cursor: null },
    trace_id: 'keys',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ApiRequestsView', () => {
  it('renders request details and real usage metrics', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listApiRequests).toHaveBeenCalledWith(expect.objectContaining({ limit: 20 }))
    expect(api.getApiUsage).toHaveBeenCalledWith(expect.objectContaining({
      group_by: 'route',
      limit: 10,
    }))
    expect(wrapper.text()).toContain('/api/v1/connections')
    expect(wrapper.text()).toContain('trace-ok')
    expect(wrapper.text()).toContain('trace-failed')
    expect(wrapper.text()).toContain('50%')
    expect(wrapper.text()).toContain('30 ms')
  })

  it('keeps request rows when usage permission is absent', async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['api_requests.read'] },
    })
    vi.mocked(authStore.initialize).mockResolvedValue()
    const wrapper = render()
    await flushPromises()

    expect(api.listApiRequests).toHaveBeenCalled()
    expect(api.getApiUsage).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('trace-ok')
    expect(wrapper.text()).toContain('缺少 api_usage.read 权限')
  })

  it('loads usage independently when request-detail permission is absent', async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['api_usage.read'] },
    })
    vi.mocked(authStore.initialize).mockResolvedValue()
    const wrapper = render()
    await flushPromises()
    await flushPromises()

    expect(api.listApiRequests).not.toHaveBeenCalled()
    expect(api.getApiUsage).toHaveBeenCalled()
    expect(api.getApiUsage).toHaveBeenCalledWith(expect.objectContaining({ group_by: 'route' }))
    expect(wrapper.text()).toContain('缺少 api_requests.read 权限')
    expect(wrapper.text()).toContain('50%')
    expect(wrapper.text()).not.toContain('Actor ID')
    expect(wrapper.text()).not.toContain('按 Actor')
  })

  it('switches usage grouping and exposes API errors with trace ids', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.getApiUsage).mockResolvedValueOnce({
      data: { ...usage, group_by: 'actor' },
      trace_id: 'usage-actor',
    })

    const actor = wrapper.findAll('button').find(button => button.text() === '按 Actor')
    await actor!.trigger('click')
    await flushPromises()
    expect(api.getApiUsage).toHaveBeenLastCalledWith(expect.objectContaining({
      group_by: 'actor',
    }))

    vi.mocked(api.listApiRequests).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-denied'),
    )
    const refresh = wrapper.findAll('button').find(button => button.text() === '刷新')
    await refresh!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('trace_id=trace-denied')
  })

  it('loads the next cursor page', async () => {
    const wrapper = render()
    await flushPromises()
    const next = wrapper.findAll('button').find(button => button.text() === '下一页')
    await next!.trigger('click')
    await flushPromises()
    expect(api.listApiRequests).toHaveBeenLastCalledWith(expect.objectContaining({
      cursor: 'next-page',
    }))
  })
})
