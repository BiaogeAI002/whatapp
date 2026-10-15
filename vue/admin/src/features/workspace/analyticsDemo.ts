import { reactive } from 'vue'

export type AnalyticsDevice = 'desktop' | 'mobile'
export type AnalyticsSource = 'direct' | 'referral' | 'search'
export type AnalyticsMetric = 'pageViews' | 'uniqueVisitors' | 'conversations'
export type AnalyticsDimension = 'date' | 'device' | 'source' | 'template'
export type ExportStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled'

export interface AnalyticsFilters {
  template: string
  device: string
  source: string
}

export interface DailyMetric {
  date: string
  template: string
  device: AnalyticsDevice
  source: AnalyticsSource
  pageViews: number
  visitorIds: string[]
  conversations: number
}

export interface VisitRecord {
  id: string
  visitedAt: string
  path: string
  template: string
  device: AnalyticsDevice
  source: AnalyticsSource
  network: string
  referrer: string
  analyticsConsent: 'granted' | 'not_granted'
}

export interface ExportJob {
  id: string
  dataset: string
  status: ExportStatus
  progress: number
  createdAt: string
  error?: string
}

export function buildTrendSegments(points: Array<{ x: number; y: number | null }>) {
  const segments: string[] = []
  let current: string[] = []
  for (const point of points) {
    if (point.y === null) {
      if (current.length) segments.push(current.join(' '))
      current = []
    } else {
      current.push(`${point.x},${point.y}`)
    }
  }
  if (current.length) segments.push(current.join(' '))
  return segments
}

const dailySeeds: DailyMetric[] = [
  { date: '10-12', template: '客服门户', device: 'desktop', source: 'direct', pageViews: 18, visitorIds: ['a', 'b', 'c'], conversations: 2 },
  { date: '10-13', template: '客服门户', device: 'mobile', source: 'search', pageViews: 22, visitorIds: ['b', 'd', 'e'], conversations: 1 },
  { date: '10-14', template: '品牌叙事', device: 'mobile', source: 'search', pageViews: 14, visitorIds: ['f', 'g'], conversations: 0 },
  { date: '10-15', template: '品牌叙事', device: 'desktop', source: 'referral', pageViews: 26, visitorIds: ['a', 'h', 'i', 'j'], conversations: 3 },
]

const visitSeeds: VisitRecord[] = [
  { id: 'visit-101', visitedAt: '2026-10-15 09:42', path: '/support', template: '客服门户', device: 'mobile', source: 'search', network: '203.0.113.0/24', referrer: 'https://search.example', analyticsConsent: 'granted' },
  { id: 'visit-102', visitedAt: '2026-10-15 09:18', path: '/about', template: '品牌叙事', device: 'desktop', source: 'referral', network: '2001:db8:1200::/48', referrer: 'https://partner.example', analyticsConsent: 'granted' },
  { id: 'visit-103', visitedAt: '2026-10-14 18:26', path: '/gallery', template: '品牌叙事', device: 'mobile', source: 'search', network: '198.51.100.0/24', referrer: 'https://search.example', analyticsConsent: 'granted' },
  { id: 'visit-104', visitedAt: '2026-10-13 11:05', path: '/help', template: '客服门户', device: 'desktop', source: 'direct', network: '不可用', referrer: '直接或未知', analyticsConsent: 'not_granted' },
]

const exportSeeds: ExportJob[] = [
  { id: 'export-1', dataset: '访问明细', status: 'completed', progress: 100, createdAt: '2026-10-14 17:30' },
]

export function createAnalyticsDemo() {
  const state = reactive({
    daily: dailySeeds.map(item => ({ ...item, visitorIds: [...item.visitorIds] })),
    visits: visitSeeds.map(item => ({ ...item })),
    exports: exportSeeds.map(item => ({ ...item })),
  })
  const api = Object.assign(state, {
    summary(filters: AnalyticsFilters) {
      const records = filteredDaily(filters)
      if (!records.length) return { pageViews: null, uniqueVisitors: null, conversations: null, conversionRate: null }
      const visitors = new Set(records.flatMap(item => item.visitorIds))
      const conversations = sum(records.map(item => item.conversations))
      return {
        pageViews: sum(records.map(item => item.pageViews)),
        uniqueVisitors: visitors.size,
        conversations,
        conversionRate: visitors.size ? Math.round((conversations / visitors.size) * 100) : null,
      }
    },
    trend(filters: AnalyticsFilters) {
      const dates = [...new Set(state.daily.map(item => item.date))].sort()
      const records = filteredDaily(filters)
      return dates.map(date => {
        const matches = records.filter(item => item.date === date)
        return { date, value: matches.length ? sum(matches.map(item => item.pageViews)) : null }
      })
    },
    distribution(filters: AnalyticsFilters) {
      const records = filteredDaily(filters)
      return (['direct', 'referral', 'search'] as AnalyticsSource[]).map(source => {
        const matches = records.filter(item => item.source === source)
        return { source, value: matches.length ? sum(matches.map(item => item.pageViews)) : null }
      })
    },
    filterVisits(filters: { query: string; device: string; source: string }) {
      const query = filters.query.trim().toLocaleLowerCase()
      return state.visits.filter(visit => {
        const matchesQuery = !query || [visit.path, visit.template, visit.network, visit.referrer].some(value => value.toLocaleLowerCase().includes(query))
        return visit.analyticsConsent === 'granted' && matchesQuery && (!filters.device || visit.device === filters.device) && (!filters.source || visit.source === filters.source)
      })
    },
    buildPivot(input: { rowDimension: string; columnDimension: string; metric: string }) {
      const dimensions: AnalyticsDimension[] = ['date', 'device', 'source', 'template']
      const metrics: AnalyticsMetric[] = ['pageViews', 'uniqueVisitors', 'conversations']
      if (!dimensions.includes(input.rowDimension as AnalyticsDimension) || !dimensions.includes(input.columnDimension as AnalyticsDimension)) throw new Error('请选择允许的透视维度')
      if (input.rowDimension === input.columnDimension) throw new Error('行列必须使用不同维度')
      if (!metrics.includes(input.metric as AnalyticsMetric)) throw new Error('请选择允许的透视指标')
      const rowDimension = input.rowDimension as AnalyticsDimension
      const columnDimension = input.columnDimension as AnalyticsDimension
      const metric = input.metric as AnalyticsMetric
      const columns = uniqueDimension(columnDimension)
      const rows = uniqueDimension(rowDimension).map(label => ({
        label,
        values: columns.map(column => aggregateCell(state.daily.filter(item => dimensionValue(item, rowDimension) === label && dimensionValue(item, columnDimension) === column), metric)),
      }))
      return { columns, rows }
    },
    createExport(dataset: string) {
      const job: ExportJob = { id: `export-${state.exports.length + 1}`, dataset, status: 'queued', progress: 0, createdAt: '本地演示时间' }
      state.exports.unshift(job)
      return job
    },
    advanceExport(id: string) {
      const job = findExport(id)
      if (['completed', 'cancelled'].includes(job.status)) throw new Error('终态任务不能继续推进')
      if (job.status === 'queued') { job.status = 'running'; job.progress = 45 }
      else if (job.status === 'running') { job.status = 'completed'; job.progress = 100 }
      else throw new Error('失败任务需重新创建导出')
      return job
    },
    cancelExport(id: string) {
      const job = findExport(id)
      if (!['queued', 'running'].includes(job.status)) throw new Error('只有等待或运行中的任务可以取消')
      job.status = 'cancelled'
      return job
    },
    reset() {
      const fresh = createAnalyticsDemo()
      state.daily = fresh.daily
      state.visits = fresh.visits
      state.exports = fresh.exports
    },
  })

  function filteredDaily(filters: AnalyticsFilters) {
    return state.daily.filter(item => (!filters.template || item.template === filters.template) && (!filters.device || item.device === filters.device) && (!filters.source || item.source === filters.source))
  }
  function uniqueDimension(dimension: AnalyticsDimension) {
    return [...new Set(state.daily.map(item => dimensionValue(item, dimension)))].sort()
  }
  function findExport(id: string) {
    const job = state.exports.find(item => item.id === id)
    if (!job) throw new Error('导出任务不存在')
    return job
  }
  return api
}

function dimensionValue(item: DailyMetric, dimension: AnalyticsDimension) {
  return String(item[dimension])
}

function aggregateCell(records: DailyMetric[], metric: AnalyticsMetric) {
  if (!records.length) return null
  if (metric === 'uniqueVisitors') return new Set(records.flatMap(item => item.visitorIds)).size
  return sum(records.map(item => item[metric]))
}

function sum(values: number[]) {
  return values.reduce((total, value) => total + value, 0)
}

export const analyticsDemo = createAnalyticsDemo()
