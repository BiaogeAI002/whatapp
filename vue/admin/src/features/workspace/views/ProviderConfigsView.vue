<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ApiError, api, type ProviderConfigView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const rows = ref<ProviderConfigView[]>([])
const loading = ref(false)
const error = ref('')
const dialog = ref(false)
const draftName = ref('Evolution')
const canCreate = computed(() => authStore.session?.permissions.includes('connections.create'))
const canDelete = computed(() => authStore.session?.permissions.includes('connections.update'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
    : caught instanceof Error ? caught.message : '渠道配置读取失败'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    rows.value = (await api.listProviderConfigs()).data
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function create() {
  error.value = ''
  try {
    await api.createProviderConfig({ name: draftName.value.trim(), provider: 'evolution' }, globalThis.crypto.randomUUID())
    dialog.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function remove(row: ProviderConfigView) {
  error.value = ''
  try {
    await api.deleteProviderConfig(row.id, globalThis.crypto.randomUUID())
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => { void load() })
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>渠道配置</h1><p>Evolution provider 使用部署级密钥，浏览器不接触 apikey。</p></div><el-tag effect="plain">F05 · API05</el-tag></div>
    <el-alert type="info" :closable="false" show-icon title="本系统使用 Evolution API 作为开源 WhatsApp 接入组件。" />
    <el-alert v-if="error" class="page-notice" type="error" :title="error" :closable="false" show-icon />
    <el-card shadow="never">
      <div class="table-actions"><span>{{ rows.length }} 个渠道配置</span><el-button v-if="canCreate" type="primary" @click="dialog = true">新增配置</el-button></div>
      <el-skeleton v-if="loading" :rows="4" animated />
      <el-table v-else :data="rows" stripe>
        <el-table-column prop="name" label="名称" min-width="180" />
        <el-table-column prop="provider" label="Provider" min-width="140" />
        <el-table-column label="密钥" min-width="130"><template #default="{ row }"><el-tag :type="row.secret_configured ? 'success' : 'warning'">{{ row.secret_configured ? '密钥已配置' : '未配置' }}</el-tag></template></el-table-column>
        <el-table-column label="能力" min-width="160"><template #default="{ row }"><el-tag v-for="(value, key) in row.capabilities" :key="key" type="warning" class="status-gap">{{ key }} · {{ value === 'unverified' ? '未验证' : value }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="110"><template #default="{ row }"><el-button v-if="canDelete" link type="danger" @click="remove(row)">删除</el-button></template></el-table-column>
      </el-table>
    </el-card>
    <el-dialog v-model="dialog" title="新增 Evolution 渠道" width="min(460px, 94vw)">
      <el-form label-position="top" @submit.prevent="create"><el-form-item label="名称" required><el-input v-model="draftName" maxlength="80" /></el-form-item><el-form-item label="Provider"><el-input model-value="evolution" disabled /></el-form-item></el-form>
      <template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="create">保存</el-button></template>
    </el-dialog>
  </section>
</template>
