<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type PrivacyEraseView,
  type PrivacyExportView,
  type PrivacyRequestView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<PrivacyRequestView[]>([])
const loading = ref(false)
const nextCursor = ref<string | null>(null)
let disposed = false
let listGeneration = 0
const error = ref('')
const createOpen = ref(false)
const creating = ref(false)
const approveTarget = ref<PrivacyRequestView>()
const approvedJobs = reactive<
  Record<string, { kind: string; status: string }>
>({})
const rejecting = ref<PrivacyRequestView>()
const exportStates = reactive<Record<string, PrivacyExportView>>({})
const eraseStates = reactive<Record<string, PrivacyEraseView>>({})
const rejectOpen = ref(false)
const rejectReason = ref('')
let statusPollTimer: ReturnType<typeof globalThis.setTimeout> | undefined
const draft = reactive({
  subject_type: 'contact' as const,
  subject_id: '',
  action: 'export' as 'export' | 'erase',
  reason: '',
})
const permissions = computed(
  () => new Set(authStore.session?.permissions ?? []),
)
const canReview = computed(() => permissions.value.has('privacy.review'))
const canApprove = computed(() => permissions.value.has('privacy.approve'))
const recoverySteps = [
  '验证加密备份清单和对象文件哈希。',
  '由运维在隔离环境恢复数据库与对象文件。',
  '核对行数、权限、额度、账单和未知外发结果。',
  '完成独立审批后才启用任务领取。',
]

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '隐私请求操作失败'
}

function clearStatusPoll() {
  if (statusPollTimer !== undefined) {
    globalThis.clearTimeout(statusPollTimer)
    statusPollTimer = undefined
  }
}

function scheduleStatusPoll() {
  clearStatusPoll()
  if (
    disposed || !canReview.value ||
    ![...Object.values(exportStates), ...Object.values(eraseStates)].some(state =>
      ['pending', 'running', 'retrying'].includes(state.status),
    )
  ) {
    return
  }
  statusPollTimer = globalThis.setTimeout(() => {
    void loadStatusStates()
  }, 2000)
}

async function loadStatusStates() {
  if (disposed) return
  const generation = listGeneration
  const exports = rows.value.filter(
    item => item.action === 'export' && item.decision === 'approved',
  )
  const erases = rows.value.filter(
    item => item.action === 'erase' && item.decision === 'approved',
  )
  await Promise.all(
    [
      ...exports.map(async item => {
        try {
          const result = await api.getPrivacyExport(item.id)
          if (!disposed && generation === listGeneration) exportStates[item.id] = result.data
        } catch (caught) {
          if (!disposed && generation === listGeneration) error.value = describe(caught)
        }
      }),
      ...erases.map(async item => {
        try {
          const result = await api.getPrivacyErase(item.id)
          if (!disposed && generation === listGeneration) eraseStates[item.id] = result.data
        } catch (caught) {
          if (!disposed && generation === listGeneration) error.value = describe(caught)
        }
      }),
    ],
  )
  if (!disposed && generation === listGeneration) scheduleStatusPoll()
}

async function load(more = false) {
  if (loading.value || disposed) return
  const generation = ++listGeneration
  clearStatusPoll()
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (!canReview.value) {
      rows.value = []
      error.value = '缺少 privacy.review 权限'
      return
    }
    const result = await api.listPrivacyRequests({
      limit: 20,
      ...(more && nextCursor.value ? { cursor: nextCursor.value } : {}),
    })
    if (disposed || generation !== listGeneration) return
    // 游标分页保留已展示的申请；刷新后只轮询当前列表中的执行状态。
    rows.value = more ? [...rows.value, ...result.data] : result.data
    nextCursor.value = result.page.next_cursor ?? null
    if (!more) {
      for (const key of Object.keys(exportStates)) delete exportStates[key]
      for (const key of Object.keys(eraseStates)) delete eraseStates[key]
    }
    await loadStatusStates()
  } catch (caught) {
    if (!more) rows.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  Object.assign(draft, {
    subject_type: 'contact',
    subject_id: '',
    action: 'export',
    reason: '',
  })
  createOpen.value = true
}

function replace(row: PrivacyRequestView) {
  rows.value = rows.value.map(item => (item.id === row.id ? row : item))
}

function canDownloadExport(item: PrivacyRequestView) {
  const memberId = authStore.session?.member?.id
  return memberId === item.requested_by || memberId === item.decided_by
}

function exportStatusLabel(status: PrivacyExportView['status']) {
  return {
    pending: '等待生成',
    running: '正在生成',
    retrying: '等待重试',
    succeeded: '导出成功',
    failed: '导出失败',
    cancelled: '已取消',
  }[status]
}

function eraseStatusLabel(status: PrivacyEraseView['status']) {
  return {
    pending: '等待擦除',
    running: '正在擦除',
    retrying: '等待重试',
    succeeded: '擦除成功',
    failed: '擦除失败',
    cancelled: '已取消',
  }[status]
}

function statusType(status: PrivacyExportView['status']) {
  if (status === 'succeeded') return 'success'
  if (status === 'failed' || status === 'cancelled') return 'danger'
  return 'warning'
}

function formatSize(value: number | null | undefined) {
  return value == null ? '' : `${value.toLocaleString()} bytes`
}

async function createRequest() {
  creating.value = true
  error.value = ''
  try {
    const result = await api.createPrivacyRequest(
      {
        subject_type: 'contact',
        subject_id: draft.subject_id,
        action: draft.action,
        reason: draft.reason,
      },
      globalThis.crypto.randomUUID(),
    )
    rows.value = [
      result.data,
      ...rows.value.filter(item => item.id !== result.data.id),
    ]
    createOpen.value = false
    ElMessage.success('已创建待审批隐私请求')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    creating.value = false
  }
}

async function approve() {
  if (!approveTarget.value) return
  error.value = ''
  try {
    const result = await api.approvePrivacyRequest(
      approveTarget.value.id,
      approveTarget.value.version,
    )
    replace(result.data.request)
    approvedJobs[result.data.request.id] = {
      kind: String(result.data.job.kind),
      status: String(result.data.job.status),
    }
    approveTarget.value = undefined
    if (result.data.request.decision === 'approved') {
      await loadStatusStates()
    }
    ElMessage.success(
      `已创建 ${result.data.job.kind} · ${result.data.job.status}`,
    )
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function downloadExport(item: PrivacyRequestView) {
  error.value = ''
  try {
    const result = await api.createPrivacyExportDownloadTicket(item.id)
    const anchor = globalThis.document.createElement('a')
    anchor.href = result.data.ticket_url
    anchor.download = ''
    anchor.rel = 'noopener'
    anchor.style.display = 'none'
    globalThis.document.body.append(anchor)
    anchor.click()
    anchor.remove()
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function reject() {
  if (!rejecting.value) return
  error.value = ''
  try {
    const result = await api.rejectPrivacyRequest(
      rejecting.value.id,
      rejecting.value.version,
      { reason: rejectReason.value },
    )
    replace(result.data)
    rejectOpen.value = false
    rejecting.value = undefined
    ElMessage.success('隐私请求已驳回')
  } catch (caught) {
    error.value = describe(caught)
  }
}

function decisionType(value: PrivacyRequestView['decision']) {
  if (value === 'approved') return 'success'
  if (value === 'rejected') return 'danger'
  return 'warning'
}

onMounted(() => {
  void load()
})

onUnmounted(() => {
  disposed = true
  listGeneration += 1
  clearStatusPoll()
})
</script>

<template>
  <section class="workspace-page privacy-page">
    <div class="page-heading">
      <div>
        <h1>隐私请求</h1>
        <p>申请审批、Contact 数据导出和本地生命周期擦除已接入；执行结果以服务端状态为准。</p>
      </div>
      <el-tag type="success" effect="plain">F21.03-B2 · connected</el-tag>
    </div>
    <el-alert
      title="仅开放 Contact 主体。擦除清除当前本地业务数据与派生文件，但不会撤回 WhatsApp/Evolution 远端副本；备份按保留期淘汰。"
      type="warning"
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
      <div class="runtime-actions">
        <el-button
          v-if="canReview"
          type="primary"
          @click="openCreate"
        >
          新建隐私请求
        </el-button>
        <el-button :loading="loading" @click="load()">刷新</el-button>
      </div>
    </el-card>

    <el-skeleton v-if="loading" :rows="7" animated />
    <el-empty
      v-else-if="!rows.length"
      description="当前没有可查看的隐私请求"
    />
    <div v-else class="privacy-request-list">
      <el-card
        v-for="item in rows"
        :key="item.id"
        shadow="never"
      >
        <div class="market-section-heading">
          <div>
            <h2>{{ item.action === 'erase' ? '主体擦除' : '数据导出' }}</h2>
            <p>{{ item.subject_type }} · {{ item.subject_id }}</p>
          </div>
          <el-tag :type="decisionType(item.decision)" effect="plain">
            {{ item.decision }}
          </el-tag>
        </div>
        <p>{{ item.reason }}</p>
        <small>
          申请人 {{ item.requested_by }} · version {{ item.version }}
          <template v-if="item.job_id"> · Job {{ item.job_id }}</template>
          <template v-if="approvedJobs[item.id]">
            · {{ approvedJobs[item.id]?.kind }} · {{ approvedJobs[item.id]?.status }}
          </template>
          <template v-if="item.decision_reason"> · {{ item.decision_reason }}</template>
        </small>
        <div
          v-if="canApprove && item.decision === 'pending'"
          class="privacy-actions"
        >
          <el-button
            type="success"
            plain
            @click="approveTarget = item"
          >
            批准
          </el-button>
          <el-button
            type="danger"
            plain
            @click="rejecting = item; rejectReason = ''; rejectOpen = true"
          >
            驳回
          </el-button>
        </div>
        <div
          v-if="canReview && item.action === 'export' && item.decision === 'approved'"
          class="privacy-export-state"
        >
          <template v-if="exportStates[item.id]">
            <el-tag
              :type="statusType(exportStates[item.id]!.status)"
              effect="plain"
            >
              {{ exportStatusLabel(exportStates[item.id]!.status) }}
            </el-tag>
            <small v-if="exportStates[item.id]!.filename">
              {{ exportStates[item.id]!.filename }} ·
              {{ formatSize(exportStates[item.id]!.size_bytes) }}
            </small>
            <small v-if="exportStates[item.id]!.expires_at">
              到期 {{ new Date(exportStates[item.id]!.expires_at!).toLocaleString() }}
            </small>
            <small v-if="exportStates[item.id]!.error_code">
              {{ exportStates[item.id]!.error_code }}
            </small>
            <small v-if="exportStates[item.id]!.sha256">
              SHA-256 {{ exportStates[item.id]!.sha256 }}
            </small>
            <el-button
              v-if="
                exportStates[item.id]!.download_available &&
                  canDownloadExport(item)
              "
              type="primary"
              plain
              @click="downloadExport(item)"
            >
              下载数据副本
            </el-button>
          </template>
          <small v-else>正在读取导出状态…</small>
        </div>
        <div
          v-if="canReview && item.action === 'erase' && item.decision === 'approved'"
          class="privacy-export-state"
        >
          <template v-if="eraseStates[item.id]">
            <el-tag
              :type="statusType(eraseStates[item.id]!.status)"
              effect="plain"
            >
              {{ eraseStatusLabel(eraseStates[item.id]!.status) }}
            </el-tag>
            <small>
              {{ eraseStates[item.id]!.counts.messages ?? 0 }} 条消息 ·
              {{ eraseStates[item.id]!.counts.conversations ?? 0 }} 个会话 ·
              {{ eraseStates[item.id]!.files_deleted }} 个文件
            </small>
            <small v-if="eraseStates[item.id]!.completed_at">
              完成 {{ new Date(eraseStates[item.id]!.completed_at!).toLocaleString() }}
            </small>
            <small v-if="eraseStates[item.id]!.error_code">
              {{ eraseStates[item.id]!.error_code }}
            </small>
            <p class="privacy-remote-notice">
              {{ eraseStates[item.id]!.remote_copy_notice }}
            </p>
          </template>
          <small v-else>正在读取擦除状态…</small>
        </div>
      </el-card>
    </div>

    <el-button v-if="nextCursor && canReview" :loading="loading" @click="load(true)">
      加载更多
    </el-button>

    <el-card shadow="never" class="recovery-runbook">
      <template #header>
        <div class="market-section-heading">
          <h2>业务数据恢复手册</h2>
          <el-tag type="info" effect="plain">只读</el-tag>
        </div>
      </template>
      <ol>
        <li v-for="(step, index) in recoverySteps" :key="step">
          <span>{{ index + 1 }}</span>
          <p>{{ step }}</p>
        </li>
      </ol>
      <el-alert
        title="真实 RPO/RTO 必须通过独立环境演练验证。本页没有数据库上传、任意命令或一键恢复。"
        type="info"
        :closable="false"
      />
    </el-card>

    <el-dialog v-model="createOpen" title="创建隐私请求" width="min(560px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="主体类型">
          <el-input model-value="contact" disabled />
        </el-form-item>
        <el-form-item label="主体 ID">
          <el-input v-model="draft.subject_id" aria-label="隐私主体 ID" />
        </el-form-item>
        <el-form-item label="申请动作">
          <el-radio-group v-model="draft.action">
            <el-radio-button value="export">数据导出</el-radio-button>
            <el-radio-button value="erase">主体擦除</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="申请原因">
          <el-input
            v-model="draft.reason"
            aria-label="隐私申请原因"
            type="textarea"
            maxlength="500"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createOpen = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="createRequest">
          保存待审批请求
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      :model-value="!!approveTarget"
      title="确认批准"
      width="min(520px, 94vw)"
      @close="approveTarget = undefined"
    >
      <p>批准会在同一事务创建 pending privacy Job；不会立即删除或导出数据。</p>
      <template #footer>
        <el-button @click="approveTarget = undefined">取消</el-button>
        <el-button type="success" @click="approve">确认批准</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="rejectOpen" title="驳回隐私请求" width="min(500px, 94vw)">
      <el-input
        v-model="rejectReason"
        type="textarea"
        maxlength="500"
        aria-label="驳回原因"
      />
      <template #footer>
        <el-button @click="rejectOpen = false">取消</el-button>
        <el-button type="danger" @click="reject">确认驳回</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.privacy-request-list {
  display: grid;
  gap: 12px;
}
.privacy-actions {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}
.privacy-export-state {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed var(--el-border-color);
}
.privacy-export-state small {
  color: #909399;
  overflow-wrap: anywhere;
}
.privacy-remote-notice {
  flex-basis: 100%;
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
</style>
