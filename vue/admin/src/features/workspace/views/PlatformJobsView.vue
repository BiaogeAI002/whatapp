<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import {
  ApiError,
  api,
  type PlatformJobQuery,
  type PlatformJobView,
} from '@wa/api-client'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { platformAuthStore } from '../../auth/platformAuthStore'

const rows = ref<PlatformJobView[]>([])
const loading = ref(false)
const detailLoading = ref(false)
const error = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const detail = ref<PlatformJobView>()
const range = ref<[string, string]>()
const filters = reactive({
  status: '' as '' | PlatformJobView['status'],
  kind: '',
})

const permissions = computed(
  () => new Set(platformAuthStore.session?.permissions ?? []),
)
const canRead = computed(() => permissions.value.has('platform.jobs.read'))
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
      : '平台任务读取失败'
}

function requestQuery(cursor = ''): PlatformJobQuery {
  return {
    ...(filters.status ? { status: filters.status } : {}),
    ...(filters.kind.trim() ? { kind: filters.kind.trim() } : {}),
    ...(range.value?.[0] ? { from: range.value[0] } : {}),
    ...(range.value?.[1] ? { to: range.value[1] } : {}),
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
      error.value = '缺少 platform.jobs.read 权限'
      return
    }
    const result = await api.listPlatformJobs(requestQuery(cursor))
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
  filters.status = ''
  filters.kind = ''
  range.value = undefined
  await search()
}

async function nextPage() {
  if (nextCursor.value) await load(nextCursor.value)
}

async function openDetail(row: PlatformJobView) {
  detailLoading.value = true
  error.value = ''
  try {
    detail.value = (await api.getPlatformJob(row.id)).data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    detailLoading.value = false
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

function statusType(value: PlatformJobView['status']) {
  if (value === 'succeeded') return 'success'
  if (value === 'failed') return 'danger'
  if (value === 'cancelled') return 'info'
  return 'warning'
}

function resourceLabel(
  resource: PlatformJobView['resource'] | null | undefined,
) {
  return resource ? `${resource.type} · ${resource.id}` : '无'
}

function errorLabel(code: string | null | undefined) {
  return code || '—'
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
        <h1>平台任务</h1>
        <p>
          平台 P 会话只读查看全局作业；不提供创建、取消、重试或删除，也不展示发起人、租约或秘密。
          域名验证由独立 worker 执行真实 DNS TXT 查询，成功后才会更新域名状态。
        </p>
      </div>
      <div class="table-actions">
        <el-tag type="success" effect="plain">F21.02-H1C-A · connected</el-tag>
        <PlatformAuthPanel @authenticated="onAuthenticated" />
      </div>
    </div>

    <el-alert
      title="该页面只接受平台 P 会话和 platform.jobs.read 权限；租户 M、支持 S 与 API Key K 均不能读取平台任务。"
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
      title="请先建立平台 P 会话；本页面不会回退到租户任务。"
      type="warning"
      :closable="false"
      show-icon
    />

    <el-card v-if="authenticated" shadow="never" class="runtime-toolbar">
      <div class="platform-job-toolbar">
        <el-select
          v-model="filters.status"
          aria-label="平台任务状态"
          placeholder="全部状态"
          clearable
        >
          <el-option
            v-for="status in ['pending','running','retrying','succeeded','failed','cancelled']"
            :key="status"
            :label="status"
            :value="status"
          />
        </el-select>
        <el-input
          v-model="filters.kind"
          aria-label="平台任务类型"
          placeholder="任务类型（精确匹配）"
          maxlength="80"
        />
        <el-date-picker
          v-model="range"
          type="datetimerange"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
          start-placeholder="开始时间"
          end-placeholder="结束时间"
          aria-label="平台任务时间范围"
        />
        <el-button type="primary" :loading="loading" @click="search">
          查询
        </el-button>
        <el-button :disabled="loading" @click="resetFilters">重置</el-button>
      </div>
    </el-card>

    <el-card v-if="authenticated" shadow="never" class="runtime-table-card">
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!rows.length"
        description="当前筛选范围没有平台任务"
      />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="时间" min-width="155">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column prop="kind" label="任务类型" min-width="180" />
        <el-table-column label="资源" min-width="245">
          <template #default="{ row }">{{ resourceLabel(row.resource) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="105">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="计数" min-width="145">
          <template #default="{ row }">
            {{ row.processed }} processed · {{ row.succeeded }} succeeded · {{ row.failed }} failed
          </template>
        </el-table-column>
        <el-table-column prop="error_code" label="错误码" min-width="140">
          <template #default="{ row }">{{ errorLabel(row.error_code) }}</template>
        </el-table-column>
        <el-table-column prop="id" label="Job ID" min-width="220" />
        <el-table-column label="操作" width="80">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              :loading="detailLoading"
              @click="openDetail(row)"
            >
              详情
            </el-button>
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
      title="平台任务详情"
      size="min(640px, 96vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="Job ID">{{ detail.id }}</el-descriptions-item>
          <el-descriptions-item label="任务类型">{{ detail.kind }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ detail.status }}</el-descriptions-item>
          <el-descriptions-item label="资源">{{ resourceLabel(detail.resource) }}</el-descriptions-item>
          <el-descriptions-item label="结果资源">{{ resourceLabel(detail.result_resource) }}</el-descriptions-item>
          <el-descriptions-item label="处理计数">
            {{ detail.processed }} processed · {{ detail.succeeded }} succeeded · {{ detail.failed }} failed
          </el-descriptions-item>
          <el-descriptions-item label="错误码">{{ errorLabel(detail.error_code) }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ formatTime(detail.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="状态地址">{{ detail.status_url }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        </el-descriptions>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.platform-job-toolbar {
  display: grid;
  gap: 12px;
  grid-template-columns:
    minmax(150px, 0.8fr)
    minmax(220px, 1fr)
    minmax(330px, 1.4fr)
    auto
    auto;
}

@media (max-width: 1000px) {
  .platform-job-toolbar {
    grid-template-columns: 1fr 1fr;
  }
}
</style>
