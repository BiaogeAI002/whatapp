<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { supportAccessApiAdapter as store } from '../authorizationSupportAdapters'
import { platformAuthStore } from '../../auth/platformAuthStore'
import { supportAuthStore } from '../../auth/supportAuthStore'
const isPlatform = computed(() => platformAuthStore.status === 'authenticated')
const tenantId = ref('')
const reason = ref('')
const actions = ref('members.read')
const scope = ref('{}')
onMounted(() => { void store.loadRequests() })
async function request() { try { const result = await store.createRequest(tenantId.value, { reason: reason.value, requested_actions: actions.value.split(',').map(item => item.trim()), requested_resource_scope: JSON.parse(scope.value), expires_at: new Date(Date.now() + 3600000).toISOString() }, `support-request-${globalThis.crypto.randomUUID()}`); if (!result) throw new Error(store.error?.message ?? '申请失败'); ElMessage.success('支持申请已提交') } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '申请失败') } }
async function approve(row: typeof store.requests[number]) { const result = await store.approve(row.id, { allowed_actions: row.requested_actions, resource_scope: row.requested_resource_scope, expires_at: row.expires_at }, row.version, `support-approve-${globalThis.crypto.randomUUID()}`); if (!result) ElMessage.warning(store.error?.message ?? '审批失败'); else ElMessage.success('支持授权已批准') }
async function createSession() { if (!tenantId.value || !store.latestGrantId) return; const result = await store.createSession(tenantId.value, store.latestGrantId); if (!result) ElMessage.warning(store.error?.message ?? 'S 会话创建失败'); else { supportAuthStore.setSession(result); ElMessage.success('S 支持会话已建立') } }
</script>
<template><section class="workspace-page"><div class="page-heading"><div><h1>支持访问审批</h1><p>M/P 审批与 S 支持会话分离；批准不会自动创建 S 会话。</p></div><el-tag type="warning">F03 · API03</el-tag></div><el-card v-if="isPlatform" shadow="never"><el-form label-position="top"><el-form-item label="租户 ID"><el-input v-model="tenantId" /></el-form-item><el-form-item label="申请原因"><el-input v-model="reason" /></el-form-item><el-form-item label="请求动作"><el-input v-model="actions" /></el-form-item><el-form-item label="资源范围 JSON"><el-input v-model="scope" type="textarea" /></el-form-item><el-button type="primary" @click="request">提交支持申请</el-button></el-form></el-card><el-alert v-else title="当前为租户 M 会话；支持申请需要平台 P 会话，审批需要具备 support.approve 权限的 M 会话。" type="info" :closable="false" /><el-card shadow="never" class="section-space"><el-table :data="store.requests"><el-table-column prop="id" label="申请 ID" /><el-table-column prop="reason" label="原因" /><el-table-column prop="decision" label="决定" /><el-table-column prop="version" label="版本" /><el-table-column label="操作"><template #default="{ row }"><el-button v-if="row.decision === 'pending'" link type="primary" @click="approve(row)">批准</el-button></template></el-table-column></el-table><el-button v-if="store.latestGrantId" type="primary" class="section-space" @click="createSession">建立 S 支持会话</el-button></el-card></section></template>
