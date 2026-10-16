<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { platformAuthStore } from '../../auth/platformAuthStore'
import { tenantDomainApiAdapter } from '../tenantDomainApiAdapter'
import type { TenantView } from '@wa/api-client'

const platformSessionReady = computed(() => platformAuthStore.status === 'authenticated')
const editing = ref(false)
const error = ref('')
const draft = reactive({ id: '', code: '', name: '', timezone: 'UTC', admin_email: '', plan_id: '00000000-0000-0000-0000-000000000001', expires_at: '', version: 0 })
const rows = computed(() => tenantDomainApiAdapter.tenants)
onMounted(async () => { if (platformAuthStore.status === 'unknown') await platformAuthStore.initialize(); if (platformSessionReady.value) void tenantDomainApiAdapter.loadTenants() })
function reload() { void tenantDomainApiAdapter.loadTenants() }

function edit(row?: TenantView) {
  Object.assign(draft, row ? { ...row, admin_email: '', plan_id: '' } : { id: '', code: '', name: '', timezone: 'UTC', admin_email: '', plan_id: '00000000-0000-0000-0000-000000000001', expires_at: '', version: 0 })
  error.value = ''
  editing.value = true
}
async function save() {
  try {
    const result = draft.id
      ? await tenantDomainApiAdapter.updateTenant(draft.id, { name: draft.name, timezone: draft.timezone, expires_at: draft.expires_at || null }, draft.version, `tenant-update-${globalThis.crypto.randomUUID()}`)
      : await tenantDomainApiAdapter.createTenant({ code: draft.code, name: draft.name, timezone: draft.timezone, admin_email: draft.admin_email, plan_id: draft.plan_id, expires_at: draft.expires_at || null }, `tenant-create-${globalThis.crypto.randomUUID()}`)
    if (!result) throw tenantDomainApiAdapter.error ?? new Error('租户 API 操作失败')
    editing.value = false
    ElMessage.success(draft.id ? '租户已更新' : '租户已创建')
  } catch (caught) { error.value = caught instanceof Error ? caught.message : '租户 API 操作失败' }
}
</script>

<template>
  <section class="workspace-page"><div class="page-heading"><div><h1>租户管理</h1><p>平台租户数据来自 API02；套餐和初始管理员字段按契约发送，但其持久化语义仍由后端负责。</p></div><div class="table-actions"><el-tag :type="platformSessionReady ? 'success' : 'warning'">F02 · {{ platformSessionReady ? 'API02 已接入' : '需要平台 P 会话' }}</el-tag><el-button v-if="platformSessionReady" type="primary" @click="edit()">新增租户</el-button><PlatformAuthPanel @authenticated="reload" /></div></div>
    <el-alert v-if="!platformSessionReady" title="租户 API02 路由要求平台 P 会话；请先建立平台登录和 MFA 会话。" type="info" :closable="false" />
    <el-alert v-if="tenantDomainApiAdapter.state === 'forbidden'" title="当前平台会话没有租户读取权限。" type="error" :closable="false" class="page-notice" />
    <el-card shadow="never" class="query-card"><el-table :data="rows" stripe><el-table-column prop="code" label="代码" width="150" /><el-table-column prop="name" label="名称" min-width="180" /><el-table-column prop="timezone" label="时区" width="130" /><el-table-column prop="status" label="状态" width="120" /><el-table-column prop="expires_at" label="到期时间" min-width="180" /><el-table-column prop="version" label="版本" width="80" /><el-table-column label="操作" width="100"><template #default="{ row }"><el-button link type="primary" @click="edit(row)">编辑</el-button></template></el-table-column></el-table><el-empty v-if="platformSessionReady && !rows.length" description="当前没有租户数据" /></el-card>
    <el-dialog v-model="editing" :title="draft.id ? '编辑租户' : '新增租户'" width="min(560px, 94vw)"><el-alert v-if="error" :title="error" type="error" :closable="false" class="page-notice" /><el-form label-position="top" @submit.prevent="save"><el-form-item v-if="!draft.id" label="租户代码" required><el-input v-model="draft.code" maxlength="32" /></el-form-item><el-form-item label="名称" required><el-input v-model="draft.name" maxlength="80" /></el-form-item><el-form-item label="时区" required><el-input v-model="draft.timezone" /></el-form-item><el-form-item v-if="!draft.id" label="管理员邮箱" required><el-input v-model="draft.admin_email" type="email" /></el-form-item><el-form-item v-if="!draft.id" label="套餐版本 ID" required><el-input v-model="draft.plan_id" /></el-form-item><el-form-item label="到期时间"><el-input v-model="draft.expires_at" placeholder="RFC3339，可留空" /></el-form-item></el-form><template #footer><el-button @click="editing = false">取消</el-button><el-button type="primary" @click="save">{{ draft.id ? '保存并校验版本' : '创建租户' }}</el-button></template></el-dialog>
  </section>
</template>
