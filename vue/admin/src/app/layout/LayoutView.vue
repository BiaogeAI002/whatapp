<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Bell, ChatDotRound, Connection, DataAnalysis, Fold, Fold as Expand, Grid, Setting, UserFilled } from '@element-plus/icons-vue'
import { pages, groups as pageGroups } from '../../features/workspace/catalog'
import { perspective, demo } from '../../features/workspace/demo'
import { organizationDemo } from '../../features/workspace/organizationDemo'
import { pagePublishingDemo } from '../../features/workspace/pagePublishingDemo'
import { analyticsDemo } from '../../features/workspace/analyticsDemo'
import { visitorDemo } from '../../features/workspace/visitorDemo'
import { commerceDemo } from '../../features/workspace/commerceDemo'
import { operationsDemo } from '../../features/workspace/operationsDemo'
import { contentAdminDemo } from '../../features/workspace/contentAdminDemo'
import { runtimeAdminDemo } from '../../features/workspace/runtimeAdminDemo'
import { shopDemo } from '../../features/workspace/shopDemo'
import { authStore } from '../../features/auth/authStore'
import { frontendIntegrationRegistry } from '../../features/workspace/apiIntegrationRegistry'

const route = useRoute()
const router = useRouter()
const collapsed = ref(false)
const search = ref('')
const dark = ref(false)
const tabs = ref(['/'])
const groups = computed(() => [
  ...pageGroups.map((label, i) => ({ label, icon: [Connection, ChatDotRound, DataAnalysis, Setting, UserFilled][i % 5], items: pages.filter(page => page.group === label && (!page.platform || perspective.role === '管理员') && (!search.value.trim() || `${label}${page.title}`.includes(search.value.trim()))).map(page => ({ label: page.title, path: page.path })) })).filter(group => group.items.length),
])
const openedGroup = computed(() => {
  if (collapsed.value) return []
  const current = groups.value.find(group => group.items.some(item => item.path === route.path))
  const group = search.value.trim() ? groups.value[0] : current
  return group ? [group.label] : []
})
const menuKey = computed(() => `${openedGroup.value[0] ?? ''}:${search.value}:${collapsed.value}:${perspective.role}`)
watch(() => route.path, path => { if (!tabs.value.includes(path)) tabs.value.push(path) }, { immediate: true })
function title(path: string) { return pages.find(page => page.path === path)?.title ?? '工作台概览' }
function close(path: string) { tabs.value = tabs.value.filter(item => item !== path); if (path === route.path) void router.push(tabs.value.at(-1) ?? '/') }
const pageTitle = computed(() => title(route.path))
const pageIntegration = computed(() => frontendIntegrationRegistry.find(item => item.pageIds.includes(route.path.slice(1))))
const integrationNotice = computed(() => {
  if (pageIntegration.value?.state === 'adapter-ready') return 'API 适配器已接入 · 当前流程验收中 · 请以接口响应为准'
  if (pageIntegration.value?.state === 'connected') return '当前页面已接入后端 API · 操作结果以当前会话权限和接口响应为准'
  if (pageIntegration.value?.state === 'demo-only') return '本页为本地演示 · 数据为虚构示例 · 业务后端尚未接入'
  return '工作空间包含已接入 API、验收中和本地演示页面；请查看各页面接入状态'
})
function resetDemos() { demo.reset(); organizationDemo.reset(); pagePublishingDemo.reset(); analyticsDemo.reset(); visitorDemo.reset(); commerceDemo.reset(); operationsDemo.reset(); contentAdminDemo.reset(); runtimeAdminDemo.reset(); shopDemo.reset() }
async function userCommand(command: string) {
  if (command === 'reset') {
    resetDemos()
    return
  }
  await authStore.logout()
  resetDemos()
  go('/login')
}
function go(path: string) { void router.push(path) }
</script>

<template>
  <div class="page-shell full-workspace" :class="{ 'theme-dark': dark }">
    <aside class="page-sidebar" :class="{ 'is-collapsed': collapsed }">
      <div class="brand"><span class="brand-mark">wa</span><span class="brand-text">WA Platform</span></div>
      <el-menu :key="menuKey" class="workspace-navigation" aria-label="业务导航" :default-active="route.path" :default-openeds="openedGroup" unique-opened background-color="#001529" text-color="#b9c7d8" active-text-color="#409eff" :collapse="collapsed" :collapse-transition="false" @select="go">
        <el-menu-item index="/"><el-icon><Grid /></el-icon><template #title>工作台概览</template></el-menu-item>
        <el-sub-menu v-for="group in groups" :key="group.label" :index="group.label">
          <template #title><el-icon><component :is="group.icon" /></el-icon><span>{{ group.label }}</span></template>
          <el-menu-item v-for="item in group.items" :key="item.path" :index="item.path">{{ item.label }}</el-menu-item>
        </el-sub-menu>
      </el-menu>
      <p v-if="!groups.length && !collapsed" class="menu-empty">没有匹配菜单</p>
    </aside>
    <section class="page-main" :class="{ 'is-expanded': collapsed }">
      <header class="page-header"><div class="header-left"><el-button text :icon="collapsed ? Expand : Fold" aria-label="折叠侧栏" @click="collapsed = !collapsed" /><el-breadcrumb><el-breadcrumb-item>工作空间</el-breadcrumb-item><el-breadcrumb-item>{{ pageTitle }}</el-breadcrumb-item></el-breadcrumb></div><div class="header-right"><el-input v-model="search" aria-label="搜索菜单" placeholder="搜索菜单" clearable /><el-select v-model="perspective.role" aria-label="演示角色"><el-option value="管理员" label="管理员视角" /><el-option value="代理" label="代理视角" /></el-select><el-switch v-model="dark" aria-label="深色主题" /><el-button text :icon="Bell" @click="go('/notification-logs')">通知</el-button><el-dropdown @command="userCommand"><el-button text>演示用户</el-button><template #dropdown><el-dropdown-menu><el-dropdown-item command="reset">重置本地示例</el-dropdown-item><el-dropdown-item command="exit">返回登录</el-dropdown-item></el-dropdown-menu></template></el-dropdown></div></header>
      <nav class="route-tabs" aria-label="打开的页面"><span v-for="path in tabs" :key="path" :class="{active:route.path === path}"><router-link :to="path">{{ title(path) }}</router-link><button v-if="path !== '/'" :aria-label="`关闭${title(path)}`" @click="close(path)">×</button></span></nav>
      <div class="workspace-banner">{{ integrationNotice }}</div>
      <main class="page-content"><router-view /></main>
    </section>
  </div>
</template>
