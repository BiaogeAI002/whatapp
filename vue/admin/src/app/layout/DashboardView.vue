<script setup lang="ts">
import { pages, groups } from '../../features/workspace/catalog'
import { perspective } from '../../features/workspace/demo'
import ReCol from '../../vendor/pure-admin/ReCol'
</script>
<template>
  <section><div class="page-heading"><div><h1>工作台概览</h1><p>浏览前端工作空间；真实数据和调度待后端接入。</p></div><el-tag>前端演示</el-tag></div>
    <el-row :gutter="16" class="dashboard-summary"><ReCol :value="6" :xs="12"><el-card shadow="never"><span>功能分组</span><strong>{{ groups.length }}</strong></el-card></ReCol><ReCol :value="6" :xs="12"><el-card shadow="never"><span>页面入口</span><strong>{{ pages.length }}</strong></el-card></ReCol><ReCol :value="6" :xs="12"><el-card shadow="never"><span>功能地图</span><strong>F01–F22</strong></el-card></ReCol><ReCol :value="6" :xs="12"><el-card shadow="never"><span>演示视角</span><strong>{{ perspective.role }}</strong></el-card></ReCol></el-row>
    <el-alert title="本阶段完成前端页面与本地演示。连接、发送、发布、采集和任务调度尚未启用。" type="info" :closable="false" show-icon />
    <div class="dashboard-groups"><el-card v-for="group in groups" :key="group" shadow="never"><template #header><strong>{{ group }}</strong></template><div class="shortcut-list"><router-link v-for="page in pages.filter(item => item.group === group && (!item.platform || perspective.role === '管理员'))" :key="page.id" :to="page.path"><span>{{ page.title }}</span><el-tag size="small" :type="page.conditional ? 'warning' : 'info'">{{ page.conditional ? '条件功能' : page.feature }}</el-tag></router-link></div></el-card></div>
  </section>
</template>
