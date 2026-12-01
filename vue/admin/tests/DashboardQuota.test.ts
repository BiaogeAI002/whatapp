import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type QuotaView } from '@wa/api-client'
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

function quota(overrides: Partial<QuotaView> = {}): QuotaView {
  return {
    configured: true,
    metric: 'messages',
    limit: 10,
    reserved: 4,
    consumed: 3,
    remaining: 3,
    period_start: '2026-11-01T00:00:00Z',
    ...overrides,
  }
}

function grant(perms: string[]) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: { permissions: perms, member: { id: 'member-1' } },
    })
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  grant(['tenant.read', 'usage.read'])
  vi.spyOn(api, 'getDashboard').mockResolvedValue({
    data: { status: 'ok', metrics: null, recent_conversations: [], rankings: [], errors: [] },
    trace_id: 'dash',
  } as never)
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('DashboardView 本月消息配额（AC17.05）', () => {
  it('binds remaining from the server instead of limit-consumed', async () => {
    vi.spyOn(api, 'getQuota').mockResolvedValue({ data: quota({ limit: 10, reserved: 4, consumed: 3, remaining: 3 }), trace_id: 'q' } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('3')
    expect(wrapper.find('[data-test="quota-limit"]').text()).toBe('10')
    expect(wrapper.find('[data-test="quota-reserved"]').text()).toBe('4')
    expect(wrapper.find('[data-test="quota-consumed"]').text()).toBe('3')
    expect(wrapper.find('[data-test="quota-period"]').text()).toBe('2026-11')
  })

  it('keeps a negative remaining exactly as served, without clamping', async () => {
    vi.spyOn(api, 'getQuota').mockResolvedValue({ data: quota({ limit: 10, remaining: -2 }), trace_id: 'q' } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('-2')
  })

  it('shows the configured limit and remaining=limit when no usage has been recorded', async () => {
    vi.spyOn(api, 'getQuota').mockResolvedValue({
      data: quota({ configured: true, limit: 50, reserved: 0, consumed: 0, remaining: 50 }),
      trace_id: 'q',
    } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-limit"]').text()).toBe('50')
    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('50')
    expect(wrapper.find('[data-test="quota-limit"]').text()).not.toBe('未配置')
    expect(wrapper.find('[data-test="quota-remaining"]').text()).not.toBe('未配置')
  })

  it('shows 未配置 for limit/remaining when configured=false and never 0/∞/不限', async () => {
    vi.spyOn(api, 'getQuota').mockResolvedValue({
      data: quota({ configured: false, limit: 0, reserved: 0, consumed: 0, remaining: 0 }),
      trace_id: 'q',
    } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-limit"]').text()).toBe('未配置')
    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('未配置')
    expect(wrapper.find('[data-test="quota-reserved"]').text()).toBe('0')
    expect(wrapper.find('[data-test="quota-consumed"]').text()).toBe('0')
    const panel = wrapper.find('.quota-panel').text()
    expect(panel).not.toContain('∞')
    expect(panel).not.toContain('不限')
  })

  it('shows a loading skeleton while the quota request is in flight', async () => {
    let release!: (value: unknown) => void
    vi.spyOn(api, 'getQuota').mockReturnValue(new Promise(resolve => { release = resolve }) as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-loading"]').exists()).toBe(true)
    release({ data: quota(), trace_id: 'q' })
    await flushPromises()
    expect(wrapper.find('[data-test="quota-loading"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('3')
  })

  it('clears stale values on failure and offers retry', async () => {
    const wrapper = render()
    vi.spyOn(api, 'getQuota')
    vi.mocked(api.getQuota).mockResolvedValueOnce({ data: quota({ remaining: 9 }), trace_id: 'ok' } as never)
    await flushPromises()
    expect(wrapper.find('[data-test="quota-remaining"]').text()).toBe('9')

    // 同一实例再拉一次并失败：旧值必须从 DOM 消失，且出现错误与重试。
    vi.mocked(api.getQuota).mockRejectedValueOnce(new ApiError('INTERNAL', '配额服务不可用', 500))
    await wrapper.find('[data-test="quota-refresh"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="quota-values"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="quota-remaining"]').exists()).toBe(false)
    expect(wrapper.find('.quota-panel').text()).not.toContain('9')
    expect(wrapper.find('[data-test="quota-error"]').text()).toContain('HTTP 500 · INTERNAL')
    expect(wrapper.find('[data-test="quota-retry"]').exists()).toBe(true)
  })

  it('does not render the block without usage.read, and shows 无权限 on 403', async () => {
    grant(['tenant.read'])
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('.quota-panel').exists()).toBe(false)

    grant(['tenant.read', 'usage.read'])
    vi.spyOn(api, 'getQuota')
    vi.mocked(api.getQuota).mockRejectedValueOnce(new ApiError('FORBIDDEN', '权限已撤销', 403))
    const forbidden = render()
    await flushPromises()
    expect(forbidden.find('[data-test="quota-forbidden"]').text()).toContain('无权限')
    expect(forbidden.find('[data-test="quota-values"]').exists()).toBe(false)
  })
})
