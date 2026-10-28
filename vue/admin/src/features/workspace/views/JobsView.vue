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
const retryableKinds = new Set([
  'file_scan',
  'contact_import_validate',
  'contact_import_apply',
  'export_generate',
  'keyword_scan',
])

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
    ElMessage.success('待领取任务已取消')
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

function resourceLabel(row: JobView) {
  return `${row.resource.type} · ${row.resource.id}`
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
      <el-tag type="warning" effect="plain">F21.02-C · adapter-ready</el-tag>
    </div>

    <el-alert
      title="jobs.cancel 可取消未领取的 pending Job；jobs.retry 只对五类安全本地 failed Job 创建新子 Job，原 failed 历史保留。running/retrying 取消、外部 unknown 重放、租约接管和平台 Job 不在本切片。"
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
            <el-tag :type="statusType(row.status)" effect="plain">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="计数" min-width="145">
          <template #default="{ row }">
            {{ row.processed }} processed · {{ row.succeeded }} succeeded · {{ row.failed }} failed
          </template>
        </el-table-column>
        <el-table-column prop="error_code" label="错误码" min-width="130">
          <template #default="{ row }">{{ row.error_code || '—' }}</template>
        </el-table-column>
        <el-table-column prop="id" label="Job ID" min-width="220" />
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <el-button link type="primary" :loading="detailLoading" @click="openDetail(row)">
              详情
            </el-button>
            <el-button
              v-if="canCancel && row.status === 'pending'"
              link
              type="warning"
              @click="openCancel(row)"
            >
              取消任务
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
          <el-descriptions-item label="错误码">{{ detail.error_code || '无' }}</el-descriptions-item>
          <el-descriptions-item label="时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
          <el-descriptions-item label="重试来源">
            {{ detail.retry_of_job_id || '无' }}
          </el-descriptions-item>
        </el-descriptions>
      </template>
    </el-drawer>

    <el-dialog
      v-model="cancelDialog"
      title="确认取消任务"
      width="min(520px, 94vw)"
    >
      <p>
        只停止尚未被 worker 领取的 pending Job。取消不会撤回任何已经发生的外部副作用，也不会删除资源或 Job 历史。
      </p>
      <template #footer>
        <el-button @click="cancelDialog = false">返回</el-button>
        <el-button type="warning" :loading="cancelling" @click="confirmCancel">
          确认取消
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
