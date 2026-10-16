<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { authStore } from '../../auth/authStore'
import { accessApiAdapter } from '../accessApiAdapter'

const apiMode = computed(() => authStore.status === 'authenticated')
const menus = computed(() => accessApiAdapter.menus)
onMounted(() => { if (apiMode.value) void accessApiAdapter.load() })
</script>

<template>
  <section class="workspace-page"><div class="page-heading"><div><h1>菜单与资源授权</h1><p>菜单是当前会话可见导航投影，不替代服务端动作授权。</p></div><el-tag :type="apiMode && accessApiAdapter.state === 'connected' ? 'success' : 'info'">F03 · {{ apiMode ? '读取适配器' : '本地演示' }}</el-tag></div>
    <el-alert v-if="!apiMode" title="当前未登录，菜单页面使用本地演示边界。" type="info" :closable="false" /><el-alert v-else-if="accessApiAdapter.state === 'permissionDenied'" title="当前会话没有菜单读取权限。" type="error" :closable="false" /><el-alert v-else-if="accessApiAdapter.state === 'unavailable'" title="菜单 API 暂不可用。" type="error" :closable="false" /><el-card v-else shadow="never"><el-table :data="menus" stripe><el-table-column prop="code" label="菜单代码" min-width="180" /><el-table-column prop="route_name" label="路由" min-width="180" /><el-table-column prop="permission_code" label="显示所需权限" min-width="200" /><el-table-column prop="parent_code" label="上级菜单" min-width="160" /><el-table-column prop="sort" label="排序" width="90" /></el-table><el-empty v-if="apiMode && !menus.length" description="当前权限范围没有菜单" /></el-card>
    <el-alert title="资源授权和动作权限仍由服务端判定；本页不提供本地授予权限入口。" type="info" :closable="false" class="page-notice" />
  </section>
</template>

