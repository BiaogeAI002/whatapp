<script setup lang="ts">
import { computed, ref } from 'vue'
const quantity = ref(1)
const state = ref('商品')
const amount = computed(() => 250 * quantity.value + 80)
function order() { state.value = '待付款' }
</script>
<template>
  <section><div class="page-heading"><div><h1>沙箱商店</h1><p>商品、配送资料和订单均为虚构，不收费、不发货。</p></div><el-tag type="warning">F22 · 仅本地模拟</el-tag></div>
    <div class="two-columns"><el-card shadow="never"><div class="media-placeholder shop-media">商品素材待配置</div><h2>演示商品</h2><p>固定规格 · 演示商户 · 沙箱配送区</p><h2>¥250.00</h2><el-input-number v-model="quantity" :min="1" :max="99" aria-label="购买数量" /><p>运费：¥80.00</p><el-button type="primary" @click="order">查看模拟订单</el-button></el-card>
      <el-card shadow="never"><template #header>订单预览</template><el-descriptions :column="1" border><el-descriptions-item label="状态">{{ state }}</el-descriptions-item><el-descriptions-item label="收件人">虚构收件人</el-descriptions-item><el-descriptions-item label="配送资料">示例地址，不采真实信息</el-descriptions-item><el-descriptions-item label="小计">¥{{ (quantity * 250).toFixed(2) }}</el-descriptions-item><el-descriptions-item label="总额">¥{{ amount.toFixed(2) }}</el-descriptions-item></el-descriptions><div v-if="state === '待付款'" class="table-actions"><el-button type="primary" @click="state = '模拟成功'">模拟成功</el-button><el-button @click="state = '模拟失败'">模拟失败</el-button><el-button @click="state = '已取消'">取消</el-button><el-button @click="state = '已过期'">模拟过期</el-button></div><el-result v-else-if="state !== '商品'" :icon="state === '模拟成功' ? 'success' : 'info'" :title="state" sub-title="终态不会触发付款回调或履约。" /></el-card></div>
  </section>
</template>
