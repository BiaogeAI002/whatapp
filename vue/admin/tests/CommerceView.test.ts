import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import CommerceView from '../src/features/workspace/views/CommerceView.vue'
import commerceSource from '../src/features/workspace/views/CommerceView.vue?raw'
import { shopDemo } from '../src/features/workspace/shopDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(CommerceView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(item =>
    item.textContent?.trim().startsWith(text),
  ) as HTMLButtonElement | undefined
}
async function openCheckout(wrapper: VueWrapper, quantity: number) {
  bodyButton('立即体验沙箱购买')?.click()
  await flushPromises()
  await wrapper.find('input[name="quantity"]').setValue(String(quantity))
  await flushPromises()
  bodyButton('创建沙箱订单')?.click()
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  shopDemo.reset()
  vi.stubGlobal('fetch', vi.fn())
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.restoreAllMocks()
  vi.useRealTimers()
  vi.unstubAllGlobals()
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('CommerceView sandbox purchase state machine', () => {
  it('freezes the order amount snapshot from the product version and quantity', async () => {
    const wrapper = render()
    await flushPromises()
    const createOrder = vi.spyOn(shopDemo, 'createOrder')

    await openCheckout(wrapper, 3)

    expect(createOrder).toHaveBeenCalledWith({
      productId: 'demo-product-service-kit',
      expectedProductVersion: 3,
      quantity: 3,
      deliveryProfileId: 'demo-delivery-north',
      idempotencyKey: 'create-order-1',
    })
    const order = shopDemo.orders[0]!
    expect(order.subtotalMinor).toBe(75000)
    expect(order.shippingMinor).toBe(8000)
    expect(order.amountMinor).toBe(83000)
    expect(order.productSnapshot).toMatchObject({
      name: '远程服务体验套装',
      version: 3,
      unitPriceMinor: 25000,
    })
    expect(order.deliverySnapshot).toMatchObject({
      id: 'demo-delivery-north',
      fictional: true,
    })
    expect(document.body.textContent).toContain('SANDBOX-0001')
    expect(document.body.textContent).toContain('¥830.00')
  })

  it('settles a simulated success order as paid and terminal', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 2)
    expect(shopDemo.orders[0]?.amountMinor).toBe(58000)

    bodyButton('确认模拟付款')?.click()
    await flushPromises()

    const order = shopDemo.orders[0]!
    expect(order.status).toBe('paid')
    expect(document.body.textContent).toContain('模拟支付成功')
    expect(document.body.textContent).toContain('SANDBOX-0001')
    expect(() => shopDemo.cancelOrder(order.id, order.version)).toThrow('终态')
  })

  it('settles a simulated failure as failed without becoming paid', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 1)
    const failure = document.body.querySelector(
      'input[type="radio"][value="simulated_failure"]',
    ) as HTMLInputElement
    failure.click()
    await flushPromises()

    bodyButton('确认模拟付款')?.click()
    await flushPromises()

    expect(shopDemo.orders[0]?.status).toBe('failed')
    expect(document.body.textContent).toContain('模拟支付失败')
    expect(document.body.textContent).not.toContain('模拟支付成功')
  })

  it('expires the pending order when the countdown reaches zero', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 1)
    expect(shopDemo.orders[0]?.status).toBe('pending')
    const countdown = document.body.querySelector(
      '.checkout-countdown strong',
    )
    expect(countdown?.textContent).toMatch(/^\d{2}:\d{2}$/)

    await vi.advanceTimersByTimeAsync(902_000)
    await flushPromises()

    expect(shopDemo.orders[0]?.status).toBe('expired')
    expect(document.body.textContent).toContain('已过期')
    expect(document.body.textContent).toContain('该订单已经进入终态')
  })

  it('never calls a real payment or backend API during the sandbox flow', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 1)
    bodyButton('确认模拟付款')?.click()
    await flushPromises()

    expect(shopDemo.orders[0]?.status).toBe('paid')
    expect(globalThis.fetch).not.toHaveBeenCalled()
    expect(commerceSource).not.toContain('@wa/api-client')
    expect(commerceSource).not.toMatch(/fetch\(/)
  })
})
