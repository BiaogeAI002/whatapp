<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError,
  api,
  type PlatformAuditLogQuery,
  type PlatformAuditLogView,
} from '@wa/api-client'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { platformAuthStore } from '../../auth/platformAuthStore'

const rows = ref<PlatformAuditLogView[]>([])
const loading = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const detail = ref<PlatformAuditLogView>()
const range = ref<[string, string]>()
const filters = reactive({
  action: '',
  targetTenantId: '',
  result: 'failure' as '' | 'success' | 'failure',
})

const permissions = computed(
  () => new Set(platformAuthStore.session?.permissions ?? []),
)
const canRead = computed(() => permissions.value.has('platform.audit.read'))
const authenticated = computed(
  () => platformAuthStore.status === 'authenticated',
)

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '平台认证失败审计读取失败'
}

function requestQuery(cursor = ''): PlatformAuditLogQuery {
  return {
    ...(filters.action.trim() ? { action: filters.action.trim() } : {}),
    ...(filters.targetTenantId.trim()
      ? { target_tenant_id: filters.targetTenantId.trim() }
      : {}),
    ...(range.value?.[0] ? { from: range.value[0] } : {}),
    ...(range.value?.[1] ? { to: range.value[1] } : {}),
    ...(filters.result ? { result: filters.result } : {}),
    limit: 20,
    ...(cursor ? { cursor } : {}),
  }
}

async function load(cursor = '') {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    if (platformAuthStore.status === 'unknown') {
      await platformAuthStore.initialize()
    }
    if (!authenticated.value) {
      rows.value = []
      nextCursor.value = null
      return
    }
    if (!canRead.value) {
      rows.value = []
      nextCursor.value = null
      error.value = '缺少 platform.audit.read 权限'
      return
    }
    const result = await api.listPlatformAuditLogs(requestQuery(cursor))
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
  filters.action = ''
  filters.targetTenantId = ''
  filters.result = 'failure'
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

function resultLabel(value: PlatformAuditLogView['result']) {
  return value === 'success' ? '成功' : '失败'
}

function resultType(value: PlatformAuditLogView['result']) {
  return value === 'success' ? 'success' : 'danger'
}

function actorLabel(row: PlatformAuditLogView) {
  return row.actor_type === 'system'
    ? '系统身份（已脱敏）'
    : `平台成员 · ${row.actor_id ?? '未提供'}`
}

function metadataText(value: Record<string, unknown>) {
  const text = JSON.stringify(value)
  return text.length > 112 ? `${text.slice(0, 109)}...` : text
}

function onAuthenticated() {
  error.value = ''
  void load()
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page runtime-page">
    <div class="page-heading">
      <div>
        <h1>平台认证失败审计</h1>
        <p>
          仅平台 P 会话读取注册、登录与 MFA 失败事件；本页不提供删除、清空、导出或登录重试。
        </p>
      </div>
      <div class="table-actions">
        <el-tag type="success" effect="plain">F21.01-C · connected</el-tag>
        <PlatformAuthPanel @authenticated="onAuthenticated" />
      </div>
    </div>

    <el-alert
      title="审计仅保存 realm、stage、reason 等安全摘要；用户名、邮箱、密码、TOTP、Cookie、CSRF 和身份哈希不会进入查询结果。"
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

    <el-card
      v-if="authenticated"
      shadow="never"
      class="runtime-toolbar"
    >
      <div class="platform-audit-toolbar">
        <el-select
          v-model="filters.action"
          aria-label="平台审计动作"
          filterable
          allow-create
          clearable
          placeholder="全部认证动作"
        >
          <el-option label="登录失败" value="auth.login_failed" />
          <el-option label="MFA 失败" value="auth.mfa_failed" />
          <el-option label="认证限流" value="auth.rate_limited" />
        </el-select>
        <el-input
          v-model="filters.targetTenantId"
          aria-label="目标租户 ID"
          placeholder="目标租户 UUID（可空）"
          maxlength="36"
        />
        <el-date-picker
          v-model="range"
          type="datetimerange"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          aria-label="认证失败时间范围"
        />
        <el-select
          v-model="filters.result"
          aria-label="平台审计结果"
          placeholder="全部结果"
        >
          <el-option label="成功" value="success" />
          <el-option label="失败" value="failure" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="search">
          查询
        </el-button>
        <el-button :disabled="loading" @click="resetFilters">重置</el-button>
      </div>
    </el-card>

    <el-card
      v-if="authenticated"
      shadow="never"
      class="runtime-table-card"
    >
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!rows.length"
        description="当前筛选范围没有平台认证事件"
      />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="action" label="动作" min-width="170" />
        <el-table-column label="身份" min-width="185">
          <template #default="{ row }">{{ actorLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="目标租户" min-width="180">
          <template #default="{ row }">{{ row.target_tenant_id ?? '不适用' }}</template>
        </el-table-column>
        <el-table-column label="结果" width="90">
          <template #default="{ row }">
            <el-tag :type="resultType(row.result)" effect="plain">
              {{ resultLabel(row.result) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="trace_id" label="trace ID" min-width="160" />
        <el-table-column label="安全摘要" min-width="250">
          <template #default="{ row }">{{ metadataText(row.redacted_metadata) }}</template>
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
      title="平台认证事件详情"
      size="min(640px, 96vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="事件 ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="身份">{{ actorLabel(detail) }}</el-descriptions-item>
          <el-descriptions-item label="动作">{{ detail.action }}</el-descriptions-item>
          <el-descriptions-item label="目标租户">{{ detail.target_tenant_id ?? '不适用' }}</el-descriptions-item>
          <el-descriptions-item label="结果">{{ resultLabel(detail.result) }}</el-descriptions-item>
          <el-descriptions-item label="trace ID">{{ detail.trace_id }}</el-descriptions-item>
        </el-descriptions>
        <el-divider content-position="left">脱敏安全摘要</el-divider>
        <pre class="audit-diff">{{ JSON.stringify(detail.redacted_metadata, null, 2) }}</pre>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.platform-audit-toolbar {
  display: grid;
  gap: 12px;
  grid-template-columns:
    minmax(210px, 1fr)
    minmax(230px, 1fr)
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
  .platform-audit-toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
