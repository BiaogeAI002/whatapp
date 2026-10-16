<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { platformAuthStore } from '../../auth/platformAuthStore'
import { tenantDomainApiAdapter } from '../tenantDomainApiAdapter'

const platformSessionReady = computed(() => platformAuthStore.status === 'authenticated')
const selectedTenantId = ref('')
const host = ref('')
const creating = ref(false)
const tenants = computed(() => tenantDomainApiAdapter.tenants)
const domains = computed(() => tenantDomainApiAdapter.domains)
onMounted(async () => {
  if (platformAuthStore.status === 'unknown') await platformAuthStore.initialize()
  if (!platformSessionReady.value) return
  await tenantDomainApiAdapter.loadTenants()
  selectedTenantId.value = tenants.value[0]?.id ?? ''
  if (selectedTenantId.value) await tenantDomainApiAdapter.loadDomains(selectedTenantId.value)
})
async function selectTenant(id: string) {
  selectedTenantId.value = id
  if (id) await tenantDomainApiAdapter.loadDomains(id)
}
async function create() {
  if (!selectedTenantId.value || !host.value.trim()) return
  const result = await tenantDomainApiAdapter.createDomain(selectedTenantId.value, { host: host.value }, `domain-create-${globalThis.crypto.randomUUID()}`)
  if (!result) { ElMessage.warning(tenantDomainApiAdapter.error?.message ?? '域名创建失败'); return }
  host.value = ''
  creating.value = false
  ElMessage.success('域名验证意图已创建，DNS TXT 目标仅本次返回')
  await tenantDomainApiAdapter.loadDomains(selectedTenantId.value)
}
async function verify(id: string) {
  const result = await tenantDomainApiAdapter.verifyDomain(selectedTenantId.value, id, `domain-verify-${globalThis.crypto.randomUUID()}`)
  if (!result) ElMessage.warning(tenantDomainApiAdapter.error?.message ?? '域名验证受理失败')
  else ElMessage.info(`验证任务已受理：${result.data.id}`)
}
function reload() { if (selectedTenantId.value) void tenantDomainApiAdapter.loadDomains(selectedTenantId.value) }
</script>

<template>
  <section class="workspace-page"><div class="page-heading"><div><h1>域名验证</h1><p>域名创建只生成验证意图；验证任务返回 202 后仍需读取 Job，不会立即伪造 verified。</p></div><div class="table-actions"><el-tag :type="platformSessionReady ? 'success' : 'warning'">F02 · {{ platformSessionReady ? 'API02 已接入' : '需要平台 P 会话' }}</el-tag><el-button v-if="platformSessionReady" type="primary" :disabled="!selectedTenantId" @click="creating = true">新增域名</el-button><PlatformAuthPanel @authenticated="reload" /></div></div>
    <el-alert v-if="!platformSessionReady" title="域名 API02 路由要求平台 P 会话；请先建立平台登录和 MFA 会话。" type="info" :closable="false" /><el-card v-else shadow="never" class="query-card"><div class="resource-toolbar"><el-select v-model="selectedTenantId" aria-label="选择租户" placeholder="选择租户" @change="selectTenant"><el-option v-for="tenant in tenants" :key="tenant.id" :label="`${tenant.code} · ${tenant.name}`" :value="tenant.id" /></el-select></div><el-table :data="domains" stripe class="section-space"><el-table-column prop="host" label="域名" min-width="220" /><el-table-column label="验证状态" width="120"><template #default="{ row }"><el-tag :type="row.verified_at ? 'success' : 'warning'">{{ row.verified_at ? '已验证' : '待验证' }}</el-tag></template></el-table-column><el-table-column prop="verified_at" label="验证时间" min-width="180" /><el-table-column prop="version" label="版本" width="80" /><el-table-column label="操作" width="110"><template #default="{ row }"><el-button link type="primary" :disabled="!!row.verified_at" @click="verify(row.id)">发起验证</el-button></template></el-table-column></el-table><el-empty v-if="!domains.length" description="当前租户没有域名" /></el-card>
    <el-dialog v-model="creating" title="新增域名验证意图" width="min(480px, 94vw)"><el-form label-position="top" @submit.prevent="create"><el-form-item label="域名" required><el-input v-model="host" placeholder="example.test" /></el-form-item></el-form><template #footer><el-button @click="creating = false">取消</el-button><el-button type="primary" @click="create">创建验证意图</el-button></template></el-dialog>
  </section>
</template>
