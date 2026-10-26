<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError,
  api,
  type ApiKeyView,
  type ApiRequestQuery,
  type ApiRequestView,
  type ApiUsageView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

function defaultRange(): [string, string] {
  const to = new Date()
  const from = new Date(to.getTime() - 24 * 60 * 60 * 1000)
  return [from.toISOString(), to.toISOString()]
}

const requests = ref<ApiRequestView[]>([])
const usage = ref<ApiUsageView>()
const keys = ref<ApiKeyView[]>([])
const loading = ref(false)
const usageLoading = ref(false)
const error = ref('')
const usageError = ref('')
const keyError = ref('')
const range = ref<[string, string]>(defaultRange())
const filters = reactive({
  keyId: '',
  actorId: '',
  route: '',
  method: '',
  statusCode: undefined as number | undefined,
})
const groupBy = ref<'actor' | 'route'>('route')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('api_requests.read'))
const canUsage = computed(() => permissions.value.has('api_usage.read'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : 'API 请求观测读取失败'
}

function requestQuery(cursor = ''): ApiRequestQuery {
  return {
    from: range.value[0],
    to: range.value[1],
    ...(filters.keyId ? { key_id: filters.keyId } : {}),
    ...(filters.actorId.trim() ? { actor_id: filters.actorId.trim() } : {}),
    ...(filters.route.trim() ? { route: filters.route.trim() } : {}),
    ...(filters.method ? { method: filters.method } : {}),
    ...(filters.statusCode !== undefined ? { status_code: filters.statusCode } : {}),
    limit: 20,
    ...(cursor ? { cursor } : {}),
  }
}

function usageQuery(): Parameters<typeof api.getApiUsage>[0] {
  return {
    from: range.value[0],
    to: range.value[1],
    ...(canRead.value && filters.keyId ? { key_id: filters.keyId } : {}),
    ...(canRead.value && filters.actorId.trim() ? { actor_id: filters.actorId.trim() } : {}),
    group_by: canRead.value ? groupBy.value : 'route',
    limit: 10,
  }
}

async function loadRequests(cursor = '') {
  if (!canRead.value) {
    requests.value = []
    nextCursor.value = null
    error.value = '缺少 api_requests.read 权限'
    return
  }
  loading.value = true
  error.value = ''
  try {
    const result = await api.listApiRequests(requestQuery(cursor))
    requests.value = result.data
    nextCursor.value = result.page.next_cursor ?? null
    currentCursor.value = cursor
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function loadUsage() {
  usageError.value = ''
  if (!canUsage.value) {
    usage.value = undefined
    usageError.value = '缺少 api_usage.read 权限，调用明细仍可读取。'
    return
  }
  usageLoading.value = true
  try {
    usage.value = (await api.getApiUsage(usageQuery())).data
  } catch (caught) {
    usage.value = undefined
    usageError.value = describe(caught)
  } finally {
    usageLoading.value = false
  }
}

async function loadKeys() {
  keyError.value = ''
  if (!permissions.value.has('api_keys.read')) return
  try {
    keys.value = (await api.listApiKeys({ limit: 100 })).data
  } catch (caught) {
    keyError.value = describe(caught)
  }
}

async function refresh() {
  await authStore.initialize()
  if (authStore.status !== 'authenticated') return
  await Promise.all([loadRequests(), loadUsage(), loadKeys()])
}

async function applyFilters() {
  currentCursor.value = ''
  nextCursor.value = null
  await Promise.all([loadRequests(), loadUsage()])
}

async function resetFilters() {
  range.value = defaultRange()
  filters.keyId = ''
  filters.actorId = ''
  filters.route = ''
  filters.method = ''
  filters.statusCode = undefined
  groupBy.value = 'route'
  await applyFilters()
}

async function loadNext() {
  if (nextCursor.value) await loadRequests(nextCursor.value)
}

async function selectGroup(value: 'actor' | 'route') {
  groupBy.value = value
  await loadUsage()
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(value))
}

function formatRate(value: number | null) {
  return value === null ? '不可计算' : `${Math.round(value * 1000) / 10}%`
}

function formatDuration(value: number | null) {
  return value === null ? '—' : `${value} ms`
}

function statusLabel(status: number) {
  if (status >= 200 && status < 300) return '成功 2xx'
  if (status >= 400 && status < 500) return '客户端错误 4xx'
  if (status >= 500 && status < 600) return '服务端错误 5xx'
  return `其他 ${status}`
}

function statusType(status: number) {
  if (status >= 200 && status < 300) return 'success'
  if (status >= 400 && status < 500) return 'warning'
  if (status >= 500) return 'danger'
  return 'info'
}

onMounted(() => {
  void refresh()
})
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>API 调用记录</h1>
        <p>查看租户内 K 请求明细、状态分布和耗时；这些指标不等同于计费用量。</p>
      </div>
      <el-tag type="success" effect="plain">F08.02A · API 观测</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-alert v-if="keyError" type="warning" :title="keyError" :closable="false" show-icon />

    <el-card shadow="never" class="query-card">
      <el-form label-position="top">
        <div class="resource-toolbar">
          <el-date-picker
            v-model="range"
            type="datetimerange"
            value-format="YYYY-MM-DDTHH:mm:ssZ"
            start-placeholder="开始时间"
            end-placeholder="结束时间"
            style="min-width: 360px"
          />
          <el-select
            v-if="canRead"
            v-model="filters.keyId"
            placeholder="全部 API key"
            clearable
            style="width: 180px"
          >
            <el-option
              v-for="item in keys"
              :key="item.id"
              :label="`${item.name} · ${item.prefix}`"
              :value="item.id"
            />
          </el-select>
          <el-input v-if="canRead" v-model="filters.actorId" placeholder="Actor ID" clearable />
          <el-input v-model="filters.route" placeholder="Route 模板" clearable />
          <el-select v-model="filters.method" placeholder="全部方法" clearable>
            <el-option label="GET" value="GET" />
          </el-select>
          <el-input-number
            v-model="filters.statusCode"
            :min="100"
            :max="599"
            controls-position="right"
            placeholder="HTTP 状态"
          />
          <el-button type="primary" @click="applyFilters">查询</el-button>
          <el-button @click="resetFilters">重置</el-button>
          <el-button :loading="loading" @click="refresh">刷新</el-button>
        </div>
      </el-form>
    </el-card>

    <el-alert
      v-if="usageError"
      type="info"
      :title="usageError"
      :closable="false"
      show-icon
    />

    <el-skeleton v-if="usageLoading" :rows="2" animated />
    <el-card v-else-if="usage" shadow="never">
      <div class="resource-toolbar">
        <span>观测窗口：{{ formatTime(usage.from) }} 至 {{ formatTime(usage.to) }}</span>
        <div>
          <el-button
            v-if="canRead"
            :type="groupBy === 'actor' ? 'primary' : 'default'"
            @click="selectGroup('actor')"
          >
            按 Actor
          </el-button>
          <el-button
            :type="groupBy === 'route' ? 'primary' : 'default'"
            @click="selectGroup('route')"
          >
            按路由
          </el-button>
        </div>
      </div>
      <div class="metric-grid">
        <div><span>请求数</span><strong>{{ usage.totals.request_count }}</strong></div>
        <div><span>2xx</span><strong>{{ usage.totals.success_count }}</strong></div>
        <div><span>4xx</span><strong>{{ usage.totals.client_error_count }}</strong></div>
        <div><span>5xx</span><strong>{{ usage.totals.server_error_count }}</strong></div>
        <div><span>成功率</span><strong>{{ formatRate(usage.totals.success_rate) }}</strong></div>
        <div><span>平均耗时</span><strong>{{ formatDuration(usage.totals.average_duration_ms) }}</strong></div>
        <div><span>最大耗时</span><strong>{{ formatDuration(usage.totals.max_duration_ms) }}</strong></div>
      </div>
      <el-table :data="usage.groups" class="section-space" size="small">
        <el-table-column prop="group_key" :label="groupBy === 'actor' ? 'Actor ID' : 'Route 模板'" min-width="240" />
        <el-table-column prop="request_count" label="请求数" width="100" />
        <el-table-column label="成功率" width="110">
          <template #default="{ row }">{{ formatRate(row.success_rate) }}</template>
        </el-table-column>
        <el-table-column label="平均耗时" width="120">
          <template #default="{ row }">{{ formatDuration(row.average_duration_ms) }}</template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading && !requests.length" :rows="5" animated />
      <el-empty v-else-if="!requests.length" description="当前时间与筛选条件下没有调用记录" />
      <el-table v-else :data="requests" stripe>
        <el-table-column label="时间" min-width="175">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="route" label="Route 模板" min-width="220" />
        <el-table-column prop="method" label="方法" width="80" />
        <el-table-column label="状态" width="145">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status_code)" effect="plain">
              {{ statusLabel(row.status_code) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="95">
          <template #default="{ row }">{{ row.duration_ms }} ms</template>
        </el-table-column>
        <el-table-column prop="api_key_id" label="API Key" min-width="170" />
        <el-table-column prop="actor_id" label="Actor" min-width="170" />
        <el-table-column prop="trace_id" label="Trace ID" min-width="190" />
      </el-table>
      <div class="section-space">
        <span>cursor：{{ currentCursor || '首页' }}</span>
        <el-button :disabled="!nextCursor" @click="loadNext">下一页</el-button>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(120px, 1fr));
  gap: 12px;
  margin-top: 18px;
}

.metric-grid div {
  display: grid;
  gap: 6px;
  padding: 14px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
}

.metric-grid span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.metric-grid strong {
  font-size: 22px;
}
</style>
