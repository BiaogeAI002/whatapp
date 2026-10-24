<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ApiError,
  api,
  type KeywordHitView,
  type KeywordMonitorSummary,
  type KeywordScanView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const summary = ref<KeywordMonitorSummary>()
const rows = ref<KeywordHitView[]>([])
const loading = ref(false)
const error = ref('')
const ruleFilter = ref('')
const conversationFilter = ref('')
const chatQuery = ref('')
const contentQuery = ref('')
const onlyNew = ref(false)
const nextCursor = ref<string | null>(null)
const refreshSeconds = ref(30)
const scanDialogOpen = ref(false)
const scanSubmitting = ref(false)
const scanMode = ref<'range' | 'gap_fill'>('range')
const scanStart = ref('')
const scanEnd = ref('')
const scanJob = ref<KeywordScanView>()
let refreshTimer: number | undefined
let scanTimer: number | undefined

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canReadContent = computed(() => permissions.value.has('messages.read'))
const canScan = computed(() => permissions.value.has('keyword_scan.run'))

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '关键词命中操作失败'
}

function localDateTime(value: Date) {
  const local = new Date(value.getTime() - value.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 19)
}

function resetScanWindow() {
  const now = new Date()
  scanStart.value = localDateTime(new Date(now.getTime() - 24 * 60 * 60 * 1000))
  scanEnd.value = localDateTime(now)
}

function hitQuery() {
  return {
    rule_id: ruleFilter.value.trim() || undefined,
    conversation_id: conversationFilter.value.trim() || undefined,
    only_new: onlyNew.value,
    chat_id_query: chatQuery.value.trim() || undefined,
    content_query: canReadContent.value
      ? contentQuery.value.trim() || undefined
      : undefined,
    from_at: undefined,
    to_at: undefined,
    limit: 100,
    ...(nextCursor.value ? { cursor: nextCursor.value } : {}),
  }
}

async function load(reset = true) {
  loading.value = true
  error.value = ''
  if (reset) nextCursor.value = null
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('keyword_hits.read')) {
      throw new ApiError('FORBIDDEN', '缺少关键词命中读取权限', 403)
    }
    const [summaryResult, hitResult] = await Promise.all([
      api.getKeywordMonitorSummary(),
      api.listKeywordHits(hitQuery()),
    ])
    summary.value = summaryResult.data
    rows.value = reset ? hitResult.data : [...rows.value, ...hitResult.data]
    nextCursor.value = hitResult.page.next_cursor ?? null
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

function clearRefreshTimer() {
  if (refreshTimer !== undefined) {
    globalThis.clearTimeout(refreshTimer)
    refreshTimer = undefined
  }
}

function scheduleRefresh() {
  clearRefreshTimer()
  if (
    globalThis.document.visibilityState !== 'visible' ||
    refreshSeconds.value <= 0
  ) {
    return
  }
  refreshTimer = globalThis.setTimeout(async () => {
    await load()
    scheduleRefresh()
  }, refreshSeconds.value * 1000)
}

function changeRefreshInterval() {
  scheduleRefresh()
}

async function captureBaseline() {
  error.value = ''
  try {
    await api.captureKeywordBaseline()
    ElMessage.success('已从现在起统计新增命中')
    await load()
  } catch (caught) {
    error.value = describe(caught)
  }
}

function openScan() {
  resetScanWindow()
  scanMode.value = 'range'
  scanDialogOpen.value = true
}

function clearScanTimer() {
  if (scanTimer !== undefined) {
    globalThis.clearTimeout(scanTimer)
    scanTimer = undefined
  }
}

function scheduleScanPoll() {
  clearScanTimer()
  if (!scanJob.value || globalThis.document.visibilityState !== 'visible') return
  scanTimer = globalThis.setTimeout(async () => {
    if (!scanJob.value) return
    try {
      const result = await api.getKeywordScan(scanJob.value.id)
      scanJob.value = result.data
      if (['pending', 'running', 'retrying'].includes(result.data.status)) {
        scheduleScanPoll()
      } else {
        await load()
      }
    } catch (caught) {
      error.value = describe(caught)
    }
  }, 2000)
}

async function submitScan() {
  if (!scanStart.value || !scanEnd.value) {
    error.value = '请选择扫描开始和结束时间'
    return
  }
  const fromAt = new Date(scanStart.value)
  const toAt = new Date(scanEnd.value)
  if (toAt <= fromAt) {
    error.value = '扫描结束时间必须晚于开始时间'
    return
  }
  if (toAt.getTime() - fromAt.getTime() > 24 * 60 * 60 * 1000) {
    error.value = '关键词扫描范围不能超过 24 小时'
    return
  }
  scanSubmitting.value = true
  error.value = ''
  try {
    const result = await api.createKeywordScan({
      mode: scanMode.value,
      from_at: fromAt.toISOString(),
      to_at: toAt.toISOString(),
    })
    scanJob.value = result.data
    scanDialogOpen.value = false
    scheduleScanPoll()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    scanSubmitting.value = false
  }
}

function onVisibilityChange() {
  if (globalThis.document.visibilityState === 'visible') {
    scheduleRefresh()
    if (scanJob.value) scheduleScanPoll()
  } else {
    clearRefreshTimer()
    clearScanTimer()
  }
}

function shortId(value: string) {
  return value.length > 18 ? `${value.slice(0, 8)}…${value.slice(-6)}` : value
}

onMounted(async () => {
  resetScanWindow()
  globalThis.document.addEventListener('visibilitychange', onVisibilityChange)
  await load()
  if (globalThis.document.visibilityState === 'visible') scheduleRefresh()
})

onBeforeUnmount(() => {
  globalThis.document.removeEventListener('visibilitychange', onVisibilityChange)
  clearRefreshTimer()
  clearScanTimer()
})
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>命中与扫描</h1>
        <p>普通查询和自动刷新只读；“从现在起看新增”会显式捕获本人独立基准。</p>
      </div>
      <el-tag type="success" effect="plain">F09 · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <div class="keyword-summary">
      <el-card v-if="summary" shadow="never">
        <span>已启用规则 {{ summary.enabled_count }}/{{ summary.rule_count }}</span>
        <strong>总命中{{ summary.hit_count }}</strong>
        <strong>新增{{ summary.new_count }}</strong>
        <span>本人基准序号 {{ summary.baseline_seq }}</span>
        <span>最新序号 {{ summary.latest_hit_seq }}</span>
      </el-card>
    </div>

    <el-card shadow="never" class="query-card">
      <div class="resource-toolbar">
        <el-input v-model="ruleFilter" aria-label="规则 ID" placeholder="规则 ID" clearable />
        <el-input
          v-model="conversationFilter"
          aria-label="会话 ID"
          placeholder="会话 ID"
          clearable
        />
        <el-input
          v-model="chatQuery"
          aria-label="会话 ID 查询"
          placeholder="外部会话 ID 字面查询"
          clearable
        />
        <el-input
          v-if="canReadContent"
          v-model="contentQuery"
          aria-label="正文查询"
          placeholder="正文字面查询"
          clearable
        />
        <el-checkbox v-model="onlyNew">只看新增</el-checkbox>
        <el-select
          v-model="refreshSeconds"
          aria-label="自动刷新命中"
          @change="changeRefreshInterval"
        >
          <el-option label="关闭自动刷新" :value="0" />
          <el-option label="每 10 秒" :value="10" />
          <el-option label="每 30 秒" :value="30" />
          <el-option label="每 60 秒" :value="60" />
        </el-select>
        <el-button @click="load()">查询命中</el-button>
        <el-button @click="captureBaseline">从现在起看新增</el-button>
        <el-button v-if="canScan" type="primary" @click="openScan">立即扫描</el-button>
      </div>
    </el-card>

    <el-card v-if="scanJob" shadow="never">
      <div class="keyword-scan-status">
        <strong>扫描 Job</strong>
        <el-tag :type="scanJob.status === 'failed' ? 'danger' : 'info'" effect="plain">
          {{ scanJob.status }}
        </el-tag>
        <span>处理 {{ scanJob.processed }} · 成功 {{ scanJob.succeeded }}</span>
        <span v-if="scanJob.last_success_watermark">
          成功水位 {{ scanJob.last_success_watermark }}
        </span>
        <span v-if="scanJob.error_code" class="error-text">{{ scanJob.error_code }}</span>
      </div>
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="5" animated />
      <el-empty v-else-if="!rows.length" description="当前筛选没有关键词命中" />
      <el-table v-else :data="rows" stripe>
        <el-table-column label="序号" prop="hit_seq" width="80" />
        <el-table-column label="规则" min-width="170">
          <template #default="{ row }">
            <code>{{ shortId(row.rule_id) }}</code>
            <span> v{{ row.rule_version }}</span>
          </template>
        </el-table-column>
        <el-table-column label="会话" min-width="170">
          <template #default="{ row }">
            <code>{{ shortId(row.conversation_id) }}</code>
          </template>
        </el-table-column>
        <el-table-column
          v-if="canReadContent"
          prop="body_preview"
          label="正文预览"
          min-width="240"
          show-overflow-tooltip
        />
        <el-table-column prop="matched_at" label="命中时间" min-width="180" />
      </el-table>
      <div v-if="nextCursor" class="quick-reply-load-more">
        <el-button @click="load(false)">加载更多命中</el-button>
      </div>
    </el-card>

    <el-dialog v-model="scanDialogOpen" title="本地关键词扫描" width="560px">
      <el-form label-position="top" @submit.prevent="submitScan">
        <el-form-item label="扫描模式">
          <el-select v-model="scanMode" aria-label="扫描模式">
            <el-option label="明确时间范围" value="range" />
            <el-option label="从成功水位补齐" value="gap_fill" />
          </el-select>
        </el-form-item>
        <el-form-item label="开始时间" required>
          <el-input
            v-model="scanStart"
            type="datetime-local"
            step="1"
            aria-label="扫描开始时间"
          />
        </el-form-item>
        <el-form-item label="结束时间" required>
          <el-input
            v-model="scanEnd"
            type="datetime-local"
            step="1"
            aria-label="扫描结束时间"
          />
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          title="单次范围最长 24 小时；Job 使用当前启用规则的版本快照。"
        />
      </el-form>
      <template #footer>
        <el-button @click="scanDialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="scanSubmitting" @click="submitScan">
          提交扫描
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>
