<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { Promotion, Refresh, Star, UserFilled } from '@element-plus/icons-vue'
import {
  ApiError,
  api,
  type ConnectionView,
  type ConversationView,
  type MemberView,
  type MessageView,
  type QuickReplyView,
  type ReplyBasesView,
} from '@wa/api-client'
import { ElMessage, ElMessageBox } from 'element-plus'
import { authStore } from '../../auth/authStore'
import MessageAttachmentView from '../components/MessageAttachmentView.vue'

const conversations = ref<ConversationView[]>([])
const connections = ref<ConnectionView[]>([])
const members = ref<MemberView[]>([])
const quickReplies = ref<QuickReplyView[]>([])
const selected = ref<ConversationView>()
const messages = ref<MessageView[]>([])
const loading = ref(false)
const loadingMessages = ref(false)
const sendingReply = ref(false)
const error = ref('')
const replyBases = ref<ReplyBasesView>()
const selectedReplyBasisId = ref('')
const selectedQuickReplyId = ref('')
const quickReplyQuery = ref('')
const quickReplyWarning = ref('')
const loadingQuickReplies = ref(false)
const replyText = ref('')
const connectionFilter = ref('')
const query = ref('')
const archivedFilter = ref('')
const starredFilter = ref('')
const unreadFilter = ref('')
const nextCursor = ref<string | null>(null)
const assignDialog = ref(false)
const assignmentMembership = ref('')
const reconcileDialog = ref(false)
const reconcilingMessage = ref<MessageView>()
const reconcileTarget = ref<'accepted' | 'delivered' | 'read' | 'failed'>(
  'delivered',
)
const reconcileEvidenceKind = ref<'provider_export' | 'support_ticket'>(
  'provider_export',
)
const reconcileEvidenceRef = ref('')
const reconcileObservedAt = ref('')
const reconcileIdempotencyKey = ref('')
const submittingReconciliation = ref(false)
const messageList = ref<{ scrollTop: number; scrollHeight: number }>()
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canUpdate = computed(() => permissions.value.has('conversations.update'))
const canSend = computed(() => permissions.value.has('messages.send'))
const canReconcile = computed(() =>
  permissions.value.has('messages.reconcile'),
)
const canReadQuickReplies = computed(
  () => permissions.value.has('quick_replies.read'),
)
const canAssign = computed(
  () =>
    permissions.value.has('conversations.assign') &&
    permissions.value.has('members.read'),
)
const canSubmitReply = computed(
  () =>
    canSend.value &&
    Boolean(selected.value) &&
    Boolean(selectedReplyBasisId.value) &&
    Boolean(replyText.value.trim()) &&
    replyBases.value?.connection_ready === true,
)
const selectedMemberName = computed(() => {
  const id = selected.value?.assigned_membership_id
  return members.value.find(item => item.id === id)?.display_name ?? id ?? '未分配'
})
let messageGeneration = 0

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '会话读取失败'
}

function boolValue(value: string): boolean | undefined {
  return value === '' ? undefined : value === 'true'
}

function connectionName(id: string) {
  return connections.value.find(item => item.id === id)?.name ?? id
}

function formatTime(value: string | null) {
  if (!value) return '暂无消息'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

function statusLabel(value: string | null | undefined) {
  const labels: Record<string, string> = {
    queued: '队列中',
    submitting: '提交中',
    retry_wait: '等待重试',
    accepted: '已接受',
    delivered: '已送达',
    read: '已读',
    failed: '失败',
    unknown: '待对账',
    cancelled: '已取消',
  }
  return value ? labels[value] ?? value : ''
}

function canOpenReconciliation(message: MessageView) {
  return (
    canReconcile.value &&
    message.direction === 'outbound' &&
    message.kind === 'text' &&
    message.status === 'unknown' &&
    message.reconciliation_required === true
  )
}

function localDateTimeValue(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function openReconciliation(message: MessageView) {
  if (!canOpenReconciliation(message)) return
  reconcilingMessage.value = message
  reconcileTarget.value = 'delivered'
  reconcileEvidenceKind.value = 'provider_export'
  reconcileEvidenceRef.value = ''
  reconcileObservedAt.value = localDateTimeValue()
  reconcileIdempotencyKey.value = newClientMessageId()
  error.value = ''
  reconcileDialog.value = true
}

async function submitReconciliation() {
  const message = reconcilingMessage.value
  const evidenceRef = reconcileEvidenceRef.value.trim()
  if (!message) return
  if (!/^[A-Za-z0-9._:/=-]{1,255}$/.test(evidenceRef)) {
    error.value = '证据引用只能包含字母、数字和 ._:/=-，长度 1-255'
    return
  }
  const observed = new Date(reconcileObservedAt.value)
  if (Number.isNaN(observed.getTime())) {
    error.value = '请选择有效的证据观察时间'
    return
  }
  if (!/^[\x21-\x7e]{16,128}$/.test(reconcileIdempotencyKey.value)) {
    error.value = '补账幂等键无效，请关闭后重新打开'
    return
  }
  submittingReconciliation.value = true
  error.value = ''
  try {
    const result = await api.reconcileMessage(
      message.id,
      {
        target_status: reconcileTarget.value,
        evidence_kind: reconcileEvidenceKind.value,
        evidence_ref: evidenceRef,
        observed_at: observed.toISOString(),
      },
      message.version,
      reconcileIdempotencyKey.value,
    )
    messages.value = messages.value.map(row =>
      row.id === result.data.message.id ? result.data.message : row,
    )
    reconcileDialog.value = false
    ElMessage.success('人工补账已记录，消息没有重发')
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submittingReconciliation.value = false
  }
}

function replaceConversation(row: ConversationView) {
  const index = conversations.value.findIndex(item => item.id === row.id)
  if (index >= 0) conversations.value[index] = row
  if (selected.value?.id === row.id) selected.value = row
}

async function scrollMessagesToBottom() {
  await nextTick()
  if (messageList.value) messageList.value.scrollTop = messageList.value.scrollHeight
}

async function markLatestRead(
  conversation: ConversationView,
  visibleMessages: MessageView[],
  hasMore: boolean,
) {
  const latest = visibleMessages.at(-1)
  if (!latest) return
  await api.markConversationRead(conversation.id, {
    last_message_id: latest.id,
  })
  if (!hasMore) {
    replaceConversation({ ...conversation, unread_count: 0 })
  }
}

async function selectConversation(row: ConversationView) {
  const generation = ++messageGeneration
  const switched = selected.value?.id !== row.id
  selected.value = row
  messages.value = []
  nextCursor.value = null
  replyBases.value = undefined
  selectedReplyBasisId.value = ''
  if (switched) replyText.value = ''
  loadingMessages.value = true
  error.value = ''
  try {
    const replyBasisRequest = canSend.value
      ? api.getConversationReplyBases(row.id)
      : Promise.resolve(undefined)
    const [detailResult, messageResult, replyBasisResult] = await Promise.all([
      api.getConversation(row.id),
      api.listConversationMessages(row.id, { limit: 100 }),
      replyBasisRequest,
    ])
    if (generation !== messageGeneration) return
    selected.value = detailResult.data
    replaceConversation(detailResult.data)
    messages.value = messageResult.data
    nextCursor.value = messageResult.page.next_cursor ?? null
    replyBases.value = replyBasisResult?.data
    selectedReplyBasisId.value = replyBases.value?.bases[0]?.id ?? ''
    await scrollMessagesToBottom()
    if (row.unread_count > 0) {
      await markLatestRead(
        detailResult.data,
        messageResult.data,
        messageResult.page.next_cursor !== null,
      )
    }
  } catch (caught) {
    if (generation === messageGeneration) error.value = describe(caught)
  } finally {
    if (generation === messageGeneration) loadingMessages.value = false
  }
}

function newClientMessageId() {
  if (
    typeof globalThis.crypto !== 'undefined' &&
    typeof globalThis.crypto.randomUUID === 'function'
  ) {
    return globalThis.crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, char => {
    const value = Math.floor(Math.random() * 16)
    return (char === 'x' ? value : (value & 0x3) | 0x8).toString(16)
  })
}

async function insertQuickReply(id: string) {
  const quickReply = quickReplies.value.find(item => item.id === id)
  selectedQuickReplyId.value = ''
  if (!quickReply) return
  if (replyText.value.trim()) {
    try {
      await ElMessageBox.confirm(
        '当前草稿非空，确定替换为所选话术吗？',
        '替换草稿',
        { type: 'warning' },
      )
    } catch {
      return
    }
  }
  replyText.value = quickReply.body
}

async function loadQuickReplies() {
  if (!canReadQuickReplies.value) {
    quickReplies.value = []
    quickReplyWarning.value = ''
    return
  }
  loadingQuickReplies.value = true
  quickReplyWarning.value = ''
  try {
    const search = quickReplyQuery.value.trim()
    const result = await api.listQuickReplies({
      ...(search ? { q: search } : {}),
      enabled: true,
      limit: 100,
    })
    quickReplies.value = result.data
  } catch (caught) {
    quickReplies.value = []
    quickReplyWarning.value = `话术加载失败：${describe(caught)}`
  } finally {
    loadingQuickReplies.value = false
  }
}

async function sendReply() {
  const conversation = selected.value
  const text = replyText.value.trim()
  if (!conversation || !selectedReplyBasisId.value || !text || !canSubmitReply.value) {
    return
  }
  sendingReply.value = true
  error.value = ''
  try {
    const clientMessageId = newClientMessageId()
    const result = await api.sendConversationText(
      conversation.id,
      {
        client_message_id: clientMessageId,
        kind: 'text',
        text,
        purpose: 'service',
        business_basis: {
          type: 'inbound_reply',
          id: selectedReplyBasisId.value,
        },
      },
      clientMessageId,
    )
    if (!messages.value.some(message => message.id === result.data.id)) {
      messages.value = [...messages.value, result.data]
    }
    replyText.value = ''
    await scrollMessagesToBottom()
    ElMessage.success(`回复已进入${statusLabel(result.data.status)}状态`)
    await selectConversation(conversation)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    sendingReply.value = false
  }
}

async function loadConversations() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    const currentPermissions = new Set(authStore.session?.permissions ?? [])
    if (!currentPermissions.has('messages.read')) {
      throw new ApiError('FORBIDDEN', '缺少消息读取权限', 403)
    }
    const connectionRequest = currentPermissions.has('connections.read')
      ? api.listConnections({ limit: 100 })
      : Promise.resolve({
          data: [] as ConnectionView[],
          page: { limit: 100, next_cursor: null },
          trace_id: '',
        })
    const memberRequest = canAssign.value
      ? api.listMembers({ limit: 100 })
      : Promise.resolve({
          data: [] as MemberView[],
          page: { limit: 100, next_cursor: null },
          trace_id: '',
        })
    const [connectionResult, memberResult, conversationResult] = await Promise.all([
      connectionRequest,
      memberRequest,
      api.listConversations({
        connection_id: connectionFilter.value || undefined,
        q: query.value.trim() || undefined,
        archived: boolValue(archivedFilter.value),
        starred: boolValue(starredFilter.value),
        unread: boolValue(unreadFilter.value),
        limit: 100,
      }),
    ])
    connections.value = connectionResult.data
    members.value = memberResult.data
    conversations.value = conversationResult.data
    await loadQuickReplies()
    const retained = conversations.value.find(item => item.id === selected.value?.id)
    if (retained) {
      await selectConversation(retained)
    } else if (conversations.value[0]) {
      await selectConversation(conversations.value[0])
    } else {
      selected.value = undefined
      messages.value = []
      nextCursor.value = null
    }
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function loadMoreMessages() {
  if (!selected.value || !nextCursor.value) return
  const generation = ++messageGeneration
  loadingMessages.value = true
  try {
    const result = await api.listConversationMessages(selected.value.id, {
      limit: 100,
      cursor: nextCursor.value,
    })
    if (generation !== messageGeneration) return
    messages.value = [...messages.value, ...result.data]
    nextCursor.value = result.page.next_cursor ?? null
    await scrollMessagesToBottom()
    await markLatestRead(selected.value, result.data, result.page.next_cursor !== null)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    if (generation === messageGeneration) loadingMessages.value = false
  }
}

async function toggleConversation(field: 'starred' | 'archived') {
  const row = selected.value
  if (!row) return
  error.value = ''
  try {
    const update =
      field === 'starred'
        ? { starred: !row.starred }
        : { archived: !row.archived }
    const result = await api.updateConversation(row.id, update, row.version)
    replaceConversation(result.data)
    if (
      (field === 'archived' && archivedFilter.value !== '') ||
      (field === 'starred' && starredFilter.value !== '')
    ) {
      await loadConversations()
    }
  } catch (caught) {
    error.value = describe(caught)
  }
}

function openAssignment() {
  if (!selected.value) return
  assignmentMembership.value =
    selected.value.assigned_membership_id ?? members.value[0]?.id ?? ''
  assignDialog.value = true
}

async function saveAssignment() {
  if (!selected.value || !assignmentMembership.value) {
    error.value = '请选择负责人'
    return
  }
  error.value = ''
  try {
    const result = await api.assignConversation(
      selected.value.id,
      { membership_id: assignmentMembership.value },
      selected.value.version,
    )
    replaceConversation(result.data)
    assignDialog.value = false
    ElMessage.success('会话负责人已更新')
  } catch (caught) {
    error.value = describe(caught)
  }
}

onMounted(() => {
  void loadConversations()
})
</script>

<template>
  <section class="workspace-page conversation-inbox-page">
    <div class="page-heading">
      <div>
        <h1>消息工作台</h1>
        <p>按连接、未读、关注和归档筛选会话，并读取本人授权范围内的私聊消息。</p>
      </div>
      <el-tag type="success" effect="plain">F06 · connected</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <el-alert
      v-if="quickReplyWarning"
      type="warning"
      :title="quickReplyWarning"
      :closable="false"
      show-icon
    />

    <el-card shadow="never" class="conversation-filter-card">
      <div class="conversation-filters">
        <el-select
          v-model="connectionFilter"
          aria-label="连接筛选"
          placeholder="全部连接"
          clearable
          :disabled="!connections.length"
          @change="loadConversations"
        >
          <el-option
            v-for="connection in connections"
            :key="connection.id"
            :label="connection.name"
            :value="connection.id"
          />
        </el-select>
        <el-input
          v-model="query"
          aria-label="搜索会话"
          placeholder="搜索联系人或会话标识"
          clearable
          maxlength="100"
          @clear="loadConversations"
          @keyup.enter="loadConversations"
        />
        <el-select v-model="archivedFilter" aria-label="归档筛选" @change="loadConversations">
          <el-option label="全部归档状态" value="" />
          <el-option label="未归档" value="false" />
          <el-option label="已归档" value="true" />
        </el-select>
        <el-select v-model="starredFilter" aria-label="关注筛选" @change="loadConversations">
          <el-option label="全部关注状态" value="" />
          <el-option label="已关注" value="true" />
          <el-option label="未关注" value="false" />
        </el-select>
        <el-select v-model="unreadFilter" aria-label="未读筛选" @change="loadConversations">
          <el-option label="全部消息" value="" />
          <el-option label="仅未读" value="true" />
          <el-option label="仅已读" value="false" />
        </el-select>
        <el-button :icon="Refresh" :loading="loading" @click="loadConversations">刷新</el-button>
      </div>
    </el-card>

    <div class="conversation-live-grid">
      <aside class="conversation-thread-pane">
        <div class="conversation-pane-heading">
          <strong>会话</strong>
          <span>{{ conversations.length }}</span>
        </div>
        <el-skeleton v-if="loading && !conversations.length" :rows="5" animated />
        <el-empty
          v-else-if="!conversations.length"
          description="暂无符合条件的会话"
          :image-size="64"
        />
        <template v-else>
          <button
            v-for="conversation in conversations"
            :key="conversation.id"
            class="conversation-thread"
            :class="{ selected: selected?.id === conversation.id }"
            @click="selectConversation(conversation)"
          >
            <span class="thread-main">
              <strong>{{
                conversation.contact_display_name ??
                conversation.phone_masked ??
                '未命名联系人'
              }}</strong>
              <small>{{ connectionName(conversation.connection_id) }}</small>
            </span>
            <span class="thread-meta">
              <time>{{ formatTime(conversation.last_message_at) }}</time>
              <span class="thread-markers">
                <el-icon v-if="conversation.starred"><Star /></el-icon>
                <el-badge
                  v-if="conversation.unread_count"
                  :value="conversation.unread_count"
                  :max="99"
                />
              </span>
            </span>
          </button>
        </template>
      </aside>

      <main class="conversation-chat-pane">
        <template v-if="selected">
          <header class="conversation-chat-header">
            <div>
              <strong>{{
                selected.contact_display_name ??
                selected.phone_masked ??
                '未命名联系人'
              }}</strong>
              <span>{{ connectionName(selected.connection_id) }}</span>
            </div>
            <div class="conversation-actions">
              <el-button
                v-if="canUpdate"
                :icon="Star"
                @click="toggleConversation('starred')"
              >
                {{ selected.starred ? '取消关注' : '关注' }}
              </el-button>
              <el-button v-if="canUpdate" @click="toggleConversation('archived')">
                {{ selected.archived ? '取消归档' : '归档' }}
              </el-button>
              <el-button
                v-if="canAssign"
                :icon="UserFilled"
                :disabled="!members.length"
                @click="openAssignment"
              >
                分配
              </el-button>
            </div>
          </header>

          <div ref="messageList" class="conversation-message-list">
            <el-skeleton v-if="loadingMessages" :rows="6" animated />
            <el-empty
              v-else-if="!messages.length"
              description="该会话暂无消息"
              :image-size="70"
            />
            <template v-else>
              <div class="conversation-load-more">
                <el-button
                  v-if="nextCursor"
                  link
                  type="primary"
                  :loading="loadingMessages"
                  @click="loadMoreMessages"
                >
                  加载更多历史消息
                </el-button>
              </div>
              <article
                v-for="message in messages"
                :key="message.id"
                class="conversation-message"
                :class="message.direction"
              >
                <MessageAttachmentView
                  v-if="message.attachment"
                  :message-id="message.id"
                  :attachment="message.attachment"
                />
                <p v-if="message.body || message.caption">
                  {{ message.body ?? message.caption }}
                </p>
                <p v-else-if="!message.attachment">非文本消息</p>
                <small>
                  {{ message.direction === 'inbound' ? '客户发送' : '成员发送' }}
                  · {{ formatTime(message.occurred_at) }}
                  <template v-if="message.status">
                    · {{ statusLabel(message.status) }}
                  </template>
                </small>
                <small
                  v-if="message.status === 'unknown'"
                  class="conversation-reconcile-note"
                >
                  不会自动重发，等待可信回执或 external ID
                </small>
                <div
                  v-if="canOpenReconciliation(message)"
                  class="conversation-message-actions"
                >
                  <el-button
                    data-test="reconcile-message"
                    size="small"
                    @click="openReconciliation(message)"
                  >
                    人工补账
                  </el-button>
                </div>
              </article>
            </template>
          </div>

          <form
            v-if="canSend"
            class="conversation-composer"
            @submit.prevent="sendReply"
          >
            <div class="conversation-composer-basis">
              <span>回复依据</span>
              <el-select
                v-model="selectedReplyBasisId"
                aria-label="回复依据"
                placeholder="选择客户入站消息"
                :disabled="!replyBases?.bases.length"
              >
                <el-option
                  v-for="basis in replyBases?.bases ?? []"
                  :key="basis.id"
                  :label="`${basis.body_preview || '入站消息'} · ${formatTime(basis.occurred_at)}`"
                  :value="basis.id"
                />
              </el-select>
            </div>
            <div class="conversation-composer-input" aria-label="回复内容">
              <el-input
                v-model="replyText"
                type="textarea"
                :rows="3"
                maxlength="4096"
                show-word-limit
                placeholder="输入文本回复"
              />
            </div>
            <div class="conversation-composer-actions">
              <label
                v-if="canReadQuickReplies"
                class="conversation-quick-reply-search"
              >
                <input
                  v-model="quickReplyQuery"
                  aria-label="搜索话术"
                  placeholder="搜索话术"
                  @keyup.enter="loadQuickReplies"
                >
                <button
                  type="button"
                  :disabled="loadingQuickReplies"
                  @click="loadQuickReplies"
                >
                  搜索话术
                </button>
              </label>
              <label
                v-if="canReadQuickReplies && quickReplies.length"
                class="conversation-quick-reply"
              >
                <span>话术</span>
                <select
                  v-model="selectedQuickReplyId"
                  aria-label="选择话术"
                  @change="insertQuickReply(selectedQuickReplyId)"
                >
                  <option value="">选择话术</option>
                  <option
                    v-for="quickReply in quickReplies"
                    :key="quickReply.id"
                    :value="quickReply.id"
                  >
                    {{ quickReply.title }}
                  </option>
                </select>
              </label>
              <small v-if="replyBases && !replyBases.connection_ready">
                当前连接或会话暂不可发送
              </small>
              <small v-else-if="replyBases && !replyBases.bases.length">
                暂无可用入站回复依据
              </small>
              <small v-else>回复只使用当前会话中的真实入站消息作为依据</small>
              <el-button
                native-type="submit"
                type="primary"
                :icon="Promotion"
                :loading="sendingReply"
                :disabled="!canSubmitReply"
              >
                发送回复
              </el-button>
            </div>
          </form>
        </template>
        <el-empty v-else description="请选择左侧会话" :image-size="80" />
      </main>

      <aside class="conversation-contact-pane">
        <template v-if="selected">
          <div class="conversation-pane-heading">
            <strong>会话信息</strong>
            <el-tag size="small" effect="plain">版本 {{ selected.version }}</el-tag>
          </div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="联系人">
              {{ selected.contact_display_name ?? '未命名联系人' }}
            </el-descriptions-item>
            <el-descriptions-item label="号码">
              {{ selected.phone_masked ?? '未公开' }}
            </el-descriptions-item>
            <el-descriptions-item label="外部会话">
              <span class="conversation-external-id">{{
                selected.external_chat_id ?? '本地会话'
              }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="负责人">
              {{ selectedMemberName }}
            </el-descriptions-item>
            <el-descriptions-item label="未读">
              {{ selected.unread_count }}
            </el-descriptions-item>
          </el-descriptions>
          <div class="conversation-contact-tags">
            <el-tag v-if="selected.starred" type="warning" effect="plain">已关注</el-tag>
            <el-tag v-if="selected.archived" type="info" effect="plain">已归档</el-tag>
          </div>
        </template>
      </aside>
    </div>

    <el-dialog v-model="assignDialog" title="分配会话负责人" width="min(460px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="负责人" required>
          <el-select v-model="assignmentMembership" style="width: 100%">
            <el-option
              v-for="member in members"
              :key="member.id"
              :label="member.display_name"
              :value="member.id"
            />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="assignDialog = false">取消</el-button>
        <el-button type="primary" @click="saveAssignment">保存分配</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="reconcileDialog"
      title="人工补账"
      width="min(520px, 94vw)"
      :close-on-click-modal="!submittingReconciliation"
    >
      <el-alert
        type="warning"
        :closable="false"
        show-icon
        title="该操作只结算这条 unknown 消息的额度与状态，不会调用 provider，也不会重发消息。"
      />
      <el-alert
        v-if="error"
        data-test="reconcile-error"
        class="reconciliation-error"
        type="error"
        :title="error"
        :closable="false"
        show-icon
      />
      <el-form label-position="top" class="reconciliation-form">
        <el-form-item label="目标状态" required>
          <select v-model="reconcileTarget" data-test="reconcile-target">
            <option value="accepted">已接受</option>
            <option value="delivered">已送达</option>
            <option value="read">已读</option>
            <option value="failed">失败</option>
          </select>
        </el-form-item>
        <el-form-item label="证据类型" required>
          <select
            v-model="reconcileEvidenceKind"
            data-test="reconcile-evidence-kind"
          >
            <option value="provider_export">Provider 导出记录</option>
            <option value="support_ticket">支持工单</option>
          </select>
        </el-form-item>
        <el-form-item label="证据引用" required>
          <input
            v-model="reconcileEvidenceRef"
            data-test="reconcile-evidence-ref"
            type="text"
            maxlength="255"
            autocomplete="off"
            placeholder="例如 export-demo-001"
          >
        </el-form-item>
        <el-form-item label="证据观察时间" required>
          <input
            v-model="reconcileObservedAt"
            data-test="reconcile-observed-at"
            type="datetime-local"
          >
        </el-form-item>
        <p class="reconciliation-boundary">
          仅填写可审计的安全引用；不要粘贴 URL、消息正文、JID、手机号或原始 provider 载荷。
        </p>
      </el-form>
      <template #footer>
        <el-button
          :disabled="submittingReconciliation"
          @click="reconcileDialog = false"
        >
          取消
        </el-button>
        <el-button
          type="primary"
          :loading="submittingReconciliation"
          @click="submitReconciliation"
        >
          提交补账
        </el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.conversation-message-actions {
  margin-top: 0.45rem;
}

.reconciliation-form {
  margin-top: 1rem;
}

.reconciliation-error {
  margin-top: 0.75rem;
}

.reconciliation-form select,
.reconciliation-form input {
  width: 100%;
  min-height: 34px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 0.7rem;
  background: var(--el-fill-color-blank);
}

.reconciliation-boundary {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 0.82rem;
  line-height: 1.55;
}

.conversation-quick-reply {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  white-space: nowrap;
}

.conversation-quick-reply-search {
  display: flex;
  align-items: center;
  gap: 0.35rem;
}

.conversation-quick-reply-search input {
  width: 130px;
  min-height: 30px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 0.6rem;
  background: var(--el-fill-color-blank);
}

.conversation-quick-reply-search button {
  min-height: 30px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 0.6rem;
  background: var(--el-fill-color-blank);
  color: var(--el-color-primary);
}

.conversation-quick-reply select {
  min-width: 180px;
  min-height: 30px;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0 0.6rem;
  background: var(--el-fill-color-blank);
}

.conversation-reconcile-note {
  display: block;
  margin-top: 0.35rem;
  color: var(--el-color-warning);
}
</style>
