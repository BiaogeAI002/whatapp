<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ApiError } from '@wa/api-client'
import { authStore } from '../../auth/authStore'
import { organizationApiAdapter } from '../organizationApiAdapter'
import { organizationDemo as store, type Member } from '../organizationDemo'
const tab = ref('members')
const query = ref('')
const organization = ref('')
const status = ref('')
const open = ref(false)
const error = ref('')
const ready = ref(false)
const loading = ref(false)
const onlineLoading = ref(false)
const readError = ref('')
const demoMode = ref(false)
const editingId = ref('')
const draft = reactive({ name: '', email: '', loginName: '', organizationId: 'sales', roleIds: [] as string[] })
const apiMode = computed(() => authStore.status === 'authenticated')
const canInvite = computed(() => demoMode.value || (apiMode.value && authStore.session?.permissions.includes('members.invite')))
const canUpdate = computed(() => demoMode.value || (apiMode.value && authStore.session?.permissions.includes('members.update')))
const showData = computed(() => demoMode.value || (ready.value && !loading.value && apiMode.value && !readError.value))
const sessionKey = computed(() => authStore.session ? `${authStore.session.tenant_code ?? ''}:${authStore.session.member?.id ?? ''}` : '')
const onlineCardVisible = computed(() => apiMode.value && !demoMode.value && !readError.value && !loading.value && (organizationApiAdapter.onlineMembers.length > 0 || onlineLoading.value))
const onlineErrorText = computed(() => organizationApiAdapter.onlineMembersError ? describeReadError(organizationApiAdapter.onlineMembersError) : '')
const modeLabel = computed(() => loading.value ? '检查中' : demoMode.value ? '本地演示' : readError.value ? (readError.value.includes('HTTP 403') ? '权限不足' : 'API 读取失败') : apiMode.value ? 'API02 已接入' : '需要租户登录')
const apiRows = computed<Member[]>(() => organizationApiAdapter.members.map(item => ({ id: item.id, name: item.display_name, email: '', organizationId: item.organization_id ?? '', roleIds: item.role_ids, status: item.status === 'active' ? '正常' : '已停用', version: item.version })))
const memberRows = computed(() => demoMode.value ? store.members : apiMode.value && !readError.value ? apiRows.value : [])
const rows = computed(() => memberRows.value.filter(item => (!query.value || `${item.name}${item.email}`.toLowerCase().includes(query.value.toLowerCase())) && (!organization.value || item.organizationId === organization.value) && (!status.value || item.status === status.value)))
const invitations = computed(() => demoMode.value ? store.invitations : [])
const organizations = computed(() => demoMode.value ? store.organizations : organizationApiAdapter.organizations)
function formatOnlineTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short',
  }).format(date)
}
function describeReadError(caught: unknown): string {
  if (caught instanceof ApiError) return 'HTTP ' + caught.status + ' · ' + caught.code + ' · ' + caught.message + (caught.traceId ? ' · trace_id=' + caught.traceId : '')
  return caught instanceof Error ? caught.message : '成员 API 读取失败，请重试。'
}
// The identity watchers refresh the online card themselves. During the initial
// load a refresh is queued instead of skipped, so an identity switch that lands
// while the first request is still in flight still fetches for the new identity.
// Each fetch carries a token: only the newest one may clear the loading flag, and
// the adapter drops responses started before the last reset.
let bootstrapping = false
let refreshQueued = false
let onlineRequestId = 0
let onlineLoadedForKey = ''
async function fetchOnlineMembers() {
  const id = ++onlineRequestId
  const key = sessionKey.value
  onlineLoading.value = true
  try {
    const result = await organizationApiAdapter.loadOnlineMembers()
    if (id === onlineRequestId && result !== undefined) onlineLoadedForKey = key
  } finally {
    if (id === onlineRequestId) onlineLoading.value = false
  }
}
async function refreshOnlineMembers() {
  if (!apiMode.value || demoMode.value) return
  if (!authStore.session?.permissions.includes('members.read')) return
  if (onlineLoadedForKey === sessionKey.value) return
  if (bootstrapping) { refreshQueued = true; return }
  await fetchOnlineMembers()
}
async function loadMembers() {
  loading.value = true
  readError.value = ''
  demoMode.value = false
  bootstrapping = true
  try {
    // 每次直接打开页面都恢复 M Cookie；退出 S 不会退出 M，也不能把未知 M 状态当演示身份。
    await authStore.initialize()
    if (!apiMode.value) return
    const result = await organizationApiAdapter.loadMembers()
    if (!result) {
      readError.value = describeReadError(organizationApiAdapter.error)
      return
    }
    if (authStore.session?.permissions.includes('members.read')) await fetchOnlineMembers()
    // 组织过滤器另有读取权限，不允许它的成功响应覆盖成员接口的 403/500。
    if (authStore.session?.permissions.includes('organizations.read')) await organizationApiAdapter.loadOrganizations()
  } catch (caught) { readError.value = describeReadError(caught) }
  finally {
    ready.value = true
    loading.value = false
    bootstrapping = false
    if (refreshQueued) {
      refreshQueued = false
      void refreshOnlineMembers()
    }
  }
}
// Switching identity or demo mode clears the cache first (cross-tenant data must
// not stay on screen) and then reloads the card for the new identity.
watch(sessionKey, async (next, previous) => {
  if (next === previous) return
  organizationApiAdapter.reset()
  onlineLoadedForKey = ''
  await refreshOnlineMembers()
})
watch(demoMode, async (next, previous) => {
  if (next === previous) return
  organizationApiAdapter.reset()
  onlineLoadedForKey = ''
  await refreshOnlineMembers()
})
onMounted(() => { void loadMembers() })
function org(id: string) { return organizations.value.find(item => item.id === id)?.name ?? '未知组织' }
function roles(ids: string[]) { return ids.map(id => store.roles.find(role => role.id === id)?.name ?? '未知角色').join('、') }
function edit(member?: Member) {
  if (member ? !canUpdate.value : !canInvite.value) return
  editingId.value = member?.id ?? ''
  Object.assign(draft, member ? { ...member, loginName: member.name, roleIds: [...member.roleIds] } : { name: '', email: '', loginName: '', organizationId: 'sales', roleIds: [] })
  error.value = ''; open.value = true
}
async function save() {
  if (editingId.value ? !canUpdate.value : !canInvite.value) return
  try {
    if (apiMode.value) {
      if (editingId.value) {
        const member = memberRows.value.find(item => item.id === editingId.value)
        if (!member) throw new Error('成员不存在')
        const result = await organizationApiAdapter.updateMember(editingId.value, { display_name: draft.name, organization_id: draft.organizationId || null, role_ids: [...draft.roleIds] }, member.version ?? 0, `member-update-${globalThis.crypto.randomUUID()}`)
        if (!result) throw organizationApiAdapter.error ?? new Error('成员 API 保存失败')
      } else {
        if (!draft.loginName.trim()) throw new Error('API02 邀请需要登录名')
        const result = await organizationApiAdapter.invite({ email: draft.email, login_name: draft.loginName, organization_id: draft.organizationId || null, role_ids: [...draft.roleIds] }, `member-invite-${globalThis.crypto.randomUUID()}`)
        if (!result) throw organizationApiAdapter.error ?? new Error('邀请 API 保存失败')
        ElMessage.success('邀请已提交，令牌仅由后端返回一次')
        tab.value = 'invitations'
      }
    } else if (editingId.value) {
      const member = store.members.find(item => item.id === editingId.value)!
      store.saveMember({ ...member, ...draft, roleIds: [...draft.roleIds] })
    } else {
      store.invite({ ...draft, roleIds: [...draft.roleIds] })
      tab.value = 'invitations'
    }
    open.value = false; ElMessage.success(editingId.value ? (apiMode.value ? '成员已更新到 API02' : '成员已更新到本地演示') : '邀请草稿已保存，尚未发送邮件')
  } catch (caught) { error.value = (caught as Error).message }
}
async function toggle(member: Member) {
  if (!canUpdate.value) return
  try {
    await ElMessageBox.confirm(`在${apiMode.value ? 'API02' : '本地演示中'}${member.status === '正常' ? '停用' : '启用'}「${member.name}」？`, '成员状态')
    if (apiMode.value) {
      const result = await organizationApiAdapter.updateMember(member.id, { status: member.status === '正常' ? 'disabled' : 'active' }, member.version ?? 0, `member-status-${globalThis.crypto.randomUUID()}`)
      if (!result) throw organizationApiAdapter.error ?? new Error('成员状态 API 操作失败')
    } else {
      store.saveMember({ ...member, status: member.status === '正常' ? '已停用' : '正常' })
    }
  }
  catch (caught) { if (caught instanceof Error) ElMessage.warning(caught.message) }
}
</script>
<template>
  <section><div class="page-heading"><div><h1>成员与邀请</h1><p>{{ demoMode ? '当前为手动选择的本地演示，修改不会影响真实账号。' : '真实成员数据由 API02 按当前租户权限读取；邀请由后端签发一次性令牌。' }}</p></div><div class="table-actions"><el-tag :type="apiMode && !readError ? 'success' : 'info'">F02 · {{ modeLabel }}</el-tag><el-button v-if="canInvite" type="primary" @click="edit()">邀请成员</el-button></div></div>
    <el-alert v-if="loading" title="正在恢复租户会话并读取成员……" type="info" :closable="false" />
    <el-alert v-if="readError" :title="readError" type="error" :closable="false" role="alert" />
    <el-alert v-if="ready && !apiMode && !readError && !demoMode" title="请先登录租户 M 账号；本页不会把未认证或权限不足自动切换为演示数据。" type="info" :closable="false" />
    <div class="table-actions section-space"><el-button :loading="loading || onlineLoading" @click="loadMembers">重新检查成员权限</el-button><template v-if="ready && !apiMode && !readError"><a href="/login">租户登录</a><el-button v-if="!demoMode" @click="demoMode = true">查看本地演示</el-button></template></div>
    <el-alert v-if="demoMode" title="当前为手动选择的本地演示，所有数据及修改均为虚构，不改变后端成员或权限。" type="warning" :closable="false" />
    <el-alert v-if="onlineErrorText && apiMode && !demoMode" :title="onlineErrorText" type="warning" :closable="false" class="section-space" role="alert" />
    <el-card v-if="onlineCardVisible" v-loading="onlineLoading" shadow="never" class="section-space"><template #header><div class="table-actions"><strong>在线成员</strong><el-tag type="success" effect="plain">{{ organizationApiAdapter.onlineMembers.length }} 人</el-tag></div></template><el-table :data="organizationApiAdapter.onlineMembers" size="small"><el-table-column prop="display_name" label="姓名" min-width="160" /><el-table-column label="最近活动" min-width="210"><template #default="{ row }"><span :title="row.last_seen_at">{{ formatOnlineTime(row.last_seen_at) }}</span></template></el-table-column><el-table-column prop="session_count" label="活动会话" width="100" /></el-table><el-alert title="仅显示最近五分钟内有活动会话的成员，不含联系方式、会话令牌或 IP。" type="info" :closable="false" /></el-card>
    <el-card v-if="showData" shadow="never"><el-tabs v-model="tab"><el-tab-pane label="成员列表" name="members" /><el-tab-pane :label="`邀请记录（${invitations.length}）`" name="invitations" /></el-tabs>
      <template v-if="tab === 'members'"><div class="resource-toolbar"><el-input v-model="query" aria-label="搜索成员" placeholder="姓名 / 邮箱" clearable /><el-select v-model="organization" placeholder="全部组织" clearable aria-label="成员组织筛选"><el-option v-for="item in organizations" :key="item.id" :value="item.id" :label="item.name" /></el-select><el-select v-model="status" placeholder="全部状态" clearable aria-label="成员状态筛选"><el-option value="正常" /><el-option value="已停用" /></el-select><el-button @click="query = ''; organization = ''; status = ''">重置</el-button></div>
      <el-table :data="rows" class="section-space"><el-table-column prop="name" label="姓名" min-width="140" /><el-table-column prop="email" label="邮箱" min-width="230" /><el-table-column label="组织" min-width="130"><template #default="{ row }">{{ org(row.organizationId) }}</template></el-table-column><el-table-column label="角色" min-width="150"><template #default="{ row }">{{ roles(row.roleIds) }}</template></el-table-column><el-table-column prop="status" label="状态" /><el-table-column label="操作" width="140"><template #default="{ row }"><el-button v-if="canUpdate" link type="primary" @click="edit(row)">编辑</el-button><el-button v-if="canUpdate" link @click="toggle(row)">{{ row.status === '正常' ? '停用' : '启用' }}</el-button></template></el-table-column></el-table></template>
      <template v-else><el-alert :title="apiMode ? 'API02 邀请详情不会回显令牌；当前页面只展示本地草稿记录。' : '待发送是本地草稿状态，邀请令牌和到期时间须由后端签发。'" type="info" :closable="false" /><el-table :data="invitations" class="section-space"><el-table-column prop="name" label="姓名" /><el-table-column prop="email" label="邮箱" min-width="230" /><el-table-column label="组织"><template #default="{ row }">{{ org(row.organizationId) }}</template></el-table-column><el-table-column label="角色"><template #default="{ row }">{{ roles(row.roleIds) }}</template></el-table-column><el-table-column prop="status" label="状态" /><el-table-column label="操作"><template #default="{ row }"><el-button link :disabled="row.status !== '待发送'" @click="row.status = '已取消（本地）'">取消草稿</el-button></template></el-table-column></el-table></template>
    </el-card>
    <el-dialog v-if="canInvite || canUpdate" v-model="open" :title="editingId ? '编辑成员' : '邀请成员'" width="min(540px,94vw)"><el-alert v-if="error" type="error" :title="error" :closable="false" class="page-notice" /><el-form label-position="top" @submit.prevent="save"><el-form-item label="显示名称" required><el-input v-model="draft.name" aria-label="成员名称" maxlength="80" /></el-form-item><el-form-item label="邮箱" required><el-input v-model="draft.email" aria-label="成员邮箱" type="email" :disabled="!!editingId" /></el-form-item><el-form-item v-if="!editingId" label="登录名" required><el-input v-model="draft.loginName" aria-label="邀请登录名" autocomplete="username" /></el-form-item><el-form-item label="所属组织" required><el-select v-model="draft.organizationId" aria-label="邀请所属组织"><el-option v-for="item in organizations.filter(item => item.enabled)" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item><el-form-item label="角色" required><el-select v-model="draft.roleIds" multiple aria-label="邀请角色"><el-option v-for="item in store.roles.filter(item => item.enabled)" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item></el-form><p class="muted">管理员不代设密码；新账号和已有账号均由本人接受邀请。</p><template #footer><el-button @click="open = false">取消</el-button><el-button type="primary" @click="save">{{ apiMode ? '提交到 API02' : (editingId ? '保存本地成员' : '保存邀请草稿') }}</el-button></template></el-dialog>
  </section>
</template>
