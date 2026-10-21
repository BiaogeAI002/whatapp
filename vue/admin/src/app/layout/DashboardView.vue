<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { pages, groups } from '../../features/workspace/catalog'
import { perspective } from '../../features/workspace/demo'
import { authStore } from '../../features/auth/authStore'
import { ApiError, api, type DashboardSourceError } from '@wa/api-client'
import { frontendIntegrationRegistry } from '../../features/workspace/apiIntegrationRegistry'
import ReCol from '../../vendor/pure-admin/ReCol'
const dashboardStatus = ref<'idle' | 'ok' | 'partial' | 'error'>('idle')
const dashboardErrors = ref<DashboardSourceError[]>([])
const dashboardError = ref('')
async function loadDashboard() {
  try {
    // 工作台聚合走真实 API04；partial 是服务端显式降级态，不回退本地演示数据。
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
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
    <el-alert title="本阶段完成前端页面与本地演示。连接、发送、发布、采集和任务调度尚未启用。" type="info" :closable="false" show-icon />
    <div class="dashboard-groups"><el-card v-for="group in groups" :key="group" shadow="never"><template #header><strong>{{ group }}</strong></template><div class="shortcut-list"><router-link v-for="page in pages.filter(item => item.group === group && (!item.platform || perspective.role === '管理员'))" :key="page.id" :to="page.path"><span>{{ page.title }}</span><el-tag size="small" :type="page.conditional ? 'warning' : integrationType(page.id)">{{ page.conditional ? '条件功能' : integrationLabel(page.id) }}</el-tag></router-link></div></el-card></div>
  </section>
</template>
