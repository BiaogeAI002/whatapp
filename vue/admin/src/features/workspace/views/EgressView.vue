<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { operationsDemo, type EgressCheckJob, type EgressProfile } from '../operationsDemo'

const store = operationsDemo
const state = ref<'data' | 'loading' | 'error'>('data')
const createOpen = ref(false)
const checkOpen = ref(false)
const checkProfile = ref<EgressProfile>()
const profileDraft = reactive({ name: '', approvedEndpointId: 'endpoint-direct', note: '', secretInput: '' })
const checkDraft = reactive({ targetId: 'target-provider-health' })
const summary = computed(() => store.egressSummary())
const selectedEndpoint = computed(() => store.approvedEndpoints.find(item => item.id === profileDraft.approvedEndpointId))

function openCreate() { Object.assign(profileDraft, { name: '', approvedEndpointId: 'endpoint-direct', note: '', secretInput: '' }); createOpen.value = true }
function createProfile() { try { store.createEgressProfile(profileDraft); profileDraft.secretInput = ''; createOpen.value = false; ElMessage.success('已创建本地出口配置，尚未连接真实网络') } catch (error) { ElMessage.warning(message(error)) } }
function toggleProfile(profile: EgressProfile, enabled: boolean) { try { store.toggleEgressProfile(profile.id, enabled, profile.version); ElMessage.success('已更新本地启用状态') } catch (error) { ElMessage.warning(message(error)) } }
function changeProfileEnabled(profile: EgressProfile, value: unknown) { toggleProfile(profile, Boolean(value)) }
function openCheck(profile: EgressProfile) { checkProfile.value = profile; checkDraft.targetId = store.approvedTargets[0]?.id ?? ''; checkOpen.value = true }
function createCheck() { if (!checkProfile.value) return; try { store.createEgressCheck(checkProfile.value.id, checkDraft.targetId); checkOpen.value = false; ElMessage.success('已创建本地健康检查任务') } catch (error) { ElMessage.warning(message(error)) } }
function advance(job: EgressCheckJob) { try { store.advanceEgressCheck(job.id); ElMessage.success('已推进检查任务演示状态') } catch (error) { ElMessage.warning(message(error)) } }
function statusLabel(job: EgressCheckJob) { return job.status === 'queued' ? '等待中' : job.status === 'running' ? '检查中' : job.result === 'healthy' ? '健康' : '异常' }
function statusType(job: EgressCheckJob) { return job.status === 'completed' ? (job.result === 'healthy' ? 'success' : 'danger') : job.status === 'running' ? 'warning' : 'info' }
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page egress-page">
    <div class="page-heading"><div><h1>受控网络出口</h1><p>出口配置只能引用批准目录；健康检查只能访问固定目标。</p></div><el-tag effect="plain">F18 · 条件功能</el-tag></div>
    <el-alert title="DEC07 尚未确认：本页不会建立代理连接或发起真实网络请求。" type="warning" :closable="false" show-icon />
    <div class="egress-kpis" aria-label="受控出口使用统计"><el-card shadow="never"><span>检查调用</span><strong>{{ summary.total }}</strong><small>本地虚构用量</small></el-card><el-card shadow="never"><span>成功</span><strong>{{ summary.succeeded }}</strong><small>固定目标检查</small></el-card><el-card shadow="never"><span>失败</span><strong>{{ summary.failed }}</strong><small>不代表供应商收入</small></el-card><el-card shadow="never"><span>成功率</span><strong>{{ summary.successRate }}%</strong><small>演示统计口径</small></el-card></div>
    <el-card shadow="never" class="operations-toolbar"><div><strong>页面状态</strong><span>预览加载、失败和正常状态</span></div><el-select v-model="state" aria-label="预览受控出口页面状态"><el-option label="示例数据" value="data" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select><el-button type="primary" @click="openCreate">新增出口配置</el-button></el-card>
    <el-skeleton v-if="state === 'loading'" :rows="9" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="出口配置读取失败（演示）" sub-title="真实重试接口将在 API18 接入后实现。"><template #extra><el-button type="primary" @click="state = 'data'">返回示例数据</el-button></template></el-result>
    <template v-else>
      <el-card shadow="never" class="egress-profiles-card"><template #header><div class="market-section-heading"><h2>出口配置</h2><span>{{ store.egressProfiles.length }} 个本地配置</span></div></template><el-table :data="store.egressProfiles" stripe><el-table-column label="配置" min-width="170"><template #default="{ row }"><strong>{{ row.name }}</strong><small class="table-secondary">{{ row.note || '无备注' }}</small></template></el-table-column><el-table-column prop="endpointLabel" label="批准端点" min-width="170" /><el-table-column label="类型 / 区域" width="125"><template #default="{ row }">{{ row.kind }} · {{ row.country }}</template></el-table-column><el-table-column prop="provider" label="提供方" min-width="135" /><el-table-column label="秘密" width="95"><template #default="{ row }"><el-tag :type="row.secretConfigured ? 'success' : 'info'" effect="plain">{{ row.secretConfigured ? '已配置' : '无需配置' }}</el-tag></template></el-table-column><el-table-column label="启用" width="90"><template #default="{ row }"><el-switch :model-value="row.enabled" :aria-label="`${row.name}启用状态`" @change="changeProfileEnabled(row, $event)" /></template></el-table-column><el-table-column label="操作" width="120"><template #default="{ row }"><el-button link type="primary" @click="openCheck(row)">健康检查</el-button></template></el-table-column></el-table></el-card>
      <div class="egress-lower-grid"><el-card shadow="never"><template #header><div class="market-section-heading"><h2>批准端点目录</h2><span>只读白名单</span></div></template><div class="approved-endpoint-list"><article v-for="endpoint in store.approvedEndpoints" :key="endpoint.id"><div><strong>{{ endpoint.label }}</strong><span>{{ endpoint.provider }} · {{ endpoint.country }}</span></div><el-tag effect="plain">{{ endpoint.kind }}</el-tag><small>{{ endpoint.requiresSecret ? '需要秘密写入' : '无需秘密' }}</small></article></div></el-card><el-card shadow="never"><template #header><div class="market-section-heading"><h2>检查任务</h2><span>queued → running → completed</span></div></template><el-empty v-if="!store.egressChecks.length" description="尚无本地检查任务" /><div v-else class="egress-check-list" aria-live="polite"><article v-for="job in store.egressChecks" :key="job.id"><div><strong>{{ job.targetLabel }}</strong><span>{{ store.egressProfiles.find(item => item.id === job.profileId)?.name }}</span></div><el-tag :type="statusType(job)" effect="plain">{{ statusLabel(job) }}</el-tag><span>{{ job.durationMs ? `${job.durationMs} ms` : job.createdAt }}</span><el-button v-if="job.status !== 'completed'" link type="primary" @click="advance(job)">推进演示</el-button><small v-else>终态只读</small></article></div></el-card></div>
    </template>
    <el-dialog v-model="createOpen" title="新增受控出口配置" width="min(560px, 94vw)"><el-alert title="不提供 URL、主机或端口输入；只能选择平台批准端点。" type="info" :closable="false" /><el-form label-position="top" class="dialog-form"><el-form-item label="配置名称" required><el-input v-model="profileDraft.name" maxlength="80" /></el-form-item><el-form-item label="批准端点" required><el-select v-model="profileDraft.approvedEndpointId"><el-option v-for="endpoint in store.approvedEndpoints" :key="endpoint.id" :label="`${endpoint.label} · ${endpoint.kind}`" :value="endpoint.id" /></el-select></el-form-item><el-form-item v-if="selectedEndpoint?.requiresSecret" label="秘密写入" required><el-input v-model="profileDraft.secretInput" type="password" autocomplete="new-password" show-password /><small>仅转换为“已配置”状态，不保留或回显输入原文。</small></el-form-item><el-form-item label="备注"><el-input v-model="profileDraft.note" type="textarea" maxlength="160" show-word-limit /></el-form-item></el-form><template #footer><el-button @click="createOpen = false; profileDraft.secretInput = ''">取消</el-button><el-button type="primary" @click="createProfile">创建本地配置</el-button></template></el-dialog>
    <el-dialog v-model="checkOpen" title="创建固定目标健康检查" width="min(520px, 94vw)"><p>出口配置：{{ checkProfile?.name }}</p><el-form label-position="top"><el-form-item label="批准检查目标" required><el-select v-model="checkDraft.targetId"><el-option v-for="target in store.approvedTargets" :key="target.id" :label="`${target.label} · ${target.purpose}`" :value="target.id" /></el-select></el-form-item></el-form><el-alert title="页面不接受任意 URL，任务也不会发起真实请求。" type="warning" :closable="false" /><template #footer><el-button @click="checkOpen = false">取消</el-button><el-button type="primary" @click="createCheck">创建检查任务</el-button></template></el-dialog>
  </section>
</template>
