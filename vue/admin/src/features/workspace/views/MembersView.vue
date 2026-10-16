<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authStore } from '../../auth/authStore'
import { organizationApiAdapter } from '../organizationApiAdapter'
import { organizationDemo as store, type Member } from '../organizationDemo'
const tab = ref('members')
const query = ref('')
const organization = ref('')
const status = ref('')
const open = ref(false)
const error = ref('')
const editingId = ref('')
const draft = reactive({ name: '', email: '', loginName: '', organizationId: 'sales', roleIds: [] as string[] })
const apiMode = computed(() => authStore.status === 'authenticated')
const apiRows = computed<Member[]>(() => organizationApiAdapter.members.map(item => ({ id: item.id, name: item.display_name, email: '', organizationId: item.organization_id ?? '', roleIds: item.role_ids, status: item.status === 'active' ? '正常' : '已停用', version: item.version })))
const memberRows = computed(() => apiMode.value ? apiRows.value : store.members)
const rows = computed(() => memberRows.value.filter(item => (!query.value || `${item.name}${item.email}`.toLowerCase().includes(query.value.toLowerCase())) && (!organization.value || item.organizationId === organization.value) && (!status.value || item.status === status.value)))
const invitations = computed(() => apiMode.value ? [] : store.invitations)
const organizations = computed(() => apiMode.value ? organizationApiAdapter.organizations : store.organizations)
onMounted(() => { if (apiMode.value) { void organizationApiAdapter.loadOrganizations(); void organizationApiAdapter.loadMembers() } })
function org(id: string) { return organizations.value.find(item => item.id === id)?.name ?? '未知组织' }
function roles(ids: string[]) { return ids.map(id => store.roles.find(role => role.id === id)?.name ?? '未知角色').join('、') }
function edit(member?: Member) {
  editingId.value = member?.id ?? ''
  Object.assign(draft, member ? { ...member, loginName: member.name, roleIds: [...member.roleIds] } : { name: '', email: '', loginName: '', organizationId: 'sales', roleIds: [] })
  error.value = ''; open.value = true
}
async function save() {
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
  <section><div class="page-heading"><div><h1>成员与邀请</h1><p>{{ apiMode ? '当前数据来自 API02；邀请由后端签发一次性令牌。' : '邀请与成员激活分开；本地草稿不会发送邮件或改变真实账号。' }}</p></div><div class="table-actions"><el-tag :type="apiMode ? 'success' : 'info'">F02 · {{ apiMode ? 'API02 已接入' : '本地演示' }}</el-tag><el-button type="primary" @click="edit()">邀请成员</el-button></div></div>
    <el-card shadow="never"><el-tabs v-model="tab"><el-tab-pane label="成员列表" name="members" /><el-tab-pane :label="`邀请记录（${invitations.length}）`" name="invitations" /></el-tabs>
      <template v-if="tab === 'members'"><div class="resource-toolbar"><el-input v-model="query" aria-label="搜索成员" placeholder="姓名 / 邮箱" clearable /><el-select v-model="organization" placeholder="全部组织" clearable aria-label="成员组织筛选"><el-option v-for="item in organizations" :key="item.id" :value="item.id" :label="item.name" /></el-select><el-select v-model="status" placeholder="全部状态" clearable aria-label="成员状态筛选"><el-option value="正常" /><el-option value="已停用" /></el-select><el-button @click="query = ''; organization = ''; status = ''">重置</el-button></div>
      <el-table :data="rows" class="section-space"><el-table-column prop="name" label="姓名" min-width="140" /><el-table-column prop="email" label="邮箱" min-width="230" /><el-table-column label="组织" min-width="130"><template #default="{ row }">{{ org(row.organizationId) }}</template></el-table-column><el-table-column label="角色" min-width="150"><template #default="{ row }">{{ roles(row.roleIds) }}</template></el-table-column><el-table-column prop="status" label="状态" /><el-table-column label="操作" width="140"><template #default="{ row }"><el-button link type="primary" @click="edit(row)">编辑</el-button><el-button link @click="toggle(row)">{{ row.status === '正常' ? '停用' : '启用' }}</el-button></template></el-table-column></el-table></template>
      <template v-else><el-alert :title="apiMode ? 'API02 邀请详情不会回显令牌；当前页面只展示本地草稿记录。' : '待发送是本地草稿状态，邀请令牌和到期时间须由后端签发。'" type="info" :closable="false" /><el-table :data="invitations" class="section-space"><el-table-column prop="name" label="姓名" /><el-table-column prop="email" label="邮箱" min-width="230" /><el-table-column label="组织"><template #default="{ row }">{{ org(row.organizationId) }}</template></el-table-column><el-table-column label="角色"><template #default="{ row }">{{ roles(row.roleIds) }}</template></el-table-column><el-table-column prop="status" label="状态" /><el-table-column label="操作"><template #default="{ row }"><el-button link :disabled="row.status !== '待发送'" @click="row.status = '已取消（本地）'">取消草稿</el-button></template></el-table-column></el-table></template>
    </el-card>
    <el-dialog v-model="open" :title="editingId ? '编辑成员' : '邀请成员'" width="min(540px,94vw)"><el-alert v-if="error" type="error" :title="error" :closable="false" class="page-notice" /><el-form label-position="top" @submit.prevent="save"><el-form-item label="显示名称" required><el-input v-model="draft.name" aria-label="成员名称" maxlength="80" /></el-form-item><el-form-item label="邮箱" required><el-input v-model="draft.email" aria-label="成员邮箱" type="email" :disabled="!!editingId" /></el-form-item><el-form-item v-if="!editingId" label="登录名" required><el-input v-model="draft.loginName" aria-label="邀请登录名" autocomplete="username" /></el-form-item><el-form-item label="所属组织" required><el-select v-model="draft.organizationId" aria-label="邀请所属组织"><el-option v-for="item in organizations.filter(item => item.enabled)" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item><el-form-item label="角色" required><el-select v-model="draft.roleIds" multiple aria-label="邀请角色"><el-option v-for="item in store.roles.filter(item => item.enabled)" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item></el-form><p class="muted">管理员不代设密码；新账号和已有账号均由本人接受邀请。</p><template #footer><el-button @click="open = false">取消</el-button><el-button type="primary" @click="save">{{ apiMode ? '提交到 API02' : (editingId ? '保存本地成员' : '保存邀请草稿') }}</el-button></template></el-dialog>
  </section>
</template>
