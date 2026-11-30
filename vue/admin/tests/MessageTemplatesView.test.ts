import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ConnectionView, type MessageTemplateView } from '@wa/api-client'
import MessageTemplatesView from '../src/features/workspace/views/MessageTemplatesView.vue'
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

const connection: ConnectionView = {
  id: 'connection-1',
  name: 'Main number',
  provider: 'evolution',
  provider_config_id: 'provider-1',
  organization_ids: [],
  phone_e164: '+8613812345678',
  status: 'active',
  note: null,
  authorized_at: '2026-11-03T00:00:00Z',
  last_checked_at: '2026-11-03T00:00:00Z',
  last_error_code: null,
  remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
  version: 1,
}

const approved: MessageTemplateView = {
  id: 'template-approved',
  connection_id: connection.id,
  name: 'Approved welcome',
  locale: 'zh-CN',
  template_version: 3,
  approval: 'approved',
  body_schema: {
    variables: {
      customer_name: { required: true },
      order_id: { required: false },
    },
  },
  version: 2,
}

const rejected: MessageTemplateView = {
  ...approved,
  id: 'template-rejected',
  name: 'Rejected promotion',
  approval: 'rejected',
  body_schema: { variables: {} },
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []

function authenticate(
  permissions = ['connections.read', 'message_templates.read', 'message_templates.sync'],
) {
  Object.assign(authStore, {
    status: 'authenticated',
    session: {
      permissions,
      member: { id: 'member-template' },
    },
  })
}

function render() {
  const wrapper = mount(MessageTemplatesView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'authenticated', session: undefined })
  authenticate()
  vi.spyOn(api, 'listConnections').mockResolvedValue({
    data: [connection],
    page: { limit: 100, next_cursor: null },
    trace_id: 'connections',
  })
  vi.spyOn(api, 'listMessageTemplates').mockResolvedValue({
    data: [approved, rejected],
    page: { limit: 20, next_cursor: null },
    trace_id: 'templates',
  })
  vi.spyOn(api, 'syncMessageTemplates').mockResolvedValue({
    data: {
      id: 'job-template-sync',
      kind: 'message_template_sync',
      status: 'failed',
      processed: 1,
      succeeded: 0,
      failed: 1,
      resource: { type: 'connection', id: connection.id, url: null },
      result_resource: null,
      error_code: 'PROVIDER_CAPABILITY_UNSUPPORTED',
      created_at: '2026-11-03T00:00:00Z',
      status_url: '/api/v1/jobs/job-template-sync',
      version: 1,
    },
    trace_id: 'sync',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('MessageTemplatesView', () => {
  it('lists real templates with approval, locale, version and variable facts', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listConnections).toHaveBeenCalledWith({ limit: 100 })
    expect(api.listMessageTemplates).toHaveBeenCalledWith({
      connection_id: connection.id,
      approval: undefined,
      locale: undefined,
      limit: 20,
    })
    expect(wrapper.text()).toContain('F11.01-A · connected')
    expect(wrapper.text()).toContain('Approved welcome')
    expect(wrapper.text()).toContain('Rejected promotion')
    expect(wrapper.text()).toContain('已批准')
    expect(wrapper.text()).toContain('已拒绝')
    expect(wrapper.text()).toContain('zh-CN')
    expect(wrapper.text()).toContain('v3')
    expect(wrapper.text()).toContain('customer_name')
    expect(wrapper.text()).toContain('order_id')
    expect(wrapper.text()).toContain('+86****5678')
    expect(wrapper.text()).not.toContain(connection.phone_e164)
    expect(wrapper.text()).not.toContain('计划发送')
    expect(wrapper.text()).not.toContain('立即发送')
  })

  it('surfaces the exact provider sync failure code', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="sync-templates"]').trigger('click')
    await flushPromises()

    expect(api.syncMessageTemplates).toHaveBeenCalledWith(
      connection.id,
      expect.stringMatching(/^message-template-sync-/),
    )
    expect(wrapper.text()).toContain('PROVIDER_CAPABILITY_UNSUPPORTED')
    expect(wrapper.text()).not.toContain('同步成功')
  })

  it('does not call template APIs without message_templates.read', async () => {
    authenticate(['connections.read'])
    const wrapper = render()
    await flushPromises()

    expect(api.listMessageTemplates).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 message_templates.read 权限')
  })

  it('hides sync from read-only members', async () => {
    authenticate(['connections.read', 'message_templates.read'])
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="sync-templates"]').exists()).toBe(false)
  })

  it('renders malformed body schema as no variables instead of failing', async () => {
    vi.mocked(api.listMessageTemplates).mockResolvedValueOnce({
      data: [
        {
          ...approved,
          body_schema: { variables: ['not', 'an', 'object'] },
        },
      ],
      page: { limit: 20, next_cursor: null },
      trace_id: 'templates-malformed',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('Approved welcome')
    expect(wrapper.text()).toContain('无变量')
    expect(wrapper.text()).not.toContain('消息模板读取失败')
  })

  it('shows backend list errors and trace ids without demo fallback', async () => {
    vi.mocked(api.listMessageTemplates).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-template-denied'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-template-denied',
    )
  })
})
