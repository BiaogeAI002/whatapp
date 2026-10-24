<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { DocumentCopy, Plus, Refresh, RefreshRight, Delete } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type ApiKeyView,
  type ConnectionView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const keys = ref<ApiKeyView[]>([])
const connections = ref<ConnectionView[]>([])
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const createDialog = ref(false)
const secretDialog = ref(false)
const oneTimeSecret = ref('')
const name = ref('')
const selectedConnectionIds = ref<string[]>([])
const selectedScopes = ref<string[]>(['connections.read'])
const expiresDate = ref('')
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canCreate = computed(
  () =>
    permissions.value.has('api_keys.create') &&
    permissions.value.has('connections.read'),
)
const canRotate = computed(() => permissions.value.has('api_keys.rotate'))
const canRevoke = computed(() => permissions.value.has('api_keys.revoke'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : 'API 密钥操作失败'
}

function newIdempotencyKey() {
  if (
    typeof globalThis.crypto !== 'undefined' &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {
    const value = Math.floor(Math.random() * 16)
    return (char === 'x' ? value : (value & 0x3) | 0x8).toString(16)
  })
}

function statusLabel(value: string) {
  return value === 'active' ? '有效' : value === 'revoked' ? '已撤销' : '已过期'
}

function statusType(value: string) {
  return value === 'active' ? 'success' : value === 'revoked' ? 'danger' : 'info'
}

function formatDate(value: string | null | undefined) {
  if (!value) return '长期有效'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
      }).format(date)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('api_keys.read')) {
      throw new ApiError('FORBIDDEN', '缺少 API 密钥读取权限', 403)
    }
    const connectionRequest = permissions.value.has('connections.read')
      ? api.listConnections({ limit: 100 })
      : Promise.resolve({
          data: [] as ConnectionView[],
          page: { limit: 100, next_cursor: null },
          trace_id: '',
        })
    const [keyResult, connectionResult] = await Promise.all([
      api.listApiKeys({ limit: 100 }),
      connectionRequest,
    ])
    keys.value = keyResult.data
    connections.value = connectionResult.data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

function openCreate() {
  name.value = ''
  selectedConnectionIds.value = []
  selectedScopes.value = ['connections.read']
  expiresDate.value = ''
  createDialog.value = true
}

async function createKey() {
  if (
    !name.value.trim()
    || !selectedConnectionIds.value.length
    || !selectedScopes.value.length
  ) {
    error.value = '请填写名称并至少选择一个连接和一项权限'
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const expiresAt = expiresDate.value
      ? new Date(`${expiresDate.value}T23:59:59Z`).toISOString()
      : undefined
    const result = await api.createApiKey(
      {
        name: name.value.trim(),
        scopes: [...selectedScopes.value],
        resource_scope: { connection_ids: selectedConnectionIds.value },
        ...(expiresAt ? { expires_at: expiresAt } : {}),
      },
      newIdempotencyKey(),
    )
    createDialog.value = false
    if (result.data.secret) {
      oneTimeSecret.value = result.data.secret
      secretDialog.value = true
    }
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

async function rotateKey(row: ApiKeyView) {
  error.value = ''
  try {
    const result = await api.rotateApiKey(
      row.id,
      row.version,
      newIdempotencyKey(),
    )
    if (result.data.secret) {
      oneTimeSecret.value = result.data.secret
      secretDialog.value = true
    }
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function revokeKey(row: ApiKeyView) {
  try {
    await ElMessageBox.confirm(
      `撤销后 prefix ${row.prefix} 将立即失效，且不能恢复。`,
      '撤销 API 密钥',
      { type: 'warning' },
    )
  } catch {
    return
  }
  error.value = ''
  try {
    await api.revokeApiKey(row.id)
    ElMessage.success('API 密钥已撤销')
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function copySecret() {
  await globalThis.navigator.clipboard.writeText(oneTimeSecret.value)
  ElMessage.success('已复制')
}

function closeSecret() {
  secretDialog.value = false
  oneTimeSecret.value = ''
}

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>API 密钥</h1>
        <p>为服务端集成创建最小权限、限定连接范围且可轮换的租户 API 密钥。</p>
      </div>
      <el-tag type="success" effect="plain">F08 · API Keys</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <el-card shadow="never" class="query-card">
      <div class="resource-toolbar">
        <span>密钥 secret 仅在创建或轮换后展示一次。</span>
        <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        <el-button v-if="canCreate" type="primary" :icon="Plus" @click="openCreate">
          创建密钥
        </el-button>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading && !keys.length" :rows="5" animated />
      <el-empty v-else-if="!keys.length" description="还没有 API 密钥" />
      <el-table v-else :data="keys" stripe style="width:100%">
        <el-table-column prop="name" label="名称" min-width="170" />
        <el-table-column prop="prefix" label="Prefix" min-width="120" />
        <el-table-column label="Scope" min-width="180">
          <template #default="{ row }">{{ row.scopes.join(', ') }}</template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" effect="plain">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="到期时间" min-width="130">
          <template #default="{ row }">{{ formatDate(row.expires_at) }}</template>
        </el-table-column>
        <el-table-column label="版本" prop="version" width="80" />
        <el-table-column label="操作" width="190" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="canRotate && row.status === 'active'"
              link
              type="primary"
              :icon="RefreshRight"
              @click="rotateKey(row)"
            >
              轮换
            </el-button>
            <el-button
              v-if="canRevoke && row.status === 'active'"
              link
              type="danger"
              :icon="Delete"
              @click="revokeKey(row)"
            >
              撤销
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="createDialog" title="创建 API 密钥" width="min(560px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="名称" required>
          <el-input v-model="name" maxlength="80" />
        </el-form-item>
        <el-form-item label="连接范围" required>
          <el-select
            v-model="selectedConnectionIds"
            multiple
            filterable
            placeholder="选择允许读取的连接"
            style="width: 100%"
          >
            <el-option
              v-for="connection in connections"
              :key="connection.id"
              :label="connection.name"
              :value="connection.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="权限">
          <el-checkbox-group v-model="selectedScopes">
            <el-checkbox value="connections.read">读取连接</el-checkbox>
            <el-checkbox value="messages.read">读取会话与消息</el-checkbox>
          </el-checkbox-group>
        </el-form-item>
        <el-form-item label="到期日期">
          <el-date-picker
            v-model="expiresDate"
            type="date"
            value-format="YYYY-MM-DD"
            placeholder="长期有效"
            style="width: 100%"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialog = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="createKey">
          生成密钥
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="secretDialog"
      title="请立即保存 API 密钥"
      width="min(620px, 94vw)"
      :close-on-click-modal="false"
      @closed="closeSecret"
    >
      <el-alert
        type="warning"
        title="关闭后将无法再次查看该 secret；丢失时只能轮换或重新创建。"
        :closable="false"
        show-icon
      />
      <div class="api-key-secret-box">
        <code>{{ oneTimeSecret }}</code>
        <el-button :icon="DocumentCopy" @click="copySecret">复制</el-button>
      </div>
      <template #footer>
        <el-button type="primary" @click="closeSecret">我已保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.api-key-secret-box {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 16px;
  padding: 14px;
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-fill-color-light);
}

.api-key-secret-box code {
  min-width: 0;
  flex: 1;
  overflow-wrap: anywhere;
  word-break: break-all;
}
</style>
