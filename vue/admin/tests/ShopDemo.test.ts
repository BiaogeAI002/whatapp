import { describe, expect, it } from 'vitest'
import { createShopDemo } from '../src/features/workspace/shopDemo'
import commerceSource from '../src/features/workspace/views/CommerceView.vue?raw'

const createInput = {
  productId: 'demo-product-service-kit',
  expectedProductVersion: 3,
  quantity: 2,
  deliveryProfileId: 'demo-delivery-north',
  idempotencyKey: 'create-order-1',
}

describe('sandbox shop order snapshots', () => {
  it('calculates trusted integer amounts and snapshots fictional order data', () => {
    const store = createShopDemo({ now: () => Date.parse('2026-10-15T12:00:00Z') })
    const order = store.createOrder(createInput)

    expect(order.subtotalMinor).toBe(50000)
    expect(order.shippingMinor).toBe(8000)
    expect(order.amountMinor).toBe(58000)
    expect(order.currency).toBe('CNY')
    expect(order.productSnapshot.unitPriceMinor).toBe(25000)
    expect(order.productSnapshot.version).toBe(3)
    expect(order.deliverySnapshot.fictional).toBe(true)
    expect(order.expiresAt).toBe('2026-10-15T12:15:00.000Z')
  })

  it.each([0, 100, -1, 1.5])('rejects invalid quantity %s', quantity => {
    const store = createShopDemo()

    expect(() => store.createOrder({ ...createInput, quantity, idempotencyKey: `quantity-${quantity}` })).toThrow('1 到 99')
    expect(store.orders).toHaveLength(0)
  })

  it('rejects stale product versions instead of silently changing the amount', () => {
    const store = createShopDemo()

    expect(() => store.createOrder({ ...createInput, expectedProductVersion: 2 })).toThrow('商品版本已变化')
    expect(store.orders).toHaveLength(0)
  })

  it('deduplicates identical creates and rejects conflicting reuse of a key', () => {
    const store = createShopDemo()
    const order = store.createOrder(createInput)

    expect(store.createOrder(createInput)).toBe(order)
    expect(store.orders).toHaveLength(1)
    expect(() => store.createOrder({ ...createInput, quantity: 3 })).toThrow('幂等键参数冲突')
  })
})

describe('sandbox payment state machine', () => {
  it('moves through paying to paid and deduplicates the same result event', () => {
    const store = createShopDemo()
    const order = store.createOrder(createInput)

    store.startPayment(order.id, order.version, 'simulated_success', 'pay-operation-1')
    expect(order.status).toBe('paying')
    expect(order.paymentMethod).toBe('simulated_success')

    const paid = store.resolvePayment(order.id, order.version, 'paid', 'payment-event-1')
    expect(paid.status).toBe('paid')
    expect(store.resolvePayment(order.id, 1, 'paid', 'payment-event-1')).toBe(paid)
    expect(() => store.cancelOrder(order.id, order.version)).toThrow('终态')
    expect(() => store.startPayment(order.id, order.version, 'simulated_success', 'pay-operation-2')).toThrow('待付款')
  })

  it('supports a simulated failure without allowing a conflicting success event', () => {
    const store = createShopDemo()
    const order = store.createOrder({ ...createInput, idempotencyKey: 'create-failed-order' })

    store.startPayment(order.id, order.version, 'simulated_failure', 'pay-failure')
    store.resolvePayment(order.id, order.version, 'failed', 'failed-event')

    expect(order.status).toBe('failed')
    expect(() => store.resolvePayment(order.id, order.version, 'paid', 'late-success')).toThrow('终态')
  })

  it('keeps cancelled and expired orders terminal', () => {
    const store = createShopDemo()
    const cancelled = store.createOrder({ ...createInput, idempotencyKey: 'create-cancelled' })
    const expired = store.createOrder({ ...createInput, idempotencyKey: 'create-expired' })

    store.cancelOrder(cancelled.id, cancelled.version)
    store.expireOrder(expired.id, expired.version)

    expect(cancelled.status).toBe('cancelled')
    expect(expired.status).toBe('expired')
    expect(() => store.startPayment(cancelled.id, cancelled.version, 'simulated_success', 'cancelled-pay')).toThrow('待付款')
    expect(() => store.startPayment(expired.id, expired.version, 'simulated_success', 'expired-pay')).toThrow('待付款')
  })

  it('checks versions and does not extend the stored expiry while counting down', () => {
    const base = Date.parse('2026-10-15T12:00:00Z')
    const store = createShopDemo({ now: () => base })
    const order = store.createOrder(createInput)
    const expiresAt = order.expiresAt

    expect(() => store.cancelOrder(order.id, 0)).toThrow('订单版本已变化')
    expect(store.remainingSeconds(order.id, base)).toBe(900)
    expect(store.remainingSeconds(order.id, base + 60_000)).toBe(840)
    expect(order.expiresAt).toBe(expiresAt)
  })

  it('expires an overdue order inside the state machine before payment starts', () => {
    const base = Date.parse('2026-10-15T12:00:00Z')
    let now = base
    const store = createShopDemo({ now: () => now })
    const pending = store.createOrder(createInput)
    const paying = store.createOrder({ ...createInput, idempotencyKey: 'overdue-paying' })
    store.startPayment(paying.id, paying.version, 'simulated_success', 'start-before-expiry')
    now += 16 * 60_000

    expect(() => store.startPayment(pending.id, pending.version, 'simulated_success', 'late-pay')).toThrow('已过期')
    expect(() => store.resolvePayment(paying.id, paying.version, 'paid', 'late-result')).toThrow('已过期')
    expect(pending.status).toBe('expired')
    expect(paying.status).toBe('expired')
  })

  it('resets local orders and command deduplication state', () => {
    const store = createShopDemo()
    store.createOrder(createInput)

    store.reset()

    expect(store.orders).toEqual([])
    expect(store.createOrder(createInput).orderNumber).toBe('SANDBOX-0001')
  })
})

describe('sandbox shop page contract', () => {
  it('exposes the complete fictional checkout flow without real payment or unsafe HTML', () => {
    for (const text of ['shopDemo', '虚构配送资料', '订单金额快照', '倒计时', '模拟成功', '模拟失败', '创建新的沙箱订单', '本站客服']) {
      expect(commerceSource).toContain(text)
    }
    expect(commerceSource).not.toMatch(/银行卡|卡号|CVV|支付宝|微信支付|PayPal|Stripe/i)
    expect(commerceSource).not.toMatch(/v-html|innerHTML|https?:\/\/.*checkout/i)
  })
})
