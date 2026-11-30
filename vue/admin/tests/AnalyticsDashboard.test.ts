import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError } from '@wa/api-client'
import AnalyticsDashboardView from '../src/features/analytics/views/AnalyticsDashboardView.vue'
import {
  ANALYTICS_DIMENSIONS,
  ANALYTICS_RANGES,
  buildAnalyticsQuery,
  createAnalyticsAdapter,
  mockAnalyticsTransport,
  type AnalyticsAdapter,
  type AnalyticsOverview,
  type AnalyticsParams,
} from '../src/features/analytics/analyticsAdapter'

const overview: AnalyticsOverview = {
  from: '2026-11-23',
  to: '2026-11-30',
  timezone: 'Asia/Shanghai',
  definitions_version: 'metrics-2026-11',
  values: { page_views: 1234, unique_visitors: 321, conversations: null },
  dimensions: [
    { dimension: 'date', value: '2026-11-30', values: { page_views: 900, unique_visitors: 210, conversations: 7 } },
    { dimension: 'date', value: '2026-11-29', values: { page_views: 334, unique_visitors: 111, conversations: 2 } },
  ],
}

function fakeAdapter(handler: (params: AnalyticsParams) => Promise<AnalyticsOverview>) {
  const calls: AnalyticsParams[] = []
  const adapter: AnalyticsAdapter = {
    async fetchAnalytics(params) {
      calls.push(params)
      return handler(params)
    },
  }
  return { adapter, calls }
}

const wrappers: ReturnType<typeof mount>[] = []
function render(adapter: AnalyticsAdapter) {
  const wrapper = mount(AnalyticsDashboardView, {
    props: { adapter },
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message, .el-message-box').forEach(node => node.remove())
  vi.restoreAllMocks()
})

describe('分析看板数据链路', () => {
  it('renders the metrics returned by the adapter for the default week range', async () => {
    const { adapter, calls } = fakeAdapter(async () => overview)
    const wrapper = render(adapter)
    await flushPromises()

    expect(calls).toEqual([{ range: 'week', dimension: 'date' }])
    expect(wrapper.find('.analytics-metrics').text()).toContain('1,234')
    expect(wrapper.find('.analytics-metrics').text()).toContain('321')
    // API15 契约：无数据为 null，界面显示不可计算而不是 0。
    expect(wrapper.find('.analytics-metrics').text()).toContain('不可计算')
    expect(wrapper.find('.analytics-metrics').text()).not.toContain('0')
    expect(wrapper.find('.analytics-table').text()).toContain('2026-11-30')
    expect(wrapper.find('.analytics-table').text()).toContain('900')
    expect(wrapper.find('.analytics-source').text()).toContain('metrics-2026-11')
  })

  it('refetches with the chosen range and dimension and replaces the old numbers', async () => {
    const { adapter, calls } = fakeAdapter(async params =>
      params.range === 'month'
        ? { ...overview, values: { page_views: 4321, unique_visitors: 999, conversations: 12 }, dimensions: [] }
        : overview,
    )
    const wrapper = render(adapter)
    await flushPromises()

    const monthLabel = ANALYTICS_RANGES.find(item => item.value === 'month')!.label
    const monthButton = wrapper.findAll('.el-radio-button').find(item => item.text() === monthLabel)!
    await monthButton.trigger('click')
    await flushPromises()

    expect(calls.at(-1)).toEqual({ range: 'month', dimension: 'date' })
    expect(wrapper.find('.analytics-metrics').text()).toContain('4,321')
    expect(wrapper.find('.analytics-metrics').text()).not.toContain('1,234')

    await wrapper.find('.analytics-filters .el-select').trigger('click')
    const sourceLabel = ANALYTICS_DIMENSIONS.find(item => item.value === 'source')!.label
    const option = Array.from(document.querySelectorAll('.el-select-dropdown__item')).find(
      item => item.textContent?.trim() === sourceLabel,
    ) as HTMLElement | undefined
    expect(option, 'dimension options must come from the whitelist').toBeTruthy()
    option!.click()
    await flushPromises()

    expect(calls.at(-1)).toEqual({ range: 'month', dimension: 'source' })
  })

  it('shows the empty state when API15 returns null values and no dimension rows', async () => {
    const { adapter } = fakeAdapter(async () => ({
      ...overview,
      values: null,
      dimensions: [],
    }))
    const wrapper = render(adapter)
    await flushPromises()

    expect(wrapper.find('.analytics-empty').text()).toContain('所选范围内暂无分析数据')
    expect(wrapper.find('.analytics-metrics').exists()).toBe(false)
    expect(wrapper.find('.analytics-table').exists()).toBe(false)
  })

  it('shows the backend error code and trace id without falling back to empty or demo data', async () => {
    const { adapter } = fakeAdapter(async () => {
      throw new ApiError('FORBIDDEN', '缺少分析读取权限', 403, null, 'trace-analytics-403')
    })
    const wrapper = render(adapter)
    await flushPromises()

    expect(wrapper.find('.analytics-error').text()).toContain(
      'HTTP 403 · FORBIDDEN · 缺少分析读取权限 · trace_id=trace-analytics-403',
    )
    expect(wrapper.find('.analytics-empty').exists()).toBe(false)
    expect(wrapper.find('.analytics-metrics').exists()).toBe(false)
  })

  it('shows the loading skeleton until the adapter settles', async () => {
    let release!: (value: AnalyticsOverview) => void
    const { adapter } = fakeAdapter(() => new Promise(resolve => { release = resolve }))
    const wrapper = render(adapter)
    await flushPromises()

    expect(wrapper.find('.analytics-loading').exists()).toBe(true)
    release(overview)
    await flushPromises()
    expect(wrapper.find('.analytics-loading').exists()).toBe(false)
    expect(wrapper.find('.analytics-metrics').text()).toContain('1,234')
  })
})

describe('API15 查询构造', () => {
  it('rejects dimensions outside the whitelist before calling the transport', async () => {
    const transport = vi.fn(mockAnalyticsTransport)
    const adapter = createAnalyticsAdapter(transport)

    await expect(
      adapter.fetchAnalytics({ range: 'week', dimension: 'country' as never }),
    ).rejects.toMatchObject({ code: 'VALIDATION_FAILED', status: 422 })
    expect(transport).not.toHaveBeenCalled()
  })

  it('maps day/week/month to the API15 from/to window in the requested timezone', () => {
    const now = new Date('2026-11-30T10:00:00+08:00')
    expect(buildAnalyticsQuery({ range: 'day', dimension: 'device', now })).toEqual({
      from: '2026-11-29', to: '2026-11-30', timezone: 'Asia/Shanghai', dimension: 'device',
    })
    expect(buildAnalyticsQuery({ range: 'week', dimension: 'date', now, timezone: 'UTC' })).toEqual({
      from: '2026-11-23', to: '2026-11-30', timezone: 'UTC', dimension: 'date',
    })
    expect(buildAnalyticsQuery({ range: 'month', dimension: 'source', now }).from).toBe('2026-10-31')
  })

  it('keeps unavailable metric values as null instead of fabricating zero', async () => {
    const result = await createAnalyticsAdapter(mockAnalyticsTransport).fetchAnalytics({
      range: 'week', dimension: 'template',
    })

    expect(result.definitions_version).toBeTruthy()
    expect(result.dimensions.length).toBeGreaterThan(0)
    expect(result.dimensions.every(row => row.values.conversations === null)).toBe(true)
    expect(result.dimensions.some(row => row.values.conversations === 0)).toBe(false)
  })
})
