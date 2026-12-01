<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type CampaignRecipientPreviewView,
  type QuotaView,
  type ConnectionCapabilities,
  type CampaignRecipientReportView,
  type CampaignReportView,
  type CampaignContentPresetSnapshotView,
  type CampaignValidationView,
  type CampaignView,
  type ConnectionView,
  type ContentPresetView,
  type MessageTemplateView,
  type VariableBinding,
} from '@wa/api-client'
import { authStore } from '../../auth/authStore'
import {
  cancelCampaign,
  pauseCampaign,
  resumeCampaign,
} from '../../../api/campaignControl'
import RecipientPreviewTable from './RecipientPreviewTable.vue'
import ContentPresetPanel from './ContentPresetPanel.vue'

const connections = ref<ConnectionView[]>([])
const templates = ref<MessageTemplateView[]>([])
const campaigns = ref<CampaignView[]>([])
const contentPresets = ref<ContentPresetView[]>([])
const validation = ref<CampaignValidationView | null>(null)
const previewRows = ref<CampaignRecipientPreviewView[]>([])
const previewCursor = ref<string | null>(null)
const previewLoading = ref(false)
const previewError = ref('')
const loading = ref(false)
const error = ref('')
const syncing = ref(false)
const submitting = ref(false)
const controlling = ref<string | null>(null)
const draftOpen = ref(false)
const connectionId = ref('')
const selectedTemplateId = ref('')
const editingCampaignId = ref<string | null>(null)
const form = reactive({
  name: '',
  tags: '',
  contactIds: '',
  importId: '',
  contentPresetId: '',
  contentPresetVersion: null as number | null,
  contentPresetSnapshot: null as CampaignContentPresetSnapshotView | null,
})
const bindings = reactive<Record<string, VariableBinding>>({})

const permissions = computed(() => new Set(authStore.session?.permissions ?? []))
const canEdit = computed(() => permissions.value.has('campaigns.edit'))
/** 冻结权限：schedule 需要 campaigns.edit + messages.send，入口与提交都按同一口径。 */
const canSchedule = computed(() => canEdit.value && permissions.value.has('messages.send'))
/** 所选连接的 send_media 能力：决定预设媒体入口是否可用。 */
const connectionCapabilities = ref<ConnectionCapabilities | null>(null)
const presetMediaCapability = computed<'supported' | 'unverified' | 'unsupported' | 'unknown'>(() => {
  const state = connectionCapabilities.value?.send_media
  return state === 'supported' || state === 'unsupported' || state === 'unverified' ? state : 'unknown'
})
const scheduleOpen = ref(false)
const scheduleTarget = ref<CampaignView | null>(null)
const scheduleAt = ref('')
const scheduling = ref(false)
const scheduleError = ref('')
/** AC17.06：排期抽屉内的额度预检提示（只读，不阻断）。 */
const scheduleQuota = ref<QuotaView>()
const scheduleQuotaLoading = ref(false)
const scheduleQuotaUnavailable = ref(false)
const canReadQuota = computed(() => permissions.value.has('usage.read'))
const scheduleEligibleCount = computed<number | null>(() => {
  const row = scheduleTarget.value
  const current = validation.value
  // 只认同一活动的预检结果；无预检或属于别的活动时不评超额。
  if (!row || !current || current.campaign_id !== row.id) return null
  return current.eligible_count
})
const scheduleOverrun = computed<{ eligible: number; remaining: number } | null>(() => {
  const quota = scheduleQuota.value
  const eligible = scheduleEligibleCount.value
  if (!quota || !quota.configured || quota.remaining === null || eligible === null) return null
  return eligible > quota.remaining ? { eligible, remaining: quota.remaining } : null
})

function scheduleQuotaLimitLabel(value: QuotaView) {
  // configured=false 一律「未配置」，不得显示 0/∞；configured=true 原样展示（负值不 clamp）。
  return value.configured ? (value.limit === null ? '—' : String(value.limit)) : '未配置'
}

function scheduleQuotaRemainingLabel(value: QuotaView) {
  return value.configured ? (value.remaining === null ? '—' : String(value.remaining)) : '未配置'
}

async function loadScheduleQuota() {
  // 每次打开抽屉都清空旧值，不复用上一次结果。
  scheduleQuota.value = undefined
  scheduleQuotaUnavailable.value = false
  if (!canReadQuota.value) {
    scheduleQuotaUnavailable.value = true
    return
  }
  scheduleQuotaLoading.value = true
  try {
    const result = await api.getQuota()
    scheduleQuota.value = result.data
  } catch {
    scheduleQuota.value = undefined
    scheduleQuotaUnavailable.value = true
  } finally {
    scheduleQuotaLoading.value = false
  }
}
const CAPABILITY_UNSUPPORTED = 'PROVIDER_CAPABILITY_UNSUPPORTED'

async function loadConnectionCapabilities(id: string) {
  connectionCapabilities.value = null
  if (!id) return
  try {
    const result = await api.getConnectionCapabilities(id)
    connectionCapabilities.value = result.data
  } catch {
    connectionCapabilities.value = null
  }
}

const capabilityChecked = ref(false)
async function checkMediaCapability() {
  capabilityChecked.value = true
  await loadConnectionCapabilities(connectionId.value)
}

// 换连接就刷新/清空能力，不能沿用上一个连接的 send_media。
watch(connectionId, id => {
  capabilityChecked.value = false
  if (!id) {
    connectionCapabilities.value = null
    return
  }
  void loadConnectionCapabilities(id)
})

function openSchedule(row: CampaignView) {
  if (!canSchedule.value) return
  scheduleTarget.value = row
  scheduleAt.value = ''
  scheduleError.value = ''
  scheduleOpen.value = true
  void loadScheduleQuota()
}

async function submitSchedule() {
  const row = scheduleTarget.value
  const token = validation.value?.validation_token
  if (!row || !token) {
    scheduleError.value = '请先对该活动执行预检，拿到 validation_token 后再排期'
    return
  }
  if (!scheduleAt.value) {
    scheduleError.value = '请选择排期时间'
    return
  }
  scheduling.value = true
  scheduleError.value = ''
  try {
    const result = await api.scheduleCampaign(
      row.id,
      { scheduled_at: new Date(scheduleAt.value).toISOString(), validation_token: token },
      row.version,
    )
    const index = campaigns.value.findIndex(item => item.id === result.data.id)
    if (index >= 0) campaigns.value[index] = result.data
    scheduleOpen.value = false
    ElMessage.success('活动已排期；发送由后端在计划时间执行')
  } catch (caught) {
    if (caught instanceof ApiError && caught.code === CAPABILITY_UNSUPPORTED) {
      // 人话解释：不降级、不重试。
      scheduleError.value =
        '当前连接不支持自由格式媒体发送（send_media 未通过）：请改用已审批模板，或更换支持媒体的连接。本次没有排期，也不会自动改成纯文本发送。'
    } else {
      scheduleError.value = describe(caught)
    }
  } finally {
    scheduling.value = false
  }
}
const canReadConnections = computed(() => permissions.value.has('connections.read'))
const canReadTemplates = computed(() => permissions.value.has('message_templates.read'))
const canSync = computed(() => permissions.value.has('message_templates.sync'))
const canPreview = computed(
  () =>
    permissions.value.has('contacts.read') &&
    permissions.value.has('messages.read'),
)
const approvedTemplates = computed(() =>
  templates.value.filter(template => template.approval === 'approved'),
)
const selectedTemplate = computed(() =>
  approvedTemplates.value.find(template => template.id === selectedTemplateId.value),
)
type ContentPresetOption = ContentPresetView & { offPage?: boolean }

const contentPresetOptions = computed<ContentPresetOption[]>(() => {
  const rows: ContentPresetOption[] = [...contentPresets.value]
  if (
    form.contentPresetId &&
    form.contentPresetSnapshot &&
    !rows.some(preset => preset.id === form.contentPresetId)
  ) {
    rows.push({
      ...form.contentPresetSnapshot,
      enabled: false,
      provider_approved: false,
      offPage: true,
      media_file_id: form.contentPresetSnapshot.media_file_id ?? null,
    })
  }
  return rows
})

function describe(caught: unknown) {
  return caught instanceof ApiError
    ? `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
        caught.traceId ? ` · trace_id=${caught.traceId}` : ''
      }`
    : caught instanceof Error
      ? caught.message
      : '活动操作失败'
}

function newIdempotencyKey() {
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

function templateVariables(template: MessageTemplateView | undefined) {
  const schema = template?.body_schema ?? {}
  const variables =
    schema && typeof schema === 'object' && 'variables' in schema
      ? (schema.variables as Record<string, unknown>)
      : {}
  return Object.keys(variables)
}

function resetBindings(template: MessageTemplateView | undefined) {
  for (const key of Object.keys(bindings)) delete bindings[key]
  for (const key of templateVariables(template)) {
    bindings[key] = {
      source: `recipient.variables.${key}`,
      fallback: '',
    }
  }
}

function reconcileBindings(template: MessageTemplateView | undefined) {
  const current = Object.fromEntries(
    Object.entries(bindings).map(([key, binding]) => [key, { ...binding }]),
  )
  resetBindings(template)
  for (const key of templateVariables(template)) {
    if (current[key]) bindings[key] = current[key]
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    await authStore.initialize()
    if (authStore.status !== 'authenticated') return
    if (!permissions.value.has('campaigns.read')) {
      throw new ApiError('FORBIDDEN', '缺少活动读取权限', 403)
    }
    // 只读活动成员可以独立查看草稿；连接和模板数据只在具备对应权限时加载。
    const connectionRequest = canReadConnections.value
      ? api.listConnections({ limit: 100 })
      : Promise.resolve({
          data: [] as ConnectionView[],
          page: { limit: 100, next_cursor: null },
          trace_id: '',
        })
    const [connectionPage, campaignPage] = await Promise.all([
      connectionRequest,
      api.listCampaigns({ limit: 100 }),
    ])
    connections.value = connectionPage.data
    if (!connectionId.value) {
      connectionId.value = connections.value[0]?.id ?? ''
    }
    campaigns.value = campaignPage.data
    if (canReadTemplates.value) await loadTemplates()
    else templates.value = []
  } catch (caught) {
    connections.value = []
    templates.value = []
    campaigns.value = []
    error.value = describe(caught)
  } finally {
    loading.value = false
  }
}

async function loadTemplates() {
  if (!connectionId.value) {
    templates.value = []
    selectedTemplateId.value = ''
    resetBindings(undefined)
    return
  }
  const templatePage = await api.listMessageTemplates({
    connection_id: connectionId.value,
    limit: 100,
  })
  templates.value = templatePage.data
  if (!approvedTemplates.value.some(template => template.id === selectedTemplateId.value)) {
    selectedTemplateId.value = approvedTemplates.value[0]?.id ?? ''
  }
  resetBindings(selectedTemplate.value)
}

async function syncTemplates() {
  if (!connectionId.value) {
    error.value = '请先选择连接'
    return
  }
  syncing.value = true
  error.value = ''
  try {
    const job = await api.syncMessageTemplates(
      connectionId.value,
      newIdempotencyKey(),
    )
    if (job.data.status === 'failed') {
      error.value = `${job.data.kind} · ${job.data.error_code ?? 'SYNC_FAILED'}`
    } else {
      ElMessage.info('模板同步已提交')
    }
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    syncing.value = false
  }
}

function openCreate() {
  if (!selectedTemplate.value) {
    error.value = '没有可用 approved 模板，不能创建活动'
    return
  }
  form.name = ''
  form.tags = ''
  form.contactIds = ''
  form.importId = ''
  form.contentPresetId = ''
  form.contentPresetVersion = null
  form.contentPresetSnapshot = null
  editingCampaignId.value = null
  validation.value = null
  resetBindings(selectedTemplate.value)
  draftOpen.value = true
}

function openEdit(campaign: CampaignView) {
  const template = approvedTemplates.value.find(
    item => item.id === campaign.message_template_id,
  )
  if (!template) {
    error.value = '活动使用的模板当前不可用'
    return
  }
  editingCampaignId.value = campaign.id
  selectedTemplateId.value = template.id
  form.name = campaign.name
  form.tags = (campaign.recipient_filter.tags ?? []).join(',')
  form.contactIds = (campaign.recipient_filter.contact_ids ?? []).join(',')
  form.importId = campaign.recipient_filter.import_id ?? ''
  form.contentPresetId = campaign.content_preset_id ?? ''
  form.contentPresetVersion = campaign.content_preset_version
  form.contentPresetSnapshot = campaign.content_preset_snapshot
  resetBindings(template)
  for (const [key, binding] of Object.entries(campaign.variable_bindings)) {
    bindings[key] = { ...binding }
  }
  draftOpen.value = true
}

function contentPresetsLoaded(rows: ContentPresetView[]) {
  contentPresets.value = rows
}

async function applyContentPreset(preset: ContentPresetView) {
  const dirty =
    Boolean(form.name.trim()) ||
    Boolean(form.tags.trim()) ||
    Boolean(form.contactIds.trim()) ||
    Boolean(form.importId.trim())
  if (
    draftOpen.value &&
    dirty &&
    form.contentPresetId !== preset.id
  ) {
    try {
      await ElMessageBox.confirm(
        '替换当前草稿中的本地内容预设？',
        '替换内容预设',
        { type: 'warning' },
      )
    } catch {
      return
    }
  }
  if (!draftOpen.value) openCreate()
  form.contentPresetId = preset.id
  form.contentPresetVersion = preset.version
  form.contentPresetSnapshot = {
    id: preset.id,
    version: preset.version,
    name: preset.name,
    body: preset.body,
    locale: preset.locale,
    variable_keys: preset.variable_keys,
    media_file_id: preset.media_file_id ?? null,
  }
}

function syncContentPresetVersion(id: string | null | undefined) {
  form.contentPresetId = id ?? ''
  const preset = contentPresets.value.find(item => item.id === id)
  form.contentPresetVersion = preset?.version ?? null
  form.contentPresetSnapshot = preset
    ? {
        id: preset.id,
        version: preset.version,
        name: preset.name,
        body: preset.body,
        locale: preset.locale,
        variable_keys: preset.variable_keys,
        media_file_id: preset.media_file_id ?? null,
      }
    : null
}

function presetOptionLabel(preset: ContentPresetView) {
  if (
    preset.id === form.contentPresetId &&
    form.contentPresetSnapshot?.version !== null &&
    form.contentPresetVersion !== null
  ) {
    return `${form.contentPresetSnapshot?.name ?? preset.name} · v${form.contentPresetVersion}`
  }
  return `${preset.name} · v${preset.version}`
}

async function saveDraft() {
  if (!selectedTemplate.value) return
  if (!form.name.trim()) {
    error.value = '请填写活动名称'
    return
  }
  error.value = ''
  const tags = form.tags
    .split(',')
    .map(value => value.trim())
    .filter(Boolean)
  const contactIds = form.contactIds
    .split(',')
    .map(value => value.trim())
    .filter(Boolean)
  const importId = form.importId.trim()
  if (!tags.length && !contactIds.length && !importId) {
    error.value = '标签、联系人 ID、导入 ID 至少选择一项'
    return
  }
  submitting.value = true
  const variableBindings = Object.fromEntries(
    Object.entries(bindings).map(([key, binding]) => [
      key,
      {
        source: binding.source,
        ...(binding.fallback?.trim()
          ? { fallback: binding.fallback.trim() }
          : {}),
      },
    ]),
  )
  try {
    const payload = {
      name: form.name.trim(),
      connection_id: selectedTemplate.value.connection_id,
      message_template_id: selectedTemplate.value.id,
      locale: selectedTemplate.value.locale,
      variable_bindings: variableBindings,
      recipient_filter: {
        tags,
        contact_ids: contactIds,
        import_id: importId || null,
      },
      content_preset_id: form.contentPresetId || null,
      content_preset_version: form.contentPresetVersion,
    }
    if (editingCampaignId.value) {
      const current = campaigns.value.find(
        campaign => campaign.id === editingCampaignId.value,
      )
      if (!current) throw new Error('活动草稿已变化，请刷新')
      await api.updateCampaign(editingCampaignId.value, payload, current.version)
    } else {
      await api.createCampaign(payload, newIdempotencyKey())
    }
    ElMessage.success(editingCampaignId.value ? '活动草稿已更新' : '活动草稿已保存')
    draftOpen.value = false
    await load()
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

type CampaignControlAction = 'pause' | 'resume' | 'cancel'

function canPause(row: CampaignView) {
  return row.status === 'scheduled' || row.status === 'running'
}

function canResume(row: CampaignView) {
  return (
    row.status === 'paused' &&
    canEdit.value &&
    permissions.value.has('messages.send')
  )
}

function formatScheduledAt(value: string) {
  // 后端存 naive UTC（不带时区后缀）；补 Z 再交给 Intl，避免被浏览器当成本地时间。
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZoneName: 'short',
  }).format(date)
}

function canCancel(row: CampaignView) {
  return (
    row.status === 'draft' ||
    row.status === 'validating' ||
    row.status === 'scheduled' ||
    row.status === 'running' ||
    row.status === 'paused'
  )
}

async function controlCampaign(row: CampaignView, action: CampaignControlAction) {
  if (!canEdit.value || controlling.value) return
  controlling.value = row.id
  error.value = ''
  try {
    const response =
      action === 'pause'
        ? await pauseCampaign(row.id, row.version)
        : action === 'resume'
          ? await resumeCampaign(row.id, row.version)
          : await cancelCampaign(row.id, row.version)
    const updated = response.data
    const index = campaigns.value.findIndex(item => item.id === updated.id)
    if (index === -1) campaigns.value = [...campaigns.value, updated]
    else campaigns.value[index] = updated
    ElMessage.success(
      action === 'pause'
        ? '活动已暂停'
        : action === 'resume'
          ? '活动已恢复'
          : '活动已取消',
    )
  } catch (caught) {
    if (caught instanceof ApiError && caught.code === 'VERSION_CONFLICT') {
      await load()
      error.value = '活动版本已变化，正在刷新最新状态，请重试'
    } else if (caught instanceof ApiError && caught.code === 'PRECONDITION_REQUIRED') {
      error.value = '缺少版本前置条件，操作未提交，请刷新后重试'
    } else if (caught instanceof ApiError && caught.code === 'STATE_CONFLICT') {
      error.value = '当前状态不允许该操作，请刷新页面后重试'
    } else {
      error.value = describe(caught)
    }
  } finally {
    controlling.value = null
  }
}

async function waitForJob(jobId: string) {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    const job = (await api.getJob(jobId)).data
    if (['succeeded', 'failed', 'cancelled'].includes(job.status)) return job
    await new Promise(resolve => globalThis.setTimeout(resolve, 1000))
  }
  throw new Error('验证任务超时，请刷新后重试')
}

function resetPreviews() {
  previewRows.value = []
  previewCursor.value = null
  previewLoading.value = false
  previewError.value = ''
}

async function loadRecipientPreviews(campaignId: string, cursor = '') {
  if (!canPreview.value) {
    previewError.value = '缺少 contacts.read 或 messages.read 权限，不能查看收件人预览'
    return
  }
  previewLoading.value = true
  previewError.value = ''
  try {
    const page = await api.listCampaignRecipientPreviews(campaignId, {
      limit: 20,
      ...(cursor ? { cursor } : {}),
    })
    previewRows.value = cursor
      ? [...previewRows.value, ...page.data]
      : page.data
    previewCursor.value = page.page.next_cursor ?? null
  } catch (caught) {
    previewError.value = describe(caught)
    if (!cursor) {
      previewRows.value = []
      previewCursor.value = null
    }
  } finally {
    previewLoading.value = false
  }
}

async function loadMorePreviews() {
  if (!validation.value || !previewCursor.value) return
  await loadRecipientPreviews(validation.value.campaign_id, previewCursor.value)
}

async function validateDraft(campaign: CampaignView) {
  if (!canEdit.value) return
  submitting.value = true
  error.value = ''
  resetPreviews()
  try {
    const job = await api.validateCampaign(
      campaign.id,
      campaign.version,
      newIdempotencyKey(),
    )
    const terminal = await waitForJob(job.data.id)
    if (terminal.status !== 'succeeded') {
      error.value = `${terminal.status} · ${terminal.error_code ?? 'CAMPAIGN_VALIDATION_FAILED'}`
      return
    }
    const result = terminal.result_resource
    if (!result?.id) {
      error.value = '验证成功但缺少结果标识'
      return
    }
    validation.value = (
      await api.getCampaignValidation(campaign.id, result.id)
    ).data
    await loadRecipientPreviews(campaign.id)
  } catch (caught) {
    error.value = describe(caught)
  } finally {
    submitting.value = false
  }
}

watch(connectionId, () => {
  void loadTemplates().catch(caught => {
    error.value = describe(caught)
  })
})

watch(selectedTemplateId, () => {
  // 编辑草稿切换模板时保留同名变量绑定，避免 watcher 覆盖已保存的 fallback。
  if (editingCampaignId.value) reconcileBindings(selectedTemplate.value)
  else resetBindings(selectedTemplate.value)
})

/** F11.03 活动报告：14 桶计数 + 收件人明细（游标累加）。 */
const canReadCampaigns = computed(() => permissions.value.has('campaigns.read'))
const reportOpen = ref(false)
const reportCampaign = ref<CampaignView | null>(null)
const report = ref<CampaignReportView | null>(null)
const reportLoading = ref(false)
const reportError = ref('')
const recipients = ref<CampaignRecipientReportView[]>([])
const recipientCursor = ref<string | null>(null)
const recipientStatus = ref<CampaignRecipientReportView['status'] | ''>('')
const recipientsLoading = ref(false)
const recipientsError = ref('')
let reportRequest = 0

const RECIPIENT_STATUSES: Array<CampaignRecipientReportView['status']> = [
  'pending', 'suppressed', 'queued', 'submitting', 'retry_wait',
  'accepted', 'delivered', 'read', 'failed', 'unknown', 'cancelled',
]

/** 报告标题必须按 campaign_status 说真话：cancelled/failed 不能写「正在投递」。 */
const REPORT_STATUS: Record<CampaignReportView['campaign_status'], { label: string; type: 'success' | 'warning' | 'danger' | 'info' | 'primary' }> = {
  completed: { label: '已完成投递流程（不等于全部送达）', type: 'success' },
  running: { label: '投递进行中', type: 'primary' },
  paused: { label: '活动已暂停，投递未完成', type: 'warning' },
  scheduled: { label: '尚未开始投递', type: 'info' },
  draft: { label: '草稿，尚未发送', type: 'info' },
  validating: { label: '预检中，尚未发送', type: 'info' },
  cancelled: { label: '活动已取消，投递未完成', type: 'danger' },
  failed: { label: '活动失败，投递未完成', type: 'danger' },
}
const UNKNOWN_REPORT_STATUS = { label: '状态未知，投递情况以明细为准', type: 'info' as const }
const reportStatus = computed(() => {
  const current = report.value
  if (!current) return REPORT_STATUS.draft
  if (current.completed) return REPORT_STATUS.completed
  // 线上可能「旧前端 × 新后端」：契约外状态不能查表得到 undefined 再取 .type 白屏。
  return (
    (REPORT_STATUS as Record<string, (typeof REPORT_STATUS)[keyof typeof REPORT_STATUS]>)[
      current.campaign_status
    ] ?? UNKNOWN_REPORT_STATUS
  )
})

const reportHasData = computed(
  () => Boolean(report.value) && (report.value!.timeline.length > 0 || report.value!.counts.selected > 0),
)

const COUNT_GROUPS: Array<{ title: string; keys: Array<keyof CampaignReportView['counts']> }> = [
  { title: '已选与可投', keys: ['selected', 'eligible'] },
  { title: '抑制与待处理', keys: ['suppressed', 'pending'] },
  { title: '进行中', keys: ['queued', 'submitting', 'retry_wait'] },
  { title: '终态', keys: ['accepted', 'delivered', 'read', 'failed', 'unknown', 'cancelled'] },
]

/** 口径文案：accepted 不是送达、unknown 不并入失败、completed 不等于全部送达。 */
const COUNT_LABELS: Record<keyof CampaignReportView['counts'], string> = {
  selected: '已选 selected',
  eligible: '可投 eligible',
  suppressed: '抑制 suppressed',
  pending: '待处理 pending',
  queued: '排队中 queued',
  submitting: '提交中 submitting',
  retry_wait: '重试等待 retry_wait',
  accepted: '已接受 accepted（非已送达）',
  delivered: '已送达 delivered',
  read: '已读 read',
  failed: '失败 failed',
  unknown: '结果未知 unknown（不并入失败）',
  cancelled: '已取消 cancelled',
  delivered_total: 'delivered_total（派生值，不是桶）',
}

function describeReport(caught: unknown) {
  if (caught instanceof ApiError) {
    return `HTTP ${caught.status} · ${caught.code} · ${caught.message}${
      caught.traceId ? ` · trace_id=${caught.traceId}` : ''
    }`
  }
  return caught instanceof Error ? caught.message : '报告读取失败，请重试。'
}

async function loadReport(id: string) {
  const request = ++reportRequest
  reportLoading.value = true
  reportError.value = ''
  report.value = null
  try {
    const result = await api.getCampaignReport(id)
    if (request !== reportRequest) return
    report.value = result.data
  } catch (caught) {
    if (request !== reportRequest) return
    reportError.value = describeReport(caught)
  } finally {
    if (request === reportRequest) reportLoading.value = false
  }
}

async function loadRecipients(id: string, reset = false) {
  const request = reportRequest
  recipientsLoading.value = true
  recipientsError.value = ''
  if (reset) {
    recipients.value = []
    recipientCursor.value = null
  }
  try {
    const result = await api.listCampaignRecipients(id, {
      status: recipientStatus.value || undefined,
      limit: 50,
      cursor: reset ? undefined : recipientCursor.value ?? undefined,
    })
    if (request !== reportRequest) return
    // 逐页累加；每桶累计数必须与报告的对应桶一致。
    recipients.value = reset ? result.data : [...recipients.value, ...result.data]
    recipientCursor.value = result.page.next_cursor ?? null
  } catch (caught) {
    if (request !== reportRequest) return
    recipientsError.value = describeReport(caught)
  } finally {
    if (request === reportRequest) recipientsLoading.value = false
  }
}

function openReport(row: CampaignView) {
  reportCampaign.value = row
  reportOpen.value = true
  recipientStatus.value = ''
  void loadReport(row.id)
  void loadRecipients(row.id, true)
}

watch(recipientStatus, () => {
  if (!reportCampaign.value || !reportOpen.value) return
  void loadRecipients(reportCampaign.value.id, true)
})

onMounted(() => {
  void load()
})
</script>

<template>
  <section class="workspace-page">
    <div class="page-heading">
      <div>
        <h1>营销活动</h1>
        <p>选择已审批模板、配置受众与逐人变量并执行预检；排期需先预检，页面不直接发送。</p>
      </div>
      <el-tag type="warning" effect="plain">F11.01-A · draft/validate</el-tag>
    </div>

    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />

    <div v-if="canEdit" style="display: flex; align-items: center; gap: 10px; margin-top: 16px">
      <el-button
        data-test="check-media-capability"
        @click="checkMediaCapability"
      >
        检查连接媒体能力
      </el-button>
      <span style="color: var(--el-text-color-secondary); font-size: 13px">
        当前 send_media：{{ presetMediaCapability }}
      </span>
    </div>

    <ContentPresetPanel
      v-if="canEdit"
      :can-edit="canEdit"
      :media-capability="presetMediaCapability"
      @loaded="contentPresetsLoaded"
      @select="applyContentPreset"
    />

    <el-card shadow="never">
      <div class="resource-toolbar">
        <el-select
          v-model="connectionId"
          aria-label="连接"
          placeholder="选择连接"
          data-test="connection-select"
        >
          <el-option
            v-for="connection in connections"
            :key="connection.id"
            :label="connection.name"
            :value="connection.id"
          />
        </el-select>
        <el-select
          v-model="selectedTemplateId"
          aria-label="消息模板"
          placeholder="选择 approved 模板"
          data-test="template-select"
        >
          <el-option
            v-for="template in approvedTemplates"
            :key="template.id"
            :label="`${template.name} · ${template.locale}`"
            :value="template.id"
          />
        </el-select>
        <el-button
          v-if="canSync"
          data-test="sync-templates"
          :loading="syncing"
          @click="syncTemplates"
        >
          同步模板
        </el-button>
        <el-button
          v-if="canEdit"
          type="primary"
          data-test="new-campaign"
          :disabled="!selectedTemplate"
          @click="openCreate"
        >
          新建活动
        </el-button>
      </div>
      <el-empty
        v-if="!loading && !templates.length"
        description="没有可用模板；当前 provider templates 能力不支持。"
      />
    </el-card>

    <el-card shadow="never">
      <el-skeleton v-if="loading" :rows="4" animated />
      <el-empty v-else-if="!campaigns.length" description="没有活动草稿" />
      <el-table v-else :data="campaigns" stripe data-test="campaign-table">
        <el-table-column label="活动" min-width="200">
          <template #default="{ row }">
            {{ row.name }}
            <el-tag
              v-if="row.content_preset_snapshot?.media_file_id"
              type="success"
              effect="plain"
              data-test="campaign-media-hint"
            >
              含媒体附件
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="110" />
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column label="原计划时间" width="190">
          <template #default="{ row }">
            <span
              v-if="row.scheduled_at"
              data-test="campaign-scheduled-at"
            >
              {{ formatScheduledAt(row.scheduled_at) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="260">
          <template #default="{ row }">
            <el-button
              v-if="canSchedule && row.status === 'draft'"
              link
              type="warning"
              data-test="schedule-campaign"
              @click="openSchedule(row)"
            >
              排期
            </el-button>
            <el-button
              v-if="canReadCampaigns"
              link
              type="primary"
              data-test="open-report"
              @click="openReport(row)"
            >
              报告
            </el-button>
            <el-button
              link
              type="primary"
              data-test="validate-campaign"
              :disabled="row.status !== 'draft' || submitting || !canEdit"
              @click="validateDraft(row)"
            >
              预检
            </el-button>
            <el-button
              v-if="canEdit"
              link
              data-test="edit-campaign"
              :disabled="row.status !== 'draft'"
              @click="openEdit(row)"
            >
              编辑
            </el-button>
            <el-button
              v-if="canEdit && canPause(row)"
              link
              type="warning"
              data-test="pause-campaign"
              :disabled="controlling !== null || submitting"
              @click="controlCampaign(row, 'pause')"
            >
              暂停
            </el-button>
            <el-button
              v-if="canEdit && canResume(row)"
              link
              type="success"
              data-test="resume-campaign"
              :disabled="controlling !== null || submitting"
              @click="controlCampaign(row, 'resume')"
            >
              恢复
            </el-button>
            <span
              v-if="canEdit && canResume(row)"
              class="campaign-resume-hint"
              data-test="resume-hint"
            >
              {{ row.scheduled_at ? `按原计划时间恢复（${formatScheduledAt(row.scheduled_at)}）` : '按原计划时间恢复' }}
            </span>
            <el-button
              v-if="canEdit && canCancel(row)"
              link
              type="danger"
              data-test="cancel-campaign"
              :disabled="controlling !== null || submitting"
              @click="controlCampaign(row, 'cancel')"
            >
              取消
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card v-if="validation" shadow="never">
      <template #header>最近预检结果</template>
      <el-descriptions :column="1" border>
        <el-descriptions-item label="eligible_count">
          {{ validation.eligible_count }}
        </el-descriptions-item>
        <el-descriptions-item label="suppressed_count">
          {{ validation.suppressed_count }}
        </el-descriptions-item>
        <el-descriptions-item label="errors">
          {{ validation.errors.length }}
        </el-descriptions-item>
      </el-descriptions>
      <el-table v-if="validation.errors.length" :data="validation.errors" size="small">
        <el-table-column prop="contact_id" label="联系人" min-width="220" />
        <el-table-column prop="code" label="错误" width="180" />
        <el-table-column label="变量" min-width="180">
          <template #default="{ row }">
            {{ (row.variables ?? []).join(', ') }}
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <template v-if="validation">
      <el-alert
        v-if="!canPreview"
        title="缺少 contacts.read 或 messages.read 权限，不能查看收件人预览"
        type="warning"
        :closable="false"
        show-icon
      />
      <template v-else>
        <el-alert
          v-if="previewError"
          :title="previewError"
          type="error"
          :closable="false"
          show-icon
        />
        <RecipientPreviewTable
          :source="previewRows"
          :next-cursor="previewCursor"
          :loading="previewLoading"
          @load-next="loadMorePreviews"
        />
      </template>
    </template>

    <el-dialog
      v-model="draftOpen"
      :title="editingCampaignId ? '编辑活动草稿' : '新建活动草稿'"
      width="min(520px, 94vw)"
    >
      <el-form label-position="top">
        <el-form-item label="活动名称" required>
          <el-input v-model="form.name" aria-label="活动名称" maxlength="80" />
        </el-form-item>
        <el-form-item label="收件人标签">
          <el-input
            v-model="form.tags"
            aria-label="收件人标签"
            placeholder="多个标签用逗号分隔"
          />
        </el-form-item>
        <el-form-item label="联系人 ID">
          <el-input
            v-model="form.contactIds"
            aria-label="联系人 ID"
            placeholder="多个 UUID 用逗号分隔"
          />
        </el-form-item>
        <el-form-item label="导入 ID">
          <el-input v-model="form.importId" aria-label="导入 ID" />
        </el-form-item>
        <el-form-item label="本地内容预设">
          <el-select
            v-model="form.contentPresetId"
            data-test="content-preset-select"
            aria-label="本地内容预设"
            clearable
            placeholder="不使用本地预设"
            @change="syncContentPresetVersion"
          >
            <el-option
              v-for="preset in contentPresetOptions"
              :key="preset.id"
              :label="`${presetOptionLabel(preset)}${
                preset.enabled
                  ? ''
                  : preset.offPage
                    ? ' · 不在当前列表'
                    : ' · 已归档'
              }`"
              :value="preset.id"
              :disabled="!preset.enabled && preset.id !== form.contentPresetId"
            />
          </el-select>
        </el-form-item>
        <el-form-item
          v-if="form.contentPresetSnapshot"
          label="固定预设快照（只读）"
        >
          <el-input
            :model-value="form.contentPresetSnapshot.body"
            type="textarea"
            :rows="3"
            disabled
            aria-label="固定预设快照"
          />
        </el-form-item>
        <el-form-item
          v-for="(binding, key) in bindings"
          :key="key"
          :label="`${key} 变量`"
        >
          <el-select v-model="binding.source" :aria-label="`${key} 来源`">
            <el-option
              :value="`recipient.variables.${key}`"
              label="联系人导入变量"
            />
            <el-option value="recipient.display_name" label="联系人姓名" />
            <el-option value="recipient.phone_masked" label="遮罩手机号" />
          </el-select>
          <el-input
            v-model="binding.fallback"
            :aria-label="`${key} fallback`"
            placeholder="可选 fallback"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="draftOpen = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveDraft">
          保存活动
        </el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="scheduleOpen" title="排期发送" width="min(520px, 94vw)">
      <el-alert
        v-if="scheduleError"
        class="schedule-error"
        type="error"
        :title="scheduleError"
        :closable="false"
        show-icon
      />
      <p class="schedule-hint">
        排期前请先预检；后端会校验快照媒体与连接 send_media 能力，不满足时返回 409 且不写入。
      </p>
      <section class="schedule-quota" aria-label="额度预检" data-test="schedule-quota">
        <el-skeleton v-if="scheduleQuotaLoading" :rows="1" animated data-test="schedule-quota-loading" />
        <el-alert
          v-else-if="scheduleQuotaUnavailable"
          type="info"
          :closable="false"
          show-icon
          data-test="schedule-quota-unavailable"
          title="额度信息暂不可用"
        />
        <template v-else-if="scheduleQuota">
          <p class="schedule-quota-values">
            本月额度
            <strong data-test="schedule-quota-limit">{{ scheduleQuotaLimitLabel(scheduleQuota) }}</strong>
            ，剩余
            <strong data-test="schedule-quota-remaining">{{ scheduleQuotaRemainingLabel(scheduleQuota) }}</strong>
          </p>
          <el-alert
            v-if="scheduleOverrun"
            type="warning"
            :closable="false"
            show-icon
            data-test="schedule-quota-overrun"
            :title="`本次预计发送 ${scheduleOverrun.eligible} 人，本月剩余 ${scheduleOverrun.remaining}`"
            description="预计人数来自预检快照，是上界；派发前还会重新校验，本次仍可继续排期。"
          />
        </template>
      </section>

      <el-date-picker
        v-model="scheduleAt"
        type="datetime"
        aria-label="排期时间"
        placeholder="选择计划发送时间"
        value-format="YYYY-MM-DDTHH:mm:ss"
      />
      <template #footer>
        <el-button @click="scheduleOpen = false">取消</el-button>
        <el-button type="primary" :loading="scheduling" data-test="confirm-schedule" @click="submitSchedule">
          确认排期
        </el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="reportOpen" title="活动报告" width="min(780px, 96vw)">
      <el-skeleton v-if="reportLoading" :rows="4" animated data-test="report-loading" />
      <el-alert
        v-else-if="reportError"
        class="report-error"
        type="error"
        :title="reportError"
        :closable="false"
        show-icon
      />
      <el-empty
        v-else-if="!report || !reportHasData"
        class="report-empty"
        description="该活动暂无报告数据"
      />
      <template v-else>
        <div class="report-head">
          <el-tag :type="reportStatus.type" data-test="report-completed">
            {{ reportStatus.label }}
          </el-tag>
          <span data-test="report-delivered-total">
            delivered_total（派生值）：{{ report.counts.delivered_total }}
          </span>
          <span v-if="report.scheduled_at">计划时间 {{ formatScheduledAt(report.scheduled_at) }}</span>
        </div>
        <div class="report-groups">
          <section v-for="group in COUNT_GROUPS" :key="group.title" class="report-group">
            <h4>{{ group.title }}</h4>
            <dl>
              <div v-for="key in group.keys" :key="key" :data-test="'count-' + String(key)">
                <dt>{{ COUNT_LABELS[key] }}</dt>
                <dd>{{ report.counts[key] }}</dd>
              </div>
            </dl>
          </section>
        </div>
        <p v-if="report.timeline_truncated" class="report-truncated" data-test="report-truncated">
          只显示最近 50 条
        </p>
        <div class="report-recipients">
          <el-select v-model="recipientStatus" aria-label="收件人状态筛选" style="width: 200px" clearable>
            <el-option label="全部状态" value="" />
            <el-option v-for="status in RECIPIENT_STATUSES" :key="status" :label="status" :value="status" />
          </el-select>
          <el-alert
            v-if="recipientsError"
            class="report-recipients-error"
            type="error"
            :title="recipientsError"
            :closable="false"
            show-icon
          />
          <el-table :data="recipients" size="small" data-test="recipient-table">
            <el-table-column prop="contact_id" label="联系人" min-width="220" />
            <el-table-column prop="status" label="状态" width="120" />
            <el-table-column prop="eligibility" label="可投性" width="120" />
            <el-table-column prop="reason_code" label="原因码" width="140" />
            <el-table-column prop="occurred_at" label="时间" min-width="180" />
          </el-table>
          <el-empty v-if="!recipients.length && !recipientsLoading" description="没有符合条件的收件人明细" />
          <el-button
            v-if="recipientCursor"
            class="report-load-more"
            :loading="recipientsLoading"
            data-test="load-more-recipients"
            @click="reportCampaign && loadRecipients(reportCampaign.id)"
          >
            加载更多
          </el-button>
        </div>
      </template>
    </el-dialog>

  </section>
</template>
