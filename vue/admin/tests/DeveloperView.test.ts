import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ConnectionView, type JobView } from '@wa/api-client'
import DeveloperView from '../src/features/workspace/views/DeveloperView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const connection: ConnectionView = {
  id: 'connection-1', name: 'Main', provider: 'evolution',
  provider_config_id: 'provider-1', organization_ids: [], phone_e164: null,
  status: 'active', note: null, authorized_at: '2026-10-30T00:00:00Z',
  last_checked_at: null, last_error_code: null, version: 1,
}

function job(status: JobView['status'], version: number): JobView {
  return {
    id: 'job-1', kind: 'api_test_read_connection', status, processed: status === 'succeeded' ? 1 : 0,
    succeeded: status === 'succeeded' ? 1 : 0, failed: 0,
    resource: { type: 'connection', id: connection.id, url: `/api/v1/connections/${connection.id}` },
    result_resource: status === 'succeeded' ? { type: 'connection', id: connection.id, url: null } : null,
    error_code: null, created_at: '2026-10-30T00:00:00Z', status_url: '/api/v1/jobs/job-1', version,
    retry_of_job_id: null, cancel_requested_at: null,
  }
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(DeveloperView, { attachTo: document.body, global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['api_keys.read', 'connections.read'] },
    })
  })
  vi.spyOn(api, 'listConnections').mockResolvedValue({
    data: [connection], page: { limit: 100, next_cursor: null }, trace_id: 'connections',
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))
afterEach(() => vi.useRealTimers())

describe('DeveloperView', () => {
  it('hides downloads and Job controls without api_keys.read', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, { status: 'authenticated', session: { permissions: ['connections.read'] } })
    })
    const wrapper = render()
    await flushPromises()

    const buttons = wrapper.findAll('button').map(item => item.text())
    expect(buttons).not.toContain('下载 API 契约')
    expect(buttons).not.toContain('运行只读测试')
    expect(wrapper.text()).toContain('缺少 api_keys.read 权限')
  })

  it('starts and polls the fixed read_connection Job', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'createApiTest').mockResolvedValue({ data: job('pending', 1), trace_id: 'created' })
    vi.spyOn(api, 'getJob').mockResolvedValue({ data: job('succeeded', 2), trace_id: 'done' })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(item => item.text() === '运行只读测试')!.trigger('click')
    await flushPromises()
    expect(api.createApiTest).toHaveBeenCalledWith({
      connection_id: 'connection-1', scenario: 'read_connection',
    })
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()

    expect(api.getJob).toHaveBeenCalledWith('job-1')
    expect(document.body.textContent).toContain('succeeded')
    expect(document.body.textContent).not.toContain('sandbox_send')
  })

  it('shows trace_id from API test failures', async () => {
    vi.spyOn(api, 'createApiTest').mockRejectedValue(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-api-test'),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(item => item.text() === '运行只读测试')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-api-test')
  })
})
