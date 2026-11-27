import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ConnectionView } from '@wa/api-client'
import ConnectionsView from '../src/features/workspace/views/ConnectionsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const wrappers: ReturnType<typeof mount>[] = []
function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>(done => { resolve = done })
  return { promise, resolve }
}

function render() {
  const wrapper = mount(ConnectionsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

const connection: ConnectionView = {
  id: 'connection-1',
  name: 'Main',
  provider: 'evolution',
  provider_config_id: 'provider-1',
  organization_ids: [],
  phone_e164: '+86138****5678',
  status: 'active',
  note: null,
  authorized_at: '2026-10-22T00:00:00Z',
  last_checked_at: '2026-10-22T00:04:00Z',
  last_error_code: null,
  version: 3,
}

beforeEach(() => {
  vi.useRealTimers()
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: ['connections.read', 'connections.create', 'connections.update', 'connections.revoke', 'organizations.read'] },
    })
  })
  vi.spyOn(api, 'listProviderConfigs').mockResolvedValue({
    data: [{ id: 'provider-1', name: 'Evolution', provider: 'evolution', enabled: true, secret_configured: true, capabilities: { messaging: 'unverified' } }],
    page: { limit: 20, next_cursor: null },
    trace_id: 'providers',
  })
  vi.spyOn(api, 'listOrganizations').mockResolvedValue({
    data: [{ id: 'org-1', name: 'Support', parent_id: null, kind: 'department', enabled: true, version: 1 }],
    page: { limit: 20, next_cursor: null },
    trace_id: 'organizations',
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))
afterEach(() => vi.useRealTimers())

describe('ConnectionsView', () => {
  it('hides mutation controls for a read-only member', async () => {
    vi.mocked(authStore.initialize).mockImplementationOnce(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['connections.read'] },
      })
    })
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [{ ...connection, status: 'active' }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections-read-only',
    })
    const wrapper = render()
    await flushPromises()
    const buttons = wrapper.findAll('button').map(button => button.text())
    expect(buttons).toContain('详情')
    expect(buttons).not.toContain('新增连接')
    expect(buttons).not.toContain('健康检查')
    expect(buttons).not.toContain('撤销')
    expect(buttons).not.toContain('归档')
    expect(buttons).not.toContain('分配')
  })

  it('renders API05 connections and displays the onboarding QR in a dialog', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [{ ...connection, status: 'pending_authorization', phone_e164: null }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'startConnectionOnboarding').mockResolvedValue({
      data: { intent_id: 'intent-1', connection_id: 'connection-1', status: 'pending_authorization', qr_code: 'data:image/png;base64,qr', expires_at: '2026-10-22T00:05:00Z' },
      trace_id: 'intent',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('Main')
    expect(wrapper.text()).toContain('待扫码')
    expect(wrapper.text()).toContain('分配')
    expect(wrapper.text()).toContain('能力')
    const scan = wrapper.findAll('button').find(button => button.text() === '扫码接入')
    expect(scan).toBeTruthy()
    await scan!.trigger('click')
    await flushPromises()
    expect(api.startConnectionOnboarding).toHaveBeenCalledWith('connection-1', expect.any(String))
    expect(wrapper.find('img[alt="Evolution 二维码"]').attributes('src')).toBe('data:image/png;base64,qr')
  })

  it('opens a read-only detail drawer with truthful capabilities and events', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'getConnectionCapabilities').mockResolvedValue({
      data: {
        whatsapp_business_messaging: 'supported',
        analytics: 'unverified',
        templates: 'unsupported',
      },
      trace_id: 'capabilities',
    })
    vi.spyOn(api, 'listConnectionEvents').mockResolvedValue({
      data: [
        {
          id: 'event-1',
          occurred_at: '2026-10-22T00:04:00Z',
          from_state: 'verifying',
          to_state: 'active',
          reason_code: 'PROVIDER_OPEN',
        },
      ],
      page: { limit: 20, next_cursor: null },
      trace_id: 'events',
    })

    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()

    expect(api.getConnectionCapabilities).toHaveBeenCalledWith('connection-1')
    expect(api.listConnectionEvents).toHaveBeenCalledWith('connection-1', { limit: 20 })
    // 详情在 teleport 的抽屉里：取「本页容器 + 抽屉」文本，不扫整份 body
    const text = wrapper.text() + (document.body.querySelector('.el-drawer')?.textContent ?? '')
    expect(text).toContain('连接详情')
    expect(text).toContain('+86138****5678')
    expect(text).toContain('supported')
    expect(text).toContain('unverified')
    expect(text).toContain('unsupported')
    expect(text).toContain('PROVIDER_OPEN')
    expect(text).toContain('verifying → active')
    expect(text).not.toContain('apikey')
    expect(text).not.toContain('instanceName')
  })

  it('discards a delayed detail response after another connection is opened', async () => {
    const second = { ...connection, id: 'connection-2', name: 'Second' }
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection, second],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    const oldCapabilities = deferred<Awaited<ReturnType<typeof api.getConnectionCapabilities>>>()
    const oldEvents = deferred<Awaited<ReturnType<typeof api.listConnectionEvents>>>()
    vi.spyOn(api, 'getConnectionCapabilities').mockImplementation(async id => {
      if (id === connection.id) return oldCapabilities.promise
      return { data: { analytics: 'supported' }, trace_id: 'capabilities-second' }
    })
    vi.spyOn(api, 'listConnectionEvents').mockImplementation(async id => {
      if (id === connection.id) return oldEvents.promise
      return { data: [], page: { limit: 20, next_cursor: null }, trace_id: 'events-second' }
    })

    const wrapper = render()
    await flushPromises()
    const details = wrapper.findAll('button').filter(button => button.text() === '详情')
    void details[0].trigger('click')
    await flushPromises()
    await details[1].trigger('click')
    await flushPromises()
    oldCapabilities.resolve({
      data: { whatsapp_business_messaging: 'unsupported' },
      trace_id: 'capabilities-first',
    })
    oldEvents.resolve({
      data: [{
        id: 'stale-event', occurred_at: '2026-10-22T00:04:00Z',
        from_state: 'active', to_state: 'degraded', reason_code: 'STALE_A',
      }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'events-first',
    })
    await flushPromises()

    // 详情在 teleport 的抽屉里：取「本页容器 + 抽屉」文本，不扫整份 body
    const text = wrapper.text() + (document.body.querySelector('.el-drawer')?.textContent ?? '')
    expect(text).toContain('Second')
    expect(text).toContain('analytics')
    expect(text).not.toContain('STALE_A')
  })

  it('shows capability trace errors without demo fallback', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'getConnectionCapabilities').mockRejectedValue(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-capability'),
    )
    vi.spyOn(api, 'listConnectionEvents').mockResolvedValue({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'events',
    })

    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()

    // Scope to this page's own detail drawer: other test files also render into
    // document.body (dialogs/drawers are teleported), so a body-wide negative
    // assertion fails by file ordering, not by this page's behaviour.
    const detailDrawer = document.body.querySelector('.el-drawer')
    expect(detailDrawer, 'detail drawer must be rendered').toBeTruthy()
    expect(detailDrawer!.textContent).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-capability',
    )
    expect(detailDrawer!.textContent).not.toContain('演示')
  })

  it('loads older state events with the exact returned cursor', async () => {
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'getConnectionCapabilities').mockResolvedValue({
      data: { whatsapp_business_messaging: 'supported' },
      trace_id: 'capabilities',
    })
    vi.spyOn(api, 'listConnectionEvents')
      .mockResolvedValueOnce({
        data: [
          {
            id: 'event-new',
            occurred_at: '2026-10-22T00:04:00Z',
            from_state: 'verifying',
            to_state: 'active',
            reason_code: 'PROVIDER_OPEN',
          },
        ],
        page: { limit: 20, next_cursor: 'event-page-2' },
        trace_id: 'events-1',
      })
      .mockResolvedValueOnce({
        data: [
          {
            id: 'event-old',
            occurred_at: '2026-10-21T23:00:00Z',
            from_state: null,
            to_state: 'pending_authorization',
            reason_code: 'CREATED',
          },
        ],
        page: { limit: 20, next_cursor: null },
        trace_id: 'events-2',
      })

    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()
    const next = wrapper.findAll('button').find(button => button.text() === '加载更早事件')
    expect(next).toBeTruthy()
    await next!.trigger('click')
    await flushPromises()

    expect(api.listConnectionEvents).toHaveBeenLastCalledWith('connection-1', {
      limit: 20,
      cursor: 'event-page-2',
    })
    expect(document.body.textContent).toContain('CREATED')
    expect(document.body.textContent).toContain('初始 → pending_authorization')
    const timelineText = wrapper.text() + (document.body.querySelector('.el-drawer')?.textContent ?? '')
    expect(timelineText).not.toMatch(/共\s*\d+\s*条/)
  })

  it('polls a health-check Job before refreshing connection facts', async () => {
    vi.useFakeTimers()
    const list = vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'checkConnection').mockResolvedValue({
      data: {
        id: 'job-check-1',
        kind: 'connection_check',
        status: 'pending',
        processed: 0,
        succeeded: 0,
        failed: 0,
        resource: { type: 'connection', id: connection.id, url: null },
        result_resource: null,
        error_code: null,
        created_at: '2026-10-22T00:05:00Z',
        status_url: '/api/v1/jobs/job-check-1',
        version: 1,
      },
      trace_id: 'check',
    })
    const getJob = vi.spyOn(api, 'getJob')
      .mockResolvedValueOnce({
        data: {
          id: 'job-check-1',
          kind: 'connection_check',
          status: 'running',
          processed: 0,
          succeeded: 0,
          failed: 0,
          resource: { type: 'connection', id: connection.id, url: null },
          result_resource: null,
          error_code: null,
          created_at: '2026-10-22T00:05:00Z',
          status_url: '/api/v1/jobs/job-check-1',
          version: 2,
        },
        trace_id: 'job-running',
      })
      .mockResolvedValueOnce({
        data: {
          id: 'job-check-1',
          kind: 'connection_check',
          status: 'succeeded',
          processed: 1,
          succeeded: 1,
          failed: 0,
          resource: { type: 'connection', id: connection.id, url: null },
          result_resource: null,
          error_code: null,
          created_at: '2026-10-22T00:05:00Z',
          status_url: '/api/v1/jobs/job-check-1',
          version: 3,
        },
        trace_id: 'job-succeeded',
      })

    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '健康检查')!.trigger('click')
    await flushPromises()

    expect(api.checkConnection).toHaveBeenCalledWith('connection-1', expect.any(String))
    expect(getJob).not.toHaveBeenCalled()
    expect(list).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(getJob).toHaveBeenCalledWith('job-check-1')
    expect(list).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()
    expect(list).toHaveBeenCalledTimes(2)
  })

  it('does not replace the open detail when another connection health-check finishes', async () => {
    vi.useFakeTimers()
    const second = { ...connection, id: 'connection-2', name: 'Second' }
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection, second],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'getConnectionCapabilities').mockResolvedValue({
      data: { analytics: 'supported' }, trace_id: 'capabilities',
    })
    vi.spyOn(api, 'listConnectionEvents').mockResolvedValue({
      data: [], page: { limit: 20, next_cursor: null }, trace_id: 'events',
    })
    vi.spyOn(api, 'checkConnection').mockResolvedValue({
      data: {
        id: 'job-check-a', kind: 'connection_check', status: 'pending',
        processed: 0, succeeded: 0, failed: 0,
        resource: { type: 'connection', id: connection.id, url: null },
        result_resource: null, error_code: null,
        created_at: '2026-10-22T00:05:00Z',
        status_url: '/api/v1/jobs/job-check-a', version: 1,
      },
      trace_id: 'check',
    })
    vi.spyOn(api, 'getJob').mockResolvedValue({
      data: {
        id: 'job-check-a', kind: 'connection_check', status: 'succeeded',
        processed: 1, succeeded: 1, failed: 0,
        resource: { type: 'connection', id: connection.id, url: null },
        result_resource: null, error_code: null,
        created_at: '2026-10-22T00:05:00Z',
        status_url: '/api/v1/jobs/job-check-a', version: 2,
      },
      trace_id: 'job',
    })

    const wrapper = render()
    await flushPromises()
    const healthButtons = wrapper.findAll('button').filter(button => button.text() === '健康检查')
    const detailButtons = wrapper.findAll('button').filter(button => button.text() === '详情')
    void healthButtons[0].trigger('click')
    await flushPromises()
    await detailButtons[1].trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()

    expect(document.body.textContent).toContain('Second')
    expect(api.getConnectionCapabilities).toHaveBeenLastCalledWith('connection-2')
  })

  it('shows failed health-check state without claiming readiness', async () => {
    vi.useFakeTimers()
    vi.spyOn(api, 'listConnections').mockResolvedValue({
      data: [connection],
      page: { limit: 20, next_cursor: null },
      trace_id: 'connections',
    })
    vi.spyOn(api, 'checkConnection').mockResolvedValue({
      data: {
        id: 'job-check-failed',
        kind: 'connection_check',
        status: 'pending',
        processed: 0,
        succeeded: 0,
        failed: 0,
        resource: { type: 'connection', id: connection.id, url: null },
        result_resource: null,
        error_code: null,
        created_at: '2026-10-22T00:05:00Z',
        status_url: '/api/v1/jobs/job-check-failed',
        version: 1,
      },
      trace_id: 'check',
    })
    vi.spyOn(api, 'getJob').mockResolvedValue({
      data: {
        id: 'job-check-failed',
        kind: 'connection_check',
        status: 'failed',
        processed: 1,
        succeeded: 0,
        failed: 1,
        resource: { type: 'connection', id: connection.id, url: null },
        result_resource: null,
        error_code: 'PROVIDER_RETRY_EXHAUSTED',
        created_at: '2026-10-22T00:05:00Z',
        status_url: '/api/v1/jobs/job-check-failed',
        version: 2,
      },
      trace_id: 'job-failed',
    })

    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '健康检查')!.trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(1000)
    await flushPromises()

    expect(document.body.textContent).toContain('PROVIDER_RETRY_EXHAUSTED')
    expect(wrapper.text()).not.toContain('健康检查成功')
  })
})
