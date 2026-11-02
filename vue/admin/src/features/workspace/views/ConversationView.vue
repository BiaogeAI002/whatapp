<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type MemberView,
  type VisitorConversationView,
  type VisitorMessageView,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'

const conversations = ref<VisitorConversationView[]>([])
const selectedId = ref<string>()
const selected = ref<VisitorConversationView>()
const messages = ref<VisitorMessageView[]>([])
const members = ref<MemberView[]>([])
const targetMemberId = ref<string>()
const draft = ref('')
const statusFilter = ref<VisitorConversationView['status']>()
const loading = ref(false)
const error = ref('')
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const currentMemberId = computed(() => authStore.session?.member?.id)
const canRead = computed(() => permissions.value.has('visitor_conversations.read'))
const canWrite = computed(() => permissions.value.has('visitor_conversations.write'))
const canAssign = computed(() => permissions.value.has('visitor_conversations.assign'))
const isAssignee = computed(() => Boolean(selected.value && selected.value.assignee_id === currentMemberId.value))
const latestMessage = computed(() => messages.value.at(-1))
const statusLabel: Record<VisitorConversationView['status'], string> = {
  open: '待接手',
  assigned: '处理中',
  waiting: '等访客',
  resolved: '已解决',
  closed: '已关闭',
}

function uuid(): string {
  return typeof globalThis.crypto !== 'undefined' && typeof globalThis.crypto.randomUUID === 'function'
    ? globalThis.crypto.randomUUID()
    : `${Date.now()}-${Math.random()}`
}

function showError(reason: unknown): void {
  error.value = reason instanceof ApiError
    ? `${reason.message} · trace_id ${reason.traceId ?? 'unavailable'}`
    : reason instanceof Error ? reason.message : '网站客服加载失败'
  ElMessage.error(error.value)
}

function replaceSelected(row: VisitorConversationView): void {
  selected.value = row
  const index = conversations.value.findIndex(item => item.id === row.id)
  if (index >= 0) conversations.value[index] = row
}

async function loadList(): Promise<void> {
  if (!canRead.value) return
  loading.value = true
  error.value = ''
  try {
    const response = await api.listVisitorConversations({ status: statusFilter.value, limit: 20 })
    conversations.value = response.data
    if (!selectedId.value && response.data[0]) await selectConversation(response.data[0])
  } catch (reason) {
    showError(reason)
  } finally {
    loading.value = false
  }
}

async function loadMembers(): Promise<void> {
  if (!permissions.value.has('members.read')) return
  try {
    const response = await api.listMembers({ limit: 100 })
    members.value = response.data.filter(member => member.status === 'active')
    targetMemberId.value = members.value.find(member => member.id !== currentMemberId.value)?.id
  } catch {
    members.value = []
  }
}

async function selectConversation(row: VisitorConversationView): Promise<void> {
  selectedId.value = row.id
  try {
    const [detail, history] = await Promise.all([
      api.getVisitorConversation(row.id),
      api.listVisitorMessages(row.id, { limit: 100 }),
    ])
    replaceSelected(detail.data)
    messages.value = history.data
  } catch (reason) {
    showError(reason)
  }
}

async function claim(): Promise<void> {
  if (!selected.value) return
  try {
    replaceSelected((await api.claimVisitorConversation(
      selected.value.id,
      selected.value.version,
    )).data)
    ElMessage.success('会话已接手')
  } catch (reason) {
    showError(reason)
  }
}

async function applyAction(action: 'wait' | 'resolve' | 'close'): Promise<void> {
  if (!selected.value) return
  try {
    const response = action === 'wait'
      ? await api.waitVisitorConversation(selected.value.id, selected.value.version)
      : action === 'resolve'
        ? await api.resolveVisitorConversation(selected.value.id, selected.value.version)
        : await api.closeVisitorConversation(selected.value.id, selected.value.version)
    replaceSelected(response.data)
  } catch (reason) {
    showError(reason)
  }
}

async function transfer(): Promise<void> {
  if (!selected.value || !targetMemberId.value) return
  try {
    await ElMessageBox.confirm('确认转交当前网站客服会话？', '转交会话')
    replaceSelected((await api.transferVisitorConversation(
      selected.value.id,
      { membership_id: targetMemberId.value },
      selected.value.version,
    )).data)
  } catch (reason) {
    if (reason !== 'cancel' && reason !== 'close') showError(reason)
  }
}

async function markRead(): Promise<void> {
  if (!selected.value || !latestMessage.value) return
  try {
    replaceSelected((await api.markVisitorConversationRead(
      selected.value.id,
      { message_id: latestMessage.value.id },
    )).data)
  } catch (reason) {
    showError(reason)
  }
}

async function hideBefore(): Promise<void> {
  if (!selected.value || !latestMessage.value) return
  try {
    await ElMessageBox.confirm('隐藏此前消息不会删除记录，也不会改变已读游标。', '隐藏此前')
    await api.hideVisitorMessages(selected.value.id, {
      message_id: latestMessage.value.id,
    })
    messages.value = []
  } catch (reason) {
    if (reason !== 'cancel' && reason !== 'close') showError(reason)
  }
}

async function send(): Promise<void> {
  if (!selected.value || !draft.value.trim()) return
  const text = draft.value.trim()
  draft.value = ''
  try {
    const response = await api.sendVisitorMessage(selected.value.id, {
      client_message_id: uuid(),
      text,
    })
    if (!messages.value.some(message => message.id === response.data.id)) {
      messages.value.push(response.data)
    }
    replaceSelected({
      ...selected.value,
      last_message_seq: response.data.seq,
      last_message_at: response.data.occurred_at,
      version: selected.value.version + 1,
    })
  } catch (reason) {
    draft.value = text
    showError(reason)
  }
}

onMounted(async () => {
  await authStore.initialize()
  await Promise.all([loadList(), loadMembers()])
})
</script>

<template>
  <section class="web-support-page">
    <div class="page-heading">
      <div><h1>网站客服</h1><p>站内访客会话、接手、转交、状态处理与成员独立已读。</p></div>
      <el-tag type="success">F07.01-A · connected</el-tag>
    </div>
    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
    <el-alert v-if="!canRead" title="当前成员缺少网站客服读取权限" type="warning" :closable="false" />
    <el-card v-else shadow="never" :body-style="{ padding: '0' }">
      <div class="support-grid">
        <aside class="conversation-list">
          <div class="list-toolbar">
            <el-select v-model="statusFilter" placeholder="全部状态" clearable aria-label="会话状态筛选" @change="loadList">
              <el-option v-for="(label, value) in statusLabel" :key="value" :label="label" :value="value" />
            </el-select>
            <el-button :loading="loading" @click="loadList">刷新</el-button>
          </div>
          <button v-for="row in conversations" :key="row.id" class="conversation-item" :class="{ selected: selectedId === row.id }" @click="selectConversation(row)">
            <span><strong>{{ row.visitor_label }}</strong><small>{{ statusLabel[row.status] }}</small></span>
            <el-badge v-if="row.unread_count" :value="row.unread_count" />
          </button>
          <el-empty v-if="!conversations.length" description="暂无符合条件的网站会话" :image-size="56" />
        </aside>
        <div v-if="selected" class="conversation-main">
          <header>
            <div><h2>{{ selected.visitor_label }}</h2><span>{{ statusLabel[selected.status] }} · 未读 {{ selected.unread_count }}</span></div>
            <div class="actions">
              <el-button v-if="canWrite && selected.status === 'open'" type="primary" @click="claim">接手</el-button>
              <template v-if="canWrite && isAssignee">
                <el-button v-if="selected.status === 'assigned'" @click="applyAction('wait')">等待访客</el-button>
                <el-button v-if="['assigned', 'waiting'].includes(selected.status)" @click="applyAction('resolve')">解决</el-button>
                <el-button v-if="selected.status !== 'closed'" @click="applyAction('close')">关闭</el-button>
              </template>
            </div>
          </header>
          <div v-if="canAssign && isAssignee && members.length" class="transfer-row">
            <el-select v-model="targetMemberId" placeholder="选择转交成员" aria-label="转交目标成员">
              <el-option v-for="member in members.filter(item => item.id !== currentMemberId)" :key="member.id" :label="member.display_name" :value="member.id" />
            </el-select>
            <el-button :disabled="!targetMemberId" @click="transfer">转交</el-button>
          </div>
          <div class="message-stream">
            <div v-for="message in messages" :key="message.id" class="message" :class="{ member: message.sender_type === 'member' }">
              <p>{{ message.text }}</p><small>#{{ message.seq }} · {{ message.sender_type === 'member' ? '客服' : '访客' }}</small>
            </div>
            <el-empty v-if="!messages.length" description="当前成员没有可见消息" :image-size="56" />
          </div>
          <div class="message-actions">
            <el-button :disabled="!latestMessage" @click="markRead">标记已读</el-button>
            <el-button :disabled="!latestMessage" @click="hideBefore">隐藏此前</el-button>
          </div>
          <div class="composer">
            <el-input v-model="draft" type="textarea" :rows="3" maxlength="4096" show-word-limit placeholder="回复网站访客" aria-label="网站客服回复" />
            <div class="composer-footer"><span>完成接手后即可回复；发送不会走 WhatsApp。</span><el-button type="primary" :disabled="!canWrite || !isAssignee || selected.status === 'closed' || !draft.trim()" @click="send">发送</el-button></div>
          </div>
        </div>
        <div v-else class="placeholder">请选择左侧会话</div>
        <aside v-if="selected" class="detail-panel">
          <h3>会话信息</h3>
          <el-descriptions :column="1">
            <el-descriptions-item label="状态">{{ statusLabel[selected.status] }}</el-descriptions-item>
            <el-descriptions-item label="负责人">{{ selected.assignee_id ?? '未分配' }}</el-descriptions-item>
            <el-descriptions-item label="本人已读">{{ selected.my_read_seq }}</el-descriptions-item>
            <el-descriptions-item label="隐藏此前">{{ selected.hidden_before_seq }}</el-descriptions-item>
            <el-descriptions-item label="消息版本">{{ selected.last_message_seq }}</el-descriptions-item>
          </el-descriptions>
          <el-alert title="公开访客入口与邀请属于 F07.01-B，本页只处理内部管理端会话。" type="info" :closable="false" />
        </aside>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.page-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 16px; }
.page-heading h1 { margin: 0 0 6px; }
.page-heading p { margin: 0; color: var(--el-text-color-secondary); }
.support-grid { display: grid; grid-template-columns: 250px minmax(0, 1fr) 250px; min-height: 650px; }
.conversation-list { border-right: 1px solid var(--el-border-color); padding: 12px; }
.list-toolbar { display: flex; gap: 8px; margin-bottom: 12px; }
.conversation-item { width: 100%; border: 0; border-radius: 8px; background: transparent; padding: 12px; display: flex; justify-content: space-between; text-align: left; cursor: pointer; }
.conversation-item:hover, .conversation-item.selected { background: var(--el-fill-color-light); }
.conversation-item span { display: grid; gap: 4px; }
.conversation-item small { color: var(--el-text-color-secondary); }
.conversation-main { display: flex; flex-direction: column; min-width: 0; }
.conversation-main > header { padding: 16px; border-bottom: 1px solid var(--el-border-color); display: flex; justify-content: space-between; gap: 16px; }
.conversation-main h2 { margin: 0 0 4px; font-size: 18px; }
.conversation-main header span { color: var(--el-text-color-secondary); font-size: 13px; }
.actions { display: flex; flex-wrap: wrap; }
.transfer-row { padding: 10px 16px; border-bottom: 1px solid var(--el-border-color); display: flex; gap: 8px; }
.message-stream { flex: 1; overflow: auto; padding: 16px; display: grid; align-content: start; gap: 10px; }
.message { max-width: 72%; padding: 10px 12px; background: var(--el-fill-color-light); border-radius: 10px; }
.message.member { justify-self: end; background: var(--el-color-primary-light-9); }
.message p { margin: 0 0 6px; white-space: pre-wrap; overflow-wrap: anywhere; }
.message small { color: var(--el-text-color-secondary); }
.message-actions { border-top: 1px solid var(--el-border-color); padding: 8px 16px; }
.composer { border-top: 1px solid var(--el-border-color); padding: 16px; }
.composer-footer { display: flex; justify-content: space-between; align-items: center; margin-top: 8px; color: var(--el-text-color-secondary); }
.detail-panel { border-left: 1px solid var(--el-border-color); padding: 16px; display: grid; align-content: start; gap: 16px; }
.detail-panel h3 { margin: 0; }
.placeholder { display: grid; place-items: center; color: var(--el-text-color-secondary); }
@media (max-width: 980px) {
  .support-grid { grid-template-columns: 220px minmax(0, 1fr); }
  .detail-panel { display: none; }
}
</style>
