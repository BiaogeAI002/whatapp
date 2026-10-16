<script setup lang="ts">
import { computed } from 'vue'
import { pages, groups } from '../../features/workspace/catalog'
import { perspective } from '../../features/workspace/demo'
import { frontendIntegrationRegistry } from '../../features/workspace/apiIntegrationRegistry'
import ReCol from '../../vendor/pure-admin/ReCol'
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
  <section><div class="page-heading"><div><h1>工作台概览</h1><p>浏览前端工作空间；真实数据和调度待后端接入。</p></div><el-tag>前端演示</el-tag></div>
    <el-row :gutter="16" class="dashboard-summary"><ReCol :value="4" :xs="12"><el-card shadow="never"><span>功能分组</span><strong>{{ groups.length }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>页面入口</span><strong>{{ pages.length }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>功能地图</span><strong>F01–F22</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>API 已接入</span><strong>{{ connectedCount }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>适配器就绪</span><strong>{{ adapterReadyCount }}</strong></el-card></ReCol><ReCol :value="4" :xs="12"><el-card shadow="never"><span>本地演示</span><strong>{{ demoOnlyCount }}</strong></el-card></ReCol></el-row>
    <el-alert title="本阶段完成前端页面与本地演示。连接、发送、发布、采集和任务调度尚未启用。" type="info" :closable="false" show-icon />
    <div class="dashboard-groups"><el-card v-for="group in groups" :key="group" shadow="never"><template #header><strong>{{ group }}</strong></template><div class="shortcut-list"><router-link v-for="page in pages.filter(item => item.group === group && (!item.platform || perspective.role === '管理员'))" :key="page.id" :to="page.path"><span>{{ page.title }}</span><el-tag size="small" :type="page.conditional ? 'warning' : integrationType(page.id)">{{ page.conditional ? '条件功能' : integrationLabel(page.id) }}</el-tag></router-link></div></el-card></div>
  </section>
</template>
