import { reactive } from 'vue'

export type DemoOrderStatus = 'pending' | 'paying' | 'paid' | 'failed' | 'cancelled' | 'expired'
export type SimulatedPaymentMethod = 'simulated_success' | 'simulated_failure'

export interface DemoProduct {
  id: string
  version: number
  name: string
  merchantName: string
  specification: string
  description: string
  purchaseNotice: string
  deliveryAreaLabel: string
  currency: 'CNY'
  unitPriceMinor: number
  shippingMinor: number
  sandbox: true
}

export interface DemoDeliveryProfile {
  id: string
  receiverLabel: string
  phoneMasked: string
  fictionalAddress: string
  fictional: true
}

export interface CreateDemoOrderInput {
  productId: string
  expectedProductVersion: number
  quantity: number
  deliveryProfileId: string
  idempotencyKey: string
}

export interface DemoOrder {
  id: string
  orderNumber: string
  status: DemoOrderStatus
  version: number
  quantity: number
  currency: 'CNY'
  subtotalMinor: number
  shippingMinor: number
  amountMinor: number
  productSnapshot: Omit<DemoProduct, 'id' | 'sandbox'> & { productId: string }
  deliverySnapshot: DemoDeliveryProfile
  paymentMethod?: SimulatedPaymentMethod
  createdAt: string
  expiresAt: string
}

const productSeeds: DemoProduct[] = [
  {
    id: 'demo-product-service-kit',
    version: 3,
    name: '远程服务体验套装',
    merchantName: '北岸演示商店',
    specification: '固定规格 · 数字服务演示包',
    description: '用于演示商品详情、订单确认和沙箱收银台，不代表真实库存或服务承诺。',
    purchaseNotice: '本商品、商户、价格和配送均为虚构数据；不会收费、发货或退款。',
    deliveryAreaLabel: '沙箱配送区 · 仅演示',
    currency: 'CNY',
    unitPriceMinor: 25000,
    shippingMinor: 8000,
    sandbox: true,
  },
]

const deliverySeeds: DemoDeliveryProfile[] = [
  { id: 'demo-delivery-north', receiverLabel: '虚构收件人 A', phoneMasked: '138 **** 0101', fictionalAddress: '示例北区 · 演示路 18 号（虚构）', fictional: true },
  { id: 'demo-delivery-south', receiverLabel: '虚构收件人 B', phoneMasked: '139 **** 0202', fictionalAddress: '示例南区 · 沙箱街 26 号（虚构）', fictional: true },
]

interface ShopDemoOptions {
  now?: () => number
}

interface CommandRecord {
  signature: string
  orderId: string
}

export function createShopDemo(options: ShopDemoOptions = {}) {
  const now = options.now ?? Date.now
  const state = reactive({
    products: productSeeds.map(item => ({ ...item })),
    deliveryProfiles: deliverySeeds.map(item => ({ ...item })),
    orders: [] as DemoOrder[],
  })
  const createRecords = new Map<string, CommandRecord>()
  const paymentRecords = new Map<string, CommandRecord>()
  const eventRecords = new Map<string, CommandRecord>()

  const api = Object.assign(state, {
    createOrder(input: CreateDemoOrderInput) {
      const signature = commandSignature(input)
      const existing = createRecords.get(input.idempotencyKey)
      if (existing) return replay(existing, signature, '创建订单幂等键参数冲突')
      if (!Number.isInteger(input.quantity) || input.quantity < 1 || input.quantity > 99) throw new Error('商品数量必须是 1 到 99 的整数')
      const product = state.products.find(item => item.id === input.productId)
      if (!product) throw new Error('沙箱商品不存在')
      if (product.version !== input.expectedProductVersion) throw new Error('商品版本已变化，请重新确认价格')
      const delivery = state.deliveryProfiles.find(item => item.id === input.deliveryProfileId)
      if (!delivery) throw new Error('虚构配送资料不存在')
      const subtotalMinor = product.unitPriceMinor * input.quantity
      const createdAtMs = now()
      const order: DemoOrder = {
        id: `demo-order-${state.orders.length + 1}`,
        orderNumber: `SANDBOX-${String(state.orders.length + 1).padStart(4, '0')}`,
        status: 'pending',
        version: 1,
        quantity: input.quantity,
        currency: product.currency,
        subtotalMinor,
        shippingMinor: product.shippingMinor,
        amountMinor: subtotalMinor + product.shippingMinor,
        productSnapshot: {
          productId: product.id,
          version: product.version,
          name: product.name,
          merchantName: product.merchantName,
          specification: product.specification,
          description: product.description,
          purchaseNotice: product.purchaseNotice,
          deliveryAreaLabel: product.deliveryAreaLabel,
          currency: product.currency,
          unitPriceMinor: product.unitPriceMinor,
          shippingMinor: product.shippingMinor,
        },
        deliverySnapshot: { ...delivery },
        createdAt: new Date(createdAtMs).toISOString(),
        expiresAt: new Date(createdAtMs + 15 * 60_000).toISOString(),
      }
      state.orders.unshift(order)
      createRecords.set(input.idempotencyKey, { signature, orderId: order.id })
      return state.orders[0]!
    },
    startPayment(id: string, expectedVersion: number, method: SimulatedPaymentMethod, operationKey: string) {
      const signature = commandSignature({ id, method })
      const existing = paymentRecords.get(operationKey)
      if (existing) return replay(existing, signature, '模拟付款幂等键参数冲突')
      const order = findOrder(id)
      assertVersion(order, expectedVersion)
      assertNotOverdue(order)
      if (order.status !== 'pending') throw new Error('只有待付款订单可以发起模拟付款')
      order.status = 'paying'
      order.paymentMethod = method
      order.version += 1
      paymentRecords.set(operationKey, { signature, orderId: order.id })
      return order
    },
    resolvePayment(id: string, expectedVersion: number, outcome: 'paid' | 'failed', eventKey: string) {
      const signature = commandSignature({ id, outcome })
      const existing = eventRecords.get(eventKey)
      if (existing) return replay(existing, signature, '模拟付款事件参数冲突')
      const order = findOrder(id)
      assertVersion(order, expectedVersion)
      assertNotOverdue(order)
      if (order.status !== 'paying') throw new Error('终态或非付款中订单不能接收模拟结果')
      if ((order.paymentMethod === 'simulated_success' && outcome !== 'paid') || (order.paymentMethod === 'simulated_failure' && outcome !== 'failed')) throw new Error('模拟方式与结果不一致')
      order.status = outcome
      order.version += 1
      eventRecords.set(eventKey, { signature, orderId: order.id })
      return order
    },
    cancelOrder(id: string, expectedVersion: number) {
      const order = findOrder(id)
      assertVersion(order, expectedVersion)
      if (!['pending', 'paying'].includes(order.status)) throw new Error('终态订单不能取消')
      order.status = 'cancelled'
      order.version += 1
      return order
    },
    expireOrder(id: string, expectedVersion: number) {
      const order = findOrder(id)
      assertVersion(order, expectedVersion)
      if (!['pending', 'paying'].includes(order.status)) throw new Error('终态订单不能过期')
      order.status = 'expired'
      order.version += 1
      return order
    },
    remainingSeconds(id: string, nowMs = now()) {
      const order = findOrder(id)
      return Math.max(0, Math.ceil((Date.parse(order.expiresAt) - nowMs) / 1000))
    },
    reset() {
      state.products = productSeeds.map(item => ({ ...item }))
      state.deliveryProfiles = deliverySeeds.map(item => ({ ...item }))
      state.orders = []
      createRecords.clear()
      paymentRecords.clear()
      eventRecords.clear()
    },
  })

  function findOrder(id: string) {
    const order = state.orders.find(item => item.id === id)
    if (!order) throw new Error('沙箱订单不存在')
    return order
  }
  function replay(record: CommandRecord, signature: string, conflictMessage: string) {
    if (record.signature !== signature) throw new Error(conflictMessage)
    return findOrder(record.orderId)
  }
  function assertNotOverdue(order: DemoOrder) {
    if (now() < Date.parse(order.expiresAt)) return
    if (['pending', 'paying'].includes(order.status)) {
      order.status = 'expired'
      order.version += 1
    }
    throw new Error('沙箱订单已过期')
  }
  return api
}

function assertVersion(order: DemoOrder, expectedVersion: number) {
  if (order.version !== expectedVersion) throw new Error('订单版本已变化')
}

function commandSignature(input: object) {
  return JSON.stringify(input)
}

export const shopDemo = createShopDemo()
