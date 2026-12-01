/**
 * F17.02-A / AC17.05 独立验收：工作台「本月消息配额（只读）」区块。
 *
 * 本文件由 测试QA2 独立编写，不 import 作者用例（vue/admin/tests/DashboardQuota.test.ts）。
 * 网络边界统一拦在 api.request：既验证只调了 GET /api/v1/quota，也验证整页零写请求。
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type QuotaView } from '@wa/api-client'
import DashboardView from '../src/app/layout/DashboardView.vue'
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

interface Call {
  path: string
  method: string
}

let calls: Call[] = []
const mounted: Array<{ unmount: () => void }> = []

const DASHBOARD_OK = {
  data: { status: 'ok', metrics: null, recent_conversations: [], rankings: [], errors: [] },
  trace_id: 'trace-dashboard',
}

function envelope(value: QuotaView) {
  return { data: value, trace_id: 'trace-quota' }
}

function fixture(overrides: Partial<QuotaView> = {}): QuotaView {
  return {
    configured: true,
    metric: 'messages',
    period_start: '2026-12-01T00:00:00.000000Z',
    limit: 10,
    reserved: 4,
    consumed: 3,
    remaining: 3,
    ...overrides,
  }
}

/** 网络边界：记录 path/method，按 handler 返回。 */
function stubApi(handler: (path: string) => Promise<unknown>) {
  calls = []
  vi.spyOn(api, 'request').mockImplementation(((path: string, init?: RequestInit) => {
    calls.push({ path, method: (init?.method ?? 'GET').toUpperCase() })
    return handler(path)
  }) as never)
}

function onlyQuota(value: QuotaView) {
  stubApi(path => (path === '/api/v1/quota' ? Promise.resolve(envelope(value)) : Promise.resolve(DASHBOARD_OK)))
}

function grant(perms: string[] | null) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, perms
      ? { status: 'authenticated', session: { permissions: perms, member: { id: 'member-1' } } }
      : { status: 'unauthenticated', session: undefined })
  })
}

function render(perms: string[] | null = ['tenant.read', 'usage.read']) {
  grant(perms)
  const wrapper = mount(DashboardView, { global: { plugins: [ElementPlus] } })
  mounted.push(wrapper)
  return wrapper
}

const cell = (wrapper: ReturnType<typeof mount>, name: string) =>
  wrapper.get(`[data-test="quota-${name}"]`).text()

const panelText = (wrapper: ReturnType<typeof mount>) => wrapper.get('.quota-panel').text()

const quotaCalls = () => calls.filter(call => call.path === '/api/v1/quota')

beforeEach(() => {
  vi.restoreAllMocks()
  calls = []
  Object.assign(authStore, { status: 'unknown', session: undefined })
})

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  vi.restoreAllMocks()
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('AC17.05 工作台本月消息配额（只读）', () => {
  it('① 有桶：limit/reserved/consumed/remaining 原样绑定服务端，remaining 不是 limit-consumed', async () => {
    onlyQuota(fixture({ limit: 10, reserved: 4, consumed: 3, remaining: 3 }))
    const wrapper = render()
    await flushPromises()

    expect(cell(wrapper, 'limit')).toBe('10')
    expect(cell(wrapper, 'reserved')).toBe('4')
    expect(cell(wrapper, 'consumed')).toBe('3')
    expect(cell(wrapper, 'remaining')).toBe('3')

    // 关键：不得用 limit-consumed=7 本地重算。
    expect(cell(wrapper, 'remaining')).not.toBe('7')
    expect(cell(wrapper, 'remaining')).not.toBe(String(10 - 3))

    console.log(`PROBE bucket_view limit=${cell(wrapper, 'limit')} reserved=${cell(wrapper, 'reserved')} consumed=${cell(wrapper, 'consumed')} remaining=${cell(wrapper, 'remaining')} limit_minus_consumed=${10 - 3}`)
  })

  it('① 负漂移原样显示，不 clamp 到 0', async () => {
    onlyQuota(fixture({ limit: 10, reserved: 9, consumed: 3, remaining: -2 }))
    const wrapper = render()
    await flushPromises()

    expect(cell(wrapper, 'remaining')).toBe('-2')
    expect(cell(wrapper, 'remaining')).not.toBe('0')

    console.log(`PROBE negative_drift remaining=${cell(wrapper, 'remaining')} clamped=${cell(wrapper, 'remaining') === '0'}`)
  })

  it('⑥ period_start 以 UTC 的 YYYY-MM 展示：真实微秒格式与跨本地月都不偏移', async () => {
    onlyQuota(fixture({ period_start: '2026-12-01T00:00:00.000000Z' }))
    const first = render()
    await flushPromises()
    expect(cell(first, 'period')).toBe('2026-12')

    // 本地时区 Asia/Shanghai：UTC 11-30T20:00 已是本地 12-01，按 UTC 必须仍显示 2026-11。
    onlyQuota(fixture({ period_start: '2026-11-30T20:00:00.000000Z' }))
    const second = render()
    await flushPromises()
    expect(cell(second, 'period')).toBe('2026-11')

    console.log(`PROBE period utc_micro='2026-12' local_month_shift='2026-11'`)
  })

  it('② 有配置无桶：limit/remaining 显示配置额度，页面不出现「未配置」', async () => {
    onlyQuota(fixture({ configured: true, limit: 50, reserved: 0, consumed: 0, remaining: 50 }))
    const wrapper = render()
    await flushPromises()

    expect(cell(wrapper, 'limit')).toBe('50')
    expect(cell(wrapper, 'remaining')).toBe('50')
    expect(panelText(wrapper)).not.toContain('未配置')

    console.log(`PROBE configured_no_bucket limit=${cell(wrapper, 'limit')} remaining=${cell(wrapper, 'remaining')} has_unconfigured_text=${panelText(wrapper).includes('未配置')}`)
  })

  it('③ 未配置：limit/remaining 显示「未配置」，不出现 0/∞/不限；reserved/consumed 仍显示服务端 0', async () => {
    onlyQuota(fixture({ configured: false, limit: null, reserved: 0, consumed: 0, remaining: null }))
    const wrapper = render()
    await flushPromises()

    expect(cell(wrapper, 'limit')).toBe('未配置')
    expect(cell(wrapper, 'remaining')).toBe('未配置')
    expect(cell(wrapper, 'limit')).not.toBe('0')
    expect(cell(wrapper, 'remaining')).not.toBe('0')
    expect(cell(wrapper, 'reserved')).toBe('0')
    expect(cell(wrapper, 'consumed')).toBe('0')
    expect(panelText(wrapper)).not.toContain('∞')
    expect(panelText(wrapper)).not.toContain('不限')

    console.log(`PROBE unconfigured limit='${cell(wrapper, 'limit')}' remaining='${cell(wrapper, 'remaining')}' reserved=${cell(wrapper, 'reserved')} consumed=${cell(wrapper, 'consumed')} has_infinity=${panelText(wrapper).includes('∞')} has_unlimited=${panelText(wrapper).includes('不限')}`)
  })

  it('④ 请求中显示加载态，完成后显示数值', async () => {
    let release: ((value: unknown) => void) | undefined
    stubApi(path => path === '/api/v1/quota'
      ? new Promise(resolve => { release = resolve })
      : Promise.resolve(DASHBOARD_OK))

    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="quota-loading"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="quota-values"]').exists()).toBe(false)

    release?.(envelope(fixture()))
    await flushPromises()

    expect(wrapper.find('[data-test="quota-loading"]').exists()).toBe(false)
    expect(cell(wrapper, 'remaining')).toBe('3')

    console.log(`PROBE loading skeleton_then_values=True`)
  })

  it('④ 先成功再失败：旧数值从 DOM 消失，出现错误与「重试」', async () => {
    let mode: 'ok' | 'fail' = 'ok'
    stubApi(path => {
      if (path !== '/api/v1/quota') return Promise.resolve(DASHBOARD_OK)
      if (mode === 'fail') {
        return Promise.reject(new ApiError('INTERNAL', '配额服务不可用', 500, undefined, 'trace-err'))
      }
      return Promise.resolve(envelope(fixture({ remaining: 9 })))
    })

    const wrapper = render()
    await flushPromises()
    expect(cell(wrapper, 'remaining')).toBe('9')

    mode = 'fail'
    await wrapper.get('[data-test="quota-refresh"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="quota-values"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="quota-remaining"]').exists()).toBe(false)
    // 旧数值不得残留：面板里已没有任何数值单元（dd）。
    expect(wrapper.findAll('.quota-panel dd')).toHaveLength(0)
    expect(wrapper.get('[data-test="quota-error"]').text()).toContain('HTTP 500 · INTERNAL')
    expect(wrapper.find('[data-test="quota-error"]').text()).toContain('配额服务不可用')
    expect(wrapper.find('[data-test="quota-retry"]').exists()).toBe(true)

    console.log(`PROBE failure stale_values_present=${wrapper.find('[data-test="quota-values"]').exists()} error='${wrapper.get('[data-test="quota-error"]').text()}' retry_button=True`)
  })

  it('④ 点「重试」重新请求并渲染新值（请求次数真的增加）', async () => {
    let mode: 'ok' | 'fail' = 'fail'
    let value = fixture({ remaining: 9 })
    stubApi(path => {
      if (path !== '/api/v1/quota') return Promise.resolve(DASHBOARD_OK)
      if (mode === 'fail') return Promise.reject(new ApiError('INTERNAL', '配额服务不可用', 500))
      return Promise.resolve(envelope(value))
    })

    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[data-test="quota-retry"]').exists()).toBe(true)
    const before = quotaCalls().length

    mode = 'ok'
    value = fixture({ limit: 20, reserved: 1, consumed: 4, remaining: 15 })
    await wrapper.get('[data-test="quota-retry"]').trigger('click')
    await flushPromises()

    expect(quotaCalls().length).toBe(before + 1)
    expect(cell(wrapper, 'remaining')).toBe('15')
    expect(cell(wrapper, 'limit')).toBe('20')

    console.log(`PROBE retry quota_requests ${before}->${quotaCalls().length} remaining=${cell(wrapper, 'remaining')}`)
  })

  it('⑤ 会话无 usage.read：区块不渲染且不发配额请求', async () => {
    stubApi(path => (path === '/api/v1/quota' ? Promise.resolve(envelope(fixture())) : Promise.resolve(DASHBOARD_OK)))
    const wrapper = render(['tenant.read'])
    await flushPromises()

    expect(wrapper.find('.quota-panel').exists()).toBe(false)
    expect(quotaCalls().length).toBe(0)

    console.log(`PROBE no_permission block_rendered=${wrapper.find('.quota-panel').exists()} quota_requests=${quotaCalls().length}`)
  })

  it('⑤ 未登录：区块不渲染，也不发配额请求', async () => {
    stubApi(path => (path === '/api/v1/quota' ? Promise.resolve(envelope(fixture())) : Promise.resolve(DASHBOARD_OK)))
    const wrapper = render(null)
    await flushPromises()

    expect(wrapper.find('.quota-panel').exists()).toBe(false)
    expect(quotaCalls().length).toBe(0)

    console.log(`PROBE unauthenticated block_rendered=False quota_requests=0`)
  })

  it('⑤ 服务端 403：显示「无权限」而不是空白或旧值', async () => {
    stubApi(path => {
      if (path !== '/api/v1/quota') return Promise.resolve(DASHBOARD_OK)
      return Promise.reject(new ApiError('FORBIDDEN', '权限已撤销', 403, undefined, 'trace-403'))
    })
    const wrapper = render(['tenant.read', 'usage.read'])
    await flushPromises()

    expect(wrapper.find('[data-test="quota-forbidden"]').exists()).toBe(true)
    expect(wrapper.get('[data-test="quota-forbidden"]').text()).toContain('无权限')
    expect(wrapper.find('[data-test="quota-values"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="quota-error"]').exists()).toBe(false)

    console.log(`PROBE forbidden_403 text='${wrapper.get('[data-test="quota-forbidden"]').text()}' values_present=${wrapper.find('[data-test="quota-values"]').exists()}`)
  })

  it('⑤ 成功渲染后服务端 403：旧数值清空并显示无权限', async () => {
    let mode: 'ok' | 'forbidden' = 'ok'
    stubApi(path => {
      if (path !== '/api/v1/quota') return Promise.resolve(DASHBOARD_OK)
      if (mode === 'forbidden') return Promise.reject(new ApiError('FORBIDDEN', '权限已撤销', 403))
      return Promise.resolve(envelope(fixture({ remaining: 7 })))
    })

    const wrapper = render()
    await flushPromises()
    expect(cell(wrapper, 'remaining')).toBe('7')

    mode = 'forbidden'
    await wrapper.get('[data-test="quota-refresh"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="quota-forbidden"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="quota-remaining"]').exists()).toBe(false)
    // 旧数值不得残留：面板里已没有任何数值单元（dd）。头部 API17 标签不算数值。
    expect(wrapper.findAll('.quota-panel dd')).toHaveLength(0)

    console.log(`PROBE revoked_403 stale_value_present=${wrapper.findAll('.quota-panel dd').length > 0} forbidden_prompt=True`)
  })

  it('只读边界：整页只发 GET、只打两个只读端点、不写 storage、无写操作按钮', async () => {
    const setItem = vi.spyOn(Storage.prototype, 'setItem')
    onlyQuota(fixture())
    const wrapper = render()
    await flushPromises()

    // 网络：只有 GET，且只会命中 /api/v1/quota 与 /api/v1/dashboard。
    expect(calls.every(call => call.method === 'GET')).toBe(true)
    expect(calls.map(call => call.path).sort()).toEqual(['/api/v1/dashboard', '/api/v1/quota'])

    // 按钮：只允许只读的「刷新」；失败态才允许「重试」。
    const buttons = wrapper.findAll('.quota-panel button').map(node => node.text())
    expect(buttons.every(text => text === '刷新' || text === '重试')).toBe(true)
    for (const writeWord of ['预留', '结算', '释放', '确认', '提交', '取消', '删除', '保存', '编辑']) {
      expect(buttons.join('|')).not.toContain(writeWord)
    }

    // 快照不落 storage。
    expect(setItem).not.toHaveBeenCalled()

    console.log(`PROBE readonly methods=${[...new Set(calls.map(c => c.method))].join(',')} paths=${calls.map(c => c.path).sort().join(',')} buttons=${buttons.join('|') || 'none'} storage_writes=${setItem.mock.calls.length}`)
  })
})
