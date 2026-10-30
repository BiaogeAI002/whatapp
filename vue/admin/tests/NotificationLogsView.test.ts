import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api, type NotificationLogView } from '@wa/api-client'
import NotificationLogsView from '../src/features/workspace/views/NotificationLogsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return {
    authStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const failed: NotificationLogView = {
  id: '70000000-0000-4000-8000-000000000001',
  kind: 'member_invitation',
  channel: 'email',
  destination_masked: 'm***@example.com',
  status: 'failed',
  attempt_count: 2,
  retryable: true,
  next_attempt_at: null,
  provider_id: null,
  last_error_code: 'SMTP_UNAVAILABLE',
  created_at: '2026-10-29T10:00:00Z',
  updated_at: '2026-10-29T10:01:00Z',
  version: 2,
  attempts: [
    {
      attempt_no: 2,
      outcome: 'failed',
      provider_id: null,
      error_code: 'SMTP_UNAVAILABLE',
      trace_id: 'trace-notification-failed',
      created_at: '2026-10-29T10:01:00Z',
    },
  ],
}

const unknown: NotificationLogView = {
  ...failed,
  id: '70000000-0000-4000-8000-000000000002',
  destination_masked: 'o***@example.com',
  status: 'unknown',
  retryable: false,
  last_error_code: 'SMTP_RESULT_UNKNOWN',
  version: 3,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(NotificationLogsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function authenticate(permissions = ['notifications.read', 'notifications.retry']) {
  Object.assign(authStore, {
    status: 'authenticated',
    session: {
      permissions,
      member: { id: 'member-notification' },
    },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'authenticated', session: undefined })
  authenticate()
  vi.spyOn(api, 'listNotificationLogs').mockResolvedValue({
    data: [failed, unknown],
    page: { limit: 20, next_cursor: null },
    trace_id: 'notification-list',
  })
  vi.spyOn(api, 'retryNotification').mockResolvedValue({
    data: { ...failed, status: 'pending', version: 3 },
    trace_id: 'notification-retry',
  })
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('NotificationLogsView', () => {
  it('renders real notification facts and only retries explicit failed rows', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listNotificationLogs).toHaveBeenCalledWith({ limit: 20 })
    expect(wrapper.text()).toContain('F21.01-D · connected')
    expect(wrapper.text()).toContain('m***@example.com')
    expect(wrapper.text()).toContain('SMTP_UNAVAILABLE')
    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('trace-notification-failed')
    const retryButtons = wrapper.findAll('button').filter(button => button.text() === '受控重试')
    expect(retryButtons).toHaveLength(1)
  })

  it('submits retry with CAS, idempotency and refreshes server state', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '详情')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '受控重试')!.trigger('click')
    await flushPromises()

    expect(api.retryNotification).toHaveBeenCalledWith(
      failed.id,
      2,
      expect.stringMatching(/^notification-retry-/),
    )
    expect(api.listNotificationLogs).toHaveBeenCalledTimes(2)
  })

  it('does not call the API without notifications.read', async () => {
    authenticate([])
    const wrapper = render()
    await flushPromises()

    expect(api.listNotificationLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 notifications.read 权限')
  })

  it('shows backend trace errors without demo fallback', async () => {
    vi.mocked(api.listNotificationLogs).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-notification-denied'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-notification-denied',
    )
  })
})
