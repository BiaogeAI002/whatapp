// Browser harness stub for @wa/api-client: returns deterministic fixtures and
// records every call so the picker flow can be asserted end to end.
// Only the API boundary is faked; ConversationsView and its template are real.

type Call = { method: string; args: unknown[] }

const calls: Call[] = []
function record(method: string, args: unknown[]) {
  calls.push({ method, args })
  ;(window as unknown as { __apiCalls: Call[] }).__apiCalls = calls
}

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    message: string,
    public readonly status: number,
    public readonly details?: unknown,
    public readonly traceId?: string,
  ) {
    super(message)
  }
}

const conversation = {
  id: 'conversation-1',
  connection_id: 'connection-1',
  contact_id: 'contact-1',
  contact_display_name: 'Alice',
  phone_masked: '+86****3210',
  external_chat_id: '8613800003210@s.whatsapp.net',
  last_message_at: '2026-10-23T08:02:00Z',
  last_inbound_at: '2026-10-23T08:02:00Z',
  unread_count: 0,
  archived: false,
  starred: false,
  assigned_membership_id: 'member-1',
  version: 1,
}

const messages = [
  {
    id: 'message-1',
    conversation_id: 'conversation-1',
    connection_id: 'connection-1',
    direction: 'inbound' as const,
    kind: 'text' as const,
    body: '你好，我想了解服务。',
    caption: null,
    file_id: null,
    external_message_id: 'wamid.1',
    occurred_at: '2026-10-23T08:00:00Z',
    status: null,
    reconciliation_required: false,
    version: 1,
  },
  {
    id: 'message-2',
    conversation_id: 'conversation-1',
    connection_id: 'connection-1',
    direction: 'outbound' as const,
    kind: 'text' as const,
    body: '您好，请告诉我具体需求。',
    caption: null,
    file_id: null,
    external_message_id: 'wamid.2',
    occurred_at: '2026-10-23T08:02:00Z',
    status: 'sent',
    reconciliation_required: false,
    version: 1,
  },
]

const attachmentLibraryPage1 = {
  data: [
    {
      id: 'lib-file-1',
      filename: 'invoice.pdf',
      detected_mime: 'application/pdf',
      size_bytes: 2048,
      created_at: '2026-11-25T10:00:00Z',
    },
    {
      id: 'lib-file-2',
      filename: 'photo.png',
      detected_mime: 'image/png',
      size_bytes: 5120,
      created_at: '2026-11-24T10:00:00Z',
    },
  ],
  page: {
    limit: 20,
    next_cursor: 'eyJ2IjoxLCJhbmNob3IiOiJhYmMifQ_-',
  },
  trace_id: 'attachment-library-1',
}

const attachmentLibraryPage2 = {
  data: [
    {
      id: 'lib-file-3',
      filename: 'contract.pdf',
      detected_mime: 'application/pdf',
      size_bytes: 4096,
      created_at: '2026-11-23T10:00:00Z',
    },
  ],
  page: { limit: 20, next_cursor: null },
  trace_id: 'attachment-library-2',
}

let sentMedia = false

const sentMediaMessage = {
  ...messages[1],
  id: 'message-media-1',
  kind: 'media' as const,
  body: null,
  caption: '现场照片',
  file_id: 'lib-file-1',
  status: 'queued',
  version: 1,
}

export const api = {
  async listConnections(input: unknown) {
    record('listConnections', [input])
    return {
      data: [
        {
          id: 'connection-1',
          name: '客服连接',
          provider: 'evolution',
          provider_config_id: 'provider-1',
          organization_ids: [],
          phone_e164: '+8613800000000',
          status: 'active',
          note: null,
          authorized_at: '2026-10-23T07:00:00Z',
          last_checked_at: '2026-10-23T07:00:00Z',
          last_error_code: null,
          version: 1,
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'connections',
    }
  },
  async listConversations(input: unknown) {
    record('listConversations', [input])
    return {
      data: [conversation],
      page: { limit: 100, next_cursor: null },
      trace_id: 'conversations',
    }
  },
  async getConversation(id: string) {
    record('getConversation', [id])
    return { data: { ...conversation, unread_count: 0 }, trace_id: 'detail' }
  },
  async listConversationMessages(id: string, input: unknown) {
    record('listConversationMessages', [id, input])
    return {
      data: sentMedia ? [...messages, sentMediaMessage] : messages,
      page: { limit: 100, next_cursor: null },
      trace_id: 'messages',
    }
  },
  async markConversationRead(id: string, body: unknown) {
    record('markConversationRead', [id, body])
    return undefined
  },
  async getConversationReplyBases(id: string) {
    record('getConversationReplyBases', [id])
    return {
      data: {
        conversation_id: 'conversation-1',
        connection_ready: true,
        allowed_purposes: ['service'],
        bases: [
          {
            type: 'inbound_reply',
            id: 'message-1',
            body_preview: '你好，我想了解服务。',
            occurred_at: '2026-10-23T08:00:00Z',
          },
        ],
        template_bases: [
          {
            type: 'inbound_reply',
            id: 'message-1',
            expires_at: '2099-01-01T00:00:00Z',
          },
        ],
      },
      trace_id: 'reply-bases',
    }
  },
  async listMembers(input: unknown) {
    record('listMembers', [input])
    return {
      data: [
        {
          id: 'member-1',
          display_name: '客服 Alice',
          organization_id: null,
          status: 'active',
          role_ids: [],
          version: 1,
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'members',
    }
  },
  async listQuickReplies(input: unknown) {
    record('listQuickReplies', [input])
    return {
      data: [
        {
          id: 'quick-1',
          organization_id: 'org-1',
          title: '欢迎语',
          category: '售前',
          body: '您好，感谢咨询。',
          enabled: true,
          version: 1,
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'quick-replies',
    }
  },
  async listMessageTemplates(input: unknown) {
    record('listMessageTemplates', [input])
    return {
      data: [],
      page: { limit: 50, next_cursor: null },
      trace_id: 'templates',
    }
  },
  async listMessageAttachments(input: { limit?: number; cursor?: string }) {
    record('listMessageAttachments', [input])
    return input.cursor ? attachmentLibraryPage2 : attachmentLibraryPage1
  },
  async createFileUploadIntent(input: unknown) {
    record('createFileUploadIntent', [input])
    return {
      data: {
        file_id: 'file-media-1',
        upload_url: '/api/v1/file-uploads/token-1',
        expires_at: '2026-11-25T00:15:00Z',
        version: 1,
      },
      trace_id: 'upload-intent',
    }
  },
  async uploadPrivateFile(input: unknown) {
    record('uploadPrivateFile', [input])
    return undefined
  },
  async completePrivateFile(input: unknown) {
    record('completePrivateFile', [input])
    return {
      data: {
        id: 'job-scan-1',
        kind: 'file_scan',
        status: 'succeeded',
        processed: 1,
        succeeded: 1,
        failed: 0,
        resource: { type: 'file', id: 'file-media-1', url: null },
        result_resource: null,
        error_code: null,
        created_at: '2026-11-25T00:00:00Z',
        status_url: '/api/v1/jobs/job-scan-1',
        version: 1,
      },
      trace_id: 'complete',
    }
  },
  async getJob(id: string) {
    record('getJob', [id])
    return {
      data: {
        id: 'job-scan-1',
        kind: 'file_scan',
        status: 'succeeded',
        processed: 1,
        succeeded: 1,
        failed: 0,
        resource: { type: 'file', id: 'file-media-1', url: null },
        result_resource: null,
        error_code: null,
        created_at: '2026-11-25T00:00:00Z',
        status_url: '/api/v1/jobs/job-scan-1',
        version: 1,
      },
      trace_id: 'scan-job',
    }
  },
  async sendConversationText(id: string, body: unknown, key: string) {
    record('sendConversationText', [id, body, key])
    return { data: messages[1], trace_id: 'text-send' }
  },
  async sendConversationMedia(id: string, body: unknown, key: string) {
    record('sendConversationMedia', [id, body, key])
    sentMedia = true
    return { data: sentMediaMessage, trace_id: 'media-send' }
  },
  async sendConversationTemplate(id: string, body: unknown, key: string) {
    record('sendConversationTemplate', [id, body, key])
    return { data: messages[1], trace_id: 'template-send' }
  },
  async reconcileMessage(id: string, body: unknown, key: string) {
    record('reconcileMessage', [id, body, key])
    return { data: { message: messages[1] }, trace_id: 'reconcile' }
  },
  async assignConversation(id: string, body: unknown) {
    record('assignConversation', [id, body])
    return { data: conversation, trace_id: 'assign' }
  },
  async updateConversation(id: string, body: unknown) {
    record('updateConversation', [id, body])
    return { data: conversation, trace_id: 'update' }
  },
}
