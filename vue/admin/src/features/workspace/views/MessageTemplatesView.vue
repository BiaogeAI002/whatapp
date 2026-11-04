<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type ConnectionView,
  type JobView,
  type MessageTemplateApproval,
  type MessageTemplateView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const connections = ref<ConnectionView[]>([])
const templates = ref<MessageTemplateView[]>([])
const loading = ref(false)
const syncing = ref(false)
const error = ref('')
const syncError = ref('')
const syncResult = ref<JobView | null>(null)
const connectionId = ref('')
const nextCursor = ref<string | null>(null)
const currentCursor = ref('')
const filters = reactive({
  approval: '' as '' | MessageTemplateApproval,
  locale: '',
})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canRead = computed(() => permissions.value.has('message_templates.read'))
const canSync = computed(() => permissions.value.has('message_templates.sync'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '消息模板读取失败'
}

function newIdempotencyKey() {
  if (
    typeof globalThis.crypto !== 'undefined' &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return `message-template-sync-${globalThis.crypto.randomUUID()}`
  }
  return `message-template-sync-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function templateVariables(template: MessageTemplateView) {
  const variables = template.body_schema?.variables
  if (!variables || typeof variables !== 'object' || Array.isArray(variables)) {
    return []
  }
  return Object.keys(variables)
}

function maskPhone(value: string | null | undefined) {
  if (!value) return '未绑定'
  if (value.includes('*')) return value
  if (value.length <= 7) return '***'
  return value.slice(0, 3) + '****' + value.slice(-4)
}

function connectionLabel(id: string) {
  const connection = connections.value.find(item => item.id === id)
  if (!connection) return id
  return `${connection.name} · ${maskPhone(connection.phone_e164)}`
}

function approvalLabel(approval: MessageTemplateApproval) {
  return ({
    unverified: '未验证',
    pending: '待审批',
    approved: '已批准',
    rejected: '已拒绝',
    disabled: '已停用',
  } as const)[approval]
}

function approvalType(approval: MessageTemplateApproval) {
  if (approval === 'approved') return 'success'
  if (approval === 'rejected') return 'danger'
  if (approval === 'pending') return 'warning'
  return 'info'
}

async function loadTemplates(cursor = '') {
  error.value = ''
  try {
    const result = await api.listMessageTemplates({
      connection_id: connectionId.value || undefined,
      approval: filters.approval || undefined,
      locale: filters.locale.trim() || undefined,
      limit: 20,
      ...(cursor ? { cursor } : {}),
    })
    templates.value = result.data
    nextCursor.value = result.page.next_cursor ?? null
    currentCursor.value = cursor
  } catch (caught) {
    templates.value = []
    nextCursor.value = null
    error.value = describe(caught)
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!canRead.value) {
      connections.value = []
      templates.value = []
      nextCursor.value = null
      error.value = '缺少 message_templates.read 权限'
      return
    }
    const connectionPage = await api.listConnections({ limit: 100 })
    connections.value = connectionPage.data
    if (!connectionId.value) {
      connectionId.value = connections.value[0]?.id ?? ''
    }
    await loadTemplates()
  } catch (caught) {
    connections.value = []
    templates.value = []
    nextCursor.value = null
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function search() {
  loading.value = true
  try {
    await loadTemplates()
  } finally {
    loading.value = false
  }
}

async function nextPage() {
  if (!nextCursor.value) return
  loading.value = true
  try {
    await loadTemplates(nextCursor.value)
  } finally {
    loading.value = false
  }
}

async function syncTemplates() {
  if (!connectionId.value) {
    syncError.value = '请先选择要同步的连接'
    return
  }
  syncing.value = true
  syncError.value = ''
  syncResult.value = null
  try {
    const result = await api.syncMessageTemplates(
      connectionId.value,
      newIdempotencyKey(),
    )
    syncResult.value = result.data
    if (result.data.status === 'failed') {
      syncError.value =
        result.data.error_code ?? 'PROVIDER_TEMPLATE_SYNC_FAILED'
      return
    }
    ElMessage.info('模板同步作业已提交，请按作业状态刷新模板')
    await loadTemplates()
  } catch (caught) {
    syncError.value = describe(caught)
  } finally {
    syncing.value = false
  }
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page message-template-page">
    <div class="page-heading">
      <div>
        <h1>消息模板</h1>
        <p>
          只读展示连接对应的供应商模板、审批状态与变量定义；本地内容预设不使用此页冒充已审批模板。
        </p>
      </div>
      <el-tag type="success" effect="plain">F11.01-A · connected</el-tag>
    </div>

    <el-alert
      title="同步结果以服务端 Job 为准。Provider 不支持模板能力或同步执行器未实现时会显示真实错误码，不伪造审批成功。"
      type="info"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="error"
      class="template-error"
      type="error"
      :title="error"
      :closable="false"
      show-icon
    />
    <el-alert
      v-if="syncError"
      class="template-error"
      type="warning"
      :title="`模板同步未完成：${syncError}`"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="template-toolbar">
      <div class="template-toolbar-grid">
        <el-select
          v-model="connectionId"
          data-test="connection-filter"
          aria-label="连接筛选"
          clearable
          placeholder="全部连接"
        >
          <el-option
            v-for="connection in connections"
            :key="connection.id"
            :label="`${connection.name} · ${maskPhone(connection.phone_e164)}`"
            :value="connection.id"
          />
        </el-select>
        <el-select
          v-model="filters.approval"
          data-test="approval-filter"
          aria-label="审批状态筛选"
          clearable
          placeholder="全部审批状态"
        >
          <el-option label="未验证" value="unverified" />
          <el-option label="待审批" value="pending" />
          <el-option label="已批准" value="approved" />
          <el-option label="已拒绝" value="rejected" />
          <el-option label="已停用" value="disabled" />
        </el-select>
        <el-input
          v-model="filters.locale"
          data-test="locale-filter"
          aria-label="语言筛选"
          clearable
          maxlength="16"
          placeholder="语言，例如 zh-CN"
        />
        <el-button
          type="primary"
          data-test="query-templates"
          :loading="loading"
          @click="search"
        >
          查询
        </el-button>
        <el-button
          v-if="canSync"
          data-test="sync-templates"
          :loading="syncing"
          :disabled="!connectionId || loading"
          @click="syncTemplates"
        >
          同步审批状态
        </el-button>
      </div>
      <p class="template-scope-note">
        当前页面不创建、编辑或安装本地内容预设；发送仍受上游审批、营销依据和后续发送切片约束。
      </p>
    </el-card>

    <el-card shadow="never" class="template-table-card">
      <el-skeleton v-if="loading" :rows="7" animated />
      <el-empty
        v-else-if="!templates.length"
        description="当前筛选没有可读取的消息模板"
      />
      <el-table v-else :data="templates" stripe>
        <el-table-column prop="name" label="模板名称" min-width="190" />
        <el-table-column label="连接" min-width="220">
          <template #default="{ row }">
            {{ connectionLabel(row.connection_id) }}
          </template>
        </el-table-column>
        <el-table-column label="审批状态" width="110">
          <template #default="{ row }">
            <el-tag :type="approvalType(row.approval)" effect="plain">
              {{ approvalLabel(row.approval) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="locale" label="语言" width="100" />
        <el-table-column label="模板版本" width="105">
          <template #default="{ row }">v{{ row.template_version }}</template>
        </el-table-column>
        <el-table-column label="变量" min-width="220">
          <template #default="{ row }">
            <div v-if="templateVariables(row).length" class="variable-list">
              <el-tag
                v-for="variable in templateVariables(row)"
                :key="variable"
                size="small"
                effect="plain"
              >
                {{ variable }}
              </el-tag>
            </div>
            <span v-else class="muted">无变量</span>
          </template>
        </el-table-column>
        <el-table-column label="记录版本" width="95">
          <template #default="{ row }">v{{ row.version }}</template>
        </el-table-column>
      </el-table>
      <div v-if="nextCursor" class="template-pagination">
        <el-button :loading="loading" @click="nextPage">下一页</el-button>
      </div>
    </el-card>

    <el-card v-if="syncResult" shadow="never" class="template-sync-result">
      <template #header><strong>最近同步作业</strong></template>
      <dl>
        <dt>Job</dt>
        <dd>{{ syncResult.id }}</dd>
        <dt>状态</dt>
        <dd>{{ syncResult.status }}</dd>
        <dt>错误码</dt>
        <dd>{{ syncResult.error_code ?? '—' }}</dd>
      </dl>
      <p v-if="currentCursor" class="muted">
        当前结果来自分页游标 {{ currentCursor }}
      </p>
    </el-card>
  </section>
</template>

<style scoped>
.message-template-page {
  display: grid;
  gap: 16px;
}

.template-error,
.template-toolbar,
.template-table-card,
.template-sync-result {
  margin-top: 4px;
}

.template-toolbar-grid {
  display: grid;
  grid-template-columns: minmax(220px, 1.2fr) minmax(150px, 0.8fr) minmax(170px, 0.8fr) auto auto;
  gap: 10px;
  align-items: center;
}

.template-scope-note,
.muted {
  color: var(--el-text-color-secondary);
}

.template-scope-note {
  margin: 12px 0 0;
  font-size: 13px;
}

.variable-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.template-pagination {
  display: flex;
  justify-content: flex-end;
  padding-top: 16px;
}

.template-sync-result dl {
  display: grid;
  grid-template-columns: 100px minmax(0, 1fr);
  gap: 8px 16px;
  margin: 0;
}

.template-sync-result dt {
  color: var(--el-text-color-secondary);
}

.template-sync-result dd {
  margin: 0;
  overflow-wrap: anywhere;
}

@media (max-width: 900px) {
  .template-toolbar-grid {
    grid-template-columns: 1fr;
  }
}
</style>
