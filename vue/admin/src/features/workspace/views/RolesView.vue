<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { TreeInstance } from 'element-plus'
import { organizationDemo as store, permissionTree, permissionCodes, type DemoRole } from '../organizationDemo'
import { authStore } from '../../auth/authStore'
import { accessApiAdapter } from '../accessApiAdapter'
const selectedId = ref('operator')
const query = ref('')
const tree = ref<TreeInstance>()
const error = ref('')
const dirty = ref(false)
const draft = reactive<DemoRole>({ id: '', name: '', permissions: [], enabled: true })
const apiMode = computed(() => authStore.status === 'authenticated')
const apiRoles = computed<DemoRole[]>(() => accessApiAdapter.roles.map(role => ({ id: role.id, name: role.name, permissions: role.permission_codes, enabled: role.enabled })))
const roleRows = computed(() => apiMode.value ? apiRoles.value : store.roles)
const filtered = computed(() => roleRows.value.filter(role => role.name.includes(query.value)))
const assigned = computed(() => store.members.filter(member => member.roleIds.includes(draft.id)).length)
function load(role?: DemoRole) {
  Object.assign(draft, role ? { ...role, permissions: [...role.permissions] } : { id: '', name: '', permissions: [], enabled: true })
  selectedId.value = role?.id ?? ''
  error.value = ''; dirty.value = false
  void nextTick(() => tree.value?.setCheckedKeys([...draft.permissions]))
}
async function select(role?: DemoRole) {
  if (dirty.value) {
    try { await ElMessageBox.confirm('当前权限草稿尚未保存，放弃修改并切换？', '未保存的草稿') }
    catch { return }
  }
  load(role)
}
onBeforeRouteLeave(async () => {
  if (!dirty.value) return true
  try { await ElMessageBox.confirm('角色草稿尚未保存，放弃修改并离开？', '未保存的草稿'); return true }
  catch { return false }
})
function beforeUnload(event: globalThis.BeforeUnloadEvent) {
  if (dirty.value) { event.preventDefault(); event.returnValue = '' }
}
globalThis.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => globalThis.removeEventListener('beforeunload', beforeUnload))
onMounted(() => { if (apiMode.value) void accessApiAdapter.load(); else load(store.roles[0]) })
function checked() {
  draft.permissions = (tree.value?.getCheckedKeys(true) ?? []).filter((key): key is string => typeof key === 'string' && permissionCodes.includes(key))
  dirty.value = true
}
function all(enabled: boolean) { tree.value?.setCheckedKeys(enabled ? permissionCodes : []); checked() }
function save() {
  if (apiMode.value) {
    void saveApiRole()
    return
  }
  try {
    const role = store.saveRole({ ...draft, id: draft.id || undefined, permissions: [...draft.permissions] })
    load(role); ElMessage.success('角色与权限已保存到本地演示')
  } catch (caught) { error.value = (caught as Error).message }
}
async function saveApiRole() {
  try {
    const current = accessApiAdapter.roles.find(role => role.id === draft.id)
    const result = draft.id
      ? await accessApiAdapter.updateRole(draft.id, { name: draft.name, permission_codes: [...draft.permissions], enabled: draft.enabled }, current?.version ?? 0, `role-update-${globalThis.crypto.randomUUID()}`)
      : await accessApiAdapter.createRole({ name: draft.name, permission_codes: [...draft.permissions], enabled: draft.enabled }, `role-create-${globalThis.crypto.randomUUID()}`)
    if (!result) throw accessApiAdapter.error ?? new Error('角色 API 操作失败')
    load({ id: result.id, name: result.name, permissions: result.permission_codes, enabled: result.enabled })
    ElMessage.success(draft.id ? '角色已更新到 API03' : '角色已创建到 API03')
  } catch (caught) { error.value = caught instanceof Error ? caught.message : '角色 API 操作失败' }
}
</script>
<template>
  <section><div class="page-heading"><div><h1>角色与权限</h1><p>{{ apiMode ? '角色、权限字典来自 API03；写入仍等待权限天花板和 If-Match 接入。' : '动作权限与菜单显示分别管理；以下权限为界面演示，不授予真实服务端权限。' }}</p></div><el-tag :type="apiMode ? 'warning' : 'info'">F03 · {{ apiMode ? '读取适配器' : '本地演示' }}</el-tag></div>
    <div class="organization-layout"><el-card shadow="never"><template #header><div class="table-actions"><strong>角色</strong><el-button type="primary" size="small" @click="select()">新增角色</el-button></div></template><el-input v-model="query" placeholder="搜索角色" aria-label="搜索角色" clearable /><div class="role-list"><button v-for="role in filtered" :key="role.id" :class="{selected: selectedId === role.id}" @click="select(role)"><span>{{ role.name }}</span><small>{{ role.enabled ? `${role.permissions.length} 项权限` : '已停用' }}</small></button></div><el-empty v-if="!filtered.length" description="没有匹配角色" :image-size="60" /></el-card>
      <el-card shadow="never"><template #header><div class="table-actions"><strong>{{ draft.id ? '编辑角色' : '新增角色' }}</strong><el-tag v-if="dirty" type="warning">未保存</el-tag></div></template><el-alert v-if="error" type="error" :title="error" :closable="false" class="page-notice" /><el-form label-position="top" @submit.prevent="save"><el-form-item label="角色名称" required><el-input v-model="draft.name" aria-label="角色名称" maxlength="80" @input="dirty = true" /></el-form-item><el-form-item label="启用"><el-switch v-model="draft.enabled" aria-label="角色启用" @change="dirty = true" /></el-form-item></el-form><div class="table-actions"><span>已选 {{ draft.permissions.length }} 项 · 绑定 {{ assigned }} 位成员</span><div><el-button size="small" @click="all(true)">全选权限</el-button><el-button size="small" @click="all(false)">清空选择</el-button></div></div>
        <el-tree ref="tree" :data="permissionTree" node-key="id" show-checkbox default-expand-all :default-checked-keys="draft.permissions" :expand-on-click-node="false" @check="checked" /><el-alert :title="apiMode ? '角色写入遵守 API03 权限天花板、CSRF、If-Match 和幂等键。' : '父节点联动仅方便勾选；仅保存动作代码，真实授权还需组织、资源、套餐和服务端权限校验。'" type="info" :closable="false" class="page-notice" /><div class="table-actions"><el-button type="primary" @click="save">{{ apiMode ? '保存到 API03' : '保存本地角色' }}</el-button><el-button @click="load(roleRows.find(role => role.id === selectedId))">撤销编辑</el-button></div>
      </el-card></div>
  </section>
</template>
