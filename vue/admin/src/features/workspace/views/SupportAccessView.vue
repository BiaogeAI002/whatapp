<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ApiError } from '@wa/api-client'
import PlatformAuthPanel from '../../auth/components/PlatformAuthPanel.vue'
import { authStore } from '../../auth/authStore'
import { platformAuthStore } from '../../auth/platformAuthStore'
import { supportAuthStore } from '../../auth/supportAuthStore'
import { supportAccessApiAdapter as store } from '../authorizationSupportAdapters'
const ready = ref(false)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const tenantId = ref('')
const grantId = ref('')
const reason = ref('')
const actions = ref('members.read,organizations.read')
const scope = ref('{}')
const isPlatform = computed(() => platformAuthStore.status === 'authenticated')
const canRequest = computed(() => isPlatform.value && platformAuthStore.session?.permissions.includes('platform.support.request'))
const canApprove = computed(() => authStore.status === 'authenticated' && authStore.session?.permissions.includes('support.approve'))
const canRead = computed(() => authStore.status === 'authenticated' && authStore.session?.permissions.includes('support.requests.read'))
const visibleError = computed(() => error.value || (store.error ? describeError(store.error) : ''))
function describeError(caught: unknown): string {
  if (caught instanceof ApiError) return caught.message + (caught.traceId ? ' · trace_id=' + caught.traceId : '')
  return caught instanceof Error ? caught.message : '服务暂不可用，请重试。'
}
async function loadRequests() {
  if (!canRead.value) return
  loading.value = true
  try { await store.loadRequests() } finally { loading.value = false }
}
onMounted(async () => {
  // 直接打开或刷新本页时重验两个 Cookie，不能把尚未恢复的平台会话误报为租户身份。
  const results = await Promise.allSettled([platformAuthStore.initialize(), authStore.initialize()])
  error.value = results.filter(result => result.status === 'rejected').map(result => describeError(result.reason)).join('；')
  ready.value = true
  await loadRequests()
})
async function request() {
  error.value = ''
  if (!tenantId.value.trim() || !reason.value.trim()) { error.value = '请填写租户 ID 和申请原因。'; return }
  busy.value = true
  try {
    const result = await store.createRequest(tenantId.value.trim(), { reason: reason.value.trim(), requested_actions: actions.value.split(',').map(item => item.trim()).filter(Boolean), requested_resource_scope: JSON.parse(scope.value), expires_at: new Date(Date.now() + 3600000).toISOString() }, 'support-request-' + globalThis.crypto.randomUUID())
    if (!result) throw store.error ?? new Error('申请失败')
    ElMessage.success('支持申请已提交，等待租户审批')
  } catch (caught) { error.value = describeError(caught) }
  finally { busy.value = false }
}
async function approve(row: typeof store.requests[number]) {
  error.value = ''
  busy.value = true
  try {
    const result = await store.approve(row.id, { allowed_actions: row.requested_actions, resource_scope: row.requested_resource_scope, expires_at: row.expires_at }, row.version, 'support-approve-' + globalThis.crypto.randomUUID())
    if (!result) throw store.error ?? new Error('审批失败')
    // 审批只返回 grant；提供可复制 ID，由获批的 P 另行换取 S 会话。
    grantId.value = result.id
    ElMessage.success('支持授权已批准，请由申请人建立 S 会话')
    await loadRequests()
  } catch (caught) { error.value = describeError(caught) }
  finally { busy.value = false }
}
async function createSession() {
  error.value = ''
  if (!tenantId.value.trim() || !grantId.value.trim()) { error.value = '请填写租户 ID 和已批准的授权 ID。'; return }
  busy.value = true
  try {
    const result = await store.createSession(tenantId.value.trim(), grantId.value.trim())
    if (!result) throw store.error ?? new Error('S 会话创建失败')
    supportAuthStore.setSession(result)
    ElMessage.success('S 支持会话已建立，请进入 S 支持会话页面查看')
  } catch (caught) { error.value = describeError(caught) }
  finally { busy.value = false }
}
</script>
<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div><h1>支持访问审批</h1><p>P 申请、M 审批、P 换取 S 只读会话；批准不会自动创建 S 会话。</p></div>
      <div class="table-actions"><el-tag type="warning">F03 · API03 · 验收中</el-tag><PlatformAuthPanel v-if="ready" /></div>
    </div>
    <el-alert v-if="!ready" title="正在检查平台和租户会话……" type="info" :closable="false" />
    <el-alert v-if="visibleError" :title="visibleError" type="error" :closable="false" role="alert" />
    <el-alert v-if="ready && !isPlatform" title="尚未建立平台 P 会话，请点击本页右上角的平台登录。已有租户 M 会话会保留。" type="info" :closable="false" />
    <el-alert v-if="ready && !canApprove" title="审批需要具有 support.approve 权限的租户 M 会话。请先在租户登录页登录审批人，再返回本页。" type="info" :closable="false" />
    <el-card v-if="isPlatform || store.latestGrantId" shadow="never" class="section-space">
      <el-form label-position="top" @submit.prevent="request">
        <el-form-item label="租户 ID（UUID，不是登录租户代码）" for="support-tenant-id"><el-input id="support-tenant-id" v-model="tenantId" placeholder="填写目标租户 UUID" /></el-form-item>
        <template v-if="canRequest">
          <el-form-item label="申请原因" for="support-reason"><el-input id="support-reason" v-model="reason" /></el-form-item>
          <el-form-item label="请求动作" for="support-actions"><el-input id="support-actions" v-model="actions" /></el-form-item>
          <el-form-item label="资源范围 JSON" for="support-scope"><el-input id="support-scope" v-model="scope" type="textarea" /><small>使用 member_ids / organization_ids 圈定资源；空对象不会授予任何行。</small></el-form-item>
          <el-button native-type="submit" type="primary" :loading="busy">提交支持申请</el-button>
        </template>
      </el-form>
      <el-alert v-if="isPlatform && !canRequest" title="当前平台账号没有 platform.support.request 权限。" type="warning" :closable="false" />
      <el-form label-position="top" class="section-space" @submit.prevent="createSession">
        <el-form-item label="已批准的授权 ID（grant ID）" for="support-grant-id"><el-input id="support-grant-id" v-model="grantId" placeholder="由审批人提供，本次审批后自动填入" /></el-form-item>
        <el-button v-if="canRequest" native-type="submit" type="primary" :loading="busy">建立 S 支持会话</el-button>
      </el-form>
    </el-card>
    <el-card shadow="never" class="section-space">
      <div class="table-actions"><strong>租户审批列表</strong><el-button :disabled="!canRead" :loading="loading" @click="loadRequests">刷新审批列表</el-button></div>
      <el-alert v-if="ready && !canRead" title="列表读取需要租户 M 会话的 support.requests.read 权限；平台登录不会替代租户登录。" type="info" :closable="false" />
      <el-table v-loading="loading" :data="store.requests" empty-text="暂无支持申请">
        <el-table-column prop="id" label="申请 ID" /><el-table-column prop="reason" label="原因" /><el-table-column prop="decision" label="决定" /><el-table-column prop="version" label="版本" />
        <el-table-column label="操作"><template #default="{ row }"><el-button v-if="canApprove && row.decision === 'pending'" link type="primary" :disabled="busy" @click="approve(row)">批准</el-button></template></el-table-column>
      </el-table>
    </el-card>
  </section>
</template>
