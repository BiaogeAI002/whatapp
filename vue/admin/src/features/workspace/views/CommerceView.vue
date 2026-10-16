<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { shopDemo, type DemoOrder, type SimulatedPaymentMethod } from '../shopDemo'

type ShopStage = 'catalog' | 'confirmation' | 'checkout' | 'result'

const store = shopDemo
const product = computed(() => store.products[0]!)
const stage = ref<ShopStage>('catalog')
const quantity = ref(1)
const deliveryProfileId = ref(store.deliveryProfiles[0]?.id ?? '')
const selectedMethod = ref<SimulatedPaymentMethod>('simulated_success')
const currentOrder = ref<DemoOrder>()
const supportOpen = ref(false)
const nowMs = ref(Date.now())
let commandSequence = 0
const timer = globalThis.setInterval(() => { nowMs.value = Date.now() }, 1000)
onUnmounted(() => globalThis.clearInterval(timer))

const subtotalMinor = computed(() => product.value.unitPriceMinor * quantity.value)
const amountMinor = computed(() => subtotalMinor.value + product.value.shippingMinor)
const remaining = computed(() => currentOrder.value ? store.remainingSeconds(currentOrder.value.id, nowMs.value) : 0)
const countdown = computed(() => `${String(Math.floor(remaining.value / 60)).padStart(2, '0')}:${String(remaining.value % 60).padStart(2, '0')}`)
const activeStep = computed(() => ({ catalog: 0, confirmation: 1, checkout: 2, result: 3 })[stage.value])

watch(remaining, value => {
  const order = currentOrder.value
  if (value === 0 && order && ['pending', 'paying'].includes(order.status)) {
    try { store.expireOrder(order.id, order.version); stage.value = 'result' } catch { /* another local action already moved the order */ }
  }
})

function money(value: number) { return new Intl.NumberFormat('zh-CN', { style: 'currency', currency: 'CNY' }).format(value / 100) }
function nextKey(prefix: string) { commandSequence += 1; return `${prefix}-${commandSequence}` }
function openConfirmation() { stage.value = 'confirmation' }
function createOrder() {
  try {
    currentOrder.value = store.createOrder({ productId: product.value.id, expectedProductVersion: product.value.version, quantity: quantity.value, deliveryProfileId: deliveryProfileId.value, idempotencyKey: nextKey('create-order') })
    nowMs.value = Date.now()
    stage.value = 'checkout'
  } catch (error) { ElMessage.warning(message(error)) }
}
function pay() {
  const order = currentOrder.value
  if (!order) return
  try {
    store.startPayment(order.id, order.version, selectedMethod.value, nextKey('pay'))
    store.resolvePayment(order.id, order.version, selectedMethod.value === 'simulated_success' ? 'paid' : 'failed', nextKey('payment-event'))
    stage.value = 'result'
  } catch (error) { ElMessage.warning(message(error)) }
}
function cancelOrder() {
  const order = currentOrder.value
  if (!order) return
  try { store.cancelOrder(order.id, order.version); stage.value = 'result' } catch (error) { ElMessage.warning(message(error)) }
}
function expireOrder() {
  const order = currentOrder.value
  if (!order) return
  try { store.expireOrder(order.id, order.version); stage.value = 'result' } catch (error) { ElMessage.warning(message(error)) }
}
function newOrder() {
  currentOrder.value = undefined
  quantity.value = 1
  deliveryProfileId.value = store.deliveryProfiles[0]?.id ?? ''
  selectedMethod.value = 'simulated_success'
  stage.value = 'catalog'
}
function statusLabel(status: DemoOrder['status']) { return ({ pending: '待付款', paying: '模拟处理中', paid: '模拟支付成功', failed: '模拟支付失败', cancelled: '已取消', expired: '已过期' } as const)[status] }
function resultIcon(status: DemoOrder['status']) { return status === 'paid' ? 'success' : status === 'failed' ? 'error' : 'warning' }
function message(error: unknown) { return error instanceof Error ? error.message : '本地演示操作失败' }
</script>

<template>
  <section class="workspace-page sandbox-shop-page">
    <div class="page-heading"><div><h1>沙箱商店</h1><p>完成虚构商品、订单确认和模拟付款闭环，不收费、不发货、不采集真实支付资料。</p></div><el-tag type="warning" effect="dark">F22 · SANDBOX ONLY</el-tag></div>
    <el-alert title="这是明确隔离的前端沙箱。商品、商户、配送资料和付款结果均为虚构数据，不会产生真实付款、退款、库存或履约。" type="warning" :closable="false" show-icon />
    <el-card shadow="never" class="shop-progress-card"><el-steps :active="activeStep" finish-status="success" align-center><el-step title="商品" /><el-step title="确认订单" /><el-step title="沙箱收银台" /><el-step title="结果" /></el-steps></el-card>

    <div v-if="stage === 'catalog'" class="shop-product-layout">
      <el-card shadow="never" class="shop-product-visual"><div class="shop-product-art"><span>SANDBOX PRODUCT</span><strong>Remote<br>Service Kit</strong><small>虚构商品视觉 · 无第三方品牌素材</small></div></el-card>
      <el-card shadow="never" class="shop-product-detail"><div class="shop-merchant"><span>{{ product.merchantName }}</span><el-tag size="small" type="info">虚构商户</el-tag></div><h2>{{ product.name }}</h2><p class="shop-specification">{{ product.specification }}</p><strong class="shop-price">{{ money(product.unitPriceMinor) }}</strong><dl><div><dt>配送范围</dt><dd>{{ product.deliveryAreaLabel }}</dd></div><div><dt>商品版本</dt><dd>v{{ product.version }} · 创建订单时校验</dd></div><div><dt>运费</dt><dd>{{ money(product.shippingMinor) }}</dd></div></dl><p class="shop-description">{{ product.description }}</p><el-alert :title="product.purchaseNotice" type="info" :closable="false" /><el-button type="primary" size="large" @click="openConfirmation">立即体验沙箱购买</el-button></el-card>
    </div>

    <div v-else-if="stage === 'confirmation'" class="shop-confirm-layout">
      <el-card shadow="never"><template #header><div class="shop-section-heading"><div><h2>确认演示订单</h2><span>只允许选择系统提供的虚构配送资料</span></div><el-button link @click="stage = 'catalog'">返回商品</el-button></div></template><el-form label-position="top" @submit.prevent="createOrder"><el-form-item label="购买数量（1–99）" required><el-input-number v-model="quantity" name="quantity" :min="1" :max="99" :step="1" step-strictly aria-describedby="quantity-help" /><small id="quantity-help">数量仅用于本地金额演示，不代表库存。</small></el-form-item><el-form-item label="虚构配送资料" required><el-radio-group v-model="deliveryProfileId" class="delivery-profile-list"><el-radio v-for="profile in store.deliveryProfiles" :key="profile.id" :value="profile.id" border><strong>{{ profile.receiverLabel }}</strong><span>{{ profile.phoneMasked }} · {{ profile.fictionalAddress }}</span></el-radio></el-radio-group></el-form-item><el-button native-type="submit" type="primary" size="large">创建沙箱订单 · {{ money(amountMinor) }}</el-button></el-form></el-card>
      <el-card shadow="never" class="order-snapshot-card"><template #header><div class="shop-section-heading"><div><h2>订单金额快照</h2><span>金额来自商品版本，不接受客户端改价</span></div></div></template><div class="snapshot-product"><strong>{{ product.name }}</strong><span>{{ product.specification }}</span></div><dl class="amount-breakdown"><div><dt>{{ money(product.unitPriceMinor) }} × {{ quantity }}</dt><dd>{{ money(subtotalMinor) }}</dd></div><div><dt>固定沙箱运费</dt><dd>{{ money(product.shippingMinor) }}</dd></div><div class="amount-total"><dt>订单总额</dt><dd>{{ money(amountMinor) }}</dd></div></dl><el-alert title="创建后将冻结商品名、商户、规格、须知、配送资料和金额。" type="success" :closable="false" /></el-card>
    </div>

    <div v-else-if="stage === 'checkout' && currentOrder" class="shop-checkout-layout">
      <el-card shadow="never" class="checkout-main"><template #header><div class="shop-section-heading"><div><h2>沙箱收银台</h2><span>{{ currentOrder.orderNumber }}</span></div><el-tag type="warning">仅模拟</el-tag></div></template><div class="checkout-countdown"><span>订单倒计时</span><strong aria-live="polite">{{ countdown }}</strong><small>刷新页面不会延长服务器有效期；当前为前端状态机演示。</small></div><el-descriptions :column="1" border><el-descriptions-item label="虚构商户">{{ currentOrder.productSnapshot.merchantName }}</el-descriptions-item><el-descriptions-item label="商品快照">{{ currentOrder.productSnapshot.name }} · {{ currentOrder.productSnapshot.specification }}</el-descriptions-item><el-descriptions-item label="虚构配送">{{ currentOrder.deliverySnapshot.receiverLabel }} · {{ currentOrder.deliverySnapshot.fictionalAddress }}</el-descriptions-item><el-descriptions-item label="订单总额"><strong>{{ money(currentOrder.amountMinor) }}</strong></el-descriptions-item></el-descriptions><fieldset class="sandbox-methods"><legend>选择模拟结果</legend><el-radio-group v-model="selectedMethod"><el-radio value="simulated_success" border><strong>模拟成功</strong><span>订单进入 paid 终态</span></el-radio><el-radio value="simulated_failure" border><strong>模拟失败</strong><span>订单进入 failed 终态</span></el-radio></el-radio-group></fieldset><div class="checkout-actions"><el-button type="primary" size="large" @click="pay">确认模拟付款 · {{ money(currentOrder.amountMinor) }}</el-button><el-button size="large" @click="cancelOrder">取消订单</el-button><el-button link type="warning" @click="expireOrder">模拟过期</el-button></div></el-card>
      <el-card shadow="never" class="checkout-safety-card"><h3>本次演示不会发生</h3><ul><li>不会请求真实付款渠道</li><li>不会收集账户或支付凭据</li><li>不会扣款、退款或生成物流</li><li>不会向外部系统发送订单</li></ul><el-alert title="后端 API22 尚未接入；本页结果不能作为付款或履约凭证。" type="info" :closable="false" /></el-card>
    </div>

    <el-card v-else-if="stage === 'result' && currentOrder" shadow="never" class="shop-result-card"><el-result :icon="resultIcon(currentOrder.status)" :title="statusLabel(currentOrder.status)" :sub-title="`${currentOrder.orderNumber} · ${money(currentOrder.amountMinor)} · 仅本地沙箱结果`"><template #extra><el-button type="primary" size="large" @click="newOrder">创建新的沙箱订单</el-button><el-button @click="supportOpen = true">联系本站客服</el-button></template></el-result><el-alert title="该订单已经进入终态，任何后续模拟事件都不会使它重新付款或履约。" type="warning" :closable="false" /></el-card>

    <el-button class="shop-support-button" type="primary" round @click="supportOpen = true">本站客服</el-button>
    <el-drawer v-model="supportOpen" title="本站沙箱客服" size="min(460px, 94vw)"><div class="shop-support-copy"><el-alert title="客服入口只解释当前虚构商品和沙箱订单。" type="info" :closable="false" /><h3>咨询边界</h3><p>客服不会要求付款账号、验证码、支付资料、WhatsApp 凭据或真实收货地址。</p><p v-if="currentOrder">可提供的最小订单信息：{{ currentOrder.orderNumber }}、{{ statusLabel(currentOrder.status) }}、{{ money(currentOrder.amountMinor) }}。</p><p v-else>当前尚未创建沙箱订单。</p></div></el-drawer>
  </section>
</template>
