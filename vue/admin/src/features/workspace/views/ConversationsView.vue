<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { Refresh, Star, UserFilled } from '@element-plus/icons-vue'
import {
  ApiError,
  api,
  type ConnectionView,
  type ConversationView,
  type MemberView,
  type MessageView,
} from '@wa/api-client'
import { ElMessage } from 'element-plus'
import { authStore } from '../../auth/authStore'

const conversations = ref<ConversationView[]>([])
const connections = ref<ConnectionView[]>([])
const members = ref<MemberView[]>([])
const selected = ref<ConversationView>()
const messages = ref<MessageView[]>([])
const loading = ref(false)
const loadingMessages = ref(false)
const error = ref('')
const connectionFilter = ref('')
const query = ref('')
const archivedFilter = ref('')
const starredFilter = ref('')
const unreadFilter = ref('')
const nextCursor = ref<string | null>(null)
const assignDialog = ref(false)
const assignmentMembership = ref('')
const messageList = ref<{ scrollTop: number; scrollHeight: number }>()
const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canUpdate = computed(() => permissions.value.has('conversations.update'))
const canAssign = computed(
  () =>
    permissions.value.has('conversations.assign') &&
    permissions.value.has('members.read'),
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
  selected.value = row
  messages.value = []
  nextCursor.value = null
  loadingMessages.value = true
  error.value = ''
  try {
    const [detailResult, messageResult] = await Promise.all([
      api.getConversation(row.id),
      api.listConversationMessages(row.id, { limit: 100 }),
    ])
    if (generation !== messageGeneration) return
    selected.value = detailResult.data
    replaceConversation(detailResult.data)
    messages.value = messageResult.data
    nextCursor.value = messageResult.page.next_cursor ?? null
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
                <p>{{ message.body ?? message.caption ?? '非文本消息' }}</p>
                <small>
                  {{ message.direction === 'inbound' ? '客户发送' : '成员发送' }}
                  · {{ formatTime(message.occurred_at) }}
                  <template v-if="message.status"> · {{ message.status }}</template>
                </small>
              </article>
            </template>
          </div>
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
  </section>
</template>
