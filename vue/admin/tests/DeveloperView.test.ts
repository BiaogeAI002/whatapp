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
  last_checked_at: null,
  last_error_code: null,
  version: 1,
  remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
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
    expect(wrapper.text()).not.toContain('sandbox_send')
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

describe('DeveloperView download, filter and guard branches', () => {
  it('downloads both artifacts, names each link and revokes each object URL', async () => {
    const createObjectUrl = vi.fn()
      .mockReturnValueOnce('blob:specification')
      .mockReturnValueOnce('blob:demo')
    const revoke = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectUrl })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revoke })
    const anchors: HTMLAnchorElement[] = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      anchors.push(this)
    })
    vi.spyOn(api, 'downloadDeveloperSpecification').mockResolvedValue({
      blob: new Blob(['specification']), filename: 'openapi.lock.json',
    })
    vi.spyOn(api, 'downloadDeveloperDemo').mockResolvedValue({
      blob: new Blob(['demo']), filename: 'read-only-demo.json',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(item => item.text() === '下载 API 契约')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(item => item.text() === '下载只读示例')!.trigger('click')
    await flushPromises()

    expect(api.downloadDeveloperSpecification).toHaveBeenCalledTimes(1)
    expect(api.downloadDeveloperDemo).toHaveBeenCalledTimes(1)
    expect(createObjectUrl).toHaveBeenCalledTimes(2)
    expect(revoke.mock.calls.map(call => call[0])).toEqual(['blob:specification', 'blob:demo'])
    expect(anchors.map(anchor => anchor.download)).toEqual(['openapi.lock.json', 'read-only-demo.json'])
  })

  it('shows a download failure with its trace id', async () => {
    vi.spyOn(api, 'downloadDeveloperSpecification').mockRejectedValue(
      new ApiError('FORBIDDEN', '没有下载权限', 403, undefined, 'trace-download'),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(item => item.text() === '下载 API 契约')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('HTTP 403 · FORBIDDEN · 没有下载权限 · trace_id=trace-download')
  })

  it('shows a plain Error message from a failed API test run', async () => {
    vi.spyOn(api, 'createApiTest').mockRejectedValue(new Error('连接读取超时'))
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(item => item.text() === '运行只读测试')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('连接读取超时')
    expect(wrapper.text()).not.toContain('开发者工具操作失败')
  })

  it('falls back for a thrown value that is not an Error', async () => {
    vi.spyOn(api, 'createApiTest').mockRejectedValue('oops')
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(item => item.text() === '运行只读测试')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('开发者工具操作失败')
    expect(wrapper.text()).not.toContain('oops')
  })

  it('does not load connections when the session is not authenticated', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, {
        status: 'unauthenticated',
        session: { permissions: ['api_keys.read', 'connections.read'] },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listConnections).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('Main')
    const runButton = wrapper.findAll('button').find(item => item.text() === '运行只读测试')
    expect(runButton).toBeTruthy()
    expect(runButton!.attributes('disabled')).toBeDefined()
  })

  it('lists only active connections and preselects the first one', async () => {
    vi.mocked(api.listConnections).mockResolvedValue({
      data: [connection, { ...connection, id: 'connection-2', name: 'Paused', status: 'disabled' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'createApiTest').mockResolvedValue({ data: job('succeeded', 1), trace_id: 'created' })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('.el-select__wrapper').trigger('click')
    await flushPromises()
    const labels = Array.from(document.body.querySelectorAll('.el-select-dropdown__item'))
      .map(item => item.textContent)
    expect(labels).toContain('Main')
    expect(labels).not.toContain('Paused')

    await wrapper.findAll('button').find(item => item.text() === '运行只读测试')!.trigger('click')
    await flushPromises()
    expect(api.createApiTest).toHaveBeenCalledWith({
      connection_id: 'connection-1', scenario: 'read_connection',
    })
  })
})
