import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type AuditLogView } from '@wa/api-client'
import AuditLogsView from '../src/features/workspace/views/AuditLogsView.vue'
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

const audit: AuditLogView = {
  id: '40000000-0000-4000-8000-000000000003',
  created_at: '2026-10-20T11:00:00Z',
  actor_type: 'member',
  actor_id: '50000000-0000-4000-8000-000000000001',
  action: 'support_access.approve',
  resource_type: 'support_access_request',
  resource_id: '41000000-0000-4000-8000-000000000003',
  result: 'success',
  trace_id: 'trace-audit',
  redacted_diff: {
    decision: { from: 'pending', to: 'approved' },
    allowed_actions: ['members.read'],
  },
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(AuditLogsView, {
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
        permissions: ['audit.read'],
        member: { id: 'member-audit' },
      },
    })
  })
  vi.spyOn(api, 'listAuditLogs').mockResolvedValue({
    data: [audit],
    page: { limit: 20, next_cursor: null },
    trace_id: 'audit-list',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('AuditLogsView', () => {
  it('renders real tenant audit rows without demo mutations or counts', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listAuditLogs).toHaveBeenCalledWith({ limit: 20 })
    expect(wrapper.text()).toContain('F21.01-A · connected')
    expect(wrapper.text()).toContain('support_access.approve')
    expect(wrapper.text()).toContain(audit.actor_id)
    expect(wrapper.text()).toContain('trace-audit')
    expect(wrapper.text()).toContain('members.read')
    expect(wrapper.text()).not.toContain('租户演示范围')
    const buttonLabels = wrapper.findAll('button').map(button => button.text())
    expect(buttonLabels).not.toEqual(
      expect.arrayContaining(['新建审计日志', '删除', '清空', '导出审计']),
    )
  })

  it('sends exact actor, action, result and time filters and resets cursor', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.listAuditLogs).mockResolvedValueOnce({
      data: [audit],
      page: { limit: 20, next_cursor: 'next-page' },
      trace_id: 'audit-list-page-1',
    })

    await wrapper.find('[aria-label="审计主体 ID"]').setValue(audit.actor_id)
    await wrapper.find('[aria-label="审计动作"]').setValue('support_access.approve')
    wrapper.findComponent({ name: 'ElDatePicker' }).vm.$emit(
      'update:modelValue',
      ['2026-10-01T00:00:00Z', '2026-10-31T23:59:59Z'],
    )
    wrapper.findAllComponents({ name: 'ElSelect' }).at(0)!.vm.$emit('update:modelValue', 'success')
    expect(wrapper.findAll('button').map(button => button.text())).not.toContain('清空')
    await wrapper.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()

    expect(api.listAuditLogs).toHaveBeenLastCalledWith({
      actor: audit.actor_id,
      action: 'support_access.approve',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'success',
      limit: 20,
    })

    vi.mocked(api.listAuditLogs).mockResolvedValueOnce({
      data: [audit],
      page: { limit: 20, next_cursor: null },
      trace_id: 'audit-list-page-2',
    })
    await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    expect(api.listAuditLogs).toHaveBeenLastCalledWith({
      actor: audit.actor_id,
      action: 'support_access.approve',
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'success',
      limit: 20,
      cursor: 'next-page',
    })

    await wrapper.findAll('button').find(button => button.text() === '重置')!.trigger('click')
    await flushPromises()
    expect(api.listAuditLogs).toHaveBeenLastCalledWith({ limit: 20 })
  })

  it('keeps the page empty without audit.read and never calls the API', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: [], member: { id: 'member-audit' } },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listAuditLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 audit.read 权限')
    expect(wrapper.text()).not.toContain('support_access.approve')
  })

  it('shows backend trace errors without falling back to demo data', async () => {
    vi.mocked(api.listAuditLogs).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-audit-denied'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-audit-denied',
    )
    expect(wrapper.text()).not.toContain('role.update')
    expect(wrapper.text()).not.toContain('租户演示范围')
  })

  it('renders an explicit empty state and a 401 trace', async () => {
    vi.mocked(api.listAuditLogs).mockResolvedValueOnce({
      data: [],
      page: { limit: 20, next_cursor: null },
      trace_id: 'audit-empty',
    })
    const empty = render()
    await flushPromises()
    expect(empty.text()).toContain('当前筛选范围没有审计事件')
    empty.unmount()

    vi.mocked(api.listAuditLogs).mockRejectedValueOnce(
      new ApiError('AUTH_REQUIRED', '未认证', 401, undefined, 'trace-audit-401'),
    )
    const unauthorized = render()
    await flushPromises()
    expect(unauthorized.text()).toContain(
      'HTTP 401 · AUTH_REQUIRED · 未认证 · trace_id=trace-audit-401',
    )
  })
})
