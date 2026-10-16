<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authStore } from '../../auth/authStore'
import { organizationApiAdapter } from '../organizationApiAdapter'
import { organizationDemo as store, type Organization } from '../organizationDemo'
const selected = ref('root')
const query = ref('')
const editing = ref(false)
const error = ref('')
const draft = reactive<Organization>({ id: '', name: '', parentId: 'root', kind: 'department', enabled: true })
const apiMode = computed(() => authStore.status === 'authenticated')
const apiRows = computed<Organization[]>(() => organizationApiAdapter.organizations.map(item => ({ id: item.id, name: item.name, parentId: item.parent_id ?? '', kind: item.kind, enabled: item.enabled, version: item.version })))
const organizations = computed(() => apiMode.value ? apiRows.value : store.organizations)
const apiMembers = computed(() => organizationApiAdapter.members.map(item => ({ id: item.id, name: item.display_name, email: '', organizationId: item.organization_id ?? '', roleIds: item.role_ids, status: item.status === 'active' ? '正常' as const : '已停用' as const, version: item.version })))
const memberRows = computed(() => apiMode.value ? apiMembers.value : store.members)
onMounted(() => { if (apiMode.value) { void organizationApiAdapter.loadOrganizations(); void organizationApiAdapter.loadMembers() } })
function branch(parentId: string): (Organization & { children: ReturnType<typeof branch> })[] {
  return organizations.value.filter(item => item.parentId === parentId).map(item => ({ ...item, children: branch(item.id) }))
}
const tree = computed(() => branch(''))
const current = computed(() => organizations.value.find(item => item.id === selected.value) ?? organizations.value[0] ?? store.organizations[0]!)
const children = computed(() => organizations.value.filter(item => item.parentId === current.value.id && item.name.includes(query.value)))
const members = computed(() => memberRows.value.filter(item => item.organizationId === current.value.id))
function edit(row?: Organization) {
  Object.assign(draft, row ?? { id: '', name: '', parentId: current.value.id, kind: 'department', enabled: true })
  error.value = ''; editing.value = true
}
async function save() {
  try {
    if (apiMode.value) {
      const result = draft.id
        ? await organizationApiAdapter.updateOrganization(draft.id, { name: draft.name, parent_id: draft.parentId || null, kind: draft.kind }, draft.version ?? 0, `organization-update-${globalThis.crypto.randomUUID()}`)
        : await organizationApiAdapter.createOrganization({ name: draft.name, parent_id: draft.parentId || null, kind: draft.kind }, `organization-create-${globalThis.crypto.randomUUID()}`)
      if (!result) throw organizationApiAdapter.error ?? new Error('组织 API 保存失败')
      selected.value = result.id
      editing.value = false
      ElMessage.success('组织已保存到后端')
      return
    }
    const row = store.saveOrganization({ ...draft, id: draft.id || undefined })
    selected.value = row.id; editing.value = false; ElMessage.success('组织已保存到本地演示')
  } catch (caught) { error.value = (caught as Error).message }
}
async function disable(row: Organization) {
  try {
    await ElMessageBox.confirm(`在本地演示中${row.enabled ? '停用' : '启用'}「${row.name}」？`, '组织状态', { type: 'warning' })
    if (apiMode.value) {
      const result = await organizationApiAdapter.disableOrganization(row.id, `organization-disable-${globalThis.crypto.randomUUID()}`)
      if (!result) throw organizationApiAdapter.error ?? new Error('组织状态 API 操作失败')
    } else {
      store.saveOrganization({ ...row, enabled: !row.enabled })
    }
  } catch (caught) { if (caught instanceof Error) ElMessage.warning(caught.message) }
}
</script>
<template>
  <section><div class="page-heading"><div><h1>组织与代理</h1><p>部门与内部代理层级；{{ apiMode ? '当前数据来自 API02。' : '未登录时使用本地演示数据。' }}</p></div><el-tag :type="apiMode ? 'success' : 'info'">F02 · {{ apiMode ? 'API02 已接入' : '本地演示' }}</el-tag></div>
    <div class="organization-layout"><el-card shadow="never"><template #header>组织结构</template><el-tree :data="tree" node-key="id" :props="{ label: 'name', children: 'children' }" default-expand-all highlight-current :current-node-key="selected" :expand-on-click-node="false" @node-click="(node: Organization) => selected = node.id"><template #default="{ data }"><span>{{ data.name }} <small v-if="!data.enabled">（停用）</small></span></template></el-tree></el-card>
    <el-card shadow="never"><template #header><div class="table-actions"><strong>{{ current.name }}</strong><div><el-button @click="edit(current)">编辑组织</el-button><el-button type="primary" @click="edit()">新增子组织</el-button></div></div></template>
      <el-alert v-if="apiMode && organizationApiAdapter.state === 'forbidden'" title="当前账号没有组织读取权限。" type="error" :closable="false" class="page-notice" /><el-alert v-else-if="apiMode && organizationApiAdapter.state === 'error'" title="组织 API 读取失败，请稍后重试。" type="error" :closable="false" class="page-notice" /><el-descriptions :column="2" border><el-descriptions-item label="类型">{{ current.kind === 'agency' ? '内部代理' : '部门' }}</el-descriptions-item><el-descriptions-item label="状态">{{ current.enabled ? '启用' : '停用' }}</el-descriptions-item><el-descriptions-item label="直接成员">{{ members.length }}</el-descriptions-item><el-descriptions-item label="上级">{{ organizations.find(item => item.id === current.parentId)?.name ?? '根组织' }}</el-descriptions-item></el-descriptions>
      <div class="table-actions section-space"><strong>下级组织</strong><el-input v-model="query" aria-label="搜索下级组织" placeholder="搜索下级组织" clearable style="max-width:220px" /></div><el-table :data="children"><el-table-column prop="name" label="名称" /><el-table-column label="类型"><template #default="{ row }">{{ row.kind === 'agency' ? '内部代理' : '部门' }}</template></el-table-column><el-table-column label="状态"><template #default="{ row }"><el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '启用' : '停用' }}</el-tag></template></el-table-column><el-table-column label="操作" width="160"><template #default="{ row }"><el-button link @click="selected = row.id">查看</el-button><el-button link type="primary" @click="edit(row)">编辑</el-button><el-button link @click="disable(row)">{{ row.enabled ? '停用' : '启用' }}</el-button></template></el-table-column></el-table>
      <h3 class="section-space">直接成员</h3><el-table :data="members"><el-table-column prop="name" label="姓名" /><el-table-column prop="email" label="邮箱" min-width="220" /><el-table-column prop="status" label="状态" /></el-table>
    </el-card></div>
    <el-dialog v-model="editing" :title="draft.id ? '编辑组织' : '新增子组织'" width="min(520px,94vw)"><el-alert v-if="error" :title="error" type="error" :closable="false" class="page-notice" /><el-form label-position="top" @submit.prevent="save"><el-form-item label="组织名称" required><el-input v-model="draft.name" aria-label="组织名称" maxlength="80" /></el-form-item><el-form-item label="上级组织" required><el-select v-model="draft.parentId" :disabled="draft.id === 'root'" aria-label="上级组织"><el-option v-for="item in organizations.filter(item => item.id !== draft.id && item.enabled)" :key="item.id" :value="item.id" :label="item.name" /></el-select></el-form-item><el-form-item label="组织类型"><el-radio-group v-model="draft.kind"><el-radio value="department">部门</el-radio><el-radio value="agency">内部代理</el-radio></el-radio-group></el-form-item><el-form-item v-if="!apiMode" label="启用"><el-switch v-model="draft.enabled" :disabled="draft.id === 'root'" /></el-form-item></el-form><template #footer><el-button @click="editing = false">取消</el-button><el-button type="primary" @click="save">{{ apiMode ? '保存到 API02' : '保存本地组织' }}</el-button></template></el-dialog>
  </section>
</template>
