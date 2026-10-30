<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ApiError, api, type JobQuery, type JobView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<JobView[]>([])
const loading = ref(false)
const detailLoading = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const detail = ref<JobView>()
const cancelTarget = ref<JobView>()
const cancelDialog = ref(false)
const cancelling = ref(false)
const retryTarget = ref<JobView>()
const retryDialog = ref(false)
const retrying = ref(false)
const retryIdempotencyKey = ref('')
const range = ref<[string, string]>()
const filters = reactive({
  kind: '',
  status: '' as '' | JobView['status'],
})
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('jobs.read'))
const canCancel = computed(() => permissions.value.has('jobs.cancel'))
const canRetry = computed(() => permissions.value.has('jobs.retry'))
const localCancellableKinds = new Set([
  'file_scan',
  'contact_import_validate',
  'contact_import_apply',
  'export_generate',
  'keyword_scan',
])
const retryableKinds = localCancellableKinds
const errorLabels: Record<string, string> = {
  EXTERNAL_RESULT_UNKNOWN:
    '外部结果未知，需核对 provider 后再决定是否重新发起',
  PROVIDER_RETRY_EXHAUSTED: '连接检查已达五次上限',
  PROVIDER_REJECTED: 'provider 明确拒绝该操作',
  INITIATOR_PERMISSION_REVOKED: '发起人当前权限已失效',
  CONNECTION_VERSION_CHANGED: '连接版本已变化，旧检查结果被丢弃',
}

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '任务读取失败'
}

function requestQuery(cursor = ''): JobQuery {
  return {
    ...(filters.kind.trim() ? { kind: filters.kind.trim() } : {}),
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
      error.value = '缺少 jobs.read 权限'
      return
    }
    const result = await api.listJobs(requestQuery(cursor))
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

async function openDetail(row: JobView) {
  detailLoading.value = true
  error.value = ''
  try {
    detail.value = (await api.getJob(row.id)).data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    detailLoading.value = false
  }
}

function replaceRow(row: JobView) {
  rows.value = rows.value.map(item => (item.id === row.id ? row : item))
  if (detail.value?.id === row.id) detail.value = row
}

function openCancel(row: JobView) {
  cancelTarget.value = row
  cancelDialog.value = true
}

function cancelLabel(row: JobView): string | null {
  if (!canCancel.value || row.cancel_requested_at) return null
  if (row.status === 'pending') return '取消任务'
  if (!localCancellableKinds.has(row.kind)) return null
  if (row.status === 'running') return '请求取消'
  if (row.status === 'retrying') return '取消任务'
  return null
}

async function confirmCancel() {
  if (!cancelTarget.value) return
  cancelling.value = true
  error.value = ''
  try {
    const updated = await api.cancelJob(
      cancelTarget.value.id,
      cancelTarget.value.version,
    )
    replaceRow(updated.data)
    cancelDialog.value = false
    cancelTarget.value = undefined
    ElMessage.success(
      updated.data.cancel_requested_at
        ? '取消请求已提交'
        : '任务已取消',
    )
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    cancelling.value = false
  }
}

function canRetryRow(row: JobView) {
  return canRetry.value && row.status === 'failed' && retryableKinds.has(row.kind)
}

function openRetry(row: JobView) {
  retryTarget.value = row
  retryIdempotencyKey.value = globalThis.crypto.randomUUID()
  retryDialog.value = true
}

async function confirmRetry() {
  if (!retryTarget.value) return
  retrying.value = true
  error.value = ''
  try {
    const result = await api.retryJob(
      retryTarget.value.id,
      retryTarget.value.version,
      retryIdempotencyKey.value,
    )
    detail.value = result.data
    retryDialog.value = false
    retryTarget.value = undefined
    ElMessage.success(`已创建重试任务 ${result.data.id}`)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    retrying.value = false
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

function statusType(value: JobView['status']) {
  if (value === 'succeeded') return 'success'
  if (value === 'failed') return 'danger'
  if (value === 'cancelled') return 'info'
  return 'warning'
}

function statusLabel(row: JobView) {
  return row.cancel_requested_at && row.status === 'running'
    ? '取消请求已提交'
    : row.status
}

function resourceLabel(row: JobView) {
  return `${row.resource.type} · ${row.resource.id}`
}

function errorLabel(code: string | null | undefined) {
  if (!code) return '—'
  const label = errorLabels[code]
  return label ? `${label}（${code}）` : code
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page runtime-page">
    <div class="page-heading">
      <div>
        <h1>任务调度</h1>
        <p>查看当前租户持久 Job 的状态、资源、处理计数和错误；重试只创建新的 pending 子 Job。</p>
      </div>
      <el-tag type="success" effect="plain">F21.02-A/B · connected</el-tag>
      <el-tag type="success" effect="plain">F21.02-C · connected</el-tag>
      <el-tag type="success" effect="plain">F21.02-D · connected</el-tag>
      <el-tag type="success" effect="plain">F21.02-G · connected</el-tag>
    </div>

    <el-alert
      title="pending/retrying 立即取消；running 请求取消并返回 202，由本地 worker 在不可逆提交前完成；jobs.retry 只对五类安全本地 failed Job 创建新子 Job。connection_check/revoke 使用租约和 generation，不开放取消或重试；外部 revoke 的 unknown 不会自动重放，平台 Job 与主动对账仍属后续。"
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
      <div class="job-toolbar">
        <el-input
          v-model="filters.kind"
          aria-label="任务类型"
          placeholder="任务类型（精确匹配）"
          maxlength="80"
        />
        <el-select
          v-model="filters.status"
          aria-label="任务状态"
          placeholder="全部状态"
        >
          <el-option
            v-for="status in ['pending','running','retrying','succeeded','failed','cancelled']"
            :key="status"
            :label="status"
            :value="status"
          />
        </el-select>
        <el-date-picker
          v-model="range"
          type="datetimerange"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          aria-label="任务时间范围"
        />
        <el-button type="primary" :loading="loading" @click="search">查询</el-button>
        <el-button :disabled="loading" @click="resetFilters">重置</el-button>
      </div>
    </el-card>

    <el-card shadow="never" class="runtime-table-card">
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!rows.length"
        description="当前筛选范围没有任务"
      />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="kind" label="任务类型" min-width="180" />
        <el-table-column label="资源" min-width="240">
          <template #default="{ row }">{{ resourceLabel(row) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">{{ statusLabel(row) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="计数" min-width="145">
          <template #default="{ row }">
            {{ row.processed }} processed · {{ row.succeeded }} succeeded · {{ row.failed }} failed
          </template>
        </el-table-column>
        <el-table-column prop="error_code" label="错误码" min-width="130">
          <template #default="{ row }">{{ errorLabel(row.error_code) }}</template>
        </el-table-column>
        <el-table-column prop="id" label="Job ID" min-width="220" />
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <el-button link type="primary" :loading="detailLoading" @click="openDetail(row)">
              详情
            </el-button>
            <el-button
              v-if="cancelLabel(row)"
              link
              type="warning"
              @click="openCancel(row)"
            >
              {{ cancelLabel(row) }}
            </el-button>
            <el-button
              v-if="canRetryRow(row)"
              link
              type="primary"
              @click="openRetry(row)"
            >
              重试任务
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="runtime-pagination">
        <el-button :loading="loading" @click="nextPage">下一页</el-button>
      </div>
      <small v-else-if="currentCursor" class="table-secondary">已到最后一页</small>
    </el-card>

    <el-drawer
      :model-value="!!detail"
      title="任务详情"
      size="min(620px, 96vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="Job ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="任务类型">{{ detail.kind }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
          <el-descriptions-item label="资源">{{ resourceLabel(detail) }}</el-descriptions-item>
          <el-descriptions-item label="结果资源">
            {{ detail.result_resource ? `${detail.result_resource.type} · ${detail.result_resource.id}` : '无' }}
          </el-descriptions-item>
          <el-descriptions-item label="处理计数">
            {{ detail.processed }} processed · {{ detail.succeeded }} succeeded · {{ detail.failed }} failed
          </el-descriptions-item>
          <el-descriptions-item label="错误码">
            {{ detail.error_code ? errorLabel(detail.error_code) : '无' }}
          </el-descriptions-item>
          <el-descriptions-item label="时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
          <el-descriptions-item label="重试来源">
            {{ detail.retry_of_job_id || '无' }}
          </el-descriptions-item>
          <el-descriptions-item label="取消请求">
            {{ detail.cancel_requested_at ? formatTime(detail.cancel_requested_at) : '无' }}
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </el-drawer>

    <el-dialog
      v-model="cancelDialog"
      title="确认取消任务"
      width="min(520px, 94vw)"
    >
      <p v-if="cancelTarget?.status === 'pending'">
        该 pending Job 会立即取消。取消不会撤回任何已经发生的外部副作用，也不会删除资源或 Job 历史。
      </p>
      <p v-else-if="cancelTarget?.status === 'retrying'">
        该 retrying Job 会立即取消，并停止后续重试领取；已提交的业务事实按对应资源规则保留。
      </p>
      <p v-else>
        只提交停止请求，不会伪装成已撤回副作用。接口返回 202 后由本地 worker 在下一次检查点完成。若 worker 已先提交完成，取消会返回 409。
      </p>
      <template #footer>
        <el-button @click="cancelDialog = false">返回</el-button>
        <el-button type="warning" :loading="cancelling" @click="confirmCancel">
          {{ cancelTarget?.status === 'running' ? '确认请求取消' : '确认取消' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="retryDialog"
      title="确认重试任务"
      width="min(520px, 94vw)"
    >
      <p>
        只为五类安全本地 failed Job 创建新的 pending Job；原 Job 保留 failed 历史和版本，不会重放未知外部结果。
      </p>
      <template #footer>
        <el-button @click="retryDialog = false">返回</el-button>
        <el-button type="primary" :loading="retrying" @click="confirmRetry">
          确认重试
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.job-toolbar {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(220px, 1fr) 160px minmax(330px, 1.4fr) auto auto;
}

@media (max-width: 1000px) {
  .job-toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
