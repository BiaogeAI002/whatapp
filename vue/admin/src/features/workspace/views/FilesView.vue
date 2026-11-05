<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type FileUsageView,
  type FileView,
  type JobView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const files = ref<FileView[]>([])
const loading = ref(false)
const ready = ref(false)
const readError = ref('')
const usageError = ref('')
const actionError = ref('')
const usage = ref<FileUsageView | null>(null)
const purpose = ref<FileView['purpose'] | ''>('')
const status = ref<FileView['status'] | ''>('')
const nextCursor = ref<string | null>(null)
const detail = ref<FileView>()
const deletingIds = ref<Set<string>>(new Set())

const canWrite = computed(
  () => authStore.session?.permissions.includes('files.write') ?? false,
)
const summary = computed(() => ({
  ready: usage.value?.ready_file_count ?? 0,
  processing: usage.value?.processing_file_count ?? 0,
  referenced: files.value.filter(file => file.references.length > 0).length,
  stored: usage.value?.stored_bytes ?? 0,
}))

function describeError(caught: unknown): string {
  if (caught instanceof ApiError) {
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
  }
  return caught instanceof Error ? caught.message : '文件 API 请求失败，请重试。'
}

async function loadFiles(reset = true) {
  actionError.value = ''
  if (reset) {
    loading.value = true
    readError.value = ''
    nextCursor.value = null
  }
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const result = await api.listPrivateFiles({
      purpose: purpose.value || undefined,
      status: status.value || undefined,
      limit: 20,
      cursor: reset ? undefined : nextCursor.value || undefined,
    })
    files.value = reset ? result.data : [...files.value, ...result.data]
    nextCursor.value = result.page.next_cursor ?? null
  } catch (caught) {
    readError.value = describeError(caught)
  } finally {
    ready.value = true
    loading.value = false
  }
}

async function loadUsage() {
  usageError.value = ''
  try {
    usage.value = (await api.getFileUsage()).data
  } catch (caught) {
    usageError.value = describeError(caught)
  }
}

function deletable(file: FileView): boolean {
  return (
    canWrite.value
    && ['ready', 'rejected', 'failed'].includes(file.status)
    && file.references.length === 0
  )
}

function expiredForRetention(file: FileView): boolean {
  return (
    file.purpose === 'export'
    && file.status === 'ready'
    && !!file.expires_at
    && Date.parse(file.expires_at) <= Date.now()
    && file.references.some(reference =>
      reference.type === 'export' && reference.status === 'succeeded',
    )
  )
}

function canDownload(file: FileView): boolean {
  if (file.status !== 'ready' || expiredForRetention(file)) return false
  const granted = authStore.session?.permissions ?? []
  if (!granted.includes('files.read')) return false
  if (file.purpose === 'contact_import') {
    return (
      granted.includes('contacts.import')
      && granted.includes('contacts.pii.read')
    )
  }
  return (
    granted.includes('contacts.import')
    || granted.includes('contacts.read')
  )
}

function setDeleting(id: string, deleting: boolean) {
  const next = new Set(deletingIds.value)
  if (deleting) next.add(id)
  else next.delete(id)
  deletingIds.value = next
}

function newIdempotencyKey(): string {
  if (
    typeof globalThis.crypto !== 'undefined'
    && typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return `file-delete-${globalThis.crypto.randomUUID()}`
  }
  return `file-delete-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function terminalJob(job: JobView): boolean {
  return ['succeeded', 'failed', 'cancelled'].includes(job.status)
}

async function waitForDeleteJob(initial: JobView): Promise<JobView> {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    const job = (await api.getJob(initial.id)).data
    if (terminalJob(job)) return job
    await new Promise(resolve => globalThis.setTimeout(resolve, 500))
  }
  throw new Error('删除作业等待超时，请稍后刷新')
}

async function removeFile(file: FileView) {
  if (!deletable(file) || deletingIds.value.has(file.id)) return
  actionError.value = ''
  setDeleting(file.id, true)
  try {
    const accepted = await api.deletePrivateFile(
      file.id,
      file.version,
      newIdempotencyKey(),
    )
    const completed = await waitForDeleteJob(accepted.data)
    if (completed.status !== 'succeeded') {
      throw new Error(
        completed.error_code
          ? `删除作业 ${completed.status} · ${completed.error_code}`
          : `删除作业 ${completed.status}`,
      )
    }
    await Promise.all([loadFiles(), loadUsage()])
    ElMessage.success('私有文件字节已删除，审计元数据已保留')
  } catch (caught) {
    actionError.value = describeError(caught)
  } finally {
    setDeleting(file.id, false)
  }
}

async function downloadFile(file: FileView) {
  if (!canDownload(file)) return
  actionError.value = ''
  try {
    const ticket = await api.createPrivateFileDownloadTicket(file.id)
    const opened = globalThis.open(
      ticket.data.ticket_url,
      '_blank',
      'noopener,noreferrer',
    )
    if (opened === null) {
      throw new Error('浏览器阻止了私有下载窗口，请允许弹窗后重试')
    }
  } catch (caught) {
    actionError.value = describeError(caught)
  }
}

function resetFilters() {
  purpose.value = ''
  status.value = ''
  void loadFiles()
}

function formatBytes(value: number) {
  if (value >= 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MiB`
  if (value >= 1024) return `${Math.ceil(value / 1024)} KiB`
  return `${value} B`
}

function purposeLabel(value: FileView['purpose']) {
  return value === 'contact_import' ? '联系人导入' : '导出文件'
}

function statusLabel(value: FileView['status']) {
  return ({
    pending_upload: '待上传',
    quarantined: '隔离区',
    scanning: '扫描中',
    ready: '可使用',
    rejected: '已拒绝',
    retrying: '重试中',
    failed: '失败',
    deleted: '已删除',
  } as const)[value]
}

function statusType(value: FileView['status']) {
  if (value === 'ready') return 'success'
  if (['rejected', 'failed'].includes(value)) return 'danger'
  if (['pending_upload', 'quarantined', 'scanning', 'retrying'].includes(value)) {
    return 'warning'
  }
  return 'info'
}

function referenceLabel(reference: FileView['references'][number]) {
  return reference.type === 'contact_import' ? '联系人导入' : '导出'
}

onMounted(() => {
  void loadFiles()
  void loadUsage()
})
</script>

<template>
  <section class="workspace-page files-page">
    <div class="page-heading">
      <div>
        <h1>文件资源</h1>
        <p>按服务端状态检查私有文件引用；只有满足权限、版本和引用条件时才允许异步删除。</p>
      </div>
      <el-tag effect="plain">F20.02-A · API20 已接入</el-tag>
    </div>

    <el-alert
      v-if="readError"
      type="error"
      :title="readError"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="actionError"
      type="error"
      :title="actionError"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="usageError"
      type="error"
      :title="usageError"
      :closable="false"
      show-icon
    />

    <div class="content-kpis">
      <el-card shadow="never"><span>可使用</span><strong>{{ summary.ready }}</strong><small>全租户已就绪</small></el-card>
      <el-card shadow="never"><span>处理中</span><strong>{{ summary.processing }}</strong><small>全租户上传、隔离或扫描</small></el-card>
      <el-card shadow="never"><span>有引用</span><strong>{{ summary.referenced }}</strong><small>本页记录，禁止删除</small></el-card>
      <el-card shadow="never"><span>已存储大小</span><strong>{{ formatBytes(summary.stored) }}</strong><small>全租户已存储字节</small></el-card>
    </div>

    <el-card shadow="never" class="content-toolbar">
      <div class="content-filters">
        <el-select
          v-model="purpose"
          aria-label="文件用途筛选"
          placeholder="全部用途"
          clearable
          @change="loadFiles()"
        >
          <el-option label="联系人导入" value="contact_import" />
          <el-option label="导出文件" value="export" />
        </el-select>
        <el-select
          v-model="status"
          aria-label="文件状态筛选"
          placeholder="全部状态"
          clearable
          @change="loadFiles()"
        >
          <el-option
            v-for="item in ['pending_upload','quarantined','scanning','ready','rejected','retrying','failed','deleted']"
            :key="item"
            :label="statusLabel(item as FileView['status'])"
            :value="item"
          />
        </el-select>
        <el-button @click="resetFilters">重置</el-button>
      </div>
      <span class="table-secondary">
        {{ canWrite ? '具备 files.write，可提交符合条件的安全删除' : '只读：缺少 files.write，删除入口不可用' }}
      </span>
    </el-card>

    <el-skeleton v-if="loading" :rows="8" animated />
    <el-card v-else-if="ready && !readError" shadow="never" class="content-table-card">
      <template #header>
        <div class="market-section-heading">
          <h2>租户私有文件</h2>
          <span>{{ files.length }} 个资源</span>
        </div>
      </template>
      <el-empty v-if="!files.length" description="当前筛选范围没有文件" />
      <el-table v-else :data="files" stripe>
        <el-table-column label="文件" min-width="230">
          <template #default="{ row }">
            <strong>{{ row.filename }}</strong>
            <small class="table-secondary">
              {{ row.detected_mime || row.declared_mime }} · {{ row.created_at }}
            </small>
            <small v-if="expiredForRetention(row)" class="table-secondary">
              已到期，等待清理
            </small>
          </template>
        </el-table-column>
        <el-table-column label="用途" width="120">
          <template #default="{ row }">{{ purposeLabel(row.purpose) }}</template>
        </el-table-column>
        <el-table-column label="大小" width="100">
          <template #default="{ row }">{{ formatBytes(row.size_bytes) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <span
              class="file-status"
              :class="`is-${statusType(row.status)}`"
            >
              {{ statusLabel(row.status) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="引用" min-width="190">
          <template #default="{ row }">
            <span v-if="!row.references.length">无</span>
            <span v-else>
              {{ row.references.length }} 项 ·
              {{ row.references.map(referenceLabel).join('、') }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="detail = row">详情</el-button>
            <el-button
              v-if="canDownload(row)"
              link
              type="primary"
              @click="downloadFile(row)"
            >私有下载</el-button>
            <span
              v-if="expiredForRetention(row)"
              class="table-secondary"
            >已到期，等待清理</span>
            <span
              v-else-if="row.references.length"
              class="table-secondary"
            >被引用，不能删除</span>
            <el-button
              v-else-if="deletable(row)"
              link
              type="danger"
              :loading="deletingIds.has(row.id)"
              :disabled="deletingIds.has(row.id)"
              @click="removeFile(row)"
            >
              {{ deletingIds.has(row.id) ? '删除中' : '删除' }}
            </el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="page-notice">
        <el-button :loading="loading" @click="loadFiles(false)">加载更多</el-button>
      </div>
    </el-card>

    <el-drawer
      :model-value="!!detail"
      title="私有文件详情"
      size="min(640px, 95vw)"
      @close="detail = undefined"
    >
      <template v-if="detail">
        <el-descriptions :column="1" border>
          <el-descriptions-item label="文件名">{{ detail.filename }}</el-descriptions-item>
          <el-descriptions-item label="用途">{{ purposeLabel(detail.purpose) }}</el-descriptions-item>
          <el-descriptions-item label="声明 MIME">{{ detail.declared_mime }}</el-descriptions-item>
          <el-descriptions-item label="检测 MIME">{{ detail.detected_mime || '未检测' }}</el-descriptions-item>
          <el-descriptions-item label="大小">{{ formatBytes(detail.size_bytes) }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ statusLabel(detail.status) }}</el-descriptions-item>
          <el-descriptions-item label="SHA-256">{{ detail.sha256 || '不可用' }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ detail.version }}</el-descriptions-item>
        </el-descriptions>
        <h3>资源引用</h3>
        <el-empty v-if="!detail.references.length" description="没有资源引用" />
        <div v-else class="file-reference-list">
          <article
            v-for="reference in detail.references"
            :key="`${reference.type}-${reference.id}`"
          >
            <strong>{{ referenceLabel(reference) }}</strong>
            <span>{{ reference.id }}</span>
            <el-tag effect="plain">{{ reference.status }}</el-tag>
          </article>
        </div>
        <el-alert
          title="页面不会展示 storage key、绝对路径或任意下载地址。"
          type="info"
          :closable="false"
          class="page-notice"
        />
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.file-status {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  line-height: 20px;
  color: #475467;
  background: #f2f4f7;
}

.file-status.is-success {
  color: #067647;
  background: #ecfdf3;
}

.file-status.is-warning {
  color: #b54708;
  background: #fffaeb;
}

.file-status.is-danger {
  color: #b42318;
  background: #fef3f2;
}

.file-status.is-info {
  color: #344054;
  background: #f2f4f7;
}
</style>
