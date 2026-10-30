<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type NotificationLogQuery,
  type NotificationLogView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<NotificationLogView[]>([])
const loading = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const detail = ref<NotificationLogView>()
const range = ref<[string, string]>()
const filters = reactive({
  kind: '' as '' | NotificationLogView['kind'],
  status: '' as '' | NotificationLogView['status'],
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('notifications.read'))
const canRetry = computed(() => permissions.value.has('notifications.retry'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '通知记录读取失败'
}

function query(cursor = ''): NotificationLogQuery {
  return {
    ...(filters.kind ? { kind: filters.kind } : {}),
    ...(filters.status ? { status: filters.status } : {}),
    ...(range.value?.[0] ? { from: range.value[0] } : {}),
    ...(range.value?.[1] ? { to: range.value[1] } : {}),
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
      error.value = '缺少 notifications.read 权限'
      return
    }
    const result = await api.listNotificationLogs(query(cursor))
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
  filters.kind = ''
  filters.status = ''
  range.value = undefined
  await search()
}

async function nextPage() {
  if (nextCursor.value) await load(nextCursor.value)
}

async function retry(row: NotificationLogView) {
  try {
    await ElMessageBox.confirm(
      '只会重新投递明确失败且仍可用的通知。',
      '确认受控重试',
      {
        confirmButtonText: '确认重试',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
    await api.retryNotification(
      row.id,
      row.version,
      `notification-retry-${globalThis.crypto.randomUUID()}`,
    )
    ElMessage.success('通知已重新入队')
    detail.value = undefined
    await load()
  } catch (caught) {
    if (caught === 'cancel' || caught === 'close') return
    error.value = describe(caught)
  }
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

function statusLabel(value: NotificationLogView['status']) {
  return ({
    pending: '等待投递',
    processing: '投递中',
    retrying: '等待重试',
    accepted: '供应商已受理',
    failed: '明确失败',
    unknown: '结果未知',
  } as const)[value]
}

function statusType(value: NotificationLogView['status']) {
  if (value === 'accepted') return 'success'
  if (value === 'failed') return 'danger'
  if (value === 'unknown') return 'warning'
  return 'info'
}

function kindLabel(value: NotificationLogView['kind']) {
  return value === 'member_invitation' ? '成员邀请' : '密码重置'
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page runtime-page">
    <div class="page-heading">
      <div>
        <h1>通知记录</h1>
        <p>
          分别展示平台受理、明确失败和结果未知；unknown 不会自动或人工通用重发。
        </p>
      </div>
      <el-tag type="success" effect="plain">F21.01-D · connected</el-tag>
    </div>

    <el-alert
      title="目标地址只显示脱敏值；邮件正文、邀请令牌、重置令牌、SMTP 凭据和供应商原始响应不会进入查询结果。"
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
      <div class="notification-toolbar">
        <el-select
          v-model="filters.kind"
          aria-label="通知类型筛选"
          clearable
          placeholder="全部通知类型"
        >
          <el-option label="成员邀请" value="member_invitation" />
          <el-option label="密码重置" value="password_reset" />
        </el-select>
        <el-select
          v-model="filters.status"
          aria-label="通知状态筛选"
          clearable
          placeholder="全部投递状态"
        >
          <el-option label="等待投递" value="pending" />
          <el-option label="投递中" value="processing" />
          <el-option label="等待重试" value="retrying" />
          <el-option label="供应商已受理" value="accepted" />
          <el-option label="明确失败" value="failed" />
          <el-option label="结果未知" value="unknown" />
        </el-select>
        <el-date-picker
          v-model="range"
          type="datetimerange"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          aria-label="通知时间范围"
        />
        <el-button type="primary" :loading="loading" @click="search">
          查询
        </el-button>
        <el-button :disabled="loading" @click="resetFilters">重置</el-button>
      </div>
    </el-card>

    <el-card shadow="never" class="runtime-table-card">
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!rows.length"
        description="当前范围没有通知记录"
      />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="创建时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="类型" min-width="120">
          <template #default="{ row }">{{ kindLabel(row.kind) }}</template>
        </el-table-column>
        <el-table-column prop="channel" label="渠道" width="85" />
        <el-table-column prop="destination_masked" label="脱敏目标" min-width="165" />
        <el-table-column label="状态" min-width="130">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="attempt_count" label="尝试" width="75" />
        <el-table-column prop="last_error_code" label="错误码" min-width="170" />
        <el-table-column label="操作" width="115">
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
      title="通知投递详情"
      size="min(680px, 96vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="通知 ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="类型">{{ kindLabel(detail.kind) }}</el-descriptions-item>
          <el-descriptions-item label="脱敏目标">{{ detail.destination_masked }}</el-descriptions-item>
          <el-descriptions-item label="当前状态">{{ statusLabel(detail.status) }}</el-descriptions-item>
          <el-descriptions-item label="尝试次数">{{ detail.attempt_count }}</el-descriptions-item>
          <el-descriptions-item label="供应商引用">{{ detail.provider_id ?? '未返回' }}</el-descriptions-item>
        </el-descriptions>
        <el-alert
          v-if="detail.status === 'unknown'"
          class="page-notice"
          title="供应商结果未知，禁止自动重发或通用重试；必须先完成外部核对。"
          type="warning"
          :closable="false"
          show-icon
        />
        <el-button
          v-if="detail.status === 'failed' && detail.retryable && canRetry"
          class="page-notice"
          type="warning"
          @click="retry(detail)"
        >
          受控重试
        </el-button>
        <el-divider content-position="left">尝试记录</el-divider>
        <el-timeline>
          <el-timeline-item
            v-for="attempt in detail.attempts"
            :key="attempt.attempt_no"
            :timestamp="formatTime(attempt.created_at)"
          >
            #{{ attempt.attempt_no }} · {{ attempt.outcome }}
            · {{ attempt.error_code ?? '无错误码' }}
            · trace_id={{ attempt.trace_id }}
          </el-timeline-item>
        </el-timeline>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.notification-toolbar {
  display: grid;
  gap: 12px;
  grid-template-columns:
    minmax(180px, 1fr)
    minmax(180px, 1fr)
    minmax(330px, 1.4fr)
    auto
    auto;
}

@media (max-width: 1050px) {
  .notification-toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
