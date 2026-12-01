<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { pages, groups } from '../../features/workspace/catalog'
import { perspective } from '../../features/workspace/demo'
import { authStore } from '../../features/auth/authStore'
import { ApiError, api, type DashboardSourceError, type QuotaView } from '@wa/api-client'
import { frontendIntegrationRegistry } from '../../features/workspace/apiIntegrationRegistry'
import ReCol from '../../vendor/pure-admin/ReCol'
const quota = ref<QuotaView>()
const quotaLoading = ref(false)
const quotaError = ref('')
const quotaForbidden = ref(false)
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canReadQuota = computed(() => permissions.value.has('usage.read'))

/** F17.02-A：只读配额快照。remaining 直接绑定服务端值，禁止用 limit-consumed 重算。 */
async function loadQuota() {
  if (!canReadQuota.value) return
  quotaLoading.value = true
  quotaError.value = ''
  quotaForbidden.value = false
  // 任何一次重新请求都先清空旧值，失败时不得把上一次结果当当前值。
  quota.value = undefined
  try {
    const result = await api.getQuota()
    quota.value = result.data
  } catch (caught) {
    if (caught instanceof ApiError && caught.status === 403) {
      quotaForbidden.value = true
    } else {
      quotaError.value = caught instanceof ApiError
        ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
        : caught instanceof Error ? caught.message : '配额读取失败。'
    }
  } finally {
    quotaLoading.value = false
  }
}

function quotaLimitLabel(value: QuotaView) {
  return value.configured ? String(value.limit) : '未配置'
}

function quotaRemainingLabel(value: QuotaView) {
  // configured=false 显示「未配置」，不得显示 0/∞/不限；configured=true 原样展示（负值不 clamp）。
  return value.configured ? String(value.remaining) : '未配置'
}

function quotaPeriodLabel(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, '0')}`
}

const dashboardStatus = ref<'idle' | 'ok' | 'partial' | 'error'>('idle')
const dashboardErrors = ref<DashboardSourceError[]>([])
const dashboardError = ref('')
async function loadDashboard() {
  try {
    // 工作台聚合走真实 API04；partial 是服务端显式降级态，不回退本地演示数据。
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    void loadQuota()
    const result = await api.getDashboard()
    dashboardStatus.value = result.data.status
    dashboardErrors.value = result.data.errors
  } catch (caught) {
    dashboardStatus.value = 'error'
    dashboardError.value = caught instanceof ApiError
      ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
      : caught instanceof Error ? caught.message : '工作台 API 读取失败。'
  }
}
onMounted(() => { void loadDashboard() })
function countFeatures(state: 'connected' | 'adapter-ready' | 'demo-only') {
  return new Set(frontendIntegrationRegistry.filter(item => item.state === state).map(item => item.feature)).size
}
const connectedCount = computed(() => countFeatures('connected'))
const adapterReadyCount = computed(() => countFeatures('adapter-ready'))
const demoOnlyCount = computed(() => countFeatures('demo-only'))
function integrationForPage(pageId: string) {
  return frontendIntegrationRegistry.find(item => item.pageIds.includes(pageId))
}
function integrationLabel(pageId: string) {
  const state = integrationForPage(pageId)?.state
  return state === 'connected' ? 'API已接入' : state === 'adapter-ready' ? '适配器就绪' : '本地演示'
}
function integrationType(pageId: string) {
  const state = integrationForPage(pageId)?.state
  return state === 'connected' ? 'success' : state === 'adapter-ready' ? 'warning' : 'info'
}
</script>
<template>
  <section><div class="page-heading"><div><h1>工作台概览</h1><p>工作台聚合与功能目录已接入 API04；指标数据源按 T10 计划接入。</p></div><el-tag>API04 已接入</el-tag></div>
    <el-alert v-if="dashboardStatus === 'partial'" type="warning" :closable="false" show-icon
      :title="`数据源未接入：${dashboardErrors.map(item => item.source).join('、')}`"
      description="指标与明细按 T10 计划接入；本页不展示占位数值。" />
    <el-alert v-else-if="dashboardStatus === 'error'" type="error" :closable="false" show-icon :title="dashboardError" />
    <el-row :gutter="16" class="dashboard-summary"><ReCol :value="4" :xs="12"><el-card shadow="never"><span>功能分组</span><strong>{{ groups.length }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>页面入口</span><strong>{{ pages.length }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>功能地图</span><strong>F01–F22</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>API 已接入</span><strong>{{ connectedCount }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>适配器就绪</span><strong>{{ adapterReadyCount }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>本地演示</span><strong>{{ demoOnlyCount }}</strong></el-card></ReCol></el-row>
    <el-card v-if="canReadQuota" class="quota-panel" shadow="never">
      <template #header>
        <div class="quota-heading"><strong>本月消息配额（只读）</strong><el-tag effect="plain">API17</el-tag></div>
      </template>

      <el-skeleton v-if="quotaLoading" :rows="2" animated data-test="quota-loading" />
      <el-alert
        v-else-if="quotaForbidden"
        type="warning"
        :closable="false"
        show-icon
        data-test="quota-forbidden"
        title="无权限查看配额（usage.read 已被撤销）"
      />
      <template v-else-if="quotaError">
        <el-alert type="error" :title="quotaError" :closable="false" show-icon data-test="quota-error" />
        <el-button class="quota-retry" data-test="quota-retry" @click="loadQuota">重试</el-button>
      </template>

      <template v-else-if="quota">
      <dl class="quota-grid" data-test="quota-values">
        <div><dt>周期</dt><dd data-test="quota-period">{{ quotaPeriodLabel(quota.period_start) }}</dd></div>
        <div><dt>额度</dt><dd data-test="quota-limit">{{ quotaLimitLabel(quota) }}</dd></div>
        <div><dt>已预留</dt><dd data-test="quota-reserved">{{ quota.reserved }}</dd></div>
        <div><dt>已消耗</dt><dd data-test="quota-consumed">{{ quota.consumed }}</dd></div>
        <div><dt>剩余</dt><dd data-test="quota-remaining">{{ quotaRemainingLabel(quota) }}</dd></div>
      </dl>
      <el-button size="small" class="quota-refresh" data-test="quota-refresh" @click="loadQuota">刷新</el-button>
      </template>
      <p class="quota-note">剩余额度直接取服务端值，前端不重算。</p>
    </el-card>

    <el-alert title="本阶段完成前端页面与本地演示。连接、发送、发布、采集和任务调度尚未启用。" type="info" :closable="false" show-icon />
    <div class="dashboard-groups"><el-card v-for="group in groups" :key="group" shadow="never"><template #header><strong>{{ group }}</strong></template><div class="shortcut-list"><router-link v-for="page in pages.filter(item => item.group === group && (!item.platform || perspective.role === '管理员'))" :key="page.id" :to="page.path"><span>{{ page.title }}</span><el-tag size="small" :type="page.conditional ? 'warning' : integrationType(page.id)">{{ page.conditional ? '条件功能' : integrationLabel(page.id) }}</el-tag></router-link></div></el-card></div>
  </section>
</template>

<style scoped>
.quota-panel { margin: 16px 0; }
.quota-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.quota-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin: 0; }
.quota-grid dt { color: var(--el-text-color-secondary); font-size: 13px; }
.quota-grid dd { margin: 6px 0 0; font-size: 20px; font-weight: 600; }
.quota-note { color: var(--el-text-color-secondary); font-size: 13px; margin: 12px 0 0; }
.quota-retry { margin-top: 10px; }
</style>
