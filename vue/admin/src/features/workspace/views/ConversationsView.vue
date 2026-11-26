<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { Document, Paperclip, Promotion, Refresh, Star, UploadFilled, UserFilled } from '@element-plus/icons-vue'
import {
  ApiError,
  api,
  type ConnectionView,
  type ConversationView,
  type MemberView,
  type MessageAttachmentLibraryItem,
  type MessageTemplateView,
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
    replyBases.value?.connection_ready === true &&
    !sendingReply.value,
)
const selectedMemberName = computed(() => {
  const id = selected.value?.assigned_membership_id
  return members.value.find(item => item.id === id)?.display_name ?? id ?? '未分配'
})
let messageGeneration = 0

const MEDIA_MIMES = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'] as const
const MEDIA_MAX_BYTES = 10 * 1024 * 1024
const MEDIA_ACCEPT = MEDIA_MIMES.join(',')
const MEDIA_EXTENSIONS: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  pdf: 'application/pdf',
}
const MEDIA_MIME_LABELS: Record<string, string> = {
  'image/jpeg': 'JPEG',
  'image/png': 'PNG',
  'image/webp': 'WebP',
  'application/pdf': 'PDF',
}
const MEDIA_SEND_ERROR_MESSAGES = new Map<string, string>([
  ['MEDIA_FILE_NOT_READY', '文件尚未完成安全扫描，请等待状态变为就绪后再发送'],
  ['PROVIDER_CAPABILITY_UNSUPPORTED', '当前连接未通过媒体发送能力验证，暂不能发送媒体'],
  [
    'MEDIA_TYPE_UNSUPPORTED',
    '文件类型不在媒体发送白名单内（仅支持 JPEG、PNG、WebP、PDF）',
  ],
  ['MEDIA_TOO_LARGE', '文件超过 10 MiB 媒体发送上限'],
])
// 500 INTERNAL 是服务端内部错误，不是业务冲突：结果未确认，不能引导用户改内容重发。
const INTERNAL_SEND_FAILURE =
  '服务端内部错误，本次发送结果未确认；请先刷新会话确认是否已出现该消息，再决定是否重发，不要改内容重复提交'
const KNOWN_MESSAGE_FAILURE_REASONS = new Map<string, string>([
  ['media_file_unavailable', '媒体文件已不可用（可能已被删除或已擦除）'],
  ['recipient_snapshot_invalid', '收件人信息已失效'],
  ['template_provider_rejected', '模板被上游明确拒绝'],
  ['template_delivery_unknown', '发送结果未知，等待可信回执'],
  ['template_unavailable', '模板已不可用'],
  ['template_not_approved', '模板未通过审批或审批已撤回'],
  ['template_version_changed', '模板版本已变化，请重新选择'],
  ['template_variables_invalid', '模板变量不合法'],
  ['template_not_sendable', '模板缺少可发送声明'],
  ['consent_missing', '缺少营销同意或同意已撤回'],
  ['service_window_closed', '服务窗口已关闭'],
  ['business_basis_invalid', '发送依据无效'],
  ['provider_capability_unsupported', '当前连接不支持模板发送'],
])
const GENERIC_MESSAGE_FAILURE_REASON =
  '发送失败，不会自动重试；失败原因由服务端记录，请核对渠道能力或文件状态后重新上传发送'
interface MediaBrowserFile {
  name: string
  size: number
  type: string
  arrayBuffer: () => Promise<ArrayBuffer>
}

interface MediaInputChangeEvent {
  target: {
    files?: ArrayLike<MediaBrowserFile> | null
    value?: string
  } | null
}

type StagedMediaFile = {
  fileId: string
  filename: string
  mime: string
  sizeBytes: number
  jobId: string
  state: 'scanning' | 'ready' | 'rejected' | 'failed'
  error: string
}
const mediaDialog = ref(false)
const mediaFiles = ref<StagedMediaFile[]>([])
const selectedMediaFileId = ref('')
const mediaCaption = ref('')
const mediaError = ref('')
const mediaInput = ref<{ click: () => void }>()
const mediaUploading = ref(false)
const sendingMedia = ref(false)
const canUseFiles = computed(() => permissions.value.has('files.write'))
const libraryItems = ref<MessageAttachmentLibraryItem[]>([])
const libraryCursor = ref<string | null>(null)
const libraryLoading = ref(false)
const libraryLoadingMore = ref(false)
const libraryLoaded = ref(false)
const libraryError = ref('')
const canSubmitMedia = computed(
  () =>
    canSend.value &&
    Boolean(selected.value) &&
    Boolean(selectedReplyBasisId.value) &&
    mediaFiles.value.some(
      file => file.fileId === selectedMediaFileId.value && file.state === 'ready',
    ) &&
    replyBases.value?.connection_ready === true &&
    !sendingMedia.value,
)

const templateDialog = ref(false)
const templates = ref<MessageTemplateView[]>([])
const selectedTemplateId = ref('')
const selectedTemplateBasisId = ref('')
const templateVariables = ref<Record<string, string>>({})
const templateError = ref('')
const loadingTemplates = ref(false)
const sendingTemplate = ref(false)
const templateIdempotencyKey = ref('')
const TEMPLATE_MAX_KEYS = 32
const TEMPLATE_KEY_MAX = 80
const TEMPLATE_VALUE_MAX = 1024
const TEMPLATE_JSON_MAX = 16 * 1024
interface TemplateParameter {
  key: string
  required: boolean
}
function templateParameters(template: MessageTemplateView | undefined): TemplateParameter[] {
  const schema = (template?.body_schema ?? {}) as { send_v1?: unknown }
  const send = schema.send_v1
  if (!send || typeof send !== 'object') return []
  const params = (send as { parameters?: unknown }).parameters
  if (!Array.isArray(params)) return []
  const seen = new Set<string>()
  const result: TemplateParameter[] = []
  for (const raw of params) {
    if (!raw || typeof raw !== 'object') continue
    const item = raw as { key?: unknown; required?: unknown }
    if (typeof item.key !== 'string') continue
    if (item.key.length === 0 || item.key.length > TEMPLATE_KEY_MAX) continue
    if (seen.has(item.key)) continue
    seen.add(item.key)
    result.push({ key: item.key, required: item.required === true })
  }
  return result
}
const selectedTemplate = computed(
  () => templates.value.find(item => item.id === selectedTemplateId.value),
)
const templateParams = computed(() => templateParameters(selectedTemplate.value))
function templateDeclarationError(template: MessageTemplateView | undefined): string {
  if (!template) return '请选择已审批模板'
  const schema = (template.body_schema ?? {}) as { send_v1?: unknown }
  const send = schema.send_v1 as
    | { category?: unknown; component?: unknown; parameters?: unknown }
    | undefined
  if (!send || typeof send !== 'object') return '模板缺少受控 send_v1 声明'
  if (send.category !== 'utility' && send.category !== 'marketing') return '模板类别不可用'
  if (send.component !== 'body_text') return '模板组件不可用'
  if (!Array.isArray(send.parameters)) return '模板参数声明不可用'
  if (send.parameters.length > TEMPLATE_MAX_KEYS) return '模板参数超过 32 个'
  const seen = new Set<string>()
  for (const raw of send.parameters) {
    if (!raw || typeof raw !== 'object') return '模板参数声明不可用'
    const item = raw as { key?: unknown; required?: unknown }
    if (
      typeof item.key !== 'string' ||
      item.key.length === 0 ||
      item.key.length > TEMPLATE_KEY_MAX
    ) {
      return '模板参数声明不可用'
    }
    if (typeof item.required !== 'boolean') return '模板参数声明不可用'
    if (seen.has(item.key)) return '模板参数声明不可用'
    seen.add(item.key)
  }
  return ''
}

type TemplateBasis = NonNullable<ReplyBasesView['template_bases']>[number]
const templateBases = computed<TemplateBasis[]>(
  () => replyBases.value?.template_bases ?? [],
)
const selectedTemplateBasis = computed(() =>
  templateBases.value.find(basis => basis.id === selectedTemplateBasisId.value),
)
const templatePurpose = computed<'service' | 'marketing'>(() =>
  selectedTemplateBasis.value?.type === 'marketing_consent' ? 'marketing' : 'service',
)
function templateCategory(template: MessageTemplateView | undefined) {
  const schema = (template?.body_schema ?? {}) as { send_v1?: { category?: unknown } }
  const category = schema.send_v1?.category
  return category === 'utility' || category === 'marketing' ? category : null
}
function templateBasisUsable(basis: TemplateBasis): boolean {
  if (basis.type === 'inbound_reply' && basis.expires_at) {
    const expires = Date.parse(basis.expires_at)
    if (!Number.isNaN(expires) && expires <= Date.now()) return false
  }
  return true
}
function templateBasisExpiryLabel(expiresAt: string | null | undefined): string {
  if (!expiresAt) return '服务窗内有效'
  const date = new Date(expiresAt)
  if (Number.isNaN(date.getTime())) return '服务窗内有效'
  return `有效至 ${new Intl.DateTimeFormat('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)}`
}
function templateBasisLabel(basis: TemplateBasis): string {
  if (basis.type === 'marketing_consent') return '营销同意（当前有效 grant）'
  return `入站回复（${templateBasisExpiryLabel(basis.expires_at)}）`
}
function onTemplateBasisSelect(event: { target: unknown }) {
  const target = event.target as { value?: unknown }
  if (typeof target.value === 'string') selectedTemplateBasisId.value = target.value
}

const templateValidationError = computed(() => {
  if (!selectedTemplate.value) return '请选择已审批模板'
  const declarationError = templateDeclarationError(selectedTemplate.value)
  if (declarationError) return declarationError
  if (selectedTemplate.value.approval !== 'approved') return '该模板未通过审批，不能发送'
  if (!templateBases.value.length) return '当前连接不支持模板发送或没有可用依据'
  const expectedType =
    templateCategory(selectedTemplate.value) === 'marketing'
      ? 'marketing_consent'
      : 'inbound_reply'
  if (!selectedTemplateBasis.value || selectedTemplateBasis.value.type !== expectedType) {
    return expectedType === 'marketing_consent'
      ? '请选择有效的营销同意依据'
      : '请选择有效期内的入站回复依据'
  }
  if (!templateBasisUsable(selectedTemplateBasis.value)) return '所选依据已过期'
  for (const param of templateParams.value) {
    const value = templateVariables.value[param.key] ?? ''
    if (typeof value !== 'string') return `参数 ${param.key} 必须是字符串`
    if (param.required && value.trim().length === 0) return `缺少必填参数：${param.key}`
    if (value.length > TEMPLATE_VALUE_MAX) return `参数 ${param.key} 超过 1024 字符`
  }
  const json = JSON.stringify(
    Object.fromEntries(
      templateParams.value.map(param => [param.key, templateVariables.value[param.key] ?? '']),
    ),
  )
  if (utf8ByteLength(json) > TEMPLATE_JSON_MAX) return '参数 JSON 超过 16 KiB'
  return ''
})
const canSubmitTemplate = computed(
  () =>
    canSend.value &&
    Boolean(selected.value) &&
    replyBases.value?.connection_ready === true &&
    Boolean(selectedTemplate.value) &&
    templateValidationError.value === '' &&
    !sendingTemplate.value,
)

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
    error.value = describeTextSendError(caught)
  } finally {
    sendingReply.value = false
  }
}

function mediaMimeLabel(mime: string) {
  return MEDIA_MIME_LABELS[mime] ?? mime
}

function mediaFileStateLabel(file: StagedMediaFile) {
  if (file.state === 'ready') return '扫描完成，可发送'
  if (file.state === 'scanning') return '安全扫描中'
  if (file.state === 'rejected') {
    return `扫描未通过${file.error ? ` · ${file.error}` : ''}`
  }
  return `扫描失败${file.error ? ` · ${file.error}` : ''}`
}

function messageFailureReason(code: string | null | undefined) {
  if (code) {
    const reason = KNOWN_MESSAGE_FAILURE_REASONS.get(code)
    if (reason) return `发送失败：${reason}，不会自动重试`
  }
  return GENERIC_MESSAGE_FAILURE_REASON
}

function mediaMessageStateLabel(status: string | null | undefined) {
  if (!status) return ''
  if (
    status === 'queued' ||
    status === 'submitting' ||
    status === 'retrying' ||
    status === 'retry_wait'
  ) {
    return '发送中'
  }
  if (status === 'failed') return '发送失败'
  if (status === 'unknown') return '待对账'
  return statusLabel(status)
}

function mediaMimeForFile(file: MediaBrowserFile): string | null {
  const declared = file.type.trim().toLowerCase()
  if (declared) {
    return (MEDIA_MIMES as readonly string[]).includes(declared)
      ? declared
      : null
  }
  const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
  return MEDIA_EXTENSIONS[extension] ?? null
}

function validateMediaFile(file: MediaBrowserFile): string {
  if (file.size <= 0) throw new Error('文件内容为空，不能作为媒体发送')
  if (file.size > MEDIA_MAX_BYTES) throw new Error('文件不能超过 10 MiB')
  const mime = mediaMimeForFile(file)
  if (!mime) throw new Error('仅支持 JPEG、PNG、WebP、PDF 文件')
  return mime
}

function sha256Hex(file: MediaBrowserFile): Promise<string> {
  const subtle = globalThis.crypto?.subtle
  if (!subtle) throw new Error('当前浏览器不支持 SHA-256 文件校验')
  return file
    .arrayBuffer()
    .then(buffer => subtle.digest('SHA-256', buffer))
    .then(digest =>
      [...new Uint8Array(digest)]
        .map(byte => byte.toString(16).padStart(2, '0'))
        .join(''),
    )
}

function wait(milliseconds: number) {
  return new Promise(resolve => globalThis.setTimeout(resolve, milliseconds))
}

function updateStagedMedia(fileId: string, patch: Partial<StagedMediaFile>) {
  mediaFiles.value = mediaFiles.value.map(file =>
    file.fileId === fileId ? { ...file, ...patch } : file,
  )
  if (
    patch.state &&
    patch.state !== 'ready' &&
    selectedMediaFileId.value === fileId
  ) {
    selectedMediaFileId.value = ''
  }
}

async function pollMediaScan(staged: StagedMediaFile) {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    try {
      const result = await api.getJob(staged.jobId)
      const job = result.data
      if (job.status === 'succeeded') {
        if (job.failed > 0 || job.error_code) {
          updateStagedMedia(staged.fileId, {
            state: 'rejected',
            error: job.error_code ?? '',
          })
        } else {
          updateStagedMedia(staged.fileId, { state: 'ready', error: '' })
        }
        return
      }
      if (job.status === 'failed' || job.status === 'cancelled') {
        updateStagedMedia(staged.fileId, {
          state: 'failed',
          error: job.error_code ?? job.status,
        })
        return
      }
    } catch (caught) {
      if (attempt === 59) {
        updateStagedMedia(staged.fileId, {
          state: 'failed',
          error: describe(caught),
        })
        return
      }
    }
    await wait(1000)
  }
  updateStagedMedia(staged.fileId, {
    state: 'failed',
    error: '扫描超时，请稍后重试',
  })
}

async function uploadMediaFile(file: MediaBrowserFile) {
  mediaError.value = ''
  let mime: string
  try {
    mime = validateMediaFile(file)
  } catch (caught) {
    mediaError.value = caught instanceof Error ? caught.message : '媒体文件无效'
    return
  }
  if (!canUseFiles.value) {
    mediaError.value = '缺少 files.write 权限，无法上传媒体文件'
    return
  }
  mediaUploading.value = true
  try {
    const digest = await sha256Hex(file)
    const intent = await api.createFileUploadIntent(
      {
        filename: file.name,
        mime,
        size_bytes: file.size,
        purpose: 'message_attachment',
      },
      newClientMessageId(),
    )
    await api.uploadPrivateFile(
      intent.data.upload_url,
      file as unknown as Parameters<typeof api.uploadPrivateFile>[1],
    )
    const job = await api.completePrivateFile(intent.data.file_id, {
      sha256: digest,
    })
    const staged: StagedMediaFile = {
      fileId: intent.data.file_id,
      filename: file.name,
      mime,
      sizeBytes: file.size,
      jobId: job.data.id,
      state: 'scanning',
      error: '',
    }
    mediaFiles.value = [staged, ...mediaFiles.value]
    await pollMediaScan(staged)
  } catch (caught) {
    mediaError.value = describe(caught)
  } finally {
    mediaUploading.value = false
  }
}

async function handleMediaFileChange(event: unknown) {
  const input = (event as MediaInputChangeEvent).target
  if (!input) return
  const file = input.files?.[0]
  if (input.value !== undefined) input.value = ''
  if (file) await uploadMediaFile(file)
}

async function loadAttachmentLibrary(reset = true) {
  if (!canSend.value) return
  if (reset) {
    libraryLoading.value = true
    libraryError.value = ''
    libraryCursor.value = null
  } else {
    libraryLoadingMore.value = true
  }
  try {
    const result = await api.listMessageAttachments({
      limit: 20,
      cursor: reset ? undefined : libraryCursor.value || undefined,
    })
    libraryItems.value = reset
      ? result.data
      : [...libraryItems.value, ...result.data]
    libraryCursor.value = result.page.next_cursor ?? null
    libraryLoaded.value = true
  } catch (caught) {
    libraryError.value = describe(caught)
  } finally {
    libraryLoading.value = false
    libraryLoadingMore.value = false
  }
}

function selectLibraryItem(item: MessageAttachmentLibraryItem) {
  if (!canSend.value) return
  const existing = mediaFiles.value.find(file => file.fileId === item.id)
  if (existing) {
    selectedMediaFileId.value = existing.fileId
    return
  }
  const staged: StagedMediaFile = {
    fileId: item.id,
    filename: item.filename,
    mime: item.detected_mime,
    sizeBytes: item.size_bytes,
    jobId: '',
    state: 'ready',
    error: '',
  }
  mediaFiles.value = [staged, ...mediaFiles.value]
  selectedMediaFileId.value = staged.fileId
}

function openMediaDialog() {
  if (!canSend.value) return
  mediaError.value = ''
  mediaDialog.value = true
  void loadAttachmentLibrary()
}

function removeStagedMedia(fileId: string) {
  mediaFiles.value = mediaFiles.value.filter(file => file.fileId !== fileId)
  if (selectedMediaFileId.value === fileId) selectedMediaFileId.value = ''
}

function isInternalSendFailure(caught: unknown): caught is ApiError {
  return (
    caught instanceof ApiError &&
    (caught.status >= 500 || caught.code === 'INTERNAL')
  )
}

function internalSendFailureText(caught: ApiError) {
  return `${INTERNAL_SEND_FAILURE}${
    caught.traceId ? `（trace_id=${caught.traceId}）` : ''
  }`
}

function describeMediaSendError(caught: unknown) {
  if (isInternalSendFailure(caught)) return internalSendFailureText(caught)
  if (caught instanceof ApiError) {
    const specific = MEDIA_SEND_ERROR_MESSAGES.get(caught.code)
    if (specific) return `${specific}（${describe(caught)}）`
    if (caught.status === 404) {
      return `文件不存在或无权访问（${describe(caught)}）`
    }
    if (caught.status === 422) {
      return `文件用途或参数不符合媒体发送要求（${describe(caught)}）`
    }
  }
  return describe(caught)
}

function describeTextSendError(caught: unknown) {
  if (isInternalSendFailure(caught)) return internalSendFailureText(caught)
  return describe(caught)
}

async function sendMedia() {
  const conversation = selected.value
  const file = mediaFiles.value.find(
    item => item.fileId === selectedMediaFileId.value && item.state === 'ready',
  )
  if (!conversation || !file || !canSubmitMedia.value) return
  const caption = mediaCaption.value.trim()
  if (caption.length > 1024) {
    mediaError.value = '媒体说明不能超过 1024 个字符'
    return
  }
  sendingMedia.value = true
  mediaError.value = ''
  try {
    const clientMessageId = newClientMessageId()
    const result = await api.sendConversationMedia(
      conversation.id,
      {
        client_message_id: clientMessageId,
        kind: 'media',
        file_id: file.fileId,
        caption: caption ? caption : null,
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
    removeStagedMedia(file.fileId)
    mediaCaption.value = ''
    mediaDialog.value = false
    await scrollMessagesToBottom()
    ElMessage.success('媒体消息已进入发送队列')
    await selectConversation(conversation)
  } catch (caught) {
    mediaError.value = describeMediaSendError(caught)
  } finally {
    sendingMedia.value = false
  }
}

async function openTemplateDialog() {
  if (!selected.value) return
  templateDialog.value = true
  templateError.value = ''
  selectedTemplateId.value = ''
  selectedTemplateBasisId.value = ''
  templateVariables.value = {}
  templateIdempotencyKey.value = newClientMessageId()
  await loadTemplates()
}

async function loadTemplates() {
  const conversation = selected.value
  if (!conversation) return
  loadingTemplates.value = true
  try {
    const result = await api.listMessageTemplates({
      connection_id: conversation.connection_id,
      approval: 'approved',
      limit: 50,
    })
    templates.value = result.data.filter(item => item.approval === 'approved')
    if (templates.value.length === 1) selectTemplate(templates.value[0]!.id)
  } catch (caught) {
    templates.value = []
    templateError.value = describe(caught)
  } finally {
    loadingTemplates.value = false
  }
}

function selectTemplate(id: string) {
  selectedTemplateId.value = id
  const template = templates.value.find(item => item.id === id)
  const next: Record<string, string> = {}
  for (const param of templateParameters(template)) next[param.key] = ''
  templateVariables.value = next
  const expectedType =
    templateCategory(template) === 'marketing' ? 'marketing_consent' : 'inbound_reply'
  selectedTemplateBasisId.value =
    templateBases.value.find(
      basis => basis.type === expectedType && templateBasisUsable(basis),
    )?.id ?? ''
}

function utf8ByteLength(value: string): number {
  let bytes = 0
  for (const char of value) {
    const code = char.codePointAt(0) ?? 0
    bytes += code <= 0x7f ? 1 : code <= 0x7ff ? 2 : code <= 0xffff ? 3 : 4
  }
  return bytes
}

function onTemplateSelect(event: { target: unknown }) {
  const target = event.target as { value?: unknown }
  if (typeof target.value === 'string') selectTemplate(target.value)
}

function setTemplateVariable(key: string, value: string) {
  templateVariables.value = { ...templateVariables.value, [key]: value }
}

async function sendTemplate() {
  const conversation = selected.value
  const template = selectedTemplate.value
  if (!conversation || !template || !canSubmitTemplate.value) return
  sendingTemplate.value = true
  templateError.value = ''
  try {
    const variables: Record<string, string> = {}
    for (const param of templateParams.value) {
      variables[param.key] = templateVariables.value[param.key] ?? ''
    }
    const result = await api.sendConversationTemplate(
      conversation.id,
      {
        kind: 'template',
        client_message_id: templateIdempotencyKey.value,
        message_template_id: template.id,
        locale: template.locale,
        variables,
        purpose: templatePurpose.value,
        business_basis: {
          type: selectedTemplateBasis.value!.type,
          id: selectedTemplateBasis.value!.id,
        },
      },
      templateIdempotencyKey.value,
    )
    if (!messages.value.some(message => message.id === result.data.id)) {
      messages.value = [...messages.value, result.data]
    }
    templateDialog.value = false
    await scrollMessagesToBottom()
    ElMessage.success('模板消息已进入队列')
    await selectConversation(conversation)
  } catch (caught) {
    templateError.value = describe(caught)
  } finally {
    sendingTemplate.value = false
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
                <p v-if="message.body || message.caption || message.kind === 'media' || message.kind === 'template'">
                  {{
                    message.body ??
                      message.caption ??
                      (message.kind === 'template' ? '模板消息' : '媒体消息')
                  }}
                </p>
                <small
                  v-if="message.kind === 'template'"
                  data-test="template-locale"
                  class="conversation-media-state"
                >
                  {{ message.locale ?? '未知语言' }}
                  <template v-if="message.template_version != null">
                    · v{{ message.template_version }}
                  </template>
                </small>
                <p v-else-if="!message.attachment">非文本消息</p>
                <small
                  v-if="message.kind === 'media' && message.status"
                  data-test="media-state"
                  class="conversation-media-state"
                >
                  {{ mediaMessageStateLabel(message.status) }}
                </small>
                <small
                  v-if="message.status === 'failed'"
                  data-test="message-failure-note"
                  class="conversation-failed-note"
                >
                  {{ messageFailureReason(message.error_code) }}
                </small>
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
                native-type="button"
                :icon="Paperclip"
                data-test="open-media-dialog"
                @click="openMediaDialog"
              >
                发送媒体
              </el-button>
              <el-button
                native-type="button"
                :icon="Document"
                data-test="open-template-dialog"
                @click="openTemplateDialog"
              >
                发送模板
              </el-button>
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

    <el-dialog
      v-model="mediaDialog"
      title="发送媒体消息"
      width="min(560px, 94vw)"
      :close-on-click-modal="!sendingMedia"
    >
      <el-alert
        v-if="mediaError"
        data-test="media-error"
        class="media-error"
        type="error"
        :title="mediaError"
        :closable="false"
        show-icon
      />
      <div class="media-upload">
        <input
          ref="mediaInput"
          class="media-file-input"
          data-testid="media-file-input"
          type="file"
          :accept="MEDIA_ACCEPT"
          aria-label="选择媒体文件"
          @change="handleMediaFileChange"
        >
        <el-button
          :icon="UploadFilled"
          :loading="mediaUploading"
          :disabled="!canUseFiles"
          @click="mediaInput?.click()"
        >
          选择文件上传
        </el-button>
        <small>
          仅支持 JPEG、PNG、WebP、PDF，且不超过 10 MiB；上传后需通过安全扫描才能发送。
        </small>
      </div>
      <p v-if="!canUseFiles" data-test="media-permission-hint" class="media-hint">
        缺少 files.write 权限，无法上传媒体文件。
      </p>
      <section v-if="canSend" data-test="media-library" class="media-library">
        <header class="media-library-heading">
          <h3>我最近上传的附件</h3>
          <small>服务端列表，刷新或重开对话后仍在；点“使用”直接进入发送队列。</small>
        </header>
        <el-alert
          v-if="libraryError"
          data-test="media-library-error"
          type="error"
          :title="libraryError"
          :closable="false"
          show-icon
        />
        <el-skeleton v-if="libraryLoading" :rows="2" animated />
        <el-empty
          v-else-if="libraryLoaded && !libraryItems.length"
          data-test="media-library-empty"
          description="还没有上传过附件，先用上方按钮上传一个。"
          :image-size="56"
        />
        <div v-else class="media-library-list">
          <article
            v-for="item in libraryItems"
            :key="item.id"
            class="media-library-item"
          >
            <strong>{{ item.filename }}</strong>
            <small>
              {{ Math.ceil(item.size_bytes / 1024) }} KiB ·
              {{ mediaMimeLabel(item.detected_mime) }}
            </small>
            <el-button
              link
              type="primary"
              data-test="media-library-use"
              @click="selectLibraryItem(item)"
            >
              使用
            </el-button>
          </article>
          <el-button
            v-if="libraryCursor"
            link
            :loading="libraryLoadingMore"
            data-test="media-library-more"
            @click="loadAttachmentLibrary(false)"
          >
            加载更多
          </el-button>
        </div>
      </section>
      <div
        v-if="mediaFiles.length"
        data-test="media-files"
        class="media-files"
      >
        <article
          v-for="file in mediaFiles"
          :key="file.fileId"
          class="media-file"
          :class="file.state"
        >
          <label>
            <input
              type="radio"
              name="media-file"
              :value="file.fileId"
              :checked="selectedMediaFileId === file.fileId"
              :disabled="file.state !== 'ready'"
              data-test="media-file-radio"
              @change="selectedMediaFileId = file.fileId"
            >
            <strong>{{ file.filename }}</strong>
            <small>
              {{ Math.ceil(file.sizeBytes / 1024) }} KiB ·
              {{ mediaMimeLabel(file.mime) }}
            </small>
          </label>
          <el-tag
            size="small"
            effect="plain"
            :type="
              file.state === 'ready'
                ? 'success'
                : file.state === 'scanning'
                  ? 'warning'
                  : 'danger'
            "
          >
            {{ mediaFileStateLabel(file) }}
          </el-tag>
          <el-button
            v-if="file.state !== 'ready'"
            link
            size="small"
            type="danger"
            @click="removeStagedMedia(file.fileId)"
          >
            移除
          </el-button>
        </article>
      </div>
      <el-empty v-else description="尚未上传媒体文件" :image-size="56" />
      <el-form label-position="top" class="media-caption">
        <el-form-item label="媒体说明（可选）">
          <el-input
            v-model="mediaCaption"
            type="textarea"
            :rows="2"
            maxlength="1024"
            show-word-limit
            placeholder="媒体说明，可留空"
          />
        </el-form-item>
      </el-form>
      <small class="media-basis">
        发送依据：{{
          selectedReplyBasisId
            ? '当前选择的入站回复依据'
            : '尚未选择入站回复依据，请先在会话中选中客户入站消息'
        }}
      </small>
      <template #footer>
        <el-button :disabled="sendingMedia" @click="mediaDialog = false">
          取消
        </el-button>
        <el-button
          type="primary"
          data-test="send-media"
          :loading="sendingMedia"
          :disabled="!canSubmitMedia"
          @click="sendMedia"
        >
          发送媒体
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="templateDialog"
      title="发送模板消息"
      width="min(560px, 94vw)"
      :close-on-click-modal="!sendingTemplate"
    >
      <el-alert
        v-if="templateError"
        data-test="template-error"
        class="media-error"
        type="error"
        :title="templateError"
        :closable="false"
        show-icon
      />
      <div v-if="loadingTemplates" class="media-hint">正在加载已审批模板…</div>
      <template v-else>
        <el-empty
          v-if="!templates.length"
          description="当前连接没有已审批模板"
          :image-size="56"
        />
        <template v-else>
          <el-form label-position="top" class="template-select">
            <el-form-item label="已审批模板" required>
              <select
                data-test="template-select"
                :value="selectedTemplateId"
                @change="onTemplateSelect"
              >
                <option value="">请选择模板</option>
                <option
                  v-for="template in templates"
                  :key="template.id"
                  :value="template.id"
                >
                  {{ template.name }} · {{ template.locale }} · v{{ template.template_version }}
                </option>
              </select>
            </el-form-item>
          </el-form>
          <template v-if="selectedTemplate">
            <el-form label-position="top" class="template-basis">
              <el-form-item label="发送依据" required>
                <select
                  data-test="template-basis"
                  :value="selectedTemplateBasisId"
                  @change="onTemplateBasisSelect"
                >
                  <option value="">请选择依据</option>
                  <option
                    v-for="basis in templateBases"
                    :key="basis.id"
                    :value="basis.id"
                  >
                    {{ templateBasisLabel(basis) }}
                  </option>
                </select>
              </el-form-item>
            </el-form>
            <el-form label-position="top" class="template-variables">
              <el-form-item
                v-for="param in templateParams"
                :key="param.key"
                :label="param.key + (param.required ? '（必填）' : '（可选）')"
              >
                <el-input
                  data-test="template-variable"
                  :model-value="templateVariables[param.key] ?? ''"
                  maxlength="1024"
                  placeholder="变量值原样发送"
                  @input="(value: string) => setTemplateVariable(param.key, value)"
                />
              </el-form-item>
            </el-form>
            <small class="media-basis">
              语言：{{ selectedTemplate.locale }} · 用途：{{ templatePurpose }}（{{
                selectedTemplateBasis ? templateBasisLabel(selectedTemplateBasis) : '未选依据'
              }}）
            </small>
            <p
              v-if="templateValidationError"
              data-test="template-validation"
              class="media-hint"
            >
              {{ templateValidationError }}
            </p>
          </template>
        </template>
      </template>
      <template #footer>
        <el-button :disabled="sendingTemplate" @click="templateDialog = false">
          取消
        </el-button>
        <el-button
          type="primary"
          data-test="send-template"
          :loading="sendingTemplate"
          :disabled="!canSubmitTemplate"
          @click="sendTemplate"
        >
          发送模板
        </el-button>
      </template>
    </el-dialog>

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

.conversation-media-state {
  display: block;
  margin-top: 0.35rem;
  color: var(--el-text-color-secondary);
}

.conversation-failed-note {
  display: block;
  margin-top: 0.35rem;
  color: var(--el-color-danger);
}

.media-error {
  margin-bottom: 0.75rem;
}

.media-upload {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  flex-wrap: wrap;
}

.media-library {
  margin: 14px 0;
  padding-top: 12px;
  border-top: 1px solid #ebeef5;
}

.media-library-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px 12px;
  margin-bottom: 8px;
}

.media-library-heading h3 {
  margin: 0;
  font-size: 14px;
}

.media-library-heading small {
  color: #909399;
}

.media-library-list {
  display: grid;
  gap: 6px;
  max-height: 200px;
  overflow: auto;
}

.media-library-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 6px 8px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
}

.media-library-item strong {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.media-library-item small {
  margin-right: auto;
  color: #909399;
}

.media-file-input {
  display: none;
}

.media-upload small,
.media-basis {
  color: var(--el-text-color-secondary);
  font-size: 0.82rem;
}

.media-hint {
  margin: 0.5rem 0 0;
  color: var(--el-color-warning);
  font-size: 0.85rem;
}

.media-files {
  display: grid;
  gap: 0.5rem;
  margin-top: 0.9rem;
}

.media-file {
  display: flex;
  align-items: center;
  gap: 0.6rem;
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  padding: 0.5rem 0.7rem;
}

.media-file label {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 1;
  min-width: 0;
}

.media-file small {
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.media-file strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.media-caption {
  margin-top: 0.9rem;
}
</style>
