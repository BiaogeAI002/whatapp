import type { components } from './generated/schema'

export type VersionInfo = components['schemas']['VersionInfo']
export type LoginRequest = components['schemas']['LoginRequest']
export type SessionView = components['schemas']['SessionView']
export type ChallengeView = components['schemas']['ChallengeView']
export type AcceptInvitationRequest = components['schemas']['AcceptInvitationRequest']
export type MemberView = components['schemas']['MemberView']
export type OnlineMemberView = components['schemas']['OnlineMemberView']
export type MfaVerifyRequest = components['schemas']['MfaVerifyRequest']
export type CsrfView = components['schemas']['CsrfView']
export type SessionListItemView = components['schemas']['SessionListItemView']
export type OrganizationView = components['schemas']['OrganizationView']
export type MemberInvitationRequest = components['schemas']['CreateMemberInvitationRequest']
export type CreateOrganizationRequest = components['schemas']['CreateOrganizationRequest']
export type PatchOrganizationRequest = components['schemas']['PatchOrganizationRequest']
export type PatchMemberRequest = components['schemas']['PatchMemberRequest']
export type InvitationIssueEnvelope = components['schemas']['InvitationIssueEnvelope']
export type InvitationView = components['schemas']['InvitationView']
export type TenantView = components['schemas']['TenantView']
export type DomainView = components['schemas']['DomainView']
export type CreateTenantRequest = components['schemas']['CreateTenantRequest']
export type PatchTenantRequest = components['schemas']['PatchTenantRequest']
export type CreateDomainRequest = components['schemas']['CreateDomainRequest']
export type DomainCreateView = components['schemas']['DomainCreateView']
export type JobView = components['schemas']['JobView']
export type PlatformJobView = components['schemas']['PlatformJobView']
export type PrivacyRequestView = components['schemas']['PrivacyRequestView']
export type PrivacyExportView = components['schemas']['PrivacyExportView']
export type PrivacyEraseView = components['schemas']['PrivacyEraseView']
export type CreatePrivacyRequest = components['schemas']['CreatePrivacyRequest']
export type RejectPrivacyRequest = components['schemas']['RejectPrivacyRequest']
export type PrivacyApprovalView = components['schemas']['PrivacyApprovalView']
export interface JobQuery {
  status?: JobView['status']
  kind?: string
  from?: string
  to?: string
  limit?: number
  cursor?: string
}
export interface PlatformJobQuery {
  status?: PlatformJobView['status']
  kind?: string
  from?: string
  to?: string
  limit?: number
  cursor?: string
}
export type PlatformLoginRequest = components['schemas']['PlatformLoginRequest']
export type PlatformSessionView = components['schemas']['PlatformSessionView']
export type CreateRoleRequest = components['schemas']['CreateRoleRequest']
export type PatchRoleRequest = components['schemas']['PatchRoleRequest']
export type RoleView = components['schemas']['RoleView']
export type CreateResourceGrantRequest = components['schemas']['CreateResourceGrantRequest']
export type ResourceGrantView = components['schemas']['ResourceGrantView']
export type CreateSupportAccessRequest = components['schemas']['CreateSupportAccessRequest']
export type ApproveSupportAccessRequest = components['schemas']['ApproveSupportAccessRequest']
export type SupportAccessRequestView = components['schemas']['SupportAccessRequestView']
export type SupportAccessGrantView = components['schemas']['SupportAccessGrantView']
export type CreateSupportSessionRequest = components['schemas']['CreateSupportSessionRequest']
export type SupportSessionView = components['schemas']['SupportSessionView']
export type SupportMemberView = components['schemas']['SupportMemberView']
export type SupportOrganizationView = components['schemas']['SupportOrganizationView']
export type DashboardView = components['schemas']['DashboardView']
export type DashboardSourceError = components['schemas']['DashboardSourceError']
export type DashboardConversationRef = components['schemas']['DashboardConversationRef']
export type DashboardRanking = components['schemas']['DashboardRanking']
export type ProductCatalogItem = components['schemas']['ProductCatalogItem']
export type QuickReplyView = components['schemas']['QuickReplyView']
export type CreateQuickReplyRequest = components['schemas']['CreateQuickReplyRequest']
export type PatchQuickReplyRequest = components['schemas']['PatchQuickReplyRequest']
export type ContactView = components['schemas']['ContactView']
export type CreateContactRequest = components['schemas']['CreateContactRequest']
export type PatchContactRequest = components['schemas']['PatchContactRequest']
export type ConsentEventView = components['schemas']['ConsentEventView']
export type ConsentEventRequest = components['schemas']['ConsentEventRequest']
export type OptOutRequest = components['schemas']['OptOutRequest']
export type ContactImportView = components['schemas']['ContactImportView']
export type ContactImportRowView = components['schemas']['ContactImportRowView']
export type ContactImportFileColumns =
  components['schemas']['ContactImportFileColumns']
export type ImportMapping = components['schemas']['ImportMapping']
export type CreateManualImportRequest =
  components['schemas']['CreateManualImportRequest']
export type CreateFileImportRequest =
  components['schemas']['CreateFileImportRequest']
export type ImportErrorsExportRequest =
  components['schemas']['ImportErrorsExportRequest']
export type ContactsExportFilters =
  components['schemas']['ContactsExportFilters']
export type ContactsExportRequest =
  components['schemas']['ContactsExportRequest']
export type CreateExportRequest =
  ImportErrorsExportRequest | ContactsExportRequest
export type ExportView = components['schemas']['ExportView']
export type DownloadTicketView = components['schemas']['DownloadTicketView']
export type ResolveContactImportRequest =
  components['schemas']['ResolveContactImportRequest']
export type ConfirmContactImportRequest =
  components['schemas']['ConfirmContactImportRequest']
export type UploadIntentRequest = components['schemas']['UploadIntentRequest']
export type UploadIntentView = components['schemas']['UploadIntentView']
export type CompleteFileRequest = components['schemas']['CompleteFileRequest']
export type FileView = components['schemas']['FileView']
export type VisitorConversationView = components['schemas']['VisitorConversationView']
export type VisitorMessageView = components['schemas']['VisitorMessageView']
export type TransferConversationRequest = components['schemas']['TransferConversationRequest']
export type CreateMemberMessageRequest = components['schemas']['CreateMemberMessageRequest']
export type MessageCursorRequest = components['schemas']['MessageCursorRequest']
export type KeywordRuleView = components['schemas']['KeywordRuleView']
export type CreateKeywordRuleRequest = components['schemas']['CreateKeywordRuleRequest']
export type PatchKeywordRuleRequest = components['schemas']['PatchKeywordRuleRequest']
export type KeywordHitView = components['schemas']['KeywordHitView']
export type KeywordMonitorSummary = components['schemas']['KeywordMonitorSummary']
export type KeywordBaselineView = components['schemas']['KeywordBaselineView']
export type KeywordScanRequest = components['schemas']['KeywordScanRequest']
export type KeywordScanView = components['schemas']['KeywordScanView']
export type ProviderConfigView = components['schemas']['ProviderConfigView']
export type CreateProviderConfigRequest = components['schemas']['CreateProviderConfigRequest']
export type ConnectionView = components['schemas']['ConnectionView']
export type ConnectionStatus = components['schemas']['ConnectionStatus']
export type CreateConnectionRequest = components['schemas']['CreateConnectionRequest']
export type PatchConnectionRequest = components['schemas']['PatchConnectionRequest']
export type OnboardingIntentView = components['schemas']['OnboardingIntentView']
export type CreateConnectionAssignmentRequest = components['schemas']['CreateConnectionAssignmentRequest']
export type ConnectionAssignmentView = components['schemas']['ConnectionAssignmentView']
export type ConnectionEventView = components['schemas']['ConnectionEventView']
export type ConnectionCapabilities = components['schemas']['ConnectionCapabilities']
export type ConversationView = components['schemas']['ConversationView']
export type ApiConversationView = components['schemas']['ApiConversationView']
export type ConversationListEnvelope = {
  data: ConversationView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type MessageView = components['schemas']['MessageView']
export type MessageAttachmentView =
  components['schemas']['MessageAttachmentView']
export type ApiMessageView = components['schemas']['ApiMessageView']
export type MessageListEnvelope = {
  data: MessageView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type PatchConversationRequest = components['schemas']['PatchConversationRequest']
export type AssignConversationRequest = components['schemas']['AssignConversationRequest']
export type MarkConversationReadRequest = components['schemas']['MarkConversationReadRequest']
export type ReplyBasesView = components['schemas']['ReplyBasesView']
export type SendTextMessageRequest = components['schemas']['SendTextMessageRequest']
export type SendMediaMessageRequest = components['schemas']['SendMediaMessageRequest']
export type SendTemplateMessageRequest = components['schemas']['SendTemplateMessageRequest']
export type ManualMessageReconciliationRequest =
  components['schemas']['ManualMessageReconciliationRequest']
export type MessageReconciliationResult =
  components['schemas']['MessageReconciliationResult']
export type ApiKeyView = components['schemas']['ApiKeyView']
export type ApiKeyIssueView = components['schemas']['ApiKeyIssueView']
export type CreateApiKeyRequest = components['schemas']['CreateApiKeyRequest']
export type CreateApiTestRequest = components['schemas']['CreateApiTestRequest']
export type ApiRequestView = components['schemas']['ApiRequestView']
export type ApiUsageView = components['schemas']['ApiUsageView']
export type AnnouncementView = components['schemas']['AnnouncementView']
export type AnnouncementOrganizationView =
  components['schemas']['AnnouncementOrganizationView']
export type CreateAnnouncementRequest =
  components['schemas']['CreateAnnouncementRequest']
export type PatchAnnouncementRequest =
  components['schemas']['PatchAnnouncementRequest']
export type DictionaryValueView = components['schemas']['DictionaryValueView']
export type DictionaryCategory = DictionaryValueView['category']
export type CreateDictionaryValueRequest =
  components['schemas']['CreateDictionaryValueRequest']
export type PatchDictionaryValueRequest =
  components['schemas']['PatchDictionaryValueRequest']
export type AuditLogView = components['schemas']['AuditLogView']
export type PlatformAuditLogView =
  components['schemas']['PlatformAuditLogView']
export type NotificationLogView = components['schemas']['NotificationLogView']
export type SettingNamespaceView = components['schemas']['SettingNamespaceView']
export type SettingCandidateView = components['schemas']['SettingCandidateView']
export type SettingRevisionView = components['schemas']['SettingRevisionView']
export type SettingRevisionSummaryView =
  components['schemas']['SettingRevisionSummaryView']
export type SettingRevisionListEnvelope =
  components['schemas']['ListEnvelope_SettingRevisionSummaryView_']
export type RuntimeLogView = components['schemas']['RuntimeLogView']

export type MessageTemplateApproval =
  | 'unverified'
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'disabled'

export interface MessageTemplateView {
  id: string
  connection_id: string
  name: string
  locale: string
  template_version: number
  approval: MessageTemplateApproval
  body_schema: Record<string, unknown>
  version: number
}

export interface MessageTemplateQuery {
  connection_id?: string
  approval?: MessageTemplateApproval
  locale?: string
  limit?: number
  cursor?: string
}

export type ContentPresetView = components['schemas']['ContentPresetView']

export interface ContentPresetQuery {
  q?: string
  enabled?: boolean
  limit?: number
  cursor?: string
}

/** 锁里请求体只以 422 约束表达；手写最小形状，媒体键按 F11.01-C 增补。 */
export interface CreateContentPresetRequest {
  name: string
  body: string
  locale: string
  variable_keys: string[]
  media_file_id?: string | null
}

export interface PatchContentPresetRequest {
  name?: string
  body?: string
  locale?: string
  variable_keys?: string[]
  /** 省略=不变、null=清除、UUID=设置。 */
  media_file_id?: string | null
}

export interface VariableBinding {
  source:
    | 'recipient.display_name'
    | 'recipient.phone_masked'
    | `recipient.variables.${string}`
  fallback?: string | null
}

export interface RecipientFilter {
  tags?: string[]
  contact_ids?: string[]
  import_id?: string | null
}

export interface RecipientFilterOutput {
  tags?: string[]
  contact_ids?: string[]
  import_id?: string | null
}

export interface CreateCampaignRequest {
  name: string
  connection_id: string
  message_template_id: string
  locale: string
  variable_bindings: Record<string, VariableBinding>
  recipient_filter: RecipientFilter
  content_preset_id?: string | null
  content_preset_version?: number | null
}

export type PatchCampaignRequest = Partial<CreateCampaignRequest>

export type CampaignContentPresetSnapshotView =
  components['schemas']['CampaignContentPresetSnapshotView']

export interface CampaignView {
  id: string
  connection_id: string
  message_template_id: string
  name: string
  locale: string
  variable_bindings: Record<string, VariableBinding>
  recipient_filter: RecipientFilterOutput
  scheduled_at: string | null
  content_preset_id: string | null
  content_preset_version: number | null
  content_preset_snapshot: CampaignContentPresetSnapshotView | null
  config_hash: string
  status:
    | 'draft'
    | 'validating'
    | 'scheduled'
    | 'running'
    | 'paused'
    | 'completed'
    | 'cancelled'
    | 'failed'
  version: number
}

export interface CampaignValidationError {
  code: 'CONSENT_MISSING' | 'VARIABLE_MISSING'
  contact_id: string
  variables: string[]
}

export interface CampaignValidationView {
  id: string
  campaign_id: string
  campaign_version: number
  config_hash: string
  validation_token: string
  expires_at: string
  eligible_count: number
  suppressed_count: number
  errors: CampaignValidationError[]
  campaign: CampaignView
}

export interface CampaignRecipientPreviewView {
  contact_id: string
  display_name: string
  phone_masked: string
  eligibility: 'eligible' | 'suppressed' | 'pending'
  reason_code: string | null
  variables: Record<string, string>
  missing_variables: string[]
  snapshot_hash: string
}

export interface RecipientPreviewQuery {
  contact_id?: string
  limit?: number
  cursor?: string
}

export interface AuditLogQuery {
  actor?: string
  action?: string
  from?: string
  to?: string
  result?: 'success' | 'failure'
  limit?: number
  cursor?: string
}

export interface PlatformAuditLogQuery {
  action?: string
  target_tenant_id?: string
  from?: string
  to?: string
  result?: 'success' | 'failure'
  limit?: number
  cursor?: string
}

export interface RuntimeLogQuery {
  level?: RuntimeLogView['level']
  component?: string
  event?: string
  request_id?: string
  limit?: number
}

export interface NotificationLogQuery {
  kind?: 'member_invitation' | 'password_reset'
  channel?: 'email'
  status?: NotificationLogView['status']
  from?: string
  to?: string
  limit?: number
  cursor?: string
}

export type SessionListEnvelope = components['schemas']['ListEnvelope_SessionListItemView_']
export type QuotaView = components['schemas']['QuotaView']
export type CampaignScheduleRequest = components['schemas']['CampaignScheduleRequest']
export type CampaignReportView = components['schemas']['CampaignReportView']
export type CampaignRecipientReportView = components['schemas']['CampaignRecipientReportView']
export type CampaignRecipientListEnvelope = components['schemas']['ListEnvelope_CampaignRecipientReportView_']

export type OrganizationListEnvelope = components['schemas']['ListEnvelope_OrganizationView_']
export type MemberListEnvelope = components['schemas']['ListEnvelope_MemberView_']
export type RoleListEnvelope = components['schemas']['ListEnvelope_RoleView_']
export type PermissionListEnvelope = components['schemas']['ListEnvelope_PermissionView_']
export type MenuListEnvelope = components['schemas']['ListEnvelope_MenuView_']
export type TenantListEnvelope = components['schemas']['ListEnvelope_TenantView_']
export type DomainListEnvelope = components['schemas']['ListEnvelope_DomainView_']
export type SupportAccessRequestListEnvelope = components['schemas']['ListEnvelope_SupportAccessRequestView_']
export type SupportMemberListEnvelope = components['schemas']['ListEnvelope_SupportMemberView_']
export type SupportOrganizationListEnvelope = components['schemas']['ListEnvelope_SupportOrganizationView_']
export type ProviderConfigListEnvelope = components['schemas']['ListEnvelope_ProviderConfigView_']
export type ConnectionListEnvelope = components['schemas']['ListEnvelope_ConnectionView_']
export type ConnectionEventListEnvelope = components['schemas']['ListEnvelope_ConnectionEventView_']
export type ApiKeyListEnvelope = components['schemas']['ListEnvelope_ApiKeyView_']
export type ApiRequestListEnvelope = components['schemas']['ListEnvelope_ApiRequestView_']
export type AnnouncementListEnvelope =
  components['schemas']['ListEnvelope_AnnouncementView_']
export type AnnouncementOrganizationListEnvelope =
  components['schemas']['ListEnvelope_AnnouncementOrganizationView_']
export type DictionaryValueListEnvelope =
  components['schemas']['ListEnvelope_DictionaryValueView_']
export type AuditLogListEnvelope =
  components['schemas']['ListEnvelope_AuditLogView_']
export type PlatformAuditLogListEnvelope =
  components['schemas']['ListEnvelope_PlatformAuditLogView_']
export type RuntimeLogListEnvelope =
  components['schemas']['SingleEnvelope_list_RuntimeLogView__']
export type NotificationLogListEnvelope =
  components['schemas']['ListEnvelope_NotificationLogView_']
export type QuickReplyListEnvelope = components['schemas']['ListEnvelope_QuickReplyView_']
export type MessageTemplateListEnvelope = {
  data: MessageTemplateView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type CampaignListEnvelope = {
  data: CampaignView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type CampaignRecipientPreviewListEnvelope = {
  data: CampaignRecipientPreviewView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type ContentPresetListEnvelope = {
  data: ContentPresetView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type ContactListEnvelope = components['schemas']['ListEnvelope_ContactView_']
export type ConsentEventListEnvelope = components['schemas']['ListEnvelope_ConsentEventView_']
export type ContactImportRowListEnvelope = {
  data: ContactImportRowView[]
  page: components['schemas']['PageMeta']
  trace_id: string
}
export type FileListEnvelope = components['schemas']['ListEnvelope_FileView_']
export type MessageAttachmentLibraryEnvelope =
  components['schemas']['ListEnvelope_MessageAttachmentLibraryView_']
export type MessageAttachmentLibraryItem =
  components['schemas']['MessageAttachmentLibraryView']
export type VisitorConversationListEnvelope = components['schemas']['ListEnvelope_VisitorConversationView_']
export type VisitorMessageListEnvelope = components['schemas']['ListEnvelope_VisitorMessageView_']
export type KeywordRuleListEnvelope = components['schemas']['ListEnvelope_KeywordRuleView_']
export type KeywordHitListEnvelope = components['schemas']['ListEnvelope_KeywordHitView_']
export type JobListEnvelope = components['schemas']['ListEnvelope_JobView_']
export type PlatformJobListEnvelope =
  components['schemas']['ListEnvelope_PlatformJobView_']
export type PrivacyRequestListEnvelope =
  components['schemas']['ListEnvelope_PrivacyRequestView_']

export interface Envelope<T> {
  data: T
  trace_id: string
}

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null

function queryString(input: { limit?: number; cursor?: string }) {
  const params = new URLSearchParams()
  if (input.limit !== undefined) params.set('limit', String(input.limit))
  if (input.cursor) params.set('cursor', input.cursor)
  const query = params.toString()
  return query ? `?${query}` : ''
}

function observationQueryString(
  input: Record<string, string | number | boolean | undefined>,
) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(input)) {
    if (value !== undefined && value !== '') params.set(key, String(value))
  }
  const query = params.toString()
  return query ? `?${query}` : ''
}

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
    public readonly details?: unknown,
    public readonly traceId?: string,
    public readonly retryAfterSeconds?: number,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

export interface ClientOptions {
  baseUrl?: string
  fetchImpl?: typeof fetch
}

export interface MutationOptions {
  csrf?: boolean
  csrfScope?: 'tenant' | 'platform' | 'support'
  ifMatch?: string
  idempotencyKey?: string
}

export interface ApiRequestQuery {
  from?: string
  to?: string
  key_id?: string
  actor_id?: string
  route?: string
  method?: string
  status_code?: number
  limit?: number
  cursor?: string
}

export interface ApiUsageQuery {
  from?: string
  to?: string
  key_id?: string
  actor_id?: string
  group_by?: 'actor' | 'route'
  limit?: number
}

export interface DeveloperArtifactDownload {
  blob: Blob
  filename: string
}

export class ApiClient {
  private csrfToken: string | undefined
  private platformCsrfToken: string | undefined
  private supportCsrfToken: string | undefined

  constructor(private readonly options: ClientOptions = {}) {}

  async request<T>(path: string, init?: RequestInit, mutation?: MutationOptions): Promise<T> {
    if (mutation?.csrf && (mutation.csrfScope === 'platform' ? !this.platformCsrfToken : mutation.csrfScope === 'support' ? !this.supportCsrfToken : !this.csrfToken)) {
      if (mutation.csrfScope === 'platform') await this.getPlatformCsrf()
      else if (mutation.csrfScope === 'support') await this.getSupportCsrf()
      else await this.getCsrf()
    }
    const fetchFn = this.options.fetchImpl ?? fetch
    // 每次请求生成关联 ID 并透传：后端 X-Request-ID 中间件回显到响应头/日志/错误封套，
    // 前端上报时可用它把用户侧错误与后端日志对上（随机兜底用于无 crypto 的运行时）
    const requestId =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : Math.random().toString(16).slice(2, 10)
    const headers: Record<string, string> = {
      Accept: 'application/json',
      'X-Request-ID': requestId,
      ...(init?.headers as Record<string, string> | undefined),
    }
    const csrfToken = mutation?.csrfScope === 'platform' ? this.platformCsrfToken : mutation?.csrfScope === 'support' ? this.supportCsrfToken : this.csrfToken
    if (mutation?.csrf && csrfToken) headers['X-CSRF-Token'] = csrfToken
    if (mutation?.ifMatch) headers['If-Match'] = mutation.ifMatch
    if (mutation?.idempotencyKey) headers['Idempotency-Key'] = mutation.idempotencyKey

    const res = await fetchFn(`${this.options.baseUrl ?? ''}${path}`, {
      ...init,
      credentials: init?.credentials ?? 'include',
      headers,
    })
    let body: unknown
    try {
      body = await res.json()
    } catch {
      body = null
    }
    if (!res.ok) {
      // 后端错误统一包在 {error:{code,message,details}, trace_id}；非该形状按 internal 兜底
      const errBody = isRecord(body) && isRecord(body.error) ? body.error : null
      const code = errBody && typeof errBody.code === 'string' ? errBody.code : 'internal'
      const message =
        errBody && typeof errBody.message === 'string' ? errBody.message : `HTTP ${res.status}`
      const traceId = isRecord(body) && typeof body.trace_id === 'string' ? body.trace_id : undefined
      const retryAfterHeader = res.headers?.get('Retry-After')
      const retryAfterSeconds = retryAfterHeader ? Number(retryAfterHeader) : undefined
      throw new ApiError(
        code,
        message,
        res.status,
        errBody?.details,
        traceId,
        Number.isFinite(retryAfterSeconds) ? retryAfterSeconds : undefined,
      )
    }
    return body as T
  }

  private async downloadDeveloperArtifact(
    path: '/api/v1/developer/specification' | '/api/v1/developer/demo',
  ): Promise<DeveloperArtifactDownload> {
    const fetchFn = this.options.fetchImpl ?? fetch
    const res = await fetchFn(`${this.options.baseUrl ?? ''}${path}`, {
      credentials: 'include',
      headers: { Accept: 'application/json' },
    })
    if (!res.ok) {
      let body: unknown
      try { body = await res.json() } catch { body = null }
      const error = isRecord(body) && isRecord(body.error) ? body.error : null
      throw new ApiError(
        error && typeof error.code === 'string' ? error.code : 'internal',
        error && typeof error.message === 'string' ? error.message : `HTTP ${res.status}`,
        res.status,
        error?.details,
        isRecord(body) && typeof body.trace_id === 'string' ? body.trace_id : undefined,
      )
    }
    const disposition = res.headers.get('Content-Disposition') ?? ''
    const match = /filename="?([^";]+)"?/i.exec(disposition)
    return {
      blob: await res.blob(),
      filename: match?.[1] ?? (path.endsWith('/demo') ? 'developer-demo.json' : 'openapi.json'),
    }
  }

  async getCsrf(): Promise<Envelope<CsrfView>> {
    const result = await this.request<Envelope<CsrfView>>('/api/v1/auth/csrf')
    this.csrfToken = result.data.token
    return result
  }

  clearCsrf(): void {
    this.csrfToken = undefined
  }

  getMe(): Promise<Envelope<SessionView>> {
    return this.request<Envelope<SessionView>>('/api/v1/auth/me')
  }

  async logout(): Promise<void> {
    await this.request<void>('/api/v1/auth/logout', { method: 'POST' }, { csrf: true })
    this.clearCsrf()
  }

  listSessions(): Promise<SessionListEnvelope> {
    return this.request<SessionListEnvelope>('/api/v1/auth/sessions')
  }

  revokeSession(sessionId: string): Promise<void> {
    return this.request<void>(`/api/v1/auth/sessions/${encodeURIComponent(sessionId)}`, { method: 'DELETE' }, { csrf: true })
  }

  listOrganizations(input: { limit?: number; cursor?: string } = {}): Promise<OrganizationListEnvelope> {
    const params = new URLSearchParams()
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<OrganizationListEnvelope>(`/api/v1/organizations${query ? `?${query}` : ''}`)
  }

  createOrganization(body: CreateOrganizationRequest, idempotencyKey: string): Promise<Envelope<OrganizationView>> {
    return this.request<Envelope<OrganizationView>>('/api/v1/organizations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  updateOrganization(id: string, body: PatchOrganizationRequest, version: number, idempotencyKey: string): Promise<Envelope<OrganizationView>> {
    return this.request<Envelope<OrganizationView>>(`/api/v1/organizations/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey })
  }

  disableOrganization(id: string, idempotencyKey: string): Promise<Envelope<OrganizationView>> {
    return this.request<Envelope<OrganizationView>>(`/api/v1/organizations/${encodeURIComponent(id)}/disable`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  listMembers(input: { limit?: number; cursor?: string } = {}): Promise<MemberListEnvelope> {
    const params = new URLSearchParams()
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<MemberListEnvelope>(`/api/v1/members${query ? `?${query}` : ''}`)
  }

  listOnlineMembers(input: { limit?: number } = {}): Promise<Envelope<OnlineMemberView[]>> {
    return this.request<Envelope<OnlineMemberView[]>>(`/api/v1/online-members${queryString(input)}`)
  }

  updateMember(id: string, body: PatchMemberRequest, version: number, idempotencyKey: string): Promise<Envelope<MemberView>> {
    return this.request<Envelope<MemberView>>(`/api/v1/members/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey })
  }

  issueInvitation(body: MemberInvitationRequest, idempotencyKey: string): Promise<InvitationIssueEnvelope> {
    return this.request<InvitationIssueEnvelope>('/api/v1/members/invitations', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  getInvitation(id: string): Promise<Envelope<InvitationView>> {
    return this.request<Envelope<InvitationView>>(`/api/v1/members/invitations/${encodeURIComponent(id)}`)
  }

  listRoles(): Promise<RoleListEnvelope> {
    return this.request<RoleListEnvelope>('/api/v1/roles')
  }

  getDashboard(): Promise<Envelope<DashboardView>> {
    return this.request<Envelope<DashboardView>>('/api/v1/dashboard')
  }

  listProducts(): Promise<Envelope<ProductCatalogItem[]>> {
    return this.request<Envelope<ProductCatalogItem[]>>('/api/v1/products')
  }

  listContacts(input: {
    q?: string
    tag?: string
    limit?: number
    cursor?: string
  } = {}): Promise<ContactListEnvelope> {
    return this.request<ContactListEnvelope>(
      `/api/v1/contacts${observationQueryString(input)}`,
    )
  }

  createContact(body: CreateContactRequest): Promise<Envelope<ContactView>> {
    return this.request<Envelope<ContactView>>(
      '/api/v1/contacts',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  getContact(id: string): Promise<Envelope<ContactView>> {
    return this.request<Envelope<ContactView>>(
      `/api/v1/contacts/${encodeURIComponent(id)}`,
    )
  }

  updateContact(
    id: string,
    body: PatchContactRequest,
    version: number,
  ): Promise<Envelope<ContactView>> {
    return this.request<Envelope<ContactView>>(
      `/api/v1/contacts/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  listConsents(
    id: string, input: { limit?: number; cursor?: string } = {},
  ): Promise<ConsentEventListEnvelope> {
    return this.request<ConsentEventListEnvelope>(
      `/api/v1/contacts/${encodeURIComponent(id)}/consents${observationQueryString(input)}`,
    )
  }

  createConsent(
    id: string,
    body: ConsentEventRequest,
  ): Promise<Envelope<ConsentEventView>> {
    return this.request<Envelope<ConsentEventView>>(
      `/api/v1/contacts/${encodeURIComponent(id)}/consents`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  optOutContact(id: string, body: OptOutRequest): Promise<void> {
    return this.request<void>(
      `/api/v1/contacts/${encodeURIComponent(id)}/opt-out`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  createManualContactImport(
    body: CreateManualImportRequest,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      '/api/v1/contact-imports/manual',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  inspectContactImportFile(
    fileId: string,
  ): Promise<Envelope<ContactImportFileColumns>> {
    return this.request<Envelope<ContactImportFileColumns>>(
      `/api/v1/contact-imports/files/${encodeURIComponent(fileId)}/columns`,
    )
  }

  createFileContactImport(
    body: CreateFileImportRequest,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      '/api/v1/contact-imports',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  createImportErrorExport(
    body: ImportErrorsExportRequest,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.createExport(body, idempotencyKey)
  }

  createExport(
    body: CreateExportRequest,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      '/api/v1/exports',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  getExport(id: string): Promise<Envelope<ExportView>> {
    return this.request<Envelope<ExportView>>(
      `/api/v1/exports/${encodeURIComponent(id)}`,
    )
  }

  createExportDownloadTicket(
    id: string,
  ): Promise<Envelope<DownloadTicketView>> {
    return this.request<Envelope<DownloadTicketView>>(
      `/api/v1/exports/${encodeURIComponent(id)}/download-tickets`,
      { method: 'POST' },
      { csrf: true },
    )
  }

  getContactImport(id: string): Promise<Envelope<ContactImportView>> {
    return this.request<Envelope<ContactImportView>>(
      `/api/v1/contact-imports/${encodeURIComponent(id)}`,
    )
  }

  listContactImportRows(
    id: string,
    input: {
      disposition?: 'valid' | 'error' | 'duplicate' | 'conflict'
      limit?: number
      cursor?: string
    } = {},
  ): Promise<ContactImportRowListEnvelope> {
    return this.request<ContactImportRowListEnvelope>(
      `/api/v1/contact-imports/${encodeURIComponent(id)}/rows${observationQueryString(input)}`,
    )
  }

  resolveContactImport(
    id: string,
    body: ResolveContactImportRequest,
    version: number,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/contact-imports/${encodeURIComponent(id)}/row-resolutions`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  confirmContactImport(
    id: string,
    body: ConfirmContactImportRequest,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/contact-imports/${encodeURIComponent(id)}/confirm`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  createFileUploadIntent(
    body: UploadIntentRequest,
    idempotencyKey: string,
  ): Promise<Envelope<UploadIntentView>> {
    return this.request<Envelope<UploadIntentView>>(
      '/api/v1/files/upload-intents',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  uploadPrivateFile(uploadUrl: string, body: BodyInit): Promise<void> {
    return this.request<void>(
      uploadUrl,
      { method: 'PUT', body },
      { csrf: true },
    )
  }

  completePrivateFile(
    id: string,
    body: CompleteFileRequest,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/files/${encodeURIComponent(id)}/complete`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  deletePrivateFile(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/files/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  getPrivateFile(id: string): Promise<Envelope<FileView>> {
    return this.request<Envelope<FileView>>(
      `/api/v1/files/${encodeURIComponent(id)}`,
    )
  }

  createPrivateFileDownloadTicket(
    id: string,
  ): Promise<Envelope<DownloadTicketView>> {
    return this.request<Envelope<DownloadTicketView>>(
      `/api/v1/files/${encodeURIComponent(id)}/download-tickets`,
      { method: 'POST' },
      { csrf: true },
    )
  }

  listPrivateFiles(input: {
    purpose?: 'contact_import' | 'export'
    status?: FileView['status']
    limit?: number
    cursor?: string
  } = {}): Promise<FileListEnvelope> {
    return this.request<FileListEnvelope>(
      `/api/v1/files${observationQueryString(input)}`,
    )
  }

  listMessageAttachments(input: {
    limit?: number
    cursor?: string
  } = {}): Promise<MessageAttachmentLibraryEnvelope> {
    return this.request<MessageAttachmentLibraryEnvelope>(
      `/api/v1/message-attachments${observationQueryString({
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  listJobs(input: JobQuery = {}): Promise<JobListEnvelope> {
    return this.request<JobListEnvelope>(
      `/api/v1/jobs${observationQueryString({
        status: input.status,
        kind: input.kind,
        from: input.from,
        to: input.to,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  listPlatformJobs(
    input: PlatformJobQuery = {},
  ): Promise<PlatformJobListEnvelope> {
    return this.request<PlatformJobListEnvelope>(
      `/api/v1/platform-jobs${observationQueryString({
        status: input.status,
        kind: input.kind,
        from: input.from,
        to: input.to,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  getPlatformJob(id: string): Promise<Envelope<PlatformJobView>> {
    return this.request<Envelope<PlatformJobView>>(
      `/api/v1/platform-jobs/${encodeURIComponent(id)}`,
    )
  }

  cancelPlatformJob(
    id: string,
    version: number,
  ): Promise<Envelope<PlatformJobView>> {
    return this.request<Envelope<PlatformJobView>>(
      `/api/v1/platform-jobs/${encodeURIComponent(id)}/cancel`,
      { method: 'POST' },
      {
        csrf: true,
        csrfScope: 'platform',
        ifMatch: `"${version}"`,
      },
    )
  }

  retryPlatformJob(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<PlatformJobView>> {
    return this.request<Envelope<PlatformJobView>>(
      `/api/v1/platform-jobs/${encodeURIComponent(id)}/retry`,
      { method: 'POST' },
      {
        csrf: true,
        csrfScope: 'platform',
        ifMatch: `"${version}"`,
        idempotencyKey,
      },
    )
  }

  cancelJob(id: string, version: number): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/jobs/${encodeURIComponent(id)}/cancel`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  retryJob(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/jobs/${encodeURIComponent(id)}/retry`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  getJob(id: string): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/jobs/${encodeURIComponent(id)}`,
    )
  }

  listPrivacyRequests(input: {
    decision?: PrivacyRequestView['decision']
    limit?: number
    cursor?: string
  } = {}): Promise<PrivacyRequestListEnvelope> {
    return this.request<PrivacyRequestListEnvelope>(
      `/api/v1/privacy-requests${observationQueryString({
        decision: input.decision,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  getPrivacyRequest(id: string): Promise<Envelope<PrivacyRequestView>> {
    return this.request<Envelope<PrivacyRequestView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}`,
    )
  }

  createPrivacyRequest(
    body: CreatePrivacyRequest,
    idempotencyKey: string,
  ): Promise<Envelope<PrivacyRequestView>> {
    return this.request<Envelope<PrivacyRequestView>>(
      '/api/v1/privacy-requests',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  approvePrivacyRequest(
    id: string,
    version: number,
  ): Promise<Envelope<PrivacyApprovalView>> {
    return this.request<Envelope<PrivacyApprovalView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}/approve`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  rejectPrivacyRequest(
    id: string,
    version: number,
    body: RejectPrivacyRequest,
  ): Promise<Envelope<PrivacyRequestView>> {
    return this.request<Envelope<PrivacyRequestView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}/reject`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  getPrivacyExport(id: string): Promise<Envelope<PrivacyExportView>> {
    return this.request<Envelope<PrivacyExportView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}/export`,
    )
  }

  getPrivacyErase(id: string): Promise<Envelope<PrivacyEraseView>> {
    return this.request<Envelope<PrivacyEraseView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}/erase`,
    )
  }

  createPrivacyExportDownloadTicket(
    id: string,
  ): Promise<Envelope<DownloadTicketView>> {
    return this.request<Envelope<DownloadTicketView>>(
      `/api/v1/privacy-requests/${encodeURIComponent(id)}/download-tickets`,
      { method: 'POST' },
      { csrf: true },
    )
  }

  listMessageTemplates(
    input: MessageTemplateQuery = {},
  ): Promise<MessageTemplateListEnvelope> {
    const params = new URLSearchParams()
    if (input.connection_id) params.set('connection_id', input.connection_id)
    if (input.approval) params.set('approval', input.approval)
    if (input.locale) params.set('locale', input.locale)
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<MessageTemplateListEnvelope>(
      `/api/v1/message-templates${query ? `?${query}` : ''}`,
    )
  }

  getMessageTemplate(id: string): Promise<Envelope<MessageTemplateView>> {
    return this.request<Envelope<MessageTemplateView>>(
      `/api/v1/message-templates/${encodeURIComponent(id)}`,
    )
  }

  listContentPresets(
    input: ContentPresetQuery = {},
  ): Promise<ContentPresetListEnvelope> {
    const params = new URLSearchParams()
    if (input.q) params.set('q', input.q)
    if (input.enabled !== undefined) params.set('enabled', String(input.enabled))
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<ContentPresetListEnvelope>(
      `/api/v1/content-presets${query ? `?${query}` : ''}`,
    )
  }

  getContentPreset(id: string): Promise<Envelope<ContentPresetView>> {
    return this.request<Envelope<ContentPresetView>>(
      `/api/v1/content-presets/${encodeURIComponent(id)}`,
    )
  }

  /** F11.01-C：排期时后端会校验快照媒体与 send_media 能力；不满足返回 409 且零写入。 */
  scheduleCampaign(
    id: string,
    body: CampaignScheduleRequest,
    version: number,
  ): Promise<Envelope<CampaignView>> {
    return this.request<Envelope<CampaignView>>(
      `/api/v1/campaigns/${encodeURIComponent(id)}/schedule`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  createContentPreset(
    body: CreateContentPresetRequest,
  ): Promise<Envelope<ContentPresetView>> {
    return this.request<Envelope<ContentPresetView>>(
      '/api/v1/content-presets',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  updateContentPreset(
    id: string,
    body: PatchContentPresetRequest,
    version: number,
  ): Promise<Envelope<ContentPresetView>> {
    return this.request<Envelope<ContentPresetView>>(
      `/api/v1/content-presets/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  archiveContentPreset(id: string): Promise<void> {
    return this.request<void>(
      `/api/v1/content-presets/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true },
    )
  }

  syncMessageTemplates(
    connectionId: string,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      '/api/v1/message-templates/sync',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ connection_id: connectionId }),
      },
      { csrf: true, idempotencyKey },
    )
  }

  listCampaigns(input: { limit?: number; cursor?: string } = {}): Promise<CampaignListEnvelope> {
    return this.request<CampaignListEnvelope>(
      `/api/v1/campaigns${queryString(input)}`,
    )
  }

  getCampaign(id: string): Promise<Envelope<CampaignView>> {
    return this.request<Envelope<CampaignView>>(
      `/api/v1/campaigns/${encodeURIComponent(id)}`,
    )
  }

  /** F17.02-A：当前租户配额只读快照；前端不得用 limit-consumed 重算 remaining。 */
  getQuota(): Promise<Envelope<QuotaView>> {
    return this.request<Envelope<QuotaView>>('/api/v1/quota')
  }

  /** F11.03 报告：14 桶计数 + 时间线；delivered_total 为派生值，completed 表示已无待投递。 */
  getCampaignReport(id: string): Promise<Envelope<CampaignReportView>> {
    return this.request<Envelope<CampaignReportView>>(
      `/api/v1/campaigns/${encodeURIComponent(id)}/report`,
    )
  }

  /** 收件人明细：status 十一个允许值，游标分页，信封第三个键是 page。 */
  listCampaignRecipients(
    id: string,
    input: { status?: CampaignRecipientReportView['status']; limit?: number; cursor?: string } = {},
  ): Promise<CampaignRecipientListEnvelope> {
    return this.request<CampaignRecipientListEnvelope>(
      `/api/v1/campaigns/${encodeURIComponent(id)}/recipients${observationQueryString(input)}`,
    )
  }

  createCampaign(
    body: CreateCampaignRequest,
    idempotencyKey: string,
  ): Promise<Envelope<CampaignView>> {
    return this.request<Envelope<CampaignView>>(
      '/api/v1/campaigns',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  updateCampaign(
    id: string,
    body: PatchCampaignRequest,
    version: number,
  ): Promise<Envelope<CampaignView>> {
    return this.request<Envelope<CampaignView>>(
      `/api/v1/campaigns/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  validateCampaign(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/campaigns/${encodeURIComponent(id)}/validate`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  getCampaignValidation(
    campaignId: string,
    validationId: string,
  ): Promise<Envelope<CampaignValidationView>> {
    return this.request<Envelope<CampaignValidationView>>(
      `/api/v1/campaigns/${encodeURIComponent(campaignId)}/validations/${encodeURIComponent(validationId)}`,
    )
  }

  listCampaignRecipientPreviews(
    campaignId: string,
    input: RecipientPreviewQuery = {},
  ): Promise<CampaignRecipientPreviewListEnvelope> {
    const params = new URLSearchParams()
    if (input.contact_id) params.set('contact_id', input.contact_id)
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<CampaignRecipientPreviewListEnvelope>(
      `/api/v1/campaigns/${encodeURIComponent(campaignId)}/recipient-previews${query ? `?${query}` : ''}`,
    )
  }

  listQuickReplies(input: {
    q?: string
    enabled?: boolean
    organization_id?: string
    limit?: number
    cursor?: string
  } = {}): Promise<QuickReplyListEnvelope> {
    const params = new URLSearchParams()
    if (input.q) params.set('q', input.q)
    if (input.enabled !== undefined) params.set('enabled', String(input.enabled))
    if (input.organization_id) params.set('organization_id', input.organization_id)
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<QuickReplyListEnvelope>(
      `/api/v1/quick-replies${query ? `?${query}` : ''}`,
    )
  }

  getQuickReply(id: string): Promise<Envelope<QuickReplyView>> {
    return this.request<Envelope<QuickReplyView>>(
      `/api/v1/quick-replies/${encodeURIComponent(id)}`,
    )
  }

  createQuickReply(
    body: CreateQuickReplyRequest,
    idempotencyKey: string,
  ): Promise<Envelope<QuickReplyView>> {
    return this.request<Envelope<QuickReplyView>>(
      '/api/v1/quick-replies',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  updateQuickReply(
    id: string,
    body: PatchQuickReplyRequest,
    version: number,
  ): Promise<Envelope<QuickReplyView>> {
    return this.request<Envelope<QuickReplyView>>(
      `/api/v1/quick-replies/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  disableQuickReply(id: string, version: number): Promise<void> {
    return this.request<void>(
      `/api/v1/quick-replies/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  listAnnouncementOrganizations(): Promise<AnnouncementOrganizationListEnvelope> {
    return this.request<AnnouncementOrganizationListEnvelope>(
      '/api/v1/announcements/organizations',
    )
  }

  listAnnouncements(input: {
    q?: string
    published?: boolean
    limit?: number
    cursor?: string
  } = {}): Promise<AnnouncementListEnvelope> {
    return this.request<AnnouncementListEnvelope>(
      `/api/v1/announcements${observationQueryString(input)}`,
    )
  }

  getAnnouncement(id: string): Promise<Envelope<AnnouncementView>> {
    return this.request<Envelope<AnnouncementView>>(
      `/api/v1/announcements/${encodeURIComponent(id)}`,
    )
  }

  createAnnouncement(
    body: CreateAnnouncementRequest,
    idempotencyKey: string,
  ): Promise<Envelope<AnnouncementView>> {
    return this.request<Envelope<AnnouncementView>>(
      '/api/v1/announcements',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  updateAnnouncement(
    id: string,
    body: PatchAnnouncementRequest,
    version: number,
  ): Promise<Envelope<AnnouncementView>> {
    return this.request<Envelope<AnnouncementView>>(
      `/api/v1/announcements/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  stopAnnouncement(id: string, version: number): Promise<void> {
    return this.request<void>(
      `/api/v1/announcements/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  getSettings(namespace: string): Promise<Envelope<SettingNamespaceView>> {
    return this.request<Envelope<SettingNamespaceView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}`,
    )
  }

  createSettingCandidate(
    namespace: string,
    key: string,
    value: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<SettingCandidateView>> {
    return this.request<Envelope<SettingCandidateView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/${encodeURIComponent(key)}`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ value }),
      },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  listSettingRevisions(
    namespace: string,
    input: { limit?: number; cursor?: string } = {},
  ): Promise<SettingRevisionListEnvelope> {
    return this.request<SettingRevisionListEnvelope>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/revisions${observationQueryString(input)}`,
    )
  }

  getSettingRevision(
    namespace: string,
    candidateVersion: number,
  ): Promise<Envelope<SettingRevisionView>> {
    return this.request<Envelope<SettingRevisionView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/revisions/${candidateVersion}`,
    )
  }

  validateSettingCandidate(
    namespace: string,
    candidateVersion: number,
    idempotencyKey: string,
  ): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/validate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ candidate_version: candidateVersion }),
      },
      { csrf: true, idempotencyKey },
    )
  }

  activateSettingCandidate(
    namespace: string,
    candidateVersion: number,
    version: number,
  ): Promise<Envelope<SettingNamespaceView>> {
    return this.request<Envelope<SettingNamespaceView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/activate`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ candidate_version: candidateVersion }),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  restoreBrandingDefaults(
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<SettingCandidateView>> {
    return this.request<Envelope<SettingCandidateView>>(
      '/api/v1/settings/branding/defaults',
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  rollbackSettingRevision(
    namespace: string,
    targetVersion: number,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<SettingCandidateView>> {
    return this.request<Envelope<SettingCandidateView>>(
      `/api/v1/settings/${encodeURIComponent(namespace)}/rollback`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_version: targetVersion }),
      },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }

  listDictionaries(input: {
    q?: string
    category?: DictionaryCategory
    enabled?: boolean
    limit?: number
    cursor?: string
  } = {}): Promise<DictionaryValueListEnvelope> {
    return this.request<DictionaryValueListEnvelope>(
      `/api/v1/dictionaries${observationQueryString(input)}`,
    )
  }

  getDictionary(id: string): Promise<Envelope<DictionaryValueView>> {
    return this.request<Envelope<DictionaryValueView>>(
      `/api/v1/dictionaries/${encodeURIComponent(id)}`,
    )
  }

  createDictionaryValue(
    body: CreateDictionaryValueRequest,
    idempotencyKey: string,
  ): Promise<Envelope<DictionaryValueView>> {
    return this.request<Envelope<DictionaryValueView>>(
      '/api/v1/dictionaries',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  updateDictionaryValue(
    id: string,
    body: PatchDictionaryValueRequest,
    version: number,
  ): Promise<Envelope<DictionaryValueView>> {
    return this.request<Envelope<DictionaryValueView>>(
      `/api/v1/dictionaries/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  listAuditLogs(input: AuditLogQuery = {}): Promise<AuditLogListEnvelope> {
    return this.request<AuditLogListEnvelope>(
      `/api/v1/audit-logs${observationQueryString({
        actor: input.actor,
        action: input.action,
        from: input.from,
        to: input.to,
        result: input.result,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  listPlatformAuditLogs(
    input: PlatformAuditLogQuery = {},
  ): Promise<PlatformAuditLogListEnvelope> {
    return this.request<PlatformAuditLogListEnvelope>(
      `/api/v1/platform-audit-logs${observationQueryString({
        action: input.action,
        target_tenant_id: input.target_tenant_id,
        from: input.from,
        to: input.to,
        result: input.result,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  listPlatformRuntimeLogs(
    input: RuntimeLogQuery = {},
  ): Promise<RuntimeLogListEnvelope> {
    return this.request<RuntimeLogListEnvelope>(
      `/api/v1/platform-runtime-logs${observationQueryString({
        level: input.level,
        component: input.component,
        event: input.event,
        request_id: input.request_id,
        limit: input.limit,
      })}`,
    )
  }

  listNotificationLogs(
    input: NotificationLogQuery = {},
  ): Promise<NotificationLogListEnvelope> {
    return this.request<NotificationLogListEnvelope>(
      `/api/v1/notification-logs${observationQueryString({
        kind: input.kind,
        channel: input.channel,
        status: input.status,
        from: input.from,
        to: input.to,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  getNotification(id: string): Promise<Envelope<NotificationLogView>> {
    return this.request<Envelope<NotificationLogView>>(
      `/api/v1/notification-logs/${encodeURIComponent(id)}`,
    )
  }

  retryNotification(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<NotificationLogView>> {
    return this.request<Envelope<NotificationLogView>>(
      `/api/v1/notification-logs/${encodeURIComponent(id)}/retry`,
      { method: 'POST' },
      {
        csrf: true,
        ifMatch: `"${version}"`,
        idempotencyKey,
      },
    )
  }

  requestPasswordReset(body: {
    tenant_code: string
    email: string
  }): Promise<
    Envelope<components['schemas']['PasswordResetAccepted']>
  > {
    return this.request('/api/v1/auth/password-resets', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  confirmPasswordReset(body: {
    token: string
    new_password: string
  }): Promise<void> {
    return this.request<void>(
      '/api/v1/auth/password-resets/confirm',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
    )
  }

  listVisitorConversations(input: {
    status?: 'open' | 'assigned' | 'waiting' | 'resolved' | 'closed'
    assignee_id?: string
    limit?: number
    cursor?: string
  } = {}): Promise<VisitorConversationListEnvelope> {
    return this.request<VisitorConversationListEnvelope>(
      `/api/v1/visitor-conversations${observationQueryString(input)}`,
    )
  }

  getVisitorConversation(id: string): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}`,
    )
  }

  claimVisitorConversation(
    id: string,
    version: number,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/claim`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  transferVisitorConversation(
    id: string,
    body: TransferConversationRequest,
    version: number,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/transfer`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  waitVisitorConversation(
    id: string,
    version: number,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/wait`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  resolveVisitorConversation(
    id: string,
    version: number,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/resolve`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  closeVisitorConversation(
    id: string,
    version: number,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/close`,
      { method: 'POST' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  listVisitorMessages(
    id: string,
    input: { after_seq?: number; limit?: number } = {},
  ): Promise<VisitorMessageListEnvelope> {
    return this.request<VisitorMessageListEnvelope>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/messages${observationQueryString(input)}`,
    )
  }

  sendVisitorMessage(
    id: string,
    body: CreateMemberMessageRequest,
  ): Promise<Envelope<VisitorMessageView>> {
    return this.request<Envelope<VisitorMessageView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/messages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  markVisitorConversationRead(
    id: string,
    body: MessageCursorRequest,
  ): Promise<Envelope<VisitorConversationView>> {
    return this.request<Envelope<VisitorConversationView>>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/read`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  hideVisitorMessages(
    id: string,
    body: MessageCursorRequest,
  ): Promise<void> {
    return this.request<void>(
      `/api/v1/visitor-conversations/${encodeURIComponent(id)}/hide-before`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  listKeywordRules(input: {
    q?: string
    enabled?: boolean
    limit?: number
    cursor?: string
  } = {}): Promise<KeywordRuleListEnvelope> {
    return this.request<KeywordRuleListEnvelope>(
      `/api/v1/keyword-rules${observationQueryString(input)}`,
    )
  }

  getKeywordRule(id: string): Promise<Envelope<KeywordRuleView>> {
    return this.request<Envelope<KeywordRuleView>>(
      `/api/v1/keyword-rules/${encodeURIComponent(id)}`,
    )
  }

  createKeywordRule(
    body: CreateKeywordRuleRequest,
    idempotencyKey: string,
  ): Promise<Envelope<KeywordRuleView>> {
    return this.request<Envelope<KeywordRuleView>>(
      '/api/v1/keyword-rules',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  updateKeywordRule(
    id: string,
    body: PatchKeywordRuleRequest,
    version: number,
  ): Promise<Envelope<KeywordRuleView>> {
    return this.request<Envelope<KeywordRuleView>>(
      `/api/v1/keyword-rules/${encodeURIComponent(id)}`,
      {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  disableKeywordRule(id: string, version: number): Promise<void> {
    return this.request<void>(
      `/api/v1/keyword-rules/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true, ifMatch: `"${version}"` },
    )
  }

  getKeywordMonitorSummary(): Promise<Envelope<KeywordMonitorSummary>> {
    return this.request<Envelope<KeywordMonitorSummary>>(
      '/api/v1/keyword-monitor/summary',
    )
  }

  listKeywordHits(input: {
    rule_id?: string
    conversation_id?: string
    only_new?: boolean
    chat_id_query?: string
    content_query?: string
    from_at?: string
    to_at?: string
    limit?: number
    cursor?: string
  } = {}): Promise<KeywordHitListEnvelope> {
    return this.request<KeywordHitListEnvelope>(
      `/api/v1/keyword-hits${observationQueryString(input)}`,
    )
  }

  captureKeywordBaseline(): Promise<Envelope<KeywordBaselineView>> {
    return this.request<Envelope<KeywordBaselineView>>(
      '/api/v1/keyword-view-baselines',
      { method: 'POST' },
      { csrf: true },
    )
  }

  createKeywordScan(body: KeywordScanRequest): Promise<Envelope<KeywordScanView>> {
    return this.request<Envelope<KeywordScanView>>(
      '/api/v1/keyword-scans',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true },
    )
  }

  getKeywordScan(id: string): Promise<Envelope<KeywordScanView>> {
    return this.request<Envelope<KeywordScanView>>(
      `/api/v1/keyword-scans/${encodeURIComponent(id)}`,
    )
  }

  listProviderConfigs(input: { limit?: number; cursor?: string } = {}): Promise<ProviderConfigListEnvelope> {
    return this.request<ProviderConfigListEnvelope>(`/api/v1/provider-configs${queryString(input)}`)
  }

  createProviderConfig(body: CreateProviderConfigRequest, idempotencyKey: string): Promise<Envelope<ProviderConfigView>> {
    return this.request<Envelope<ProviderConfigView>>('/api/v1/provider-configs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  deleteProviderConfig(id: string, idempotencyKey: string): Promise<void> {
    return this.request<void>(`/api/v1/provider-configs/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    }, { csrf: true, idempotencyKey })
  }

  listConnections(input: {
    q?: string
    status?: ConnectionStatus
    organization_id?: string
    limit?: number
    cursor?: string
  } = {}): Promise<ConnectionListEnvelope> {
    const params = new URLSearchParams()
    if (input.q) params.set('q', input.q)
    if (input.status) params.set('status', input.status)
    if (input.organization_id) params.set('organization_id', input.organization_id)
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<ConnectionListEnvelope>(`/api/v1/connections${query ? `?${query}` : ''}`)
  }

  createConnection(body: CreateConnectionRequest, idempotencyKey: string): Promise<Envelope<ConnectionView>> {
    return this.request<Envelope<ConnectionView>>('/api/v1/connections', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  getConnection(id: string): Promise<Envelope<ConnectionView>> {
    return this.request<Envelope<ConnectionView>>(`/api/v1/connections/${encodeURIComponent(id)}`)
  }

  updateConnection(id: string, body: PatchConnectionRequest, version: number, idempotencyKey: string): Promise<Envelope<ConnectionView>> {
    return this.request<Envelope<ConnectionView>>(`/api/v1/connections/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey })
  }

  startConnectionOnboarding(id: string, idempotencyKey: string): Promise<Envelope<OnboardingIntentView>> {
    return this.request<Envelope<OnboardingIntentView>>(`/api/v1/connections/${encodeURIComponent(id)}/onboarding`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  assignConnection(id: string, body: CreateConnectionAssignmentRequest, idempotencyKey: string): Promise<Envelope<ConnectionAssignmentView>> {
    return this.request<Envelope<ConnectionAssignmentView>>(`/api/v1/connections/${encodeURIComponent(id)}/assignments`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  checkConnection(id: string, idempotencyKey: string): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(`/api/v1/connections/${encodeURIComponent(id)}/check`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  revokeConnection(id: string, idempotencyKey: string): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(`/api/v1/connections/${encodeURIComponent(id)}/revoke`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  archiveConnection(id: string, idempotencyKey: string): Promise<Envelope<ConnectionView>> {
    return this.request<Envelope<ConnectionView>>(`/api/v1/connections/${encodeURIComponent(id)}/archive`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  getConnectionCapabilities(id: string): Promise<Envelope<ConnectionCapabilities>> {
    return this.request<Envelope<ConnectionCapabilities>>(`/api/v1/connections/${encodeURIComponent(id)}/capabilities`)
  }

  listConnectionEvents(id: string, input: { limit?: number; cursor?: string } = {}): Promise<ConnectionEventListEnvelope> {
    return this.request<ConnectionEventListEnvelope>(`/api/v1/connections/${encodeURIComponent(id)}/events${queryString(input)}`)
  }

  listApiKeys(input: { limit?: number; cursor?: string } = {}): Promise<ApiKeyListEnvelope> {
    return this.request<ApiKeyListEnvelope>(`/api/v1/api-keys${queryString(input)}`)
  }

  downloadDeveloperSpecification(): Promise<DeveloperArtifactDownload> {
    return this.downloadDeveloperArtifact('/api/v1/developer/specification')
  }

  downloadDeveloperDemo(): Promise<DeveloperArtifactDownload> {
    return this.downloadDeveloperArtifact('/api/v1/developer/demo')
  }

  createApiTest(body: CreateApiTestRequest): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>('/api/v1/api-tests', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true })
  }

  createApiKey(
    body: CreateApiKeyRequest,
    idempotencyKey: string,
  ): Promise<Envelope<ApiKeyIssueView>> {
    return this.request<Envelope<ApiKeyIssueView>>('/api/v1/api-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  rotateApiKey(
    id: string,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<ApiKeyIssueView>> {
    return this.request<Envelope<ApiKeyIssueView>>(
      `/api/v1/api-keys/${encodeURIComponent(id)}/rotate`,
      { method: 'POST' },
      {
        csrf: true,
        ifMatch: `"${version}"`,
        idempotencyKey,
      },
    )
  }

  revokeApiKey(id: string): Promise<void> {
    return this.request<void>(
      `/api/v1/api-keys/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
      { csrf: true },
    )
  }

  listApiRequests(input: ApiRequestQuery = {}): Promise<ApiRequestListEnvelope> {
    return this.request<ApiRequestListEnvelope>(
      `/api/v1/api-requests${observationQueryString({
        from: input.from,
        to: input.to,
        key_id: input.key_id,
        actor_id: input.actor_id,
        route: input.route,
        method: input.method,
        status_code: input.status_code,
        limit: input.limit,
        cursor: input.cursor,
      })}`,
    )
  }

  getApiUsage(input: ApiUsageQuery = {}): Promise<Envelope<ApiUsageView>> {
    return this.request<Envelope<ApiUsageView>>(
      `/api/v1/api-usage${observationQueryString({
        from: input.from,
        to: input.to,
        key_id: input.key_id,
        actor_id: input.actor_id,
        group_by: input.group_by,
        limit: input.limit,
      })}`,
    )
  }

  listConversations(input: {
    connection_id?: string
    q?: string
    archived?: boolean
    starred?: boolean
    unread?: boolean
    limit?: number
    cursor?: string
  } = {}): Promise<ConversationListEnvelope> {
    const params = new URLSearchParams()
    if (input.connection_id) params.set('connection_id', input.connection_id)
    if (input.q) params.set('q', input.q)
    if (input.archived !== undefined) params.set('archived', String(input.archived))
    if (input.starred !== undefined) params.set('starred', String(input.starred))
    if (input.unread !== undefined) params.set('unread', String(input.unread))
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<ConversationListEnvelope>(`/api/v1/conversations${query ? `?${query}` : ''}`)
  }

  getConversation(id: string): Promise<Envelope<ConversationView>> {
    return this.request<Envelope<ConversationView>>(`/api/v1/conversations/${encodeURIComponent(id)}`)
  }

  listConversationMessages(id: string, input: { limit?: number; cursor?: string } = {}): Promise<MessageListEnvelope> {
    return this.request<MessageListEnvelope>(`/api/v1/conversations/${encodeURIComponent(id)}/messages${queryString(input)}`)
  }

  getConversationReplyBases(id: string): Promise<Envelope<ReplyBasesView>> {
    return this.request<Envelope<ReplyBasesView>>(
      `/api/v1/conversations/${encodeURIComponent(id)}/reply-bases`,
    )
  }

  sendConversationText(
    id: string,
    body: SendTextMessageRequest,
    idempotencyKey: string,
  ): Promise<Envelope<MessageView>> {
    return this.request<Envelope<MessageView>>(
      `/api/v1/conversations/${encodeURIComponent(id)}/messages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  sendConversationMedia(
    id: string,
    body: SendMediaMessageRequest,
    idempotencyKey: string,
  ): Promise<Envelope<MessageView>> {
    return this.request<Envelope<MessageView>>(
      `/api/v1/conversations/${encodeURIComponent(id)}/messages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  sendConversationTemplate(
    id: string,
    body: SendTemplateMessageRequest,
    idempotencyKey: string,
  ): Promise<Envelope<MessageView>> {
    return this.request<Envelope<MessageView>>(
      `/api/v1/conversations/${encodeURIComponent(id)}/messages`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, idempotencyKey },
    )
  }

  getMessage(id: string): Promise<Envelope<MessageView>> {
    return this.request<Envelope<MessageView>>(`/api/v1/messages/${encodeURIComponent(id)}`)
  }

  reconcileMessage(
    id: string,
    body: ManualMessageReconciliationRequest,
    version: number,
    idempotencyKey: string,
  ): Promise<Envelope<MessageReconciliationResult>> {
    return this.request<Envelope<MessageReconciliationResult>>(
      `/api/v1/messages/${encodeURIComponent(id)}/reconciliation`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      },
      { csrf: true, ifMatch: `"${version}"`, idempotencyKey },
    )
  }


  createMessageAttachmentTicket(
    messageId: string,
  ): Promise<Envelope<DownloadTicketView>> {
    return this.request<Envelope<DownloadTicketView>>(
      `/api/v1/messages/${encodeURIComponent(messageId)}/attachment-tickets`,
      { method: 'POST' },
      { csrf: true },
    )
  }

  async downloadPrivateBlob(ticketUrl: string): Promise<Blob> {
    if (!ticketUrl.startsWith('/api/v1/file-downloads/')) {
      throw new ApiError('internal', '无效的私有下载票据', 0)
    }
    const fetchFn = this.options.fetchImpl ?? fetch
    const response = await fetchFn(`${this.options.baseUrl ?? ''}${ticketUrl}`, {
      credentials: 'include',
    })
    if (!response.ok) {
      let body: unknown
      try {
        body = await response.json()
      } catch {
        body = null
      }
      const error = isRecord(body) && isRecord(body.error) ? body.error : null
      throw new ApiError(
        error && typeof error.code === 'string' ? error.code : 'internal',
        error && typeof error.message === 'string'
          ? error.message
          : `HTTP ${response.status}`,
        response.status,
        error?.details,
        isRecord(body) && typeof body.trace_id === 'string'
          ? body.trace_id
          : undefined,
      )
    }
    return response.blob()
  }


  updateConversation(id: string, body: PatchConversationRequest, version: number): Promise<Envelope<ConversationView>> {
    return this.request<Envelope<ConversationView>>(`/api/v1/conversations/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"` })
  }

  assignConversation(id: string, body: AssignConversationRequest, version: number): Promise<Envelope<ConversationView>> {
    return this.request<Envelope<ConversationView>>(`/api/v1/conversations/${encodeURIComponent(id)}/assign`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"` })
  }

  markConversationRead(id: string, body: MarkConversationReadRequest): Promise<void> {
    return this.request<void>(`/api/v1/conversations/${encodeURIComponent(id)}/read`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true })
  }

  listPermissions(): Promise<PermissionListEnvelope> {
    return this.request<PermissionListEnvelope>('/api/v1/permissions')
  }

  listMenus(): Promise<MenuListEnvelope> {
    return this.request<MenuListEnvelope>('/api/v1/menus')
  }

  createRole(body: CreateRoleRequest, idempotencyKey: string): Promise<Envelope<components['schemas']['RoleView']>> {
    return this.request<Envelope<components['schemas']['RoleView']>>('/api/v1/roles', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  updateRole(id: string, body: PatchRoleRequest, version: number, idempotencyKey: string): Promise<Envelope<components['schemas']['RoleView']>> {
    return this.request<Envelope<components['schemas']['RoleView']>>(`/api/v1/roles/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey })
  }

  createResourceGrant(body: CreateResourceGrantRequest, idempotencyKey: string): Promise<Envelope<ResourceGrantView>> {
    return this.request<Envelope<ResourceGrantView>>('/api/v1/resource-grants', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, { csrf: true, idempotencyKey })
  }
  revokeResourceGrant(id: string): Promise<void> { return this.request<void>(`/api/v1/resource-grants/${encodeURIComponent(id)}`, { method: 'DELETE' }, { csrf: true }) }
  listSupportAccessRequests(input: { limit?: number; cursor?: string } = {}): Promise<SupportAccessRequestListEnvelope> { return this.request<SupportAccessRequestListEnvelope>(`/api/v1/support-access-requests${queryString(input)}`) }
  createSupportAccessRequest(tenantId: string, body: CreateSupportAccessRequest, idempotencyKey: string): Promise<Envelope<SupportAccessRequestView>> { return this.request<Envelope<SupportAccessRequestView>>(`/api/v1/tenants/${encodeURIComponent(tenantId)}/support-access-requests`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, { csrf: true, csrfScope: 'platform', idempotencyKey }) }
  approveSupportAccessRequest(id: string, body: ApproveSupportAccessRequest, version: number, idempotencyKey: string): Promise<Envelope<SupportAccessGrantView>> { return this.request<Envelope<SupportAccessGrantView>>(`/api/v1/support-access-requests/${encodeURIComponent(id)}/approve`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey }) }
  revokeSupportAccessGrant(id: string): Promise<void> { return this.request<void>(`/api/v1/support-access-grants/${encodeURIComponent(id)}`, { method: 'DELETE' }, { csrf: true }) }
  createSupportSession(tenantId: string, body: CreateSupportSessionRequest): Promise<Envelope<SupportSessionView>> { return this.request<Envelope<SupportSessionView>>(`/api/v1/tenants/${encodeURIComponent(tenantId)}/support-sessions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, { csrf: true, csrfScope: 'platform' }) }
  getSupportMe(): Promise<Envelope<SupportSessionView>> { return this.request<Envelope<SupportSessionView>>('/api/v1/support-auth/me') }
  async getSupportCsrf(): Promise<Envelope<CsrfView>> { const result = await this.request<Envelope<CsrfView>>('/api/v1/support-auth/csrf'); this.supportCsrfToken = result.data.token; return result }
  listSupportMembers(input: { limit?: number; cursor?: string } = {}): Promise<SupportMemberListEnvelope> { return this.request<SupportMemberListEnvelope>(`/api/v1/support/members${queryString(input)}`) }
  listSupportOrganizations(input: { limit?: number; cursor?: string } = {}): Promise<SupportOrganizationListEnvelope> { return this.request<SupportOrganizationListEnvelope>(`/api/v1/support/organizations${queryString(input)}`) }
  async logoutSupportSession(id: string): Promise<void> { await this.request<void>(`/api/v1/support-sessions/${encodeURIComponent(id)}`, { method: 'DELETE' }, { csrf: true, csrfScope: 'support' }); this.supportCsrfToken = undefined }

  listTenants(input: { limit?: number; cursor?: string } = {}): Promise<TenantListEnvelope> {
    const params = new URLSearchParams()
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<TenantListEnvelope>(`/api/v1/tenants${query ? `?${query}` : ''}`)
  }

  createTenant(body: CreateTenantRequest, idempotencyKey: string): Promise<Envelope<TenantView>> {
    return this.request<Envelope<TenantView>>('/api/v1/tenants', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  updateTenant(id: string, body: PatchTenantRequest, version: number, idempotencyKey: string): Promise<Envelope<TenantView>> {
    return this.request<Envelope<TenantView>>(`/api/v1/tenants/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, ifMatch: `"${version}"`, idempotencyKey })
  }

  listTenantDomains(tenantId: string, input: { limit?: number; cursor?: string } = {}): Promise<DomainListEnvelope> {
    const params = new URLSearchParams()
    if (input.limit !== undefined) params.set('limit', String(input.limit))
    if (input.cursor) params.set('cursor', input.cursor)
    const query = params.toString()
    return this.request<DomainListEnvelope>(`/api/v1/tenants/${encodeURIComponent(tenantId)}/domains${query ? `?${query}` : ''}`)
  }

  createDomain(tenantId: string, body: CreateDomainRequest, idempotencyKey: string): Promise<Envelope<DomainCreateView>> {
    return this.request<Envelope<DomainCreateView>>(`/api/v1/tenants/${encodeURIComponent(tenantId)}/domains`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, { csrf: true, idempotencyKey })
  }

  verifyDomain(tenantId: string, domainId: string, idempotencyKey: string): Promise<Envelope<JobView>> {
    return this.request<Envelope<JobView>>(`/api/v1/tenants/${encodeURIComponent(tenantId)}/domains/${encodeURIComponent(domainId)}/verify`, {
      method: 'POST',
    }, { csrf: true, idempotencyKey })
  }

  loginPlatform(body: PlatformLoginRequest): Promise<Envelope<ChallengeView>> {
    return this.request<Envelope<ChallengeView>>('/api/v1/platform-auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  verifyPlatformMfa(body: MfaVerifyRequest): Promise<Envelope<PlatformSessionView>> {
    return this.request<Envelope<PlatformSessionView>>('/api/v1/platform-auth/mfa/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  getPlatformMe(): Promise<Envelope<PlatformSessionView>> {
    return this.request<Envelope<PlatformSessionView>>('/api/v1/platform-auth/me')
  }

  async logoutPlatform(): Promise<void> {
    if (!this.platformCsrfToken) await this.getPlatformCsrf()
    await this.request<void>('/api/v1/platform-auth/logout', { method: 'POST' }, { csrf: true, csrfScope: 'platform' })
    this.clearPlatformCsrf()
  }

  async getPlatformCsrf(): Promise<Envelope<CsrfView>> {
    const result = await this.request<Envelope<CsrfView>>('/api/v1/platform-auth/csrf')
    this.platformCsrfToken = result.data.token
    return result
  }

  clearPlatformCsrf(): void {
    this.platformCsrfToken = undefined
  }

  getVersion(): Promise<VersionInfo> {
    return this.request<VersionInfo>('/version')
  }

  loginTenant(body: LoginRequest): Promise<Envelope<SessionView | ChallengeView>> {
    return this.request<Envelope<SessionView | ChallengeView>>('/api/v1/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  acceptInvitation(body: AcceptInvitationRequest): Promise<Envelope<MemberView>> {
    return this.request<Envelope<MemberView>>('/api/v1/invitations/accept', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }

  verifyTenantMfa(body: MfaVerifyRequest): Promise<Envelope<SessionView>> {
    return this.request<Envelope<SessionView>>('/api/v1/auth/mfa/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  }
}

export const api = new ApiClient({
  baseUrl: import.meta.env.VITE_SERVICE_BASE_URL || undefined,
})
