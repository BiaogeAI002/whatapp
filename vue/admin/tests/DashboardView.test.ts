import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import DashboardView from '../src/app/layout/DashboardView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(DashboardView, { global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions: ['tenant.read'] } })
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('DashboardView', () => {
  it('shows explicit partial sources instead of placeholder KPI numbers', async () => {
    vi.spyOn(api, 'getDashboard').mockResolvedValue({
      data: {
        status: 'partial',
        metrics: null,
        recent_conversations: [],
        rankings: [],
        errors: [
          { source: 'metrics', code: 'SOURCE_NOT_READY' },
          { source: 'recent_conversations', code: 'SOURCE_NOT_READY' },
          { source: 'rankings', code: 'SOURCE_NOT_READY' },
        ],
      },
      trace_id: 'trace-dash',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('数据源未接入')
    expect(wrapper.text()).toContain('metrics')
    expect(wrapper.text()).toContain('recent_conversations')
    expect(wrapper.text()).toContain('rankings')
    expect(wrapper.text()).not.toContain('会话数：0')
  })

  it('surfaces auth failures without local demo fallback', async () => {
    vi.spyOn(api, 'getDashboard').mockRejectedValue(new ApiError('FORBIDDEN', '权限不足', 403, null, 'trace-403'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('HTTP 403')
    expect(wrapper.text()).toContain('权限不足')
  })
})
