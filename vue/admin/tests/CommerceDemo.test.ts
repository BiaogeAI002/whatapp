import { nextTick, watch } from 'vue'
import { describe, expect, it } from 'vitest'
import { createCommerceDemo } from '../src/features/workspace/commerceDemo'

describe('plan versions and subscriptions demo', () => {
  it('keeps published plan versions immutable and publishes changes as a new version', () => {
    const store = createCommerceDemo()
    const original = store.plans.find(plan => plan.code === 'growth' && plan.version === 2)!

    expect(() => store.updatePublishedPlan(original.id, { name: '覆盖旧版本' })).toThrow('不可修改')
    const next = store.publishPlanVersion(original.id, {
      name: '成长版 2027',
      description: '新的前端演示版本',
      entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 30000 }],
    })

    expect(next.version).toBe(3)
    expect(original.name).toBe('成长版')
    expect(original.entitlements.find(item => item.feature === 'monthly_messages')?.limit).toBe(10000)
  })

  it('keeps the active subscription entitlement snapshot after a newer plan is published', () => {
    const store = createCommerceDemo()
    const active = store.subscription
    const originalPlan = store.plans.find(plan => plan.id === active.planVersionId)!

    store.publishPlanVersion(originalPlan.id, {
      name: '成长版新版',
      description: '不回写旧订阅',
      entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 99999 }],
    })

    expect(active.entitlementSnapshot.find(item => item.feature === 'monthly_messages')?.limit).toBe(10000)
  })

  it('rejects overlapping subscription changes and preserves history', () => {
    const store = createCommerceDemo()
    const target = store.plans.find(plan => plan.code === 'enterprise')!

    expect(() => store.scheduleSubscription(target.id, '2026-10-20', '2026-11-20')).toThrow('重叠')
    const change = store.scheduleSubscription(target.id, '2026-11-01', '2026-12-01')

    expect(change.status).toBe('scheduled')
    expect(store.subscription.planName).toBe('成长版')
    expect(store.subscriptionChanges).toHaveLength(1)
  })
})

describe('quota, usage and billing demo', () => {
  it('reserves quota idempotently without exceeding the bucket', () => {
    const store = createCommerceDemo()
    const first = store.reserveQuota('messages', 'operation-a', 7)

    expect(store.reserveQuota('messages', 'operation-a', 7)).toBe(first)
    expect(() => store.reserveQuota('messages', 'operation-a', 6)).toThrow('参数冲突')
    expect(() => store.reserveQuota('messages', 'operation-b', 4)).toThrow('额度不足')

    store.settleReservation(first.id, 'consumed')
    expect(store.quota('messages')).toEqual({ metric: 'messages', label: '消息发送', limit: 10, reserved: 0, consumed: 7, remaining: 3 })
  })

  it('does not release unknown reservations without reconciliation', () => {
    const store = createCommerceDemo()
    const reservation = store.reserveQuota('messages', 'operation-unknown', 2)

    store.settleReservation(reservation.id, 'unknown')

    expect(reservation.status).toBe('reconciliation_required')
    expect(store.quota('messages').reserved).toBe(2)
    expect(() => store.settleReservation(reservation.id, 'released')).toThrow('对账')
  })

  it('keeps usage rows append-only, deduplicates events and records adjustments separately', () => {
    const store = createCommerceDemo()
    const row = store.recordUsage({ eventId: 'event-new', metric: 'messages', units: 2, currency: 'CNY', amountMinor: 36, priceVersion: 3 })

    expect(store.recordUsage({ eventId: 'event-new', metric: 'messages', units: 2, currency: 'CNY', amountMinor: 36, priceVersion: 3 })).toBe(row)
    expect(() => store.recordUsage({ eventId: 'event-new', metric: 'messages', units: 3, currency: 'CNY', amountMinor: 54, priceVersion: 3 })).toThrow('事件冲突')

    const adjustment = store.adjustUsage(row.id, -6, '演示价格修正')
    expect(adjustment.adjustmentOf).toBe(row.id)
    expect(row.amountMinor).toBe(36)
    expect(store.usageLedger.filter(item => item.eventId === 'event-new')).toHaveLength(1)
  })

  it('keeps billing totals separated by currency and uses integer minor units', () => {
    const store = createCommerceDemo()

    expect(store.billingTotals()).toEqual({ CNY: 12840, USD: 2599 })
    expect(() => store.recordUsage({ eventId: 'bad-money', metric: 'storage', units: 1, currency: 'CNY', amountMinor: 1.5, priceVersion: 1 })).toThrow('整数')
    expect(store.billingStatements.every(statement => statement.paymentAction === 'not_available')).toBe(true)
  })

  it('moves billing exports to a protected local terminal state', () => {
    const store = createCommerceDemo()
    const job = store.createBillingExport('statement-cny-2026-10')

    expect(job.status).toBe('queued')
    store.completeBillingExport(job.id)
    expect(job.status).toBe('completed')
    expect(() => store.completeBillingExport(job.id)).toThrow('终态')
  })

  it('resets local commercial actions reactively', async () => {
    const store = createCommerceDemo()
    const changes: number[] = []
    const stop = watch(() => store.subscriptionChanges.length, value => changes.push(value))
    const target = store.plans.find(plan => plan.code === 'enterprise')!

    store.scheduleSubscription(target.id, '2026-11-01', '2026-12-01')
    store.createBillingExport('statement-cny-2026-10')
    await nextTick()
    store.reset()
    await nextTick()
    stop()

    expect(changes).toEqual([1, 0])
    expect(store.billingExports).toEqual([])
  })
})
