<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { commerceDemo, type BillingStatement } from '../commerceDemo'

const store = commerceDemo
const detail = ref<BillingStatement>()
const totals = computed(() => store.billingTotals())
function money(value: number, currency: string) { return new Intl.NumberFormat('zh-CN', { style: 'currency', currency }).format(value / 100) }
function sourceLabel(source: BillingStatement['source']) { return source === 'platform_estimate' ? '平台估算' : '供应商实际' }
function createExport(statement: BillingStatement) { store.createBillingExport(statement.id); ElMessage.success('已创建本地账单导出任务') }
function completeExport(id: string) { try { store.completeBillingExport(id) } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '任务无法推进') } }
</script>

<template>
  <section class="workspace-page commerce-page">
    <div class="page-heading"><div><h1>费用与账单</h1><p>账单按币种和来源分开；金额使用整数最小货币单位生成。</p></div><el-tag effect="plain">F17 · 前端演示</el-tag></div>
    <el-alert title="本阶段没有钱包、佣金、在线付款、退款或自动扣款；供应商实际账单与平台估算独立展示。" type="info" :closable="false" show-icon />
    <div class="billing-totals"><el-card v-for="(amount, currency) in totals" :key="currency" shadow="never"><span>{{ currency }} 独立合计</span><strong>{{ money(amount, String(currency)) }}</strong><small>不同币种不相加</small></el-card></div>
    <el-card shadow="never" class="billing-table-card"><template #header><div class="market-section-heading"><h2>账单报表</h2><span>{{ store.billingStatements.length }} 个币种报表</span></div></template><el-table :data="store.billingStatements" stripe><el-table-column prop="period" label="账期" width="115" /><el-table-column prop="currency" label="币种" width="90" /><el-table-column label="金额" min-width="130"><template #default="{ row }"><strong>{{ money(row.amountMinor, row.currency) }}</strong></template></el-table-column><el-table-column label="来源" min-width="130"><template #default="{ row }">{{ sourceLabel(row.source) }}</template></el-table-column><el-table-column prop="lineCount" label="流水行数" width="100" /><el-table-column label="状态" width="110"><template #default="{ row }"><el-tag :type="row.status === 'issued' ? 'success' : 'warning'" effect="plain">{{ row.status === 'issued' ? '已出具' : '估算中' }}</el-tag></template></el-table-column><el-table-column label="操作" width="150"><template #default="{ row }"><el-button link type="primary" @click="detail = row">详情</el-button><el-button link @click="createExport(row)">导出</el-button></template></el-table-column></el-table></el-card>
    <el-card shadow="never" class="billing-export-card"><template #header><div class="market-section-heading"><h2>导出任务</h2><span>文件入口等待 API17/API20</span></div></template><el-empty v-if="!store.billingExports.length" description="尚未创建账单导出" /><div v-else class="billing-export-list"><article v-for="job in store.billingExports" :key="job.id"><strong>{{ job.statementId }}</strong><el-tag :type="job.status === 'completed' ? 'success' : 'warning'" effect="plain">{{ job.status === 'completed' ? '已完成' : '等待中' }}</el-tag><el-button v-if="job.status === 'queued'" link type="primary" @click="completeExport(job.id)">推进演示</el-button><span v-else>真实下载待接入</span></article></div></el-card>
    <el-drawer :model-value="!!detail" title="账单详情" size="min(560px, 95vw)" @close="detail = undefined"><el-descriptions v-if="detail" :column="1" border><el-descriptions-item label="账期">{{ detail.period }}</el-descriptions-item><el-descriptions-item label="币种">{{ detail.currency }}</el-descriptions-item><el-descriptions-item label="金额">{{ money(detail.amountMinor, detail.currency) }}</el-descriptions-item><el-descriptions-item label="来源">{{ sourceLabel(detail.source) }}</el-descriptions-item><el-descriptions-item label="流水行数">{{ detail.lineCount }}</el-descriptions-item><el-descriptions-item label="支付能力">未提供真实付款入口</el-descriptions-item></el-descriptions><el-alert title="后续改价不会改变本账单快照；修正必须创建新的调整流水。" type="info" :closable="false" class="page-notice" /></el-drawer>
  </section>
</template>
