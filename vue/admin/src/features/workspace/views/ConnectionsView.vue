<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError, api, type ConnectionCapabilities, type ConnectionStatus, type ConnectionView, type OnboardingIntentView, type OrganizationView, type ProviderConfigView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<ConnectionView[]>([])
const providers = ref<ProviderConfigView[]>([])
const organizations = ref<OrganizationView[]>([])
const loading = ref(false)
const error = ref('')
const whatsappDialog = ref(false)
const whatsappName = ref('')
const qrDialog = ref(false)
const qr = ref<OnboardingIntentView>()
const assignmentDialog = ref(false)
const assignmentConnection = ref<ConnectionView>()
const assignmentOrganization = ref('')
const assignmentActions = ref<string[]>(['connections.read'])
const capabilityDialog = ref(false)
const capabilityRow = ref<ConnectionView>()
const capabilityValues = ref<ConnectionCapabilities>({})
let refreshTimer: number | undefined
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canCreate = computed(() => permissions.value.has('connections.create'))
const canUpdate = computed(() => permissions.value.has('connections.update'))
const canRevoke = computed(() => permissions.value.has('connections.revoke'))
const canAssign = computed(() => permissions.value.has('connections.update') && permissions.value.has('organizations.read'))
const labels: Record<ConnectionStatus, string> = {
  pending_authorization: '待扫码', verifying: '验证中', active: '已连接', degraded: '异常',
  disabled: '已停用', revoked: '已撤销', error: '失败', archived: '已归档',
}

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
    : caught instanceof Error ? caught.message : '连接读取失败'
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

function openWhatsAppDialog() {
  whatsappName.value = 'WhatsApp'
  whatsappDialog.value = true
}

async function createWhatsApp() {
  error.value = ''
  try {
    let provider = providers.value.find(item => item.enabled) ?? providers.value[0]
    if (!provider) {
      provider = (await api.createProviderConfig(
        { name: 'Evolution', provider: 'evolution' },
        globalThis.crypto.randomUUID(),
      )).data
    }
    const created = await api.createConnection(
      {
        name: whatsappName.value.trim(),
        provider_config_id: provider.id,
      },
      globalThis.crypto.randomUUID(),
    )
    whatsappDialog.value = false
    await load()
    await scan(created.data)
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
  try {
    if (name === 'check') await api.checkConnection(id, globalThis.crypto.randomUUID())
    else if (name === 'revoke') await api.revokeConnection(id, globalThis.crypto.randomUUID())
    else await api.archiveConnection(id, globalThis.crypto.randomUUID())
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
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

async function showCapabilities(row: ConnectionView) {
  try {
    capabilityRow.value = row
    capabilityValues.value = (await api.getConnectionCapabilities(row.id)).data
    capabilityDialog.value = true
  } catch (caught) {
    error.value = describe(caught)
  }
}

function providerName(id: string) {
  return providers.value.find(item => item.id === id)?.name ?? id
}

onMounted(() => { void load() })
function stopRefresh() {
  globalThis.clearInterval(refreshTimer)
}

onBeforeUnmount(stopRefresh)
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>企业连接</h1><p>Evolution 实例扫码接入、健康检查和撤销。</p></div><el-tag effect="plain">F05 · API05</el-tag></div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-card shadow="never">
      <div class="table-actions"><span>{{ rows.length }} 个连接</span><el-button v-if="canCreate" type="primary" @click="openWhatsAppDialog">新增 WhatsApp</el-button></div>
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="name" label="名称" min-width="160" />
        <el-table-column label="渠道" min-width="150"><template #default="{ row }">{{ providerName(row.provider_config_id) }}</template></el-table-column>
        <el-table-column prop="phone_e164" label="号码" min-width="140"><template #default="{ row }">{{ row.phone_e164 ?? '未绑定' }}</template></el-table-column>
        <el-table-column label="状态" min-width="110"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : row.status === 'error' ? 'danger' : 'warning'">{{ labels[row.status as ConnectionStatus] }}</el-tag></template></el-table-column>
        <el-table-column label="操作" min-width="250"><template #default="{ row }">
          <el-button v-if="canCreate && ['pending_authorization','error','disabled','revoked'].includes(row.status)" link type="primary" @click="scan(row)">扫码接入</el-button>
          <el-button v-if="canUpdate && row.status === 'active'" link @click="action(row.id, 'check')">健康检查</el-button>
          <el-button v-if="canAssign" link @click="openAssignment(row)">分配</el-button>
          <el-button link @click="showCapabilities(row)">能力</el-button>
          <el-button v-if="canRevoke && !['revoked','archived'].includes(row.status)" link type="danger" @click="action(row.id, 'revoke')">撤销</el-button>
          <el-button v-if="canRevoke && ['disabled','revoked','error'].includes(row.status)" link @click="action(row.id, 'archive')">归档</el-button>
        </template></el-table-column>
      </el-table>
    </el-card>
    <el-dialog v-model="whatsappDialog" title="新增 WhatsApp" width="min(500px, 94vw)">
      <el-form label-position="top" @submit.prevent="createWhatsApp">
        <el-form-item label="连接名称" required><el-input v-model="whatsappName" maxlength="80" /></el-form-item>
        <el-alert type="info" :closable="false" show-icon title="如果还没有 Evolution 渠道，系统会自动创建一个，随后直接打开扫码。" />
      </el-form>
      <template #footer><el-button @click="whatsappDialog = false">取消</el-button><el-button type="primary" @click="createWhatsApp">创建并扫码</el-button></template>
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
    <el-dialog v-model="capabilityDialog" title="连接能力" width="min(440px, 94vw)">
      <el-descriptions :column="1" border><el-descriptions-item v-for="(value, key) in capabilityValues" :key="key" :label="String(key)">{{ value }}</el-descriptions-item></el-descriptions>
      <template #footer><el-button @click="capabilityDialog = false">关闭</el-button></template>
    </el-dialog>
  </section>
</template>
