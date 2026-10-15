<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { commerceDemo, type QuotaReservation } from '../commerceDemo'

const store = commerceDemo
const tab = ref('quota')
const reserveOpen = ref(false)
const scheduleOpen = ref(false)
const reserveDraft = reactive({ metric: 'messages', operationId: 'demo-operation', units: 1 })
const scheduleDraft = reactive({ planVersionId: 'plan-enterprise-v1', startsAt: '2026-11-01', endsAt: '2026-12-01' })
const quotas = computed(() => store.quotaBuckets.map(bucket => store.quota(bucket.metric)))
const plans = computed(() => [...store.plans].sort((a, b) => b.version - a.version))

function reserve() { try { store.reserveQuota(reserveDraft.metric, reserveDraft.operationId, reserveDraft.units); reserveOpen.value = false; ElMessage.success('已创建本地额度预留') } catch (error) { ElMessage.warning(message(error)) } }
function settle(row: QuotaReservation, result: 'consumed' | 'released' | 'unknown') { try { store.settleReservation(row.id, result); ElMessage.success('已推进本地额度状态') } catch (error) { ElMessage.warning(message(error)) } }
function schedule() { try { store.scheduleSubscription(scheduleDraft.planVersionId, scheduleDraft.startsAt, scheduleDraft.endsAt); scheduleOpen.value = false; ElMessage.success('已创建本地订阅变更') } catch (error) { ElMessage.warning(message(error)) } }
function money(value: number, currency: string) { return new Intl.NumberFormat('zh-CN', { style: 'currency', currency }).format(value / 100) }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page commerce-page">
    <div class="page-heading"><div><h1>订阅与用量</h1><p>当前订阅权益使用固定快照；额度预留、消费和使用流水分别展示。</p></div><el-tag effect="plain">F17 · 前端演示</el-tag></div>
    <el-alert title="额度操作仅为本地状态机演示；真实并发控制必须由后端数据库事务完成。" type="warning" :closable="false" show-icon />
    <el-card shadow="never" class="subscription-hero"><div><span>当前订阅</span><h2>{{ store.subscription.planName }} v{{ store.subscription.planVersion }}</h2><p>{{ store.subscription.startsAt }} 至 {{ store.subscription.endsAt }}</p></div><el-tag type="success" size="large">有效订阅</el-tag><div><el-button @click="scheduleOpen = true">计划变更</el-button></div></el-card>
    <div class="subscription-entitlements"><el-card v-for="item in store.subscription.entitlementSnapshot" :key="item.feature" shadow="never"><span>{{ item.label }}</span><strong>{{ item.limit === null ? '不限量展示' : item.limit.toLocaleString() }}</strong><small>订阅时权益快照</small></el-card></div>

    <el-tabs v-model="tab" class="commerce-tabs">
      <el-tab-pane label="额度状态" name="quota"><div class="quota-grid"><el-card v-for="item in quotas" :key="item.metric" shadow="never"><div class="quota-heading"><strong>{{ item.label }}</strong><span>{{ item.remaining }} 可用</span></div><el-progress :percentage="Math.round(((item.consumed + item.reserved) / item.limit) * 100)" /><div class="quota-facts"><span>已消费 {{ item.consumed }}</span><span>预留 {{ item.reserved }}</span><span>上限 {{ item.limit }}</span></div></el-card></div><div class="commerce-section-heading"><h2>额度预留</h2><el-button type="primary" @click="reserveOpen = true">模拟预留</el-button></div><el-empty v-if="!store.reservations.length" description="尚无本地额度预留" /><el-table v-else :data="store.reservations" stripe><el-table-column prop="operationId" label="操作 ID" min-width="160" /><el-table-column prop="metric" label="指标" width="110" /><el-table-column prop="units" label="数量" width="80" /><el-table-column prop="status" label="状态" min-width="155" /><el-table-column label="推进演示" width="250"><template #default="{ row }"><template v-if="row.status === 'reserved'"><el-button link type="primary" @click="settle(row, 'consumed')">消费</el-button><el-button link @click="settle(row, 'released')">释放</el-button><el-button link type="warning" @click="settle(row, 'unknown')">未知结果</el-button></template><span v-else>终态只读</span></template></el-table-column></el-table></el-tab-pane>
      <el-tab-pane label="使用流水" name="ledger"><el-alert title="流水只追加，不提供编辑或删除；调整会创建引用原记录的新行。" type="info" :closable="false" /><el-table :data="[...store.usageLedger].reverse()" stripe class="ledger-table"><el-table-column prop="occurredAt" label="时间" min-width="145" /><el-table-column prop="eventId" label="事件" min-width="170" /><el-table-column prop="metric" label="指标" width="105" /><el-table-column prop="units" label="数量" width="80" /><el-table-column label="金额" width="125"><template #default="{ row }">{{ money(row.amountMinor, row.currency) }}</template></el-table-column><el-table-column prop="priceVersion" label="价格版本" width="105" /><el-table-column label="类型" width="100"><template #default="{ row }"><el-tag :type="row.kind === 'adjustment' ? 'warning' : 'info'" effect="plain">{{ row.kind === 'adjustment' ? '调整' : '使用' }}</el-tag></template></el-table-column></el-table></el-tab-pane>
      <el-tab-pane label="订阅变更" name="changes"><el-empty v-if="!store.subscriptionChanges.length" description="没有计划中的订阅变更" /><el-timeline v-else><el-timeline-item v-for="item in store.subscriptionChanges" :key="item.id" :timestamp="item.createdAt"><strong>{{ item.planName }}</strong><p>{{ item.startsAt }} 至 {{ item.endsAt }}</p><el-tag type="warning" effect="plain">待生效</el-tag></el-timeline-item></el-timeline></el-tab-pane>
    </el-tabs>

    <el-dialog v-model="reserveOpen" title="模拟额度预留" width="min(500px, 94vw)"><el-form label-position="top"><el-form-item label="额度指标"><el-select v-model="reserveDraft.metric"><el-option v-for="item in store.quotaBuckets" :key="item.metric" :label="item.label" :value="item.metric" /></el-select></el-form-item><el-form-item label="操作 ID"><el-input v-model="reserveDraft.operationId" /></el-form-item><el-form-item label="数量"><el-input-number v-model="reserveDraft.units" :min="1" /></el-form-item></el-form><template #footer><el-button @click="reserveOpen = false">取消</el-button><el-button type="primary" @click="reserve">预留</el-button></template></el-dialog>
    <el-dialog v-model="scheduleOpen" title="计划订阅变更" width="min(520px, 94vw)"><el-form label-position="top"><el-form-item label="目标套餐版本"><el-select v-model="scheduleDraft.planVersionId"><el-option v-for="plan in plans" :key="plan.id" :label="`${plan.name} v${plan.version}`" :value="plan.id" /></el-select></el-form-item><el-form-item label="开始日期"><el-date-picker v-model="scheduleDraft.startsAt" type="date" value-format="YYYY-MM-DD" /></el-form-item><el-form-item label="结束日期"><el-date-picker v-model="scheduleDraft.endsAt" type="date" value-format="YYYY-MM-DD" /></el-form-item></el-form><template #footer><el-button @click="scheduleOpen = false">取消</el-button><el-button type="primary" @click="schedule">创建变更</el-button></template></el-dialog>
  </section>
</template>
