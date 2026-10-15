<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { analyticsDemo, buildTrendSegments, type ExportStatus, type VisitRecord } from '../analyticsDemo'
import { pages } from '../catalog'

const route = useRoute()
const store = analyticsDemo
const page = computed(() => pages.find(item => item.path === route.path)!)
const mode = computed(() => route.path === '/visit-records' ? 'visits' : route.path === '/pivot' ? 'pivot' : 'overview')
const state = ref('data')
const filters = reactive({ template: '', device: '', source: '' })
const visitFilters = reactive({ query: '', device: '', source: '' })
const pivot = reactive({ rowDimension: 'device', columnDimension: 'source', metric: 'pageViews' })
const detail = ref<VisitRecord>()
const summary = computed(() => store.summary(filters))
const trend = computed(() => store.trend(filters))
const distribution = computed(() => store.distribution(filters))
const visits = computed(() => state.value === 'empty' ? [] : store.filterVisits(visitFilters))
const pivotResult = computed(() => pivot.rowDimension === pivot.columnDimension ? undefined : store.buildPivot(pivot))
const trendPoints = computed(() => {
  const available = trend.value.filter(point => point.value !== null)
  const max = Math.max(...available.map(point => point.value ?? 0), 1)
  return trend.value.map((point, index) => ({ ...point, x: 34 + index * (450 / Math.max(trend.value.length - 1, 1)), y: point.value === null ? null : 158 - (point.value / max) * 118 }))
})
const trendSegments = computed(() => buildTrendSegments(trendPoints.value))
const maxDistribution = computed(() => Math.max(...distribution.value.map(item => item.value ?? 0), 1))
const templates = computed(() => [...new Set(store.daily.map(item => item.template))])
const dimensions = [{ value: 'date', label: '日期' }, { value: 'device', label: '设备' }, { value: 'source', label: '来源' }, { value: 'template', label: '模板' }]
const metrics = [{ value: 'pageViews', label: '浏览量' }, { value: 'uniqueVisitors', label: '独立访客' }, { value: 'conversations', label: '咨询数' }]

watch(() => route.path, () => { state.value = 'data'; detail.value = undefined })
function format(value: number | null, suffix = '') { return value === null ? '不可计算' : `${value}${suffix}` }
function sourceLabel(source: string) { return ({ direct: '直接或未知', referral: '外部引荐', search: '搜索来源', social: '社交来源' } as Record<string, string>)[source] ?? source }
function deviceLabel(device: string) { return device === 'mobile' ? '手机' : '桌面' }
function metricLabel(metric: string) { return metrics.find(item => item.value === metric)?.label ?? metric }
function statusLabel(status: ExportStatus) { return ({ queued: '等待中', running: '处理中', completed: '已完成', failed: '失败', cancelled: '已取消' } as const)[status] }
function statusType(status: ExportStatus) { return status === 'completed' ? 'success' : status === 'failed' ? 'danger' : status === 'cancelled' ? 'info' : 'warning' }
function createExport() {
  const dataset = mode.value === 'visits' ? '访问明细' : mode.value === 'pivot' ? '数据透视' : '分析概览'
  store.createExport(dataset)
  ElMessage.success('已创建本地导出任务')
}
function advance(id: string) { try { store.advanceExport(id) } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '任务无法推进') } }
function cancel(id: string) { try { store.cancelExport(id) } catch (error) { ElMessage.warning(error instanceof Error ? error.message : '任务无法取消') } }
function clearOverviewFilters() { Object.assign(filters, { template: '', device: '', source: '' }) }
function clearVisitFilters() { Object.assign(visitFilters, { query: '', device: '', source: '' }) }
</script>

<template>
  <section class="workspace-page analytics-page">
    <div class="page-heading"><div><h1>{{ page.title }}</h1><p>{{ page.description }}</p></div><el-tag effect="plain">F15 · 前端演示</el-tag></div>
    <el-alert title="所有指标和访问记录均为虚构演示；真实统计只处理已获同意且在保留窗口内的数据。" type="info" :closable="false" show-icon />

    <el-card shadow="never" class="query-card analytics-toolbar">
      <div v-if="mode === 'overview'" class="resource-toolbar">
        <el-select v-model="filters.template" aria-label="模板筛选" placeholder="全部模板" clearable><el-option v-for="item in templates" :key="item" :label="item" :value="item" /></el-select>
        <el-select v-model="filters.device" aria-label="设备筛选" placeholder="全部设备" clearable><el-option label="桌面" value="desktop" /><el-option label="手机" value="mobile" /></el-select>
        <el-select v-model="filters.source" aria-label="来源筛选" placeholder="全部来源" clearable><el-option label="直接或未知" value="direct" /><el-option label="外部引荐" value="referral" /><el-option label="搜索来源" value="search" /><el-option label="社交来源（无数据）" value="social" /></el-select>
        <el-button @click="clearOverviewFilters">重置</el-button>
      </div>
      <div v-else-if="mode === 'visits'" class="resource-toolbar">
        <el-input v-model="visitFilters.query" aria-label="搜索访问明细" placeholder="搜索路径、模板、网段或来源" clearable />
        <el-select v-model="visitFilters.device" aria-label="访问设备筛选" placeholder="全部设备" clearable><el-option label="桌面" value="desktop" /><el-option label="手机" value="mobile" /></el-select>
        <el-select v-model="visitFilters.source" aria-label="访问来源筛选" placeholder="全部来源" clearable><el-option label="直接或未知" value="direct" /><el-option label="外部引荐" value="referral" /><el-option label="搜索来源" value="search" /></el-select>
        <el-button @click="clearVisitFilters">重置</el-button>
      </div>
      <div v-else class="pivot-controls">
        <el-form-item label="行维度"><el-select v-model="pivot.rowDimension"><el-option v-for="item in dimensions" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
        <el-form-item label="列维度"><el-select v-model="pivot.columnDimension"><el-option v-for="item in dimensions" :key="item.value" :label="item.label" :value="item.value" :disabled="item.value === pivot.rowDimension" /></el-select></el-form-item>
        <el-form-item label="指标"><el-select v-model="pivot.metric"><el-option v-for="item in metrics" :key="item.value" :label="item.label" :value="item.value" /></el-select></el-form-item>
      </div>
      <div class="analytics-state-actions"><el-select v-model="state" aria-label="预览分析页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select><el-button type="primary" @click="createExport">创建导出任务</el-button></div>
    </el-card>

    <el-skeleton v-if="state === 'loading'" :rows="9" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="分析数据读取失败（演示）" sub-title="筛选条件已保留，可以重试本地示例。"><template #extra><el-button type="primary" @click="state = 'data'">重试</el-button></template></el-result>
    <el-empty v-else-if="state === 'empty'" description="当前范围没有可计算数据"><el-button @click="state = 'data'">查看示例数据</el-button></el-empty>

    <template v-else-if="mode === 'overview'">
      <div class="analytics-kpis">
        <el-card v-for="item in [{label:'浏览量',value:format(summary.pageViews)},{label:'独立访客',value:format(summary.uniqueVisitors)},{label:'本站咨询',value:format(summary.conversations)},{label:'访客转咨询',value:format(summary.conversionRate,'%')}]" :key="item.label" shadow="never"><span>{{ item.label }}</span><strong>{{ item.value }}</strong><small>虚构演示口径</small></el-card>
      </div>
      <div class="analytics-charts">
        <el-card shadow="never" class="trend-card"><template #header><div class="market-section-heading"><h2>浏览趋势</h2><span>按日浏览量</span></div></template>
          <figure class="trend-figure"><svg viewBox="0 0 520 190" role="img" aria-labelledby="trend-chart-title trend-chart-description"><title id="trend-chart-title">按日浏览量趋势</title><desc id="trend-chart-description">对应数据同时列在图表下方表格中。</desc><line x1="34" y1="158" x2="484" y2="158" /><polyline v-for="segment in trendSegments" :key="segment" :points="segment" /><g v-for="point in trendPoints" :key="point.date"><circle v-if="point.y !== null" :cx="point.x" :cy="point.y" r="4" /><text :x="point.x" y="178" text-anchor="middle">{{ point.date }}</text></g></svg><figcaption>筛选后无数据的日期不连线，也不显示为 0。</figcaption></figure>
          <div class="chart-table-wrapper"><table><caption>浏览趋势数据</caption><thead><tr><th scope="col">日期</th><th scope="col">浏览量</th></tr></thead><tbody><tr v-for="point in trend" :key="point.date"><th scope="row">{{ point.date }}</th><td>{{ format(point.value) }}</td></tr></tbody></table></div>
        </el-card>
        <el-card shadow="never" class="source-card"><template #header><div class="market-section-heading"><h2>来源分布</h2><span>按浏览量</span></div></template><div class="source-bars"><div v-for="item in distribution" :key="item.source"><div><span>{{ sourceLabel(item.source) }}</span><strong>{{ format(item.value) }}</strong></div><progress :value="item.value ?? 0" :max="maxDistribution" :aria-label="`${sourceLabel(item.source)}浏览量`" /></div></div><el-alert title="来源为客户端声明的 origin，仅用于统计，不用于授权或身份识别。" type="info" :closable="false" /></el-card>
      </div>
    </template>

    <el-card v-else-if="mode === 'visits'" shadow="never" class="visit-table-card">
      <template #header><div class="market-section-heading"><h2>访问明细</h2><span>{{ visits.length }} 条脱敏示例</span></div></template>
      <el-empty v-if="!visits.length" description="没有匹配的访问记录" />
      <el-table v-else :data="visits" stripe><el-table-column prop="visitedAt" label="访问时间" min-width="155" /><el-table-column prop="path" label="页面路径" min-width="110" /><el-table-column prop="template" label="页面模板" min-width="125" /><el-table-column label="设备" width="90"><template #default="{ row }">{{ deviceLabel(row.device) }}</template></el-table-column><el-table-column label="来源" min-width="120"><template #default="{ row }">{{ sourceLabel(row.source) }}</template></el-table-column><el-table-column prop="network" label="脱敏网段" min-width="155" /><el-table-column prop="referrer" label="来源 Origin" min-width="190" show-overflow-tooltip /><el-table-column label="操作" width="80" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="detail = row">详情</el-button></template></el-table-column></el-table>
    </el-card>

    <el-card v-else shadow="never" class="pivot-card">
      <template #header><div class="market-section-heading"><h2>透视结果</h2><span>{{ metricLabel(pivot.metric) }}</span></div></template>
      <el-alert v-if="!pivotResult" title="行维度和列维度必须不同" type="warning" :closable="false" />
      <div v-else class="pivot-table-wrapper"><table><caption>{{ metricLabel(pivot.metric) }}透视矩阵</caption><thead><tr><th scope="col">{{ dimensions.find(item => item.value === pivot.rowDimension)?.label }}</th><th v-for="column in pivotResult.columns" :key="column" scope="col">{{ column }}</th></tr></thead><tbody><tr v-for="row in pivotResult.rows" :key="row.label"><th scope="row">{{ row.label }}</th><td v-for="(value,index) in row.values" :key="pivotResult.columns[index]">{{ format(value) }}</td></tr></tbody></table></div>
    </el-card>

    <el-card shadow="never" class="export-jobs-card">
      <template #header><div class="market-section-heading"><h2>导出任务</h2><span>真实文件下载等待 API15/API20</span></div></template>
      <div class="export-job-list"><article v-for="job in store.exports" :key="job.id"><div><strong>{{ job.dataset }}</strong><span>{{ job.createdAt }}</span></div><el-progress :percentage="job.progress" :status="job.status === 'completed' ? 'success' : undefined" /><el-tag :type="statusType(job.status)" effect="plain">{{ statusLabel(job.status) }}</el-tag><div class="export-actions"><el-button v-if="job.status === 'queued' || job.status === 'running'" link type="primary" @click="advance(job.id)">推进演示</el-button><el-button v-if="job.status === 'queued' || job.status === 'running'" link type="danger" @click="cancel(job.id)">取消</el-button><span v-if="job.status === 'completed'">文件入口待接入</span></div></article></div>
    </el-card>

    <el-drawer :model-value="!!detail" title="访问记录详情" size="min(520px, 95vw)" @close="detail = undefined"><el-descriptions v-if="detail" :column="1" border><el-descriptions-item label="访问时间">{{ detail.visitedAt }}</el-descriptions-item><el-descriptions-item label="路径">{{ detail.path }}</el-descriptions-item><el-descriptions-item label="模板">{{ detail.template }}</el-descriptions-item><el-descriptions-item label="设备">{{ deviceLabel(detail.device) }}</el-descriptions-item><el-descriptions-item label="来源">{{ sourceLabel(detail.source) }}</el-descriptions-item><el-descriptions-item label="脱敏网段">{{ detail.network }}</el-descriptions-item><el-descriptions-item label="来源 Origin">{{ detail.referrer }}</el-descriptions-item><el-descriptions-item label="分析同意">{{ detail.analyticsConsent === 'granted' ? '已同意' : '未同意，不展示分析画像' }}</el-descriptions-item></el-descriptions></el-drawer>
  </section>
</template>
