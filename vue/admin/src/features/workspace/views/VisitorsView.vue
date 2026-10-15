<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { pages } from '../catalog'
import { visitorDemo, type InvitationStatus, type VisitorSession } from '../visitorDemo'

const store = visitorDemo
const page = pages.find(item => item.id === 'visitors')!
const referenceNow = '2026-10-15T18:00:00.000Z'
const filters = reactive({ query: '', presence: '', publicationId: '' })
const state = ref('data')
const detailId = ref('')
const action = ref<'invite' | 'terminate' | ''>('')
const actionVisitor = ref<VisitorSession>()
const expectedVersion = ref(0)
const reason = ref('用户请求关闭本站会话')

const summary = computed(() => store.summary(referenceNow))
const visitors = computed(() => state.value === 'empty' ? [] : store.filterVisitors(filters, referenceNow))
const detail = computed(() => detailId.value ? store.detail(detailId.value, referenceNow) : undefined)
const publications = computed(() => [...new Map(store.visitors.map(visitor => [visitor.publicationId, visitor.publicationName])).entries()].map(([id, name]) => ({ id, name })))
const monitoringEnabled = computed({ get: () => store.monitoring.enabled, set: value => store.setMonitoring(value) })

function presenceLabel(visitorId: string) { return store.presenceOf(visitorId, referenceNow) === 'online' ? '在线' : '离线' }
function presenceType(visitorId: string) { return store.presenceOf(visitorId, referenceNow) === 'online' ? 'success' : 'info' }
function invitationLabel(status: InvitationStatus) { return ({ pending: '等待访客决定', accepted: '访客已接受', rejected: '访客已拒绝', cancelled: '会话终止，已取消' } as const)[status] }
function invitationType(status: InvitationStatus) { return status === 'accepted' ? 'success' : status === 'pending' ? 'warning' : 'info' }
function formatTime(value: string) { return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }).format(new Date(value)) }
function duration(visitor: VisitorSession) {
  const minutes = Math.max(0, Math.floor((new Date(referenceNow).getTime() - new Date(visitor.startedAt).getTime()) / 60_000))
  return minutes >= 60 ? `${Math.floor(minutes / 60)} 小时 ${minutes % 60} 分` : `${minutes} 分钟`
}
function clearFilters() { Object.assign(filters, { query: '', presence: '', publicationId: '' }) }
function refresh() { try { store.refreshMonitoring(); ElMessage.success('已刷新本地访客快照') } catch (error) { ElMessage.warning(message(error)) } }
function openAction(next: 'invite' | 'terminate', visitor: VisitorSession) {
  action.value = next
  actionVisitor.value = visitor
  expectedVersion.value = visitor.version
  reason.value = '用户请求关闭本站会话'
}
function closeAction() { action.value = ''; actionVisitor.value = undefined }
function confirmAction() {
  if (!actionVisitor.value) return
  try {
    if (action.value === 'invite') store.invite(actionVisitor.value.id)
    else store.terminate(actionVisitor.value.id, expectedVersion.value, reason.value)
    ElMessage.success(action.value === 'invite' ? '已创建本站客服邀请' : '已终止本站访客会话')
    closeAction()
  } catch (error) { ElMessage.warning(message(error)) }
}
function resolveInvitation(id: string, decision: 'accepted' | 'rejected') {
  try { store.resolveInvitation(id, decision); ElMessage.success(decision === 'accepted' ? '已模拟访客接受' : '已模拟访客拒绝') } catch (error) { ElMessage.warning(message(error)) }
}
async function copyDetail() {
  if (!detail.value) return
  try {
    await globalThis.navigator.clipboard.writeText(store.copyableDetails(detail.value.id, referenceNow))
    ElMessage.success('已复制允许展示的脱敏字段')
  } catch { ElMessage.warning('剪贴板写入失败，未复制任何内容') }
}
function message(error: unknown) { return error instanceof Error ? error.message : '操作失败' }
</script>

<template>
  <section class="workspace-page visitors-page">
    <div class="page-heading"><div><h1>{{ page.title }}</h1><p>{{ page.description }}</p></div><el-tag effect="plain">F16 · 前端演示</el-tag></div>
    <el-alert title="在线状态按本站访客会话去重；关闭管理端实时订阅不会中断访客，也不会远程控制访客设备。" type="info" :closable="false" show-icon />

    <el-card shadow="never" class="query-card visitor-toolbar-card">
      <div class="visitor-toolbar">
        <el-input v-model="filters.query" aria-label="搜索实时访客" placeholder="搜索会话、页面、站点或脱敏网段" clearable />
        <el-select v-model="filters.presence" aria-label="访客在线状态筛选" placeholder="全部状态" clearable><el-option label="在线" value="online" /><el-option label="离线" value="offline" /></el-select>
        <el-select v-model="filters.publicationId" aria-label="发布站点筛选" placeholder="全部站点" clearable><el-option v-for="item in publications" :key="item.id" :label="item.name" :value="item.id" /></el-select>
        <el-button @click="clearFilters">重置</el-button>
      </div>
      <div class="visitor-monitoring">
        <span>管理端实时订阅</span><el-switch v-model="monitoringEnabled" aria-label="管理端实时订阅" />
        <el-tag :type="store.monitoring.transport === 'connected' ? 'success' : 'info'" effect="plain">{{ store.monitoring.transport === 'connected' ? '已连接' : '已暂停' }}</el-tag>
        <el-button :disabled="!store.monitoring.enabled" @click="refresh">刷新快照</el-button>
        <el-select v-model="state" aria-label="预览实时访客页面状态"><el-option label="示例数据" value="data" /><el-option label="空状态" value="empty" /><el-option label="加载状态" value="loading" /><el-option label="失败状态" value="error" /></el-select>
      </div>
    </el-card>

    <div class="visitor-kpis">
      <el-card shadow="never"><span>在线访客</span><strong>{{ summary.online }}</strong><small>按会话去重</small></el-card>
      <el-card shadow="never"><span>离线访客</span><strong>{{ summary.offline }}</strong><small>心跳超过 60 秒</small></el-card>
      <el-card shadow="never"><span>本站连接异常</span><strong>{{ summary.abnormal }}</strong><small>不是设备异常</small></el-card>
      <el-card shadow="never"><span>有效标签页</span><strong>{{ summary.activeTabs }}</strong><small>不作为 UV</small></el-card>
    </div>

    <el-skeleton v-if="state === 'loading'" :rows="9" animated />
    <el-result v-else-if="state === 'error'" icon="error" title="实时访客快照读取失败（演示）" sub-title="管理端订阅状态与访客在线状态相互独立。"><template #extra><el-button type="primary" @click="state = 'data'">重试</el-button></template></el-result>
    <template v-else>
      <div class="visitor-grid">
        <el-card shadow="never" class="visitor-table-card">
          <template #header><div class="market-section-heading"><h2>访客连接</h2><span>{{ visitors.length }} 个会话 · {{ store.monitoring.refreshedAt }}</span></div></template>
          <el-empty v-if="!visitors.length" description="当前范围没有访客会话"><el-button @click="state = 'data'; clearFilters()">查看示例数据</el-button></el-empty>
          <el-table v-else :data="visitors" stripe>
            <el-table-column label="访客" min-width="135"><template #default="{ row }"><strong>{{ row.label }}</strong><small class="table-secondary">{{ row.id }}</small></template></el-table-column>
            <el-table-column label="在线状态" width="100"><template #default="{ row }"><el-tag :type="presenceType(row.id)" effect="plain">{{ presenceLabel(row.id) }}</el-tag></template></el-table-column>
            <el-table-column label="当前页面" min-width="135"><template #default="{ row }">{{ row.currentPath }}<small class="table-secondary">{{ row.publicationName }}</small></template></el-table-column>
            <el-table-column label="设备" width="100"><template #default="{ row }">{{ row.analyticsConsent === 'granted' ? row.deviceType ?? '未采集' : '未获同意' }}</template></el-table-column>
            <el-table-column label="有效标签" width="95"><template #default="{ row }">{{ store.activeTabCount(row.id, referenceNow) }} / {{ row.tabs.length }}</template></el-table-column>
            <el-table-column label="最后心跳" min-width="145"><template #default="{ row }">{{ formatTime(row.lastSeenAt) }}</template></el-table-column>
            <el-table-column label="连接" width="90"><template #default="{ row }"><el-tag :type="row.connectionHealth === 'normal' ? 'success' : 'warning'" effect="plain">{{ row.connectionHealth === 'normal' ? '正常' : '本站异常' }}</el-tag></template></el-table-column>
            <el-table-column label="操作" width="210" fixed="right"><template #default="{ row }"><el-button link type="primary" @click="detailId = row.id">详情</el-button><el-button link type="primary" :disabled="presenceLabel(row.id) !== '在线' || row.status === 'terminated'" @click="openAction('invite', row)">邀请客服</el-button><el-button link type="danger" :disabled="row.status === 'terminated'" @click="openAction('terminate', row)">终止</el-button></template></el-table-column>
          </el-table>
        </el-card>

        <el-card shadow="never" class="visitor-summary-card">
          <template #header><div class="market-section-heading"><h2>在线口径</h2><span>F16.01</span></div></template>
          <div class="visitor-rule-list"><div><strong>会话去重</strong><p>同一访客多个标签页只计算一个在线访客。</p></div><div><strong>心跳窗口</strong><p>任一有效标签页在 60 秒内心跳，会话即为在线。</p></div><div><strong>管理订阅</strong><p>暂停只停止本页面刷新，不改变服务端心跳。</p></div><div><strong>画像边界</strong><p>未同意分析时，设备、地区和网段显示为不可用。</p></div></div>
        </el-card>
      </div>

      <el-card shadow="never" class="visitor-invitations-card">
        <template #header><div class="market-section-heading"><h2>客服邀请</h2><span>访客自主接受或拒绝</span></div></template>
        <el-empty v-if="!store.invitations.length" description="尚未创建本站客服邀请" />
        <div v-else class="visitor-invitation-list"><article v-for="item in store.invitations" :key="item.id"><div><strong>{{ store.visitors.find(visitor => visitor.id === item.visitorId)?.label }}</strong><span>{{ item.notice }}</span></div><span>{{ item.expiresAt }}</span><el-tag :type="invitationType(item.status)" effect="plain">{{ invitationLabel(item.status) }}</el-tag><div><el-button v-if="item.status === 'pending'" link type="primary" @click="resolveInvitation(item.id, 'accepted')">模拟接受</el-button><el-button v-if="item.status === 'pending'" link @click="resolveInvitation(item.id, 'rejected')">模拟拒绝</el-button></div></article></div>
      </el-card>
    </template>

    <el-drawer :model-value="!!detail" title="实时访客详情" size="min(600px, 95vw)" @close="detailId = ''">
      <template v-if="detail">
        <div class="visitor-detail-heading"><div><strong>{{ detail.label }}</strong><span>{{ detail.id }}</span></div><el-tag :type="detail.presence === 'online' ? 'success' : 'info'" effect="plain">{{ detail.presence === 'online' ? '在线' : '离线' }}</el-tag></div>
        <el-alert v-if="detail.analyticsConsent !== 'granted'" title="该访客未同意分析，不展示设备、地区、浏览器、来源或网络画像。" type="warning" :closable="false" show-icon />
        <el-descriptions :column="1" border class="visitor-descriptions"><el-descriptions-item label="当前页面">{{ detail.currentPath }}</el-descriptions-item><el-descriptions-item label="发布站点">{{ detail.publicationName }}</el-descriptions-item><el-descriptions-item label="会话时长">{{ duration(detail) }}</el-descriptions-item><el-descriptions-item label="最后心跳">{{ formatTime(detail.lastSeenAt) }}</el-descriptions-item><el-descriptions-item label="有效标签页">{{ detail.activeTabs }} / {{ detail.tabs.length }}</el-descriptions-item><el-descriptions-item label="设备">{{ detail.deviceType ?? '未采集或未获同意' }}</el-descriptions-item><el-descriptions-item label="浏览器">{{ detail.browserFamily ?? '未采集或未获同意' }}</el-descriptions-item><el-descriptions-item label="粗粒度地区">{{ detail.country ?? '未采集或未获同意' }}</el-descriptions-item><el-descriptions-item label="脱敏网段">{{ detail.network ?? '未采集或未获同意' }}</el-descriptions-item><el-descriptions-item label="来源 Origin">{{ detail.referrerOrigin ?? '直接、未知或未获同意' }}</el-descriptions-item></el-descriptions>
        <h3>标签页心跳</h3><div class="visitor-tab-list"><article v-for="tab in detail.tabs" :key="tab.id"><div><strong>{{ tab.id }}</strong><span>{{ tab.visible ? '前台标签页' : '后台标签页' }}</span></div><span>{{ formatTime(tab.lastSeenAt) }}</span><el-tag :type="tab.revoked ? 'danger' : 'info'" effect="plain">{{ tab.revoked ? '已撤销' : '有效凭据' }}</el-tag></article></div>
        <el-button class="visitor-copy-button" @click="copyDetail">复制允许字段</el-button>
      </template>
    </el-drawer>

    <el-dialog :model-value="!!action" :title="action === 'invite' ? '邀请本站客服' : '终止本站访客会话'" width="min(540px, 94vw)" @close="closeAction">
      <template v-if="actionVisitor"><p>访客：{{ actionVisitor.label }}（{{ actionVisitor.id }}）</p><el-alert v-if="action === 'invite'" title="邀请只显示在本站会话中，由访客自主接受或拒绝；不会远程弹窗或控制设备。" type="info" :closable="false" /><template v-else><el-alert title="终止只撤销本站会话及其标签页凭据，不会断开访客网络或控制其他网站。" type="warning" :closable="false" /><el-form-item label="终止原因" class="visitor-reason"><el-input v-model="reason" type="textarea" maxlength="160" show-word-limit /></el-form-item></template></template>
      <template #footer><el-button @click="closeAction">取消</el-button><el-button :type="action === 'terminate' ? 'danger' : 'primary'" @click="confirmAction">{{ action === 'invite' ? '创建邀请' : '终止本站会话' }}</el-button></template>
    </el-dialog>
  </section>
</template>
