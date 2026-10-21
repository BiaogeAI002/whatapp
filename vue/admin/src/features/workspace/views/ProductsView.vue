<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ApiError, api, type ProductCatalogItem } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const items = ref<ProductCatalogItem[]>([])
const loading = ref(false)
const readError = ref('')
const ready = ref(false)

function describeError(caught: unknown): string {
  if (caught instanceof ApiError) {
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
  }
  return caught instanceof Error ? caught.message : '功能目录 API 读取失败，请重试。'
}

async function loadProducts() {
  loading.value = true
  readError.value = ''
  try {
    // 每次进入页面恢复 M Cookie；未登录/无权限时显示真实错误，不回退本地演示。
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const result = await api.listProducts()
    items.value = result.data
  } catch (caught) {
    readError.value = describeError(caught)
  } finally {
    ready.value = true
    loading.value = false
  }
}

onMounted(() => { void loadProducts() })
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>功能目录</h1><p>查看各业务能力的后端接入与可用状态；可用性以服务端为准。</p></div><el-tag effect="plain">F04 · API04 已接入</el-tag></div>
    <el-alert v-if="readError" type="error" :title="readError" :closable="false" show-icon />
    <el-skeleton v-if="loading" :rows="5" animated />
    <el-card v-else-if="ready && !readError" shadow="never">
      <el-table :data="items" stripe style="width:100%">
        <el-table-column prop="code" label="能力编号" min-width="200" />
        <el-table-column prop="name" label="能力" min-width="160" />
        <el-table-column label="可用性" min-width="120">
          <template #default="{ row }">
            <el-tag v-if="row.availability === 'supported'" type="success">已支持</el-tag>
            <el-tag v-else-if="row.availability === 'unsupported'" type="info">不支持</el-tag>
            <el-tag v-else type="warning">未验证</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="reason_code" label="原因" min-width="180" />
      </el-table>
    </el-card>
  </section>
</template>
