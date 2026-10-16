<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { runtimeAdminDemo, type RuntimeLog } from '../runtimeAdminDemo'

const store = runtimeAdminDemo
const filters = reactive({ query: '', level: '', component: '' })
const state = ref<'data' | 'loading' | 'error' | 'empty'>('data')
const detail = ref<RuntimeLog>()
const logs = computed(() => state.value === 'empty' ? [] : store.runtimeLogs.filter(item => (!filters.query || `${item.event}${item.requestId}${item.summary}`.toLowerCase().includes(filters.query.toLowerCase())) && (!filters.level || item.level === filters.level) && (!filters.component || item.component === filters.component)))
const components = computed(() => [...new Set(store.runtimeLogs.map(item => item.component))])
function levelLabel(value: RuntimeLog['level']) { return ({ info: '信息', warning: '警告', error: '错误' } as const)[value] }
function levelType(value: RuntimeLog['level']) { return value === 'error' ? 'danger' : value === 'warning' ? 'warning' : 'info' }
</script>

<template>
  <section class="workspace-page runtime-page"><div class="page-heading"><div><h1>运行日志</h1><p>按等级、组件、事件和请求 ID 查看安全摘要，不展示原始异常正文。</p></div><el-tag effect="plain">F21 · 只读演示</el-tag></div><el-alert title="日志字段经过白名单和脱敏处理；秘密、验证码、消息正文及完整异常栈不会在页面中出现。" type="warning" :closable="false" show-icon />
    <el-card shadow="never" class="runtime-toolbar"><div><el-input v-model="filters.query" aria-label="搜索运行日志" placeholder="事件、摘要或请求 ID" clearable /><el-select v-model="filters.level" aria-label="日志等级筛选" placeholder="全部等级" clearable><el-option label="信息" value="info" /><el-option label="警告" value="warning" /><el-option label="错误" value="error" /></el-select><el-select v-model="filters.component" aria-label="运行组件筛选" placeholder="全部组件" clearable><el-option v-for="item in components" :key="item" :label="item" :value="item" /></el-select><el-button @click="filters.query = ''; filters.level = ''; filters.component = ''">重置</el-button></div><el-select v-model="state" aria-label="预览运行日志页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="9" animated /><el-result v-else-if="state === 'error'" icon="error" title="运行日志读取失败（演示）" sub-title="本页不会回退为读取原始日志文件。"><template #extra><el-button type="primary" @click="state = 'data'">重试</el-button></template></el-result><el-card v-else shadow="never" class="runtime-table-card"><el-empty v-if="!logs.length" description="当前范围没有运行日志"><el-button @click="state = 'data'; filters.query = ''; filters.level = ''; filters.component = ''">查看示例数据</el-button></el-empty><el-table v-else :data="logs" stripe><el-table-column prop="occurredAt" label="时间" min-width="150" /><el-table-column label="等级" width="90"><template #default="{ row }"><el-tag :type="levelType(row.level)" effect="plain">{{ levelLabel(row.level) }}</el-tag></template></el-table-column><el-table-column prop="component" label="组件" width="120" /><el-table-column prop="event" label="事件" min-width="160" /><el-table-column prop="summary" label="安全摘要" min-width="260" show-overflow-tooltip /><el-table-column prop="requestId" label="请求 ID" min-width="150" /><el-table-column label="操作" width="80"><template #default="{ row }"><el-button link type="primary" @click="detail = row">详情</el-button></template></el-table-column></el-table></el-card>
    <el-drawer :model-value="!!detail" title="运行日志详情" size="min(600px, 95vw)" @close="detail = undefined"><template v-if="detail"><el-descriptions :column="1" border><el-descriptions-item label="事件">{{ detail.event }}</el-descriptions-item><el-descriptions-item label="组件">{{ detail.component }}</el-descriptions-item><el-descriptions-item label="请求 ID">{{ detail.requestId }}</el-descriptions-item><el-descriptions-item label="安全摘要">{{ detail.summary }}</el-descriptions-item></el-descriptions><h3>允许的结构化字段</h3><div class="runtime-metadata"><div v-for="(value, key) in detail.metadata" :key="key"><span>{{ key }}</span><strong>{{ value }}</strong></div></div></template></el-drawer>
  </section>
</template>
