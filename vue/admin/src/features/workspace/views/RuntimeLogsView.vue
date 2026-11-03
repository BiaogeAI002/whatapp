<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError,
  api,
  type RuntimeLogQuery,
  type RuntimeLogView,
} from '@wa/api-client'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { platformAuthStore } from '../../auth/platformAuthStore'

const rows = ref<RuntimeLogView[]>([])
const loading = ref(false)
const error = ref('')
const detail = ref<RuntimeLogView>()
const filters = reactive({
  level: '' as '' | RuntimeLogView['level'],
  component: '',
  event: '',
  requestId: '',
})

const permissions = computed(
  () => new Set(platformAuthStore.session?.permissions ?? []),
)
const authenticated = computed(
  () => platformAuthStore.status === 'authenticated',
)
const canRead = computed(() => permissions.value.has('platform.runtime_logs.read'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '运行日志读取失败'
}

function requestQuery(): RuntimeLogQuery {
  return {
    ...(filters.level ? { level: filters.level } : {}),
    ...(filters.component.trim()
      ? { component: filters.component.trim() }
      : {}),
    ...(filters.event.trim() ? { event: filters.event.trim() } : {}),
    ...(filters.requestId.trim()
      ? { request_id: filters.requestId.trim() }
      : {}),
    limit: 50,
  }
}

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    if (platformAuthStore.status === 'unknown') {
      await platformAuthStore.initialize()
    }
    if (!authenticated.value) {
      rows.value = []
      return
    }
    if (!canRead.value) {
      rows.value = []
      error.value = '缺少 platform.runtime_logs.read 权限'
      return
    }
    const result = await api.listPlatformRuntimeLogs(requestQuery())
    rows.value = result.data
  } catch (caught) {
    rows.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function search() {
  await load()
}

async function resetFilters() {
  filters.level = ''
  filters.component = ''
  filters.event = ''
  filters.requestId = ''
  await search()
}

function onAuthenticated() {
  error.value = ''
  void load()
}

function levelLabel(value: RuntimeLogView['level']) {
  return ({ info: '信息', warning: '警告', error: '错误' } as const)[value]
}

function levelType(value: RuntimeLogView['level']) {
  return value === 'error' ? 'danger' : value === 'warning' ? 'warning' : 'info'
}

function formatTime(value: string) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value || '未提供'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(date)
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page runtime-page">
    <div class="page-heading">
      <div>
        <h1>运行日志</h1>
        <p>平台 P 会话只读查询本进程安全日志摘要；不展示原始异常正文、路径或查询串。</p>
      </div>
      <div class="table-actions">
        <el-tag type="success" effect="plain">F21.01-E · connected</el-tag>
        <PlatformAuthPanel @authenticated="onAuthenticated" />
      </div>
    </div>

    <el-alert
      title="当前视图基于单进程本地 JSON 日志；多实例聚合、长期保留、告警和远程采集不在本切片内。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="error"
      class="runtime-error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />
    <el-alert
      v-else-if="!authenticated"
      class="page-notice"
      title="请先建立平台 P 会话；该查询不接受租户 M、支持 S 或 API Key K 身份。"
      type="warning"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="runtime-toolbar">
      <el-select v-model="filters.level" aria-label="日志等级筛选" placeholder="全部等级" clearable>
        <el-option label="信息" value="info" />
        <el-option label="警告" value="warning" />
        <el-option label="错误" value="error" />
      </el-select>
      <el-input v-model="filters.component" aria-label="运行组件筛选" placeholder="组件" clearable />
      <el-input v-model="filters.event" aria-label="运行事件筛选" placeholder="事件" clearable />
      <el-input v-model="filters.requestId" aria-label="请求 ID 筛选" placeholder="请求 ID" clearable />
      <el-button type="primary" :disabled="!canRead" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </el-card>

    <el-skeleton v-if="loading" :rows="9" animated />
    <el-card v-else shadow="never" class="runtime-table-card">
      <el-empty v-if="!rows.length" description="当前筛选范围没有运行日志" />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="时间" min-width="170">
          <template #default="{ row }">{{ formatTime(row.occurred_at) }}</template>
        </el-table-column>
        <el-table-column label="等级" width="90">
          <template #default="{ row }">
            <el-tag :type="levelType(row.level)" effect="plain">{{ levelLabel(row.level) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="component" label="组件" width="180" />
        <el-table-column prop="event" label="事件" min-width="170" />
        <el-table-column prop="summary" label="安全摘要" min-width="240" show-overflow-tooltip />
        <el-table-column prop="request_id" label="请求 ID" min-width="150" />
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button link type="primary" @click="detail = row">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-drawer
      :model-value="!!detail"
      title="运行日志详情"
      size="min(600px, 95vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="时间">{{ formatTime(detail.occurred_at) }}</el-descriptions-item>
          <el-descriptions-item label="等级">{{ levelLabel(detail.level) }}</el-descriptions-item>
          <el-descriptions-item label="组件">{{ detail.component }}</el-descriptions-item>
          <el-descriptions-item label="事件">{{ detail.event || '未提供' }}</el-descriptions-item>
          <el-descriptions-item label="请求 ID">{{ detail.request_id ?? '未提供' }}</el-descriptions-item>
          <el-descriptions-item label="安全摘要">{{ detail.summary }}</el-descriptions-item>
        </el-descriptions>
        <h3>允许的结构化字段</h3>
        <div class="runtime-metadata">
          <div v-for="(value, key) in detail.metadata" :key="key">
            <span>{{ key }}</span>
            <strong>{{ value }}</strong>
          </div>
        </div>
      </template>
    </el-drawer>
  </section>
</template>
