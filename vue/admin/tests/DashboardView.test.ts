import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import DashboardView from '../src/app/layout/DashboardView.vue'
import { authStore } from '../src/features/auth/authStore'
import { groups, pages } from '../src/features/workspace/catalog'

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
    expect(wrapper.text()).toContain('· trace_id=trace-403')
  })

  it('shows no source warning when the dashboard reports ok', async () => {
    vi.spyOn(api, 'getDashboard').mockResolvedValue({
      data: { status: 'ok', metrics: null, recent_conversations: [], rankings: [], errors: [] },
      trace_id: 'trace-ok',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).not.toContain('数据源未接入')
    expect(wrapper.findAll('.el-alert--warning')).toHaveLength(0)
    expect(wrapper.findAll('.el-alert--error')).toHaveLength(0)
    const compact = wrapper.text().replace(/\s+/g, '')
    expect(compact).toContain(`功能分组${groups.length}`)
    expect(compact).toContain(`页面入口${pages.length}`)
  })

  it('falls back to the plain Error message when the dashboard call fails without an ApiError', async () => {
    vi.spyOn(api, 'getDashboard').mockRejectedValue(new Error('工作台聚合超时'))
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('工作台聚合超时')
    expect(wrapper.text()).not.toContain('工作台 API 读取失败。')
    expect(wrapper.findAll('.el-alert--error')).toHaveLength(1)
  })

  it('falls back to a generic message for a non-Error rejection', async () => {
    vi.spyOn(api, 'getDashboard').mockRejectedValue('oops')
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('工作台 API 读取失败。')
    expect(wrapper.text()).not.toContain('oops')
  })

  it('does not request the dashboard or render alerts when the session is not authenticated', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    const dashboard = vi.spyOn(api, 'getDashboard')
    const wrapper = render()
    await flushPromises()

    expect(dashboard).not.toHaveBeenCalled()
    expect(wrapper.find('.el-alert--warning').exists()).toBe(false)
    expect(wrapper.find('.el-alert--error').exists()).toBe(false)
  })

  it('renders neither partial nor error alert for a healthy dashboard', async () => {
    vi.spyOn(api, 'getDashboard').mockResolvedValue({
      data: { status: 'ok', metrics: null, recent_conversations: [], rankings: [], errors: [] },
      trace_id: 'trace-ok',
    } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('.el-alert--warning').exists()).toBe(false)
    expect(wrapper.find('.el-alert--error').exists()).toBe(false)
    expect(wrapper.text()).toContain('工作台概览')
  })
})
