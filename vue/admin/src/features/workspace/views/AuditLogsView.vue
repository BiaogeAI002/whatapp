<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError,
  api,
  type AuditLogQuery,
  type AuditLogView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<AuditLogView[]>([])
const loading = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const detail = ref<AuditLogView>()
const range = ref<[string, string]>()
const filters = reactive({
  actor: '',
  action: '',
  result: '' as '' | 'success' | 'failure',
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('audit.read'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '审计日志读取失败'
}

function requestQuery(cursor = ''): AuditLogQuery {
  return {
    ...(filters.actor.trim() ? { actor: filters.actor.trim() } : {}),
    ...(filters.action.trim() ? { action: filters.action.trim() } : {}),
    ...(range.value?.[0] ? { from: range.value[0] } : {}),
    ...(range.value?.[1] ? { to: range.value[1] } : {}),
    ...(filters.result ? { result: filters.result } : {}),
    limit: 20,
    ...(cursor ? { cursor } : {}),
  }
}

async function load(cursor = '') {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!canRead.value) {
      rows.value = []
      nextCursor.value = null
      error.value = '缺少 audit.read 权限'
      return
    }
    const result = await api.listAuditLogs(requestQuery(cursor))
    rows.value = result.data
    nextCursor.value = result.page.next_cursor ?? null
    currentCursor.value = cursor
  } catch (caught) {
    rows.value = []
    nextCursor.value = null
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function search() {
  currentCursor.value = ''
  nextCursor.value = null
  await load()
}

async function resetFilters() {
  filters.actor = ''
  filters.action = ''
  filters.result = ''
  range.value = undefined
  await search()
}

async function nextPage() {
  if (nextCursor.value) await load(nextCursor.value)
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

function resultLabel(value: AuditLogView['result']) {
  return value === 'success' ? '成功' : '失败'
}

function resultType(value: AuditLogView['result']) {
  return value === 'success' ? 'success' : 'danger'
}

function actorTypeLabel(value: AuditLogView['actor_type']) {
  return ({
    member: '成员',
    api_key: 'API Key',
    system: '系统',
  } as const)[value]
}

function resourceLabel(row: AuditLogView) {
  return row.resource_id
    ? `${row.resource_type} · ${row.resource_id}`
    : row.resource_type
}

function diffText(value: Record<string, unknown> | null) {
  if (!value) return '无安全摘要'
  const text = JSON.stringify(value)
  return text.length > 100 ? `${text.slice(0, 97)}...` : text
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page runtime-page">
    <div class="page-heading">
      <div>
        <h1>审计日志</h1>
        <p>查询当前租户追加式管理事件；本页不修改、删除、清空或导出审计记录。</p>
      </div>
      <el-tag type="success" effect="plain">F21.01-A · connected</el-tag>
    </div>

    <el-alert
      title="仅展示服务端白名单字段和脱敏摘要；消息正文、密码、验证码、Cookie 与授权头不会进入审计查询结果。"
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

    <el-card shadow="never" class="runtime-toolbar">
      <div class="audit-toolbar">
        <el-input
          v-model="filters.actor"
          aria-label="审计主体 ID"
          placeholder="主体 UUID（精确匹配）"
          clearable
          maxlength="36"
        />
        <el-input
          v-model="filters.action"
          aria-label="审计动作"
          placeholder="动作（精确匹配）"
          clearable
          maxlength="100"
        />
        <el-date-picker
          v-model="range"
          type="datetimerange"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          aria-label="审计时间范围"
        />
        <el-select
          v-model="filters.result"
          aria-label="审计结果"
          placeholder="全部结果"
          clearable
        >
          <el-option label="成功" value="success" />
          <el-option label="失败" value="failure" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="search">查询</el-button>
        <el-button :disabled="loading" @click="resetFilters">重置</el-button>
      </div>
    </el-card>

    <el-card shadow="never" class="runtime-table-card">
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!rows.length"
        description="当前筛选范围没有审计事件"
      />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="主体" min-width="245">
          <template #default="{ row }">
            <code>{{ row.actor_id }}</code>
            <small class="table-secondary">{{ actorTypeLabel(row.actor_type) }}</small>
          </template>
        </el-table-column>
        <el-table-column prop="action" label="动作" min-width="170" />
        <el-table-column label="资源" min-width="235">
          <template #default="{ row }">{{ resourceLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="结果" width="90">
          <template #default="{ row }">
            <el-tag :type="resultType(row.result)" effect="plain">
              {{ resultLabel(row.result) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="trace_id" label="trace ID" min-width="160" />
        <el-table-column label="安全摘要" min-width="220">
          <template #default="{ row }">{{ diffText(row.redacted_diff) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button link type="primary" @click="detail = row">详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="runtime-pagination">
        <el-button :loading="loading" @click="nextPage">下一页</el-button>
      </div>
      <small v-else-if="currentCursor" class="table-secondary">
        已到最后一页
      </small>
    </el-card>

    <el-drawer
      :model-value="!!detail"
      title="审计事件详情"
      size="min(640px, 96vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="事件 ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="主体">{{ detail.actor_id }}</el-descriptions-item>
          <el-descriptions-item label="主体类型">{{ actorTypeLabel(detail.actor_type) }}</el-descriptions-item>
          <el-descriptions-item label="动作">{{ detail.action }}</el-descriptions-item>
          <el-descriptions-item label="资源">{{ resourceLabel(detail) }}</el-descriptions-item>
          <el-descriptions-item label="结果">{{ resultLabel(detail.result) }}</el-descriptions-item>
          <el-descriptions-item label="trace ID">{{ detail.trace_id }}</el-descriptions-item>
        </el-descriptions>
        <el-divider content-position="left">脱敏差异</el-divider>
        <pre class="audit-diff">{{ JSON.stringify(detail.redacted_diff, null, 2) }}</pre>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.audit-toolbar {
  display: grid;
  gap: 12px;
  grid-template-columns:
    minmax(220px, 1fr)
    minmax(220px, 1fr)
    minmax(330px, 1.4fr)
    140px
    auto
    auto;
}

.audit-diff {
  margin: 0;
  padding: 14px;
  overflow: auto;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  white-space: pre-wrap;
  word-break: break-word;
}

@media (max-width: 1100px) {
  .audit-toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
