<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError, api, type ConnectionCapabilities, type ConnectionEventView, type ConnectionStatus, type ConnectionView, type JobView, type OnboardingIntentView, type OrganizationView, type ProviderConfigView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<ConnectionView[]>([])
const providers = ref<ProviderConfigView[]>([])
const organizations = ref<OrganizationView[]>([])
const loading = ref(false)
const error = ref('')
const dialog = ref(false)
const qrDialog = ref(false)
const qr = ref<OnboardingIntentView>()
const assignmentDialog = ref(false)
const assignmentConnection = ref<ConnectionView>()
const assignmentOrganization = ref('')
const assignmentActions = ref<string[]>(['connections.read'])
const detailDrawer = ref(false)
const detailConnection = ref<ConnectionView>()
const detailCapabilities = ref<ConnectionCapabilities>({})
const detailEvents = ref<ConnectionEventView[]>([])
const detailCursor = ref<string | null>(null)
const detailLoading = ref(false)
const detailError = ref('')
const checkingConnectionId = ref<string | null>(null)
const detailRequestGeneration = ref(0)
const draft = ref({ name: '', providerConfigId: '' })
let refreshTimer: number | undefined
let jobPollTimer: number | undefined
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canCreate = computed(() => permissions.value.has('connections.create'))
const canUpdate = computed(() => permissions.value.has('connections.update'))
const canRevoke = computed(() => permissions.value.has('connections.revoke'))
const canAssign = computed(() => permissions.value.has('connections.update') && permissions.value.has('organizations.read'))
const labels: Record<ConnectionStatus, string> = {
  pending_authorization: '待扫码', verifying: '验证中', active: '已连接', degraded: '异常',
  disabled: '已停用', revoked: '已撤销', error: '失败', archived: '已归档',
}
const capabilityLabels: Record<'supported' | 'unsupported' | 'unverified', string> = {
  supported: '已支持',
  unsupported: '不支持',
  unverified: '未验证',
}

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
    : caught instanceof Error ? caught.message : '连接读取失败'
}

function maskPhone(value: string | null | undefined) {
  if (!value) return '未绑定'
  if (value.includes('*')) return value
  if (value.length <= 7) return '***'
  return value.slice(0, 3) + '****' + value.slice(-4)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const [providerResult, connectionResult, organizationResult] = await Promise.all([
      api.listProviderConfigs(),
      api.listConnections({ limit: 100 }),
      permissions.value.has('organizations.read') ? api.listOrganizations({ limit: 100 }) : Promise.resolve({ data: [], page: { limit: 20, next_cursor: null }, trace_id: '' }),
    ])
    providers.value = providerResult.data
    rows.value = connectionResult.data
    organizations.value = organizationResult.data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function create() {
  error.value = ''
  try {
    await api.createConnection({ name: draft.value.name.trim(), provider_config_id: draft.value.providerConfigId }, globalThis.crypto.randomUUID())
    dialog.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function refreshQr(row: ConnectionView) {
  qr.value = (await api.startConnectionOnboarding(row.id, globalThis.crypto.randomUUID())).data
  return qr.value
}

async function scan(row: ConnectionView) {
  error.value = ''
  qrDialog.value = true
  try {
    await refreshQr(row)
    globalThis.clearInterval(refreshTimer)
    refreshTimer = globalThis.setInterval(() => {
      if (qr.value?.status === 'active') {
        globalThis.clearInterval(refreshTimer)
        void load()
        return
      }
      void refreshQr(row).then(result => {
        if (result?.status === 'active') {
          globalThis.clearInterval(refreshTimer)
          qrDialog.value = false
          void load()
        }
      }).catch(caught => { error.value = describe(caught) })
    }, 30_000)
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function action(id: string, name: 'check' | 'revoke' | 'archive') {
  error.value = ''
  if (name === 'check') checkingConnectionId.value = id
  try {
    if (name === 'check') {
      const checkedConnectionId = id
      const started = await api.checkConnection(id, globalThis.crypto.randomUUID())
      const terminal = await waitForJob(started.data)
      await load()
      const refreshed = rows.value.find(row => row.id === id)
      if (detailDrawer.value && detailConnection.value?.id === checkedConnectionId && refreshed) await openDetail(refreshed)
      if (terminal.status !== 'succeeded') {
        error.value = `检查任务 ${terminal.status} · ${terminal.error_code ?? 'NO_ERROR_CODE'}`
      }
    }
    else if (name === 'revoke') await api.revokeConnection(id, globalThis.crypto.randomUUID())
    else await api.archiveConnection(id, globalThis.crypto.randomUUID())
    if (name !== 'check') await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    if (name === 'check') checkingConnectionId.value = null
  }
}

async function waitForJob(started: JobView): Promise<JobView> {
  let current = started
  for (let attempt = 0; attempt < 30; attempt += 1) {
    if (['succeeded', 'failed', 'cancelled'].includes(current.status)) return current
    await new Promise<void>(resolve => {
      jobPollTimer = globalThis.setTimeout(resolve, 1_000)
    })
    current = (await api.getJob(started.id)).data
  }
  throw new Error('检查任务仍未完成，请稍后刷新连接详情')
}

function openAssignment(row: ConnectionView) {
  assignmentConnection.value = row
  assignmentOrganization.value = organizations.value[0]?.id ?? ''
  assignmentActions.value = ['connections.read']
  assignmentDialog.value = true
}

async function saveAssignment() {
  if (!assignmentConnection.value || !assignmentOrganization.value) {
    error.value = '请选择组织'
    return
  }
  try {
    await api.assignConnection(
      assignmentConnection.value.id,
      { organization_id: assignmentOrganization.value, actions: assignmentActions.value },
      globalThis.crypto.randomUUID(),
    )
    assignmentDialog.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

function capabilityType(value: 'supported' | 'unsupported' | 'unverified') {
  if (value === 'supported') return 'success'
  if (value === 'unsupported') return 'danger'
  return 'warning'
}

function formatTime(value: string | null | undefined) {
  if (!value) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  }).format(new Date(value))
}

async function openDetail(row: ConnectionView) {
  const requestGeneration = detailRequestGeneration.value + 1
  detailRequestGeneration.value = requestGeneration
  detailConnection.value = row
  detailCapabilities.value = {}
  detailEvents.value = []
  detailCursor.value = null
  detailError.value = ''
  detailDrawer.value = true
  detailLoading.value = true
  try {
    const [capabilities, events] = await Promise.allSettled([
      api.getConnectionCapabilities(row.id),
      api.listConnectionEvents(row.id, { limit: 20 }),
    ])
    if (requestGeneration !== detailRequestGeneration.value || detailConnection.value?.id !== row.id) return
    if (capabilities.status === 'fulfilled') {
      detailCapabilities.value = capabilities.value.data
    }
    if (events.status === 'fulfilled') {
      detailEvents.value = events.value.data
      detailCursor.value = events.value.page.next_cursor ?? null
    }
    const failure = [capabilities, events].find(item => item.status === 'rejected')
    if (failure?.status === 'rejected') detailError.value = describe(failure.reason)
  } finally {
    detailLoading.value = false
  }
}

async function loadOlderEvents() {
  if (!detailConnection.value || !detailCursor.value || detailLoading.value) return
  detailLoading.value = true
  detailError.value = ''
  try {
    const connectionId = detailConnection.value.id
    const requestGeneration = detailRequestGeneration.value
    const result = await api.listConnectionEvents(connectionId, {
      limit: 20,
      cursor: detailCursor.value,
    })
    if (requestGeneration !== detailRequestGeneration.value || detailConnection.value?.id !== connectionId) return
    detailEvents.value = [...detailEvents.value, ...result.data]
    detailCursor.value = result.page.next_cursor ?? null
  } catch (caught) {
    detailError.value = describe(caught)
  } finally {
    detailLoading.value = false
  }
}

function providerName(id: string) {
  return providers.value.find(item => item.id === id)?.name ?? id
}

onMounted(() => { void load() })
function stopRefresh() {
  globalThis.clearInterval(refreshTimer)
  globalThis.clearTimeout(jobPollTimer)
}

onBeforeUnmount(stopRefresh)
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>企业连接</h1><p>Evolution 实例扫码接入、健康检查和撤销。</p></div><el-tag effect="plain">F05 · API05</el-tag></div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-card shadow="never">
      <div class="table-actions"><span>{{ rows.length }} 个连接</span><el-button v-if="canCreate" type="primary" :disabled="!providers.length" @click="draft = { name: '', providerConfigId: providers[0]?.id ?? '' }; dialog = true">新增连接</el-button></div>
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column label="渠道" min-width="150"><template #default="{ row }">{{ providerName(row.provider_config_id) }}</template></el-table-column>
        <el-table-column label="号码" min-width="140"><template #default="{ row }">{{ maskPhone(row.phone_e164) }}</template></el-table-column>
        <el-table-column label="状态" min-width="110"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : row.status === 'error' ? 'danger' : 'warning'">{{ labels[row.status as ConnectionStatus] }}</el-tag></template></el-table-column>
        <el-table-column label="操作" min-width="250"><template #default="{ row }">
          <el-button v-if="canCreate && ['pending_authorization','error','disabled','revoked'].includes(row.status)" link type="primary" @click="scan(row)">扫码接入</el-button>
          <el-button v-if="canUpdate && row.status === 'active'" link :loading="checkingConnectionId === row.id" @click="action(row.id, 'check')">健康检查</el-button>
          <el-button v-if="canAssign" link @click="openAssignment(row)">分配</el-button>
          <el-button link @click="openDetail(row)">详情</el-button>
          <el-button link @click="openDetail(row)">能力</el-button>
          <el-button v-if="canRevoke && !['revoked','archived'].includes(row.status)" link type="danger" @click="action(row.id, 'revoke')">撤销</el-button>
          <el-button v-if="canRevoke && ['disabled','revoked','error'].includes(row.status)" link @click="action(row.id, 'archive')">归档</el-button>
        </template></el-table-column>
      </el-table>
    </el-card>
    <el-dialog v-model="dialog" title="新增企业连接" width="min(500px, 94vw)">
      <el-form label-position="top" @submit.prevent="create">
        <el-form-item label="名称" required><el-input v-model="draft.name" maxlength="80" /></el-form-item>
        <el-form-item label="渠道配置" required><el-select v-model="draft.providerConfigId" style="width:100%"><el-option v-for="item in providers" :key="item.id" :label="item.name" :value="item.id" /></el-select></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="create">保存</el-button></template>
    </el-dialog>
    <el-dialog v-model="qrDialog" title="WhatsApp 扫码接入" width="min(480px, 94vw)" @closed="stopRefresh">
      <div class="qr-dialog"><img v-if="qr?.qr_code" :src="qr.qr_code" alt="Evolution 二维码" /><el-empty v-else description="二维码生成中" /></div>
      <p>手机 WhatsApp → 设置 → 已关联的设备 → 关联设备。二维码每 30 秒自动刷新。</p>
      <template #footer><el-button @click="qrDialog = false">关闭</el-button></template>
    </el-dialog>
    <el-dialog v-model="assignmentDialog" title="分配连接" width="min(520px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="组织" required>
          <el-select v-model="assignmentOrganization" style="width:100%"><el-option v-for="item in organizations" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        </el-form-item>
        <el-form-item label="允许动作">
          <el-checkbox-group v-model="assignmentActions">
            <el-checkbox label="connections.read">读取连接</el-checkbox>
            <el-checkbox label="messages.read">读取消息</el-checkbox>
            <el-checkbox label="messages.send">发送消息</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
      </el-form>
      <template #footer><el-button @click="assignmentDialog = false">取消</el-button><el-button type="primary" @click="saveAssignment">保存分配</el-button></template>
    </el-dialog>
    <el-drawer v-model="detailDrawer" title="连接详情" size="min(680px, 96vw)">
      <el-alert v-if="detailError" type="error" :title="detailError" :closable="false" show-icon />
      <el-skeleton v-if="detailLoading && !detailConnection" :rows="5" animated />
      <template v-else-if="detailConnection">
        <el-descriptions :column="2" border>
          <el-descriptions-item label="名称">{{ detailConnection.name }}</el-descriptions-item>
          <el-descriptions-item label="渠道">{{ providerName(detailConnection.provider_config_id) }}</el-descriptions-item>
          <el-descriptions-item label="号码">{{ maskPhone(detailConnection.phone_e164) }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ labels[detailConnection.status] }}</el-descriptions-item>
          <el-descriptions-item label="最近检查">{{ formatTime(detailConnection.last_checked_at) }}</el-descriptions-item>
          <el-descriptions-item label="错误码">{{ detailConnection.last_error_code ?? '—' }}</el-descriptions-item>
          <el-descriptions-item label="版本">{{ detailConnection.version }}</el-descriptions-item>
        </el-descriptions>
        <div class="detail-section">
          <h3>连接能力</h3>
          <el-empty v-if="!Object.keys(detailCapabilities).length" description="没有可用能力数据" />
          <el-descriptions v-else :column="1" border>
            <el-descriptions-item v-for="(value, key) in detailCapabilities" :key="key" :label="String(key)">
              <el-tag :type="capabilityType(value)" effect="plain">{{ value }} · {{ capabilityLabels[value] }}</el-tag>
            </el-descriptions-item>
          </el-descriptions>
        </div>
        <div class="detail-section">
          <div class="detail-heading">
            <h3>状态事件</h3>
            <el-button link type="primary" :disabled="!detailCursor || detailLoading" @click="loadOlderEvents">加载更早事件</el-button>
          </div>
          <el-empty v-if="!detailEvents.length" description="暂无状态事件" />
          <el-table v-else :data="detailEvents" size="small">
            <el-table-column label="时间" min-width="180"><template #default="{ row }">{{ formatTime(row.occurred_at) }}</template></el-table-column>
            <el-table-column label="状态变化" min-width="190"><template #default="{ row }">{{ row.from_state ? `${row.from_state} → ${row.to_state}` : `初始 → ${row.to_state}` }}</template></el-table-column>
            <el-table-column prop="reason_code" label="原因码" min-width="150" />
          </el-table>
        </div>
      </template>
    </el-drawer>
  </section>
</template>

<style scoped>
.detail-section { margin-top: 20px; }
.detail-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.detail-heading h3 { margin: 0; }
</style>
