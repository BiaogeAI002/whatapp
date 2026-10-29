<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type PrivacyRequestView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<PrivacyRequestView[]>([])
const loading = ref(false)
const error = ref('')
const createOpen = ref(false)
const creating = ref(false)
const approveTarget = ref<PrivacyRequestView>()
const approvedJobs = reactive<
  Record<string, { kind: string; status: string }>
>({})
const rejecting = ref<PrivacyRequestView>()
const rejectOpen = ref(false)
const rejectReason = ref('')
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

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (!canReview.value) {
      rows.value = []
      error.value = '缺少 privacy.review 权限'
      return
    }
    rows.value = (await api.listPrivacyRequests({ limit: 20 })).data
  } catch (caught) {
    rows.value = []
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
    ElMessage.success(
      `已创建 ${result.data.job.kind} · ${result.data.job.status}`,
    )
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
</script>

<template>
  <section class="workspace-page privacy-page">
    <div class="page-heading">
      <div>
        <h1>隐私请求</h1>
        <p>申请与审批事务接入真实 API；批准只创建 pending Job，不伪装导出或擦除已经执行。</p>
      </div>
      <el-tag type="success" effect="plain">F21.03-A · connected</el-tag>
    </div>
    <el-alert
      title="F21.03-A 仅开放 Contact 主体。visitor/site_identity 等待 T09；申请人不能审批自己的请求；本页不执行数据删除、导出或备份恢复。"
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
        <el-button :loading="loading" @click="load">刷新</el-button>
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
      </el-card>
    </div>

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
</style>
