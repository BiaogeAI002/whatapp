import {
  ANALYTICS_TIMEZONE,
  createAnalyticsAdapter,
  type AnalyticsAdapter,
  type AnalyticsDimension,
  type AnalyticsQuery,
  type AnalyticsTransport,
} from './analyticsAdapter'

/**
 * 本地演示数据。只允许被 `AnalyticsDashboardView` 在
 * `import.meta.env.DEV && import.meta.env.VITE_ANALYTICS_MOCK === '1'` 时动态 import；
 * 其他任何入口（生产包、测试默认路径）都拿不到这个模块。
 */

const DAY_MS = 24 * 60 * 60 * 1000

const DIMENSION_ROWS: Record<AnalyticsDimension, Array<{ value: string; weight: number }>> = {
  date: [{ value: '2026-11-29', weight: 0.4 }, { value: '2026-11-30', weight: 0.6 }],
  device: [{ value: 'mobile', weight: 0.7 }, { value: 'desktop', weight: 0.3 }],
  source: [{ value: 'direct', weight: 0.5 }, { value: 'search', weight: 0.3 }, { value: 'social', weight: 0.2 }],
  template: [{ value: '欢迎语模板', weight: 0.65 }, { value: '订单通知', weight: 0.35 }],
}

/** mock transport：形状与 API15 Metrics 一致，数值按所选范围缩放；不伪造 null。 */
export const mockAnalyticsTransport: AnalyticsTransport = async (query: AnalyticsQuery) => {
  const days = Math.max(
    1,
    Math.round((Date.parse(`${query.to}T00:00:00Z`) - Date.parse(`${query.from}T00:00:00Z`)) / DAY_MS),
  )
  const pageViews = days * 420
  const total = { page_views: pageViews, unique_visitors: days * 130, conversations: days * 18 }
  return {
    from: query.from,
    to: query.to,
    timezone: query.timezone || ANALYTICS_TIMEZONE,
    definitions_version: 'mock-not-a-contract',
    values: total,
    dimensions: DIMENSION_ROWS[query.dimension].map(row => ({
      dimension: query.dimension,
      value: row.value,
      values: {
        page_views: Math.round(pageViews * row.weight),
        unique_visitors: Math.round(total.unique_visitors * row.weight),
        // 模板维度下会话数不可归因，契约要求 null 而不是 0。
        conversations: query.dimension === 'template' ? null : Math.round(total.conversations * row.weight),
      },
    })),
  }
}

export function createMockAnalyticsAdapter(): AnalyticsAdapter {
  return createAnalyticsAdapter(mockAnalyticsTransport, 'mock')
}
