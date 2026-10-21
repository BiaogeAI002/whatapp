<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { ApiError } from '@wa/api-client'
import { supportAuthStore } from '../../auth/supportAuthStore'
const active = computed(() => supportAuthStore.status === 'authenticated')
const checking = computed(() => supportAuthStore.status === 'checking')
const error = ref('')
const statusLabel = computed(() => checking.value ? '检查中' : active.value ? 'S 已建立' : supportAuthStore.status === 'unauthenticated' ? '未建立或已失效' : '检查失败')
async function load() {
  error.value = ''
  try { await supportAuthStore.load() }
  catch (caught) {
    if (caught instanceof ApiError && caught.status === 401) return
    error.value = caught instanceof ApiError ? caught.message + (caught.traceId ? ' · trace_id=' + caught.traceId : '') : caught instanceof Error ? caught.message : '支持数据读取失败'
  }
}
// 进入页面无条件检查 S Cookie，不能因刷新后内存为空就跳过服务器验证。
onMounted(() => { void load() })
async function close() {
  error.value = ''
  try { await supportAuthStore.logout(); ElMessage.success('S 支持会话已退出') }
  catch (caught) { error.value = caught instanceof Error ? caught.message : '退出失败' }
}
</script>
<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>S 支持会话</h1><p>只读支持身份使用独立 Cookie 和 CSRF；不提供发送、授权、改密或创建业务作业。</p></div><div class="table-actions"><el-tag :type="active ? 'success' : 'warning'">F03 · {{ statusLabel }}</el-tag><el-button :loading="checking" @click="load">重新检查 S 会话</el-button></div></div>
    <el-alert v-if="checking" title="正在验证 S 会话并读取授权范围……" type="info" :closable="false" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" role="alert" />
    <el-alert v-if="supportAuthStore.status === 'unauthenticated'" title="S 会话未建立或已失效。请由 P 使用有效的已批准 grant 建立 S 会话；M/P 登录不能代替 S 身份。" type="info" :closable="false" />
    <template v-if="active">
      <el-card shadow="never">
        <div class="table-actions"><strong>{{ supportAuthStore.session?.tenant_code ?? '当前 S 会话' }} · 只读范围</strong><el-button type="danger" plain :disabled="!supportAuthStore.session" @click="close">退出 S 会话</el-button></div>
        <el-tag v-for="action in supportAuthStore.session?.allowed_actions" :key="action" class="mr-2">{{ action }}</el-tag>
      </el-card>
      <el-card shadow="never" class="section-space"><template #header>支持范围内成员</template><el-table :data="supportAuthStore.members" empty-text="当前授权范围内无成员数据"><el-table-column prop="display_name" label="成员" /><el-table-column prop="organization_id" label="组织" /><el-table-column prop="status" label="状态" /></el-table></el-card>
      <el-card shadow="never" class="section-space"><template #header>支持范围内组织</template><el-table :data="supportAuthStore.organizations" empty-text="当前授权范围内无组织数据"><el-table-column prop="name" label="名称" /><el-table-column prop="kind" label="类型" /><el-table-column prop="enabled" label="启用" /></el-table></el-card>
    </template>
  </section>
</template>
