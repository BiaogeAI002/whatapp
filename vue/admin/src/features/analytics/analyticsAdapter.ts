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
 * 该端点尚未进入 OpenAPI 锁工件、T10 未完成，所以默认**没有可用数据源**：
 * 默认 adapter 是 unavailable（页面显示「未接入」），本地演示数据只在
 * import.meta.env.DEV 且显式 VITE_ANALYTICS_MOCK=1 时由页面动态 import，
 * 生产包与测试默认路径都拿不到，也不会渲染任何编造数值。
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

export type AnalyticsMode = 'live' | 'mock' | 'unavailable'

export interface AnalyticsAdapter {
  mode: AnalyticsMode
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

/** 端点未接入时使用的 transport：显式失败，绝不返回编造数值。 */
export const unavailableAnalyticsTransport: AnalyticsTransport = async () => {
  throw new ApiError('ANALYTICS_ENDPOINT_UNAVAILABLE', 'API15 分析端点尚未接入', 503)
}

export function createAnalyticsAdapter(
  transport: AnalyticsTransport,
  mode: AnalyticsMode = 'live',
): AnalyticsAdapter {
  return {
    mode,
    async fetchAnalytics(params) {
      return transport(buildAnalyticsQuery(params))
    },
  }
}

/** 真实环境默认适配器：端点未接入，页面据此显示「未接入」，而不是假数据。 */
export function createUnavailableAnalyticsAdapter(): AnalyticsAdapter {
  return createAnalyticsAdapter(unavailableAnalyticsTransport, 'unavailable')
}

/** 本地演示数据开关：仅 Vite dev 且显式 VITE_ANALYTICS_MOCK=1（或 true）时启用。 */
export function analyticsMockEnabled(): boolean {
  const flag = import.meta.env.VITE_ANALYTICS_MOCK
  return import.meta.env.DEV === true && (flag === '1' || flag === 'true')
}
