import { reactive } from 'vue'

export interface PlanEntitlement {
  feature: string
  label: string
  limit: number | null
}

export interface PlanVersion {
  id: string
  code: string
  name: string
  description: string
  version: number
  enabled: boolean
  status: 'published'
  publishedAt: string
  entitlements: PlanEntitlement[]
}

export interface Subscription {
  id: string
  planVersionId: string
  planName: string
  planVersion: number
  startsAt: string
  endsAt: string
  status: 'active' | 'expired' | 'cancelled'
  entitlementSnapshot: PlanEntitlement[]
}

export interface SubscriptionChange {
  id: string
  planVersionId: string
  planName: string
  startsAt: string
  endsAt: string
  status: 'scheduled'
  createdAt: string
}

export interface QuotaBucket {
  metric: string
  label: string
  limit: number
  reserved: number
  consumed: number
}

export interface QuotaReservation {
  id: string
  metric: string
  operationId: string
  units: number
  status: 'reserved' | 'consumed' | 'released' | 'reconciliation_required'
  createdAt: string
}

export interface UsageLedgerRow {
  id: string
  eventId: string
  metric: string
  units: number
  currency: string
  amountMinor: number
  priceVersion: number
  occurredAt: string
  kind: 'usage' | 'adjustment'
  adjustmentOf?: string
  note?: string
}

export interface BillingStatement {
  id: string
  period: string
  currency: string
  amountMinor: number
  status: 'estimated' | 'issued'
  source: 'platform_estimate' | 'provider_actual'
  lineCount: number
  paymentAction: 'not_available'
}

export interface BillingExportJob {
  id: string
  statementId: string
  status: 'queued' | 'completed'
  createdAt: string
}

const planSeeds: PlanVersion[] = [
  { id: 'plan-starter-v1', code: 'starter', name: '入门版', description: '适合小型客服团队的基础能力。', version: 1, enabled: true, status: 'published', publishedAt: '2026-08-01', entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 2000 }, { feature: 'members', label: '成员席位', limit: 3 }, { feature: 'analytics', label: '分析中心', limit: null }] },
  { id: 'plan-growth-v2', code: 'growth', name: '成长版', description: '包含营销、页面发布和更高的消息额度。', version: 2, enabled: true, status: 'published', publishedAt: '2026-09-15', entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 10000 }, { feature: 'members', label: '成员席位', limit: 15 }, { feature: 'publications', label: '发布站点', limit: 5 }, { feature: 'analytics', label: '分析中心', limit: null }] },
  { id: 'plan-enterprise-v1', code: 'enterprise', name: '企业版', description: '面向多组织团队的扩展权益。', version: 1, enabled: true, status: 'published', publishedAt: '2026-10-01', entitlements: [{ feature: 'monthly_messages', label: '每月消息额度', limit: 50000 }, { feature: 'members', label: '成员席位', limit: 100 }, { feature: 'publications', label: '发布站点', limit: 30 }, { feature: 'analytics', label: '分析中心', limit: null }] },
]

const subscriptionSeed: Subscription = {
  id: 'subscription-demo', planVersionId: 'plan-growth-v2', planName: '成长版', planVersion: 2,
  startsAt: '2026-10-01', endsAt: '2026-11-01', status: 'active',
  entitlementSnapshot: cloneEntitlements(planSeeds[1]!.entitlements),
}

const quotaSeeds: QuotaBucket[] = [
  { metric: 'messages', label: '消息发送', limit: 10, reserved: 0, consumed: 0 },
  { metric: 'exports', label: '数据导出', limit: 20, reserved: 1, consumed: 6 },
  { metric: 'storage_gb', label: '文件存储（GB）', limit: 50, reserved: 0, consumed: 18 },
]

const usageSeeds: UsageLedgerRow[] = [
  { id: 'usage-1', eventId: 'event-message-1001', metric: 'messages', units: 120, currency: 'CNY', amountMinor: 2160, priceVersion: 2, occurredAt: '2026-10-12 09:30', kind: 'usage' },
  { id: 'usage-2', eventId: 'event-export-1002', metric: 'exports', units: 1, currency: 'CNY', amountMinor: 300, priceVersion: 1, occurredAt: '2026-10-13 14:05', kind: 'usage' },
  { id: 'usage-3', eventId: 'event-storage-1003', metric: 'storage_gb', units: 18, currency: 'USD', amountMinor: 2599, priceVersion: 4, occurredAt: '2026-10-14 00:00', kind: 'usage' },
]

const statementSeeds: BillingStatement[] = [
  { id: 'statement-cny-2026-10', period: '2026-10', currency: 'CNY', amountMinor: 12840, status: 'estimated', source: 'platform_estimate', lineCount: 8, paymentAction: 'not_available' },
  { id: 'statement-usd-2026-10', period: '2026-10', currency: 'USD', amountMinor: 2599, status: 'issued', source: 'provider_actual', lineCount: 1, paymentAction: 'not_available' },
]

export function createCommerceDemo() {
  const state = reactive({
    plans: clonePlans(planSeeds),
    subscription: cloneSubscription(subscriptionSeed),
    subscriptionChanges: [] as SubscriptionChange[],
    quotaBuckets: quotaSeeds.map(item => ({ ...item })),
    reservations: [] as QuotaReservation[],
    usageLedger: usageSeeds.map(item => ({ ...item })),
    billingStatements: statementSeeds.map(item => ({ ...item })),
    billingExports: [] as BillingExportJob[],
  })

  const api = Object.assign(state, {
    updatePublishedPlan(planId: string, changes: { name?: string }) {
      void changes
      const plan = findPlan(planId)
      if (plan.status === 'published') throw new Error('已发布套餐版本不可修改，请创建新版本')
    },
    publishPlanVersion(basePlanId: string, input: { name: string; description: string; entitlements: PlanEntitlement[] }) {
      const base = findPlan(basePlanId)
      if (!input.name.trim()) throw new Error('请填写套餐名称')
      validateEntitlements(input.entitlements)
      const version = Math.max(...state.plans.filter(item => item.code === base.code).map(item => item.version)) + 1
      const plan: PlanVersion = {
        id: `plan-${base.code}-v${version}`, code: base.code, name: input.name.trim(), description: input.description.trim(), version,
        enabled: true, status: 'published', publishedAt: '本地演示时间', entitlements: cloneEntitlements(input.entitlements),
      }
      state.plans.push(plan)
      return plan
    },
    scheduleSubscription(planVersionId: string, startsAt: string, endsAt: string) {
      const plan = findPlan(planVersionId)
      if (startsAt >= endsAt) throw new Error('订阅结束时间必须晚于开始时间')
      const periods = [{ startsAt: state.subscription.startsAt, endsAt: state.subscription.endsAt }, ...state.subscriptionChanges]
      if (periods.some(period => startsAt < period.endsAt && endsAt > period.startsAt)) throw new Error('订阅周期不能重叠')
      const change: SubscriptionChange = { id: `subscription-change-${state.subscriptionChanges.length + 1}`, planVersionId: plan.id, planName: `${plan.name} v${plan.version}`, startsAt, endsAt, status: 'scheduled', createdAt: '本地演示时间' }
      state.subscriptionChanges.push(change)
      return change
    },
    quota(metric: string) {
      const bucket = findBucket(metric)
      return { ...bucket, remaining: bucket.limit - bucket.reserved - bucket.consumed }
    },
    reserveQuota(metric: string, operationId: string, units: number) {
      if (!Number.isInteger(units) || units <= 0) throw new Error('预留额度必须是正整数')
      const existing = state.reservations.find(item => item.metric === metric && item.operationId === operationId)
      if (existing) {
        if (existing.units !== units) throw new Error('同一操作的额度参数冲突')
        return existing
      }
      const bucket = findBucket(metric)
      if (bucket.limit - bucket.reserved - bucket.consumed < units) throw new Error('可用额度不足')
      bucket.reserved += units
      const reservation: QuotaReservation = { id: `reservation-${state.reservations.length + 1}`, metric, operationId, units, status: 'reserved', createdAt: '本地演示时间' }
      state.reservations.push(reservation)
      return state.reservations.at(-1)!
    },
    settleReservation(reservationId: string, result: 'consumed' | 'released' | 'unknown') {
      const reservation = state.reservations.find(item => item.id === reservationId)
      if (!reservation) throw new Error('额度预留不存在')
      if (reservation.status === 'reconciliation_required') throw new Error('该预留需要人工对账，不能直接释放或消费')
      if (reservation.status !== 'reserved') throw new Error('额度预留已经进入终态')
      const bucket = findBucket(reservation.metric)
      if (result === 'unknown') {
        reservation.status = 'reconciliation_required'
        return reservation
      }
      bucket.reserved -= reservation.units
      if (result === 'consumed') bucket.consumed += reservation.units
      reservation.status = result
      return reservation
    },
    recordUsage(input: { eventId: string; metric: string; units: number; currency: string; amountMinor: number; priceVersion: number }) {
      validateMoney(input.amountMinor)
      if (!Number.isInteger(input.units) || input.units <= 0) throw new Error('使用数量必须是正整数')
      const existing = state.usageLedger.find(item => item.eventId === input.eventId && item.kind === 'usage')
      if (existing) {
        if (existing.metric !== input.metric || existing.units !== input.units || existing.currency !== input.currency || existing.amountMinor !== input.amountMinor || existing.priceVersion !== input.priceVersion) throw new Error('同一使用事件冲突：参数不一致')
        return existing
      }
      const row: UsageLedgerRow = { id: `usage-${state.usageLedger.length + 1}`, ...input, occurredAt: '本地演示时间', kind: 'usage' }
      state.usageLedger.push(row)
      return state.usageLedger.at(-1)!
    },
    adjustUsage(usageId: string, amountMinor: number, note: string) {
      validateMoney(amountMinor)
      if (!note.trim()) throw new Error('请填写调整原因')
      const original = state.usageLedger.find(item => item.id === usageId)
      if (!original) throw new Error('原使用流水不存在')
      const row: UsageLedgerRow = {
        id: `usage-${state.usageLedger.length + 1}`, eventId: `adjustment-${state.usageLedger.length + 1}`, metric: original.metric, units: 0,
        currency: original.currency, amountMinor, priceVersion: original.priceVersion, occurredAt: '本地演示时间', kind: 'adjustment', adjustmentOf: original.id, note: note.trim(),
      }
      state.usageLedger.push(row)
      return row
    },
    billingTotals() {
      return state.billingStatements.reduce<Record<string, number>>((totals, statement) => {
        totals[statement.currency] = (totals[statement.currency] ?? 0) + statement.amountMinor
        return totals
      }, {})
    },
    createBillingExport(statementId: string) {
      if (!state.billingStatements.some(statement => statement.id === statementId)) throw new Error('账单不存在')
      const job: BillingExportJob = { id: `billing-export-${state.billingExports.length + 1}`, statementId, status: 'queued', createdAt: '本地演示时间' }
      state.billingExports.unshift(job)
      return state.billingExports[0]!
    },
    completeBillingExport(jobId: string) {
      const job = state.billingExports.find(item => item.id === jobId)
      if (!job) throw new Error('账单导出任务不存在')
      if (job.status === 'completed') throw new Error('终态导出任务不能再次推进')
      job.status = 'completed'
      return job
    },
    reset() {
      state.plans = clonePlans(planSeeds)
      Object.assign(state.subscription, cloneSubscription(subscriptionSeed))
      state.subscriptionChanges = []
      state.quotaBuckets = quotaSeeds.map(item => ({ ...item }))
      state.reservations = []
      state.usageLedger = usageSeeds.map(item => ({ ...item }))
      state.billingStatements = statementSeeds.map(item => ({ ...item }))
      state.billingExports = []
    },
  })

  function findPlan(planId: string) {
    const plan = state.plans.find(item => item.id === planId)
    if (!plan) throw new Error('套餐版本不存在')
    return plan
  }
  function findBucket(metric: string) {
    const bucket = state.quotaBuckets.find(item => item.metric === metric)
    if (!bucket) throw new Error('额度指标不存在')
    return bucket
  }
  return api
}

function validateEntitlements(entitlements: PlanEntitlement[]) {
  if (!entitlements.length) throw new Error('套餐至少需要一项权益')
  if (new Set(entitlements.map(item => item.feature)).size !== entitlements.length) throw new Error('套餐权益不能重复')
  if (entitlements.some(item => item.limit !== null && (!Number.isInteger(item.limit) || item.limit < 0))) throw new Error('权益额度必须是非负整数或不限量')
}

function validateMoney(amountMinor: number) {
  if (!Number.isInteger(amountMinor)) throw new Error('金额必须使用整数最小货币单位')
}

function cloneEntitlements(items: PlanEntitlement[]) { return items.map(item => ({ ...item })) }
function clonePlans(plans: PlanVersion[]) { return plans.map(plan => ({ ...plan, entitlements: cloneEntitlements(plan.entitlements) })) }
function cloneSubscription(subscription: Subscription) { return { ...subscription, entitlementSnapshot: cloneEntitlements(subscription.entitlementSnapshot) } }

export const commerceDemo = createCommerceDemo()
