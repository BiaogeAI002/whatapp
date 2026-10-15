import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { buildTrendSegments, createAnalyticsDemo } from '../src/features/workspace/analyticsDemo'

describe('analytics demo metrics', () => {
  it('calculates page views and unique visitors without summing daily UV', () => {
    const store = createAnalyticsDemo()

    expect(store.summary({ template: '', device: '', source: '' })).toEqual({ pageViews: 80, uniqueVisitors: 10, conversations: 6, conversionRate: 60 })
    expect(store.summary({ template: '', device: 'mobile', source: '' })).toEqual({ pageViews: 36, uniqueVisitors: 5, conversations: 1, conversionRate: 20 })
  })

  it('returns unavailable metrics instead of invented zeros when no data matches', () => {
    const store = createAnalyticsDemo()

    expect(store.summary({ template: '', device: '', source: 'social' })).toEqual({ pageViews: null, uniqueVisitors: null, conversations: null, conversionRate: null })
    expect(store.trend({ template: '', device: '', source: 'social' }).every(point => point.value === null)).toBe(true)
  })

  it('filters visit details without exposing full IP addresses', () => {
    const store = createAnalyticsDemo()
    const visits = store.filterVisits({ query: 'search.example', device: 'mobile', source: '' })

    expect(visits).toHaveLength(2)
    expect(visits[0]?.network).toBe('203.0.113.0/24')
    expect(visits[0]?.referrer).toBe('https://search.example')
    expect(visits.every(visit => !/\.\d{1,3}$/.test(visit.network))).toBe(true)
    expect(visits.every(visit => visit.analyticsConsent === 'granted')).toBe(true)
    expect(store.filterVisits({ query: '/help', device: '', source: '' })).toEqual([])
  })

  it('splits trend lines at unavailable dates', () => {
    expect(buildTrendSegments([
      { x: 0, y: 12 },
      { x: 10, y: null },
      { x: 20, y: 8 },
      { x: 30, y: 4 },
    ])).toEqual(['0,12', '20,8 30,4'])
  })
})

describe('analytics pivot and export jobs', () => {
  it('builds a bounded pivot matrix from allowed dimensions and metrics', () => {
    const store = createAnalyticsDemo()
    const matrix = store.buildPivot({ rowDimension: 'device', columnDimension: 'source', metric: 'pageViews' })

    expect(matrix.columns).toEqual(['direct', 'referral', 'search'])
    expect(matrix.rows.find(row => row.label === 'desktop')?.values).toEqual([18, 26, null])
    expect(matrix.rows.find(row => row.label === 'mobile')?.values).toEqual([null, null, 36])
  })

  it('rejects unknown or duplicate pivot dimensions', () => {
    const store = createAnalyticsDemo()

    expect(() => store.buildPivot({ rowDimension: 'device', columnDimension: 'device', metric: 'pageViews' })).toThrow('不同维度')
    expect(() => store.buildPivot({ rowDimension: 'unknown', columnDimension: 'source', metric: 'pageViews' })).toThrow('维度')
    expect(() => store.buildPivot({ rowDimension: 'device', columnDimension: 'source', metric: 'revenue' })).toThrow('指标')
  })

  it('moves export jobs through queued, running, completed and cancellation states', () => {
    const store = createAnalyticsDemo()
    const job = store.createExport('访问明细')
    expect(job.status).toBe('queued')
    store.advanceExport(job.id)
    expect(job.status).toBe('running')
    expect(job.progress).toBe(45)
    store.advanceExport(job.id)
    expect(job.status).toBe('completed')
    expect(job.progress).toBe(100)

    const cancelled = store.createExport('分析概览')
    store.cancelExport(cancelled.id)
    expect(cancelled.status).toBe('cancelled')
    expect(() => store.advanceExport(cancelled.id)).toThrow('终态')
  })

  it('notifies reactive consumers and resets export drafts', async () => {
    const store = createAnalyticsDemo()
    const counts: number[] = []
    const stop = watch(() => store.exports.length, value => counts.push(value))

    store.createExport('数据透视')
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(counts).toEqual([2, 1])
  })
})
