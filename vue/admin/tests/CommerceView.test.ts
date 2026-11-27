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
function toasts() {
  return Array.from(document.body.querySelectorAll('.el-message'))
    .map(node => node.textContent ?? '')
    .join(' | ')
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
    expect(wrapper.text()).not.toContain('模拟支付成功')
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

describe('CommerceView terminal actions, reset and local errors', () => {
  it('cancels the pending order and shows the cancelled terminal state', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 1)
    bodyButton('取消订单')?.click()
    await flushPromises()

    expect(shopDemo.orders[0]?.status).toBe('cancelled')
    expect(document.body.textContent).toContain('已取消')
    expect(document.body.textContent).toContain('该订单已经进入终态')
    // 终态后不能再付款：按钮已随 checkout 阶段一起消失
    expect(bodyButton('确认模拟付款')).toBeUndefined()
  })

  it('expires the order from the checkout action instead of leaving it pending', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 1)
    bodyButton('模拟过期')?.click()
    await flushPromises()

    expect(shopDemo.orders[0]?.status).toBe('expired')
    expect(document.body.textContent).toContain('已过期')
    expect(bodyButton('确认模拟付款')).toBeUndefined()
  })

  it('freezes the chosen fictional delivery profile instead of always using the first one', async () => {
    const wrapper = render()
    await flushPromises()
    bodyButton('立即体验沙箱购买')?.click()
    await flushPromises()

    const south = document.body.querySelector(
      'input[type="radio"][value="demo-delivery-south"]',
    ) as HTMLInputElement
    south.click()
    await flushPromises()

    bodyButton('创建沙箱订单')?.click()
    await flushPromises()

    expect(shopDemo.orders[0]?.deliverySnapshot).toMatchObject({
      id: 'demo-delivery-south',
      receiverLabel: '虚构收件人 B',
      fictional: true,
    })
    expect(document.body.textContent).toContain('虚构收件人 B')
  })

  it('starts a fresh sandbox order after a terminal result and resets the form', async () => {
    const wrapper = render()
    await flushPromises()

    await openCheckout(wrapper, 2)
    bodyButton('确认模拟付款')?.click()
    await flushPromises()
    expect(shopDemo.orders[0]?.status).toBe('paid')

    // 结果页的客服入口同样只讲这张订单，且可关
    bodyButton('联系本站客服')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('SANDBOX-0001')
    expect(document.body.textContent).toContain('模拟支付成功')
    wrapper.findComponent({ name: 'ElDrawer' }).vm.$emit('update:modelValue', false)
    await flushPromises()

    bodyButton('创建新的沙箱订单')?.click()
    await flushPromises()

    // 重置只是回到商品页，不产生第二张订单
    expect(shopDemo.orders).toHaveLength(1)
    expect(bodyButton('立即体验沙箱购买')).toBeDefined()

    bodyButton('立即体验沙箱购买')?.click()
    await flushPromises()
    const quantity = wrapper.find('input[name="quantity"]').element as HTMLInputElement
    expect(Number(quantity.value)).toBe(1)
  })

  it('returns from the confirmation step to the catalog without creating an order', async () => {
    const wrapper = render()
    await flushPromises()

    bodyButton('立即体验沙箱购买')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('订单金额快照')

    bodyButton('返回商品')?.click()
    await flushPromises()

    expect(shopDemo.orders).toHaveLength(0)
    expect(document.body.textContent).toContain('SANDBOX PRODUCT')
    expect(document.body.textContent).not.toContain('订单金额快照')
  })

  it('shows the minimal order facts in the support drawer and lets the drawer close', async () => {
    const wrapper = render()
    await flushPromises()

    bodyButton('本站客服')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('当前尚未创建沙箱订单')

    const drawer = wrapper.findComponent({ name: 'ElDrawer' })
    drawer.vm.$emit('update:modelValue', false)
    await flushPromises()
    expect(drawer.props('modelValue')).toBe(false)

    await openCheckout(wrapper, 1)
    bodyButton('本站客服')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain('SANDBOX-0001')
    expect(document.body.textContent).toContain('待付款')
  })

  it('shows the store message for a real Error and a fixed fallback for anything else', async () => {
    const wrapper = render()
    await flushPromises()
    bodyButton('立即体验沙箱购买')?.click()
    await flushPromises()

    const createOrder = vi.spyOn(shopDemo, 'createOrder')
    createOrder.mockImplementationOnce(() => {
      throw new Error('商品版本已变化')
    })
    bodyButton('创建沙箱订单')?.click()
    await flushPromises()

    expect(toasts()).toContain('商品版本已变化')
    expect(shopDemo.orders).toHaveLength(0)
    // 失败后仍停在确认页，不会被推到收银台
    expect(document.body.textContent).toContain('订单金额快照')
    expect(bodyButton('确认模拟付款')).toBeUndefined()

    createOrder.mockImplementationOnce(() => {
      // 非 Error 的抛出走兜底文案
      throw 'boom'
    })
    bodyButton('创建沙箱订单')?.click()
    await flushPromises()

    expect(toasts()).toContain('本地演示操作失败')
    expect(shopDemo.orders).toHaveLength(0)
    expect(document.body.textContent).toContain('订单金额快照')
  })
})
