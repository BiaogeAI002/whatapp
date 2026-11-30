<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ApiError } from '@wa/api-client'
import {
  ANALYTICS_DIMENSIONS,
  ANALYTICS_RANGES,
  analyticsMockEnabled,
  createUnavailableAnalyticsAdapter,
  type AnalyticsAdapter,
  type AnalyticsDimension,
  type AnalyticsOverview,
  type AnalyticsRange,
} from '../analyticsAdapter'

const props = defineProps<{ adapter?: AnalyticsAdapter }>()
const adapter = ref<AnalyticsAdapter | undefined>(props.adapter)
const mode = computed(() => adapter.value?.mode ?? 'unavailable')

const range = ref<AnalyticsRange>('week')
const dimension = ref<AnalyticsDimension>('date')
const overview = ref<AnalyticsOverview>()
const error = ref('')
const loading = ref(false)
let latestRequest = 0

const isEmpty = computed(
  () =>
    overview.value !== undefined &&
    overview.value.values === null &&
    overview.value.dimensions.length === 0,
)

function describe(caught: unknown) {
  if (caught instanceof ApiError) {
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
      caught.traceId ? ` · trace_id=${caught.traceId}` : ''
    }`
  }
  return caught instanceof Error ? caught.message : '分析数据读取失败，请重试。'
}

function metric(value: number | null | undefined) {
  return value === null || value === undefined ? '不可计算' : value.toLocaleString('zh-CN')
}

/** 默认不接任何数据源；只有 dev + 显式开关才动态载入本地演示 transport。 */
async function resolveAdapter(): Promise<AnalyticsAdapter> {
  if (props.adapter) return props.adapter
  if (analyticsMockEnabled()) {
    const { createMockAnalyticsAdapter } = await import('../analyticsAdapter.mock')
    return createMockAnalyticsAdapter()
  }
  return createUnavailableAnalyticsAdapter()
}

async function load() {
  if (!adapter.value) adapter.value = await resolveAdapter()
  // 未接入时不发请求、不渲染指标，只显示明确的「未接入」。
  if (mode.value === 'unavailable') {
    error.value = ''
    overview.value = undefined
    return
  }
  // 快速切换范围/维度时，只有最后一次请求能落库，旧响应不能覆盖新结果。
  const requestId = ++latestRequest
  loading.value = true
  error.value = ''
  overview.value = undefined
  try {
    const result = await adapter.value.fetchAnalytics({ range: range.value, dimension: dimension.value })
    if (requestId !== latestRequest) return
    overview.value = result
  } catch (caught) {
    if (requestId !== latestRequest) return
    error.value = describe(caught)
  } finally {
    if (requestId === latestRequest) loading.value = false
  }
}

watch([range, dimension], () => void load())
onMounted(() => void load())
</script>

<template>
  <section class="workspace-page analytics-dashboard">
    <div class="page-heading">
      <div>
        <h1>分析看板</h1>
        <p>按日/周/月聚合访问与咨询指标；维度固定白名单，数值缺失显示不可计算，不补零。</p>
      </div>
      <el-tag effect="plain">F15 · API15 {{ mode === 'mock' ? '本地 mock（非真实数据）' : mode === 'live' ? '已接入' : '未接入' }}</el-tag>
    </div>

    <div class="analytics-filters">
      <el-radio-group v-model="range" aria-label="时间范围">
        <el-radio-button v-for="item in ANALYTICS_RANGES" :key="item.value" :value="item.value">
          {{ item.label }}
        </el-radio-button>
      </el-radio-group>
      <el-select v-model="dimension" aria-label="统计维度" style="width: 160px">
        <el-option v-for="item in ANALYTICS_DIMENSIONS" :key="item.value" :label="item.label" :value="item.value" />
      </el-select>
    </div>

    <el-alert
      v-if="mode === 'unavailable'"
      class="analytics-not-connected"
      type="info"
      :closable="false"
      title="API15 分析接口尚未接入"
      description="契约冻结并接入真实 client 前，本页不展示任何指标数据。"
    />

    <el-alert
      v-else-if="mode === 'mock'"
      class="analytics-mock"
      type="warning"
      :closable="false"
      title="本地 mock 数据"
      description="仅开发环境显式开关下启用，数值不代表任何真实指标。"
    />

    <div v-if="loading" class="analytics-loading" aria-busy="true">
      <el-skeleton :rows="4" animated />
    </div>

    <el-alert v-else-if="error" class="analytics-error" type="error" :title="error" :closable="false" />

    <el-empty v-else-if="isEmpty" class="analytics-empty" description="所选范围内暂无分析数据" />

    <template v-else-if="overview">
      <dl class="analytics-metrics">
        <div><dt>浏览量</dt><dd>{{ metric(overview.values?.page_views) }}</dd></div>
        <div><dt>独立访客</dt><dd>{{ metric(overview.values?.unique_visitors) }}</dd></div>
        <div><dt>咨询数</dt><dd>{{ metric(overview.values?.conversations) }}</dd></div>
      </dl>
      <p class="analytics-source">
        定义版本 {{ overview.definitions_version }} · {{ overview.from }} 至 {{ overview.to }}（{{ overview.timezone }}）
      </p>
      <el-table :data="overview.dimensions" class="analytics-table" row-key="value">
        <el-table-column prop="value" :label="ANALYTICS_DIMENSIONS.find(item => item.value === dimension)?.label ?? '维度'" />
        <el-table-column label="浏览量"><template #default="{ row }">{{ metric(row.values.page_views) }}</template></el-table-column>
        <el-table-column label="独立访客"><template #default="{ row }">{{ metric(row.values.unique_visitors) }}</template></el-table-column>
        <el-table-column label="咨询数"><template #default="{ row }">{{ metric(row.values.conversations) }}</template></el-table-column>
      </el-table>
    </template>
  </section>
</template>

<style scoped>
.analytics-filters { display: flex; gap: 12px; align-items: center; margin: 16px 0; flex-wrap: wrap; }
.analytics-metrics { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin: 0; }
.analytics-metrics div { border: 1px solid var(--el-border-color); border-radius: 8px; padding: 16px; }
.analytics-metrics dt { color: var(--el-text-color-secondary); font-size: 13px; }
.analytics-metrics dd { margin: 8px 0 0; font-size: 24px; font-weight: 600; }
.analytics-source { color: var(--el-text-color-secondary); font-size: 13px; margin: 12px 0; }
</style>
