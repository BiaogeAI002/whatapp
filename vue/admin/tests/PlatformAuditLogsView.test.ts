import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type PlatformAuditLogView,
} from '@wa/api-client'
import PlatformAuditLogsView from '../src/features/workspace/views/PlatformAuditLogsView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return {
    platformAuthStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const event: PlatformAuditLogView = {
  id: '40000000-0000-4000-8000-000000000004',
  created_at: '2026-10-29T10:00:00Z',
  actor_type: 'system',
  actor_id: null,
  action: 'auth.login_failed',
  target_tenant_id: '10000000-0000-4000-8000-000000000001',
  resource_type: 'auth',
  resource_id: null,
  result: 'failure',
  trace_id: 'trace-platform-auth-failure',
  redacted_metadata: {
    realm: 'tenant',
    stage: 'password',
    reason: 'invalid_password',
  },
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(PlatformAuditLogsView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: {
        PlatformAuthPanel: {
          template: '<button data-test="platform-login">平台登录</button>',
        },
      },
    },
  })
  wrappers.push(wrapper)
  return wrapper
}

function authenticate(permissions = ['platform.audit.read']) {
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: {
      platform_member_id: '50000000-0000-4000-8000-000000000001',
      display_name: '审计员',
      permissions,
      authz_version: 1,
      expires_at: '2026-10-30T10:00:00Z',
    },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: undefined,
  })
  authenticate()
  vi.spyOn(api, 'listPlatformAuditLogs').mockResolvedValue({
    data: [event],
    page: { limit: 20, next_cursor: null },
    trace_id: 'platform-audit-list',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('PlatformAuditLogsView', () => {
  it('renders P-only authentication failures without mutation actions', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformAuditLogs).toHaveBeenCalledWith({
      result: 'failure',
      limit: 20,
    })
    expect(wrapper.text()).toContain('F21.01-C · connected')
    expect(wrapper.text()).toContain('auth.login_failed')
    expect(wrapper.text()).toContain('invalid_password')
    expect(wrapper.text()).toContain('trace-platform-auth-failure')
    const buttonLabels = wrapper.findAll('button').map(button => button.text())
    expect(buttonLabels).not.toEqual(
      expect.arrayContaining(['删除', '清空', '导出审计', '重试登录']),
    )
  })

  it('requires a platform session and never calls the P API without one', async () => {
    Object.assign(platformAuthStore, {
      status: 'unauthenticated',
      session: undefined,
    })
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformAuditLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请先建立平台 P 会话')
    expect(wrapper.text()).toContain('平台登录')
    expect(wrapper.text()).not.toContain('auth.login_failed')
  })

  it('keeps the page empty without platform.audit.read', async () => {
    authenticate([])
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformAuditLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 platform.audit.read 权限')
    expect(wrapper.text()).not.toContain('auth.login_failed')
  })

  it('sends exact filters and resumes with the bound cursor', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.listPlatformAuditLogs).mockResolvedValueOnce({
      data: [event],
      page: { limit: 20, next_cursor: 'platform-page-2' },
      trace_id: 'platform-audit-page-1',
    })

    wrapper.findAllComponents({ name: 'ElSelect' }).at(0)!.vm.$emit(
      'update:modelValue',
      'auth.mfa_failed',
    )
    await wrapper.find('[aria-label="目标租户 ID"]').setValue(event.target_tenant_id)
    wrapper.findComponent({ name: 'ElDatePicker' }).vm.$emit(
      'update:modelValue',
      ['2026-10-01T00:00:00Z', '2026-10-31T23:59:59Z'],
    )
    wrapper.findAllComponents({ name: 'ElSelect' }).at(1)!.vm.$emit(
      'update:modelValue',
      'failure',
    )
    await wrapper.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()

    expect(api.listPlatformAuditLogs).toHaveBeenLastCalledWith({
      action: 'auth.mfa_failed',
      target_tenant_id: event.target_tenant_id,
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'failure',
      limit: 20,
    })

    vi.mocked(api.listPlatformAuditLogs).mockResolvedValueOnce({
      data: [event],
      page: { limit: 20, next_cursor: null },
      trace_id: 'platform-audit-page-2',
    })
    await wrapper.findAll('button').find(button => button.text() === '下一页')!.trigger('click')
    await flushPromises()
    expect(api.listPlatformAuditLogs).toHaveBeenLastCalledWith({
      action: 'auth.mfa_failed',
      target_tenant_id: event.target_tenant_id,
      from: '2026-10-01T00:00:00Z',
      to: '2026-10-31T23:59:59Z',
      result: 'failure',
      limit: 20,
      cursor: 'platform-page-2',
    })
  })

  it('shows backend trace errors without demo fallback', async () => {
    vi.mocked(api.listPlatformAuditLogs).mockRejectedValueOnce(
      new ApiError(
        'FORBIDDEN',
        '权限不足',
        403,
        undefined,
        'trace-platform-denied',
      ),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-platform-denied',
    )
    expect(wrapper.text()).not.toContain('auth.login_failed')
  })
})
