import { ApiError } from '@wa/api-client'

/**
 * API15 分析概览数据层。
 *
 * 契约来源：docs/api/API-CONTRACT.md 的 API15 段
 *   GET /analytics/overview
 *   query from/to/timezone/publication_id?/connection_id?/dimension? -> Metrics
 *   Metrics = { from, to, timezone, definitions_version, values, dimensions }
 *   无数据为 null，绝不伪造零。
 *
 * 目前尚无真实端点（OpenAPI 31 与 lock 工件都未收录 /analytics/overview），
 * 因此 transport 由 mock 提供；接入真实 API 时只替换 transport，
 * 页面与查询构造都不用改。
 */

export const ANALYTICS_DIMENSIONS = [
  { value: 'date', label: '日期' },
  { value: 'device', label: '设备' },
  { value: 'source', label: '来源' },
  { value: 'template', label: '模板' },
] as const

export type AnalyticsDimension = (typeof ANALYTICS_DIMENSIONS)[number]['value']

export const ANALYTICS_RANGES = [
  { value: 'day', label: '按日' },
  { value: 'week', label: '按周' },
  { value: 'month', label: '按月' },
] as const

export type AnalyticsRange = (typeof ANALYTICS_RANGES)[number]['value']

const RANGE_DAYS: Record<AnalyticsRange, number> = { day: 1, week: 7, month: 30 }
const DAY_MS = 24 * 60 * 60 * 1000
export const ANALYTICS_TIMEZONE = 'Asia/Shanghai'

/** API15 query 形状；时间粒度为日历日，避免时区把范围推偏一天。 */
export interface AnalyticsQuery {
  from: string
  to: string
  timezone: string
  dimension: AnalyticsDimension
}

export interface AnalyticsMetricValues {
  page_views: number | null
  unique_visitors: number | null
  conversations: number | null
}

export interface AnalyticsDimensionRow {
  dimension: AnalyticsDimension
  value: string
  values: AnalyticsMetricValues
}

/** API15 Metrics 响应。values 为聚合值，dimensions 为按维度拆分的行；无数据时均为 null / 空。 */
export interface AnalyticsOverview {
  from: string
  to: string
  timezone: string
  definitions_version: string
  values: AnalyticsMetricValues | null
  dimensions: AnalyticsDimensionRow[]
}

export interface AnalyticsParams {
  range: AnalyticsRange
  dimension: AnalyticsDimension
  now?: Date
  timezone?: string
}

export interface AnalyticsAdapter {
  fetchAnalytics(params: AnalyticsParams): Promise<AnalyticsOverview>
}

export type AnalyticsTransport = (query: AnalyticsQuery) => Promise<AnalyticsOverview>

function isAnalyticsDimension(value: string): value is AnalyticsDimension {
  return ANALYTICS_DIMENSIONS.some(item => item.value === value)
}

function isAnalyticsRange(value: string): value is AnalyticsRange {
  return ANALYTICS_RANGES.some(item => item.value === value)
}

function isoDay(date: Date) {
  return date.toISOString().slice(0, 10)
}

/**
 * 把页面上的「日/周/月 + 维度」翻成 API15 的 query。
 * 维度只接受白名单值：下拉之外的输入在数据层直接拒绝，不靠 UI 兜底。
 */
export function buildAnalyticsQuery(
  params: AnalyticsParams,
  now: Date = params.now ?? new Date(),
): AnalyticsQuery {
  if (!isAnalyticsDimension(params.dimension)) {
    throw new ApiError('VALIDATION_FAILED', `不支持的统计维度：${String(params.dimension)}`, 422)
  }
  if (!isAnalyticsRange(params.range)) {
    throw new ApiError('VALIDATION_FAILED', `不支持的时间范围：${String(params.range)}`, 422)
  }
  const to = new Date(now)
  const from = new Date(now.getTime() - RANGE_DAYS[params.range] * DAY_MS)
  return {
    from: isoDay(from),
    to: isoDay(to),
    timezone: params.timezone ?? ANALYTICS_TIMEZONE,
    dimension: params.dimension,
  }
}

const DIMENSION_ROWS: Record<AnalyticsDimension, Array<{ value: string; weight: number }>> = {
  date: [{ value: '2026-11-29', weight: 0.4 }, { value: '2026-11-30', weight: 0.6 }],
  device: [{ value: 'mobile', weight: 0.7 }, { value: 'desktop', weight: 0.3 }],
  source: [{ value: 'direct', weight: 0.5 }, { value: 'search', weight: 0.3 }, { value: 'social', weight: 0.2 }],
  template: [{ value: '欢迎语模板', weight: 0.65 }, { value: '订单通知', weight: 0.35 }],
}

/** mock transport：形状与 API15 Metrics 一致，数值按所选范围缩放；不伪造 null。 */
export const mockAnalyticsTransport: AnalyticsTransport = async query => {
  const days = Math.max(
    1,
    Math.round((Date.parse(`${query.to}T00:00:00Z`) - Date.parse(`${query.from}T00:00:00Z`)) / DAY_MS),
  )
  const pageViews = days * 420
  const total = { page_views: pageViews, unique_visitors: days * 130, conversations: days * 18 }
  return {
    from: query.from,
    to: query.to,
    timezone: query.timezone,
    definitions_version: 'metrics-2026-11',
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

export function createAnalyticsAdapter(transport: AnalyticsTransport): AnalyticsAdapter {
  return {
    async fetchAnalytics(params) {
      return transport(buildAnalyticsQuery(params))
    },
  }
}

export const analyticsAdapter: AnalyticsAdapter = createAnalyticsAdapter(mockAnalyticsTransport)
