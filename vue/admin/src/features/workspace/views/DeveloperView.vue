<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError, api, type ConnectionView, type DeveloperArtifactDownload, type JobView } from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const connections = ref<ConnectionView[]>([])
const selectedConnectionId = ref('')
const job = ref<JobView>()
const loading = ref(false)
const running = ref(false)
const error = ref('')
let pollTimer: number | undefined
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canReadArtifacts = computed(() => permissions.value.has('api_keys.read'))
const canRun = computed(() => canReadArtifacts.value && permissions.value.has('connections.read'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${caught.traceId ? ` · trace_id=${caught.traceId}` : ''}`
    : caught instanceof Error ? caught.message : '开发者工具操作失败'
}

function save(download: DeveloperArtifactDownload) {
  const url = globalThis.URL.createObjectURL(download.blob)
  const link = globalThis.document.createElement('a')
  link.href = url
  link.download = download.filename
  link.click()
  globalThis.URL.revokeObjectURL(url)
}

async function download(kind: 'specification' | 'demo') {
  error.value = ''
  try {
    save(kind === 'specification'
      ? await api.downloadDeveloperSpecification()
      : await api.downloadDeveloperDemo())
  } catch (caught) {
    error.value = describe(caught)
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!canRun.value) return
    const result = await api.listConnections({ limit: 100 })
    connections.value = result.data.filter(item => item.status === 'active')
    selectedConnectionId.value ||= connections.value[0]?.id ?? ''
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function runReadTest() {
  if (!selectedConnectionId.value) return
  running.value = true
  error.value = ''
  try {
    job.value = (await api.createApiTest({
      connection_id: selectedConnectionId.value,
      scenario: 'read_connection',
    })).data
    while (job.value && !['succeeded', 'failed', 'cancelled'].includes(job.value.status)) {
      await new Promise<void>(resolve => { pollTimer = globalThis.setTimeout(resolve, 1000) })
      job.value = (await api.getJob(job.value.id)).data
    }
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    running.value = false
  }
}

onMounted(() => { void load() })
onBeforeUnmount(() => globalThis.clearTimeout(pollTimer))
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading"><div><h1>文档与只读测试</h1><p>下载固定评审工件，并读取已连接渠道的 provider 状态。</p></div><el-tag effect="plain">F08.03-A</el-tag></div>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-card shadow="never">
      <template #header>开发者工件</template>
      <el-button v-if="canReadArtifacts" @click="download('specification')">下载 API 契约</el-button>
      <el-button v-if="canReadArtifacts" @click="download('demo')">下载只读示例</el-button>
      <el-alert v-else type="warning" title="缺少 api_keys.read 权限" :closable="false" />
    </el-card>
    <el-card shadow="never">
      <template #header>read_connection</template>
      <p>该场景只读取 provider 连接状态，不更新连接健康时间或状态。</p>
      <el-select v-if="canRun" v-model="selectedConnectionId" placeholder="选择已连接渠道" :loading="loading" style="width:320px">
        <el-option v-for="item in connections" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-button v-if="canRun" type="primary" :loading="running" :disabled="!selectedConnectionId" @click="runReadTest">运行只读测试</el-button>
      <el-alert v-else type="warning" title="需要 api_keys.read 与 connections.read 权限" :closable="false" />
      <el-descriptions v-if="job" :column="2" border style="margin-top:16px">
        <el-descriptions-item label="Job">{{ job.id }}</el-descriptions-item>
        <el-descriptions-item label="状态">{{ job.status }}</el-descriptions-item>
        <el-descriptions-item label="类型">{{ job.kind }}</el-descriptions-item>
        <el-descriptions-item label="错误码">{{ job.error_code ?? '—' }}</el-descriptions-item>
      </el-descriptions>
    </el-card>
  </section>
</template>
