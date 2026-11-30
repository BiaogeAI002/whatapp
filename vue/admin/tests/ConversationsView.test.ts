import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import {
  ApiError,
  api,
  type ConversationView,
  type JobView,
  type MessageView,
  type QuickReplyView,
} from '@wa/api-client'
import ConversationsView from '../src/features/workspace/views/ConversationsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const conversation: ConversationView = {
  id: 'conversation-1',
  connection_id: 'connection-1',
  contact_id: 'contact-1',
  contact_display_name: 'Alice',
  phone_masked: '+86****3210',
  external_chat_id: '8613800003210@s.whatsapp.net',
  last_message_at: '2026-10-23T08:02:00Z',
  last_inbound_at: '2026-10-23T08:02:00Z',
  unread_count: 2,
  archived: false,
  starred: false,
  assigned_membership_id: 'member-1',
  version: 1,
}

const messages: MessageView[] = [
  {
    id: 'message-1',
    conversation_id: 'conversation-1',
    connection_id: 'connection-1',
    direction: 'inbound',
    kind: 'text',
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
    direction: 'outbound',
    kind: 'text',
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

const unknownMessage: MessageView = {
  ...messages[1]!,
  body: '发送结果未知的消息',
  status: 'unknown',
  reconciliation_required: true,
  version: 3,
}

const mediaMessage: MessageView = {
  ...messages[1]!,
  id: 'message-media-1',
  kind: 'media',
  body: null,
  caption: '现场照片',
  file_id: 'file-media-1',
  status: 'queued',
}

const templateMessage: MessageView = {
  ...messages[1]!,
  id: 'message-template-1',
  kind: 'template',
  body: null,
  caption: null,
  file_id: null,
  status: 'queued',
  message_template_id: 'template-1',
  template_version: 2,
  locale: 'zh_CN',
}

function scanJob(
  status: JobView['status'],
  overrides: Partial<JobView> = {},
): JobView {
  return {
    id: 'job-scan-1',
    kind: 'file_scan',
    status,
    processed: status === 'succeeded' ? 1 : 0,
    succeeded: status === 'succeeded' ? 1 : 0,
    failed: 0,
    resource: { type: 'file', id: 'file-media-1', url: null },
    result_resource: null,
    error_code: null,
    created_at: '2026-11-25T00:00:00Z',
    status_url: '/api/v1/jobs/job-scan-1',
    version: 1,
    ...overrides,
  }
}

const quickReply: QuickReplyView = {
  id: 'quick-1',
  organization_id: 'org-1',
  title: '欢迎语',
  category: '售前',
  body: '您好，感谢咨询。',
  enabled: true,
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ConversationsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
    subtle: {
      digest: vi.fn().mockResolvedValue(new Uint8Array(32).fill(7).buffer),
    },
  })
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'messages.read',
          'conversations.update',
          'conversations.assign',
          'messages.send',
          'files.write',
          'connections.read',
          'members.read',
          'quick_replies.read',
          'messages.reconcile',
        ],
      },
    })
  })
  vi.spyOn(api, 'listConnections').mockResolvedValue({
    data: [{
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
      remote_delete: { state: 'not_requested', capability: 'unverified', job_id: null, attempted_at: null, finished_at: null, error_code: null },
      version: 1,
    }],
    page: { limit: 100, next_cursor: null },
    trace_id: 'connections',
  })
  vi.spyOn(api, 'listConversations').mockResolvedValue({
    data: [conversation],
    page: { limit: 100, next_cursor: null },
    trace_id: 'conversations',
  })
  vi.spyOn(api, 'getConversation').mockResolvedValue({
    data: { ...conversation, unread_count: 0 },
    trace_id: 'conversation-detail',
  })
  vi.spyOn(api, 'listConversationMessages').mockResolvedValue({
    data: messages,
    page: { limit: 100, next_cursor: null },
    trace_id: 'messages',
  })
  vi.spyOn(api, 'markConversationRead').mockResolvedValue()
  vi.spyOn(api, 'getConversationReplyBases').mockResolvedValue({
    data: {
      conversation_id: 'conversation-1',
      connection_ready: true,
      allowed_purposes: ['service'],
      bases: [{
        type: 'inbound_reply',
        id: 'message-1',
        body_preview: '你好，我想了解服务。',
        occurred_at: '2026-10-23T08:00:00Z',
      }],
      template_bases: [{
        type: 'inbound_reply' as const,
        id: 'message-1',
        expires_at: '2099-01-01T00:00:00Z',
      }],
    },
    trace_id: 'reply-bases',
  })
  vi.spyOn(api, 'sendConversationText').mockResolvedValue({
    data: {
      id: 'message-outbound',
      conversation_id: 'conversation-1',
      connection_id: 'connection-1',
      direction: 'outbound',
      kind: 'text',
      body: '收到，我来处理。',
      caption: null,
      file_id: null,
      external_message_id: null,
      occurred_at: '2026-10-23T08:03:00Z',
      status: 'queued',
      reconciliation_required: false,
      version: 1,
    },
    trace_id: 'message-send',
  })
  vi.spyOn(api, 'reconcileMessage').mockResolvedValue({
    data: {
      message: {
        ...unknownMessage,
        status: 'delivered',
        reconciliation_required: false,
        version: 4,
      },
      reconciliation: {
        id: 'record-1',
        target_status: 'delivered',
        evidence_kind: 'provider_export',
        evidence_ref: 'export-1',
        observed_at: '2026-11-02T12:00:00Z',
        version: 1,
      },
    },
    trace_id: 'reconcile-ok',
  })
  vi.spyOn(api, 'listMembers').mockResolvedValue({
    data: [{
      id: 'member-1',
      display_name: '客服 Alice',
      organization_id: null,
      status: 'active',
      role_ids: [],
      version: 1,
    }],
    page: { limit: 100, next_cursor: null },
    trace_id: 'members',
  })
  vi.spyOn(api, 'listQuickReplies').mockResolvedValue({
    data: [quickReply],
    page: { limit: 100, next_cursor: null },
    trace_id: 'quick-replies',
  })
  vi.spyOn(api, 'listMessageAttachments').mockResolvedValue({
    data: [],
    page: { limit: 20, next_cursor: null },
    trace_id: 'attachment-library',
  })
  vi.spyOn(api, 'createFileUploadIntent').mockResolvedValue({
    data: {
      file_id: 'file-media-1',
      upload_url: '/api/v1/file-uploads/token-1',
      expires_at: '2026-11-25T00:15:00Z',
      version: 1,
    },
    trace_id: 'upload-intent',
  })
  vi.spyOn(api, 'uploadPrivateFile').mockResolvedValue(undefined)
  vi.spyOn(api, 'completePrivateFile').mockResolvedValue({
    data: scanJob('succeeded'),
    trace_id: 'complete',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: scanJob('succeeded'),
    trace_id: 'scan-job',
  })
  vi.spyOn(api, 'sendConversationMedia').mockResolvedValue({
    data: mediaMessage,
    trace_id: 'media-send',
  })
  vi.spyOn(api, 'listMessageTemplates').mockResolvedValue({
    data: [],
    page: { limit: 50, next_cursor: null },
    trace_id: 'templates',
  })
  vi.spyOn(api, 'sendConversationTemplate').mockResolvedValue({
    data: templateMessage,
    trace_id: 'template-send',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('ConversationsView', () => {
  it('loads a conversation, renders messages and marks the latest visible message read', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listConversations).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 100 }),
    )
    expect(api.getConversation).toHaveBeenCalledWith('conversation-1')
    expect(api.listConversationMessages).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({ limit: 100 }),
    )
    expect(wrapper.text()).toContain('Alice')
    expect(wrapper.text()).toContain('F06 · connected')
    expect(wrapper.text()).toContain('你好，我想了解服务。')
    expect(wrapper.text()).toContain('您好，请告诉我具体需求。')
    expect(api.markConversationRead).toHaveBeenCalledWith('conversation-1', {
      last_message_id: 'message-2',
    })
  })

  it('updates star/archive state and assigns the conversation through API06', async () => {
    vi.spyOn(api, 'updateConversation')
      .mockResolvedValueOnce({
        data: { ...conversation, starred: true, version: 2 },
        trace_id: 'conversation-starred',
      })
      .mockResolvedValueOnce({
        data: { ...conversation, starred: true, archived: true, version: 3 },
        trace_id: 'conversation-archived',
      })
    vi.spyOn(api, 'assignConversation').mockResolvedValue({
      data: { ...conversation, assigned_membership_id: 'member-1', version: 3 },
      trace_id: 'conversation-assigned',
    })
    const wrapper = render()
    await flushPromises()

    const star = wrapper.findAll('button').find(button => button.text() === '关注')
    expect(star).toBeTruthy()
    await star!.trigger('click')
    await flushPromises()
    expect(api.updateConversation).toHaveBeenCalledWith(
      'conversation-1',
      { starred: true },
      1,
    )

    const archive = wrapper.findAll('button').find(button => button.text() === '归档')
    expect(archive).toBeTruthy()
    await archive!.trigger('click')
    await flushPromises()
    expect(api.updateConversation).toHaveBeenCalledWith(
      'conversation-1',
      { archived: true },
      2,
    )

    const assign = wrapper.findAll('button').find(button => button.text() === '分配')
    expect(assign).toBeTruthy()
    expect(assign!.attributes('disabled')).toBeUndefined()
    expect(api.listMembers).toHaveBeenCalled()
    await assign!.trigger('click')
    await flushPromises()
    const save = await vi.waitFor(() => {
      const button = Array.from(document.body.querySelectorAll('button')).find(
        item => item.textContent?.trim() === '保存分配',
      ) as HTMLButtonElement | undefined
      if (!button) throw new Error('save assignment button not mounted')
      return button
    })
    save.click()
    await flushPromises()
    expect(api.assignConversation).toHaveBeenCalledWith(
      'conversation-1',
      { membership_id: 'member-1' },
      3,
    )
  })

  it('loads another message page and marks the newly visible message read', async () => {
    vi.mocked(api.listConversationMessages)
      .mockResolvedValueOnce({
        data: [messages[0]!],
        page: { limit: 100, next_cursor: 'message-next' },
        trace_id: 'messages-first',
      })
      .mockResolvedValueOnce({
        data: [messages[1]!],
        page: { limit: 100, next_cursor: null },
        trace_id: 'messages-second',
      })
    const wrapper = render()
    await flushPromises()

    expect(api.markConversationRead).toHaveBeenLastCalledWith('conversation-1', {
      last_message_id: 'message-1',
    })
    const loadMore = wrapper.findAll('button').find(
      button => button.text() === '加载更多历史消息',
    )
    expect(loadMore).toBeTruthy()
    await loadMore!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('您好，请告诉我具体需求。')
    expect(api.markConversationRead).toHaveBeenLastCalledWith('conversation-1', {
      last_message_id: 'message-2',
    })
  })

  it('shows HTTP status, business code and trace id for API failures', async () => {
    vi.mocked(api.listConversations).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-denied'),
    )
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-denied',
    )
  })

  it('queues a text reply from an inbound basis without redesigning the page', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.getConversationReplyBases).toHaveBeenCalledWith('conversation-1')
    const composer = wrapper.find('[aria-label="回复内容"] textarea')
    expect(composer.exists()).toBe(true)
    await composer.setValue('收到，我来处理。')
    const send = wrapper.findAll('button').find(button => button.text() === '发送回复')
    expect(send).toBeTruthy()
    await send!.trigger('click')
    await flushPromises()

    expect(api.sendConversationText).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({
        kind: 'text',
        text: '收到，我来处理。',
        purpose: 'service',
        business_basis: {
          type: 'inbound_reply',
          id: 'message-1',
        },
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('hides the reply composer without messages.send permission', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: [
            'messages.read',
            'conversations.update',
            'connections.read',
          ],
        },
      })
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.find('[aria-label="回复内容"]').exists()).toBe(false)
    expect(api.getConversationReplyBases).not.toHaveBeenCalled()
  })

  it('shows send failure status, business code and trace id', async () => {
    vi.mocked(api.sendConversationText).mockRejectedValueOnce(
      new ApiError(
        'QUOTA_EXCEEDED',
        '消息额度不足',
        409,
        undefined,
        'trace-send-failed',
      ),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="回复内容"] textarea').setValue('发送失败')
    const send = wrapper.findAll('button').find(button => button.text() === '发送回复')
    await send!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain(
      'HTTP 409 · QUOTA_EXCEEDED · 消息额度不足 · trace_id=trace-send-failed',
    )
  })

  it('ignores a second text send while the first is still in flight', async () => {
    let rejectSend!: (error: unknown) => void
    const pending = new Promise<never>((_resolve, reject) => {
      rejectSend = reject
    })
    vi.mocked(api.sendConversationText).mockReturnValueOnce(pending as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="回复内容"] textarea').setValue('在途防重')
    const send = wrapper
      .findAll('button')
      .find(button => button.text() === '发送回复')!
    await send.trigger('click')
    await flushPromises()

    expect((send.element as HTMLButtonElement).disabled).toBe(true)
    await send.trigger('click')
    await flushPromises()
    expect(api.sendConversationText).toHaveBeenCalledTimes(1)

    rejectSend(new ApiError('INTERNAL', '内部错误', 500))
    await flushPromises()
    expect((send.element as HTMLButtonElement).disabled).toBe(false)
  })

  it('inserts a quick reply into the draft without sending a message', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listQuickReplies).toHaveBeenCalledWith({
      enabled: true,
      limit: 100,
    })
    await wrapper.find('[aria-label="选择话术"]').setValue('quick-1')
    await flushPromises()

    expect(
      (wrapper.find('[aria-label="回复内容"] textarea').element as HTMLTextAreaElement).value,
    ).toBe('您好，感谢咨询。')
    expect(api.sendConversationText).not.toHaveBeenCalled()
  })

  it('asks before replacing a non-empty conversation draft', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="回复内容"] textarea').setValue('已有草稿')
    await wrapper.find('[aria-label="选择话术"]').setValue('quick-1')
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalledWith(
      '当前草稿非空，确定替换为所选话术吗？',
      '替换草稿',
      { type: 'warning' },
    )
    expect(
      (wrapper.find('[aria-label="回复内容"] textarea').element as HTMLTextAreaElement).value,
    ).toBe('您好，感谢咨询。')
    expect(api.sendConversationText).not.toHaveBeenCalled()
  })

  it('searches quick replies on the server without blocking the conversation', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="搜索话术"]').setValue('售后')
    await wrapper.findAll('button')
      .find(button => button.text() === '搜索话术')!
      .trigger('click')
    await flushPromises()

    expect(api.listQuickReplies).toHaveBeenLastCalledWith({
      q: '售后',
      enabled: true,
      limit: 100,
    })
  })

  it('keeps core conversations usable when quick reply loading fails', async () => {
    vi.mocked(api.listQuickReplies).mockRejectedValueOnce(
      new ApiError(
        'SOURCE_FAILED',
        '话术加载失败',
        500,
        undefined,
        'trace-quick-failed',
      ),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('你好，我想了解服务。')
    expect(wrapper.find('[aria-label="回复内容"]').exists()).toBe(true)
    expect(wrapper.text()).toContain(
      'HTTP 500 · SOURCE_FAILED · 话术加载失败 · trace_id=trace-quick-failed',
    )
  })

  it('shows unknown outbound messages as pending reconciliation without retry', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{ ...messages[1]!, status: 'unknown' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-message',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('待对账')
    expect(wrapper.text()).toContain('不会自动重发，等待可信回执或 external ID')
    expect(
      wrapper.findAll('button').some(button => button.text() === '重试发送'),
    ).toBe(false)
  })

  it('labels a claimed outbound message as submitting', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{ ...messages[1]!, status: 'submitting' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'submitting-message',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('提交中')
    expect(wrapper.text()).not.toContain('发送中')
  })

  it('shows manual reconciliation only for server-eligible unknown messages', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [unknownMessage],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-eligible',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="reconcile-message"]').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('重试发送')
    expect(wrapper.text()).not.toContain('发送新消息')
  })

  it('does not show manual reconciliation without permission or server eligibility', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['messages.read', 'connections.read'],
        },
      })
    })
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [unknownMessage],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-no-permission',
    })
    const first = render()
    await flushPromises()
    expect(first.find('[data-test="reconcile-message"]').exists()).toBe(false)
    first.unmount()

    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: [
            'messages.read',
            'messages.reconcile',
            'connections.read',
          ],
        },
      })
    })
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{ ...unknownMessage, reconciliation_required: false }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-not-eligible',
    })
    const second = render()
    await flushPromises()
    expect(second.find('[data-test="reconcile-message"]').exists()).toBe(false)
  })

  it('submits evidence with the opened message version and idempotency key', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [unknownMessage],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-submit',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="reconcile-message"]').trigger('click')
    await flushPromises()
    const evidenceRef = document.body.querySelector(
      '[data-test="reconcile-evidence-ref"]',
    ) as HTMLInputElement | null
    expect(evidenceRef).not.toBeNull()
    evidenceRef!.value = 'export-1'
    evidenceRef!.dispatchEvent(new Event('input'))
    const target = document.body.querySelector(
      '[data-test="reconcile-target"]',
    ) as HTMLSelectElement | null
    target!.value = 'delivered'
    target!.dispatchEvent(new Event('change'))
    const submit = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '提交补账',
    ) as HTMLButtonElement | undefined
    expect(submit).toBeTruthy()
    submit!.click()
    await flushPromises()

    expect(api.reconcileMessage).toHaveBeenCalledWith(
      unknownMessage.id,
      expect.objectContaining({
        target_status: 'delivered',
        evidence_kind: 'provider_export',
        evidence_ref: 'export-1',
        observed_at: expect.stringMatching(/Z$/),
      }),
      unknownMessage.version,
      expect.stringMatching(/^.{16,128}$/),
    )
    expect(wrapper.text()).toContain('已送达')
  })

  it('keeps reconciliation evidence hidden and reports stale version conflicts', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [unknownMessage],
      page: { limit: 100, next_cursor: null },
      trace_id: 'unknown-stale',
    })
    vi.mocked(api.reconcileMessage).mockRejectedValueOnce(
      new ApiError(
        'VERSION_CONFLICT',
        '消息版本已变化',
        409,
        undefined,
        'trace-reconcile-stale',
      ),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="reconcile-message"]').trigger('click')
    await flushPromises()
    const evidenceRef = document.body.querySelector(
      '[data-test="reconcile-evidence-ref"]',
    ) as HTMLInputElement
    evidenceRef.value = 'ticket-1'
    evidenceRef.dispatchEvent(new Event('input'))
    const submit = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '提交补账',
    ) as HTMLButtonElement
    submit.click()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 409 · VERSION_CONFLICT · 消息版本已变化 · trace_id=trace-reconcile-stale',
    )
    expect(
      document.body.querySelector('[data-test="reconcile-error"]')?.textContent,
    ).toContain('消息版本已变化')
    expect(wrapper.text()).not.toContain('provider payload')
  })

  it('renders safe media attachment state without a provider URL', async () => {
    const ticketSpy = vi.spyOn(api, 'createMessageAttachmentTicket')
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{
        ...messages[0]!,
        kind: 'media',
        body: null,
        caption: '现场照片',
        file_id: 'file-media-1',
        attachment: {
          status: 'scanning',
          media_type: 'image',
          filename: 'photo.png',
          mime: 'image/png',
          size_bytes: 128,
          downloadable: false,
          error_code: null,
        },
      }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'media-message',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('安全扫描中')
    expect(wrapper.text()).toContain('现场照片')
    expect(wrapper.text()).not.toContain('https://provider')
    expect(ticketSpy).not.toHaveBeenCalled()
  })

  async function uploadReadyMedia(wrapper: ReturnType<typeof mount>) {
    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()
    const file = new File(['png-bytes'], 'photo.png', { type: 'image/png' })
    Object.defineProperty(file, 'arrayBuffer', {
      configurable: true,
      value: () =>
        new Promise<ArrayBuffer>((resolve, reject) => {
          const reader = new window.FileReader()
          reader.onload = () => resolve(reader.result as ArrayBuffer)
          reader.onerror = () => reject(reader.error)
          reader.readAsArrayBuffer(file)
        }),
    })
    const input = document.body.querySelector(
      '[data-testid="media-file-input"]',
    ) as HTMLInputElement
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [file],
    })
    input.dispatchEvent(new Event('change'))
    await vi.waitFor(() => {
      const radio = document.body.querySelector(
        '[data-test="media-file-radio"]',
      ) as HTMLInputElement | null
      if (!radio || radio.disabled) throw new Error('media file not ready')
    })
    const radio = document.body.querySelector(
      '[data-test="media-file-radio"]',
    ) as HTMLInputElement
    radio.checked = true
    radio.dispatchEvent(new Event('change'))
    await flushPromises()
  }

  it('hides the media entry without messages.send permission', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: { permissions: ['messages.read', 'connections.read'] },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('[data-test="open-media-dialog"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('发送媒体')
  })

  it('uploads a scanned private file and sends it as a media message', async () => {
    const wrapper = render()
    await flushPromises()
    await uploadReadyMedia(wrapper)

    expect(api.createFileUploadIntent).toHaveBeenCalledWith(
      {
        filename: 'photo.png',
        mime: 'image/png',
        size_bytes: 9,
        purpose: 'message_attachment',
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
    expect(api.uploadPrivateFile).toHaveBeenCalledWith(
      '/api/v1/file-uploads/token-1',
      expect.any(File),
    )
    expect(api.completePrivateFile).toHaveBeenCalledWith('file-media-1', {
      sha256: expect.stringMatching(/^[0-9a-f]{64}$/),
    })
    expect(api.getJob).toHaveBeenCalledWith('job-scan-1')
    expect(document.body.textContent).toContain('扫描完成，可发送')

    const send = document.body.querySelector(
      '[data-test="send-media"]',
    ) as HTMLButtonElement
    send.click()
    await flushPromises()

    expect(api.sendConversationMedia).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({
        kind: 'media',
        file_id: 'file-media-1',
        caption: null,
        purpose: 'service',
        business_basis: { type: 'inbound_reply', id: 'message-1' },
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('pre-validates media type and size before an upload request', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()
    const input = document.body.querySelector(
      '[data-testid="media-file-input"]',
    ) as HTMLInputElement

    const gif = new File(['gif'], 'anim.gif', { type: 'image/gif' })
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [gif],
    })
    input.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(api.createFileUploadIntent).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain(
      '仅支持 JPEG、PNG、WebP、PDF 文件',
    )

    const oversized = new File(
      [new Uint8Array(10 * 1024 * 1024 + 1)],
      'big.png',
      { type: 'image/png' },
    )
    Object.defineProperty(input, 'files', {
      configurable: true,
      value: [oversized],
    })
    input.dispatchEvent(new Event('change'))
    await flushPromises()
    expect(api.createFileUploadIntent).not.toHaveBeenCalled()
    expect(document.body.textContent).toContain('文件不能超过 10 MiB')
  })

  it('shows a queued media message as sending', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{ ...mediaMessage, status: 'queued' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'media-queued',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('[data-test="media-state"]').text()).toBe('发送中')
    expect(wrapper.text()).toContain('现场照片')
  })

  it('shows failed media state without offering a retry action', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [{ ...mediaMessage, status: 'failed' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'media-failed',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('[data-test="media-state"]').text()).toBe('发送失败')
    expect(wrapper.text()).toContain('不会自动重试')
    expect(
      wrapper.findAll('button').some(button => button.text().includes('重试')),
    ).toBe(false)
  })

  it('keeps unknown media messages in reconciliation without resend', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        {
          ...mediaMessage,
          status: 'unknown',
          reconciliation_required: true,
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'media-unknown',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.get('[data-test="media-state"]').text()).toBe('待对账')
    expect(wrapper.text()).toContain(
      '不会自动重发，等待可信回执或 external ID',
    )
    expect(
      wrapper.findAll('button').some(button => button.text() === '重试发送'),
    ).toBe(false)
  })

  it('maps media send errors to distinct messages', async () => {
    const wrapper = render()
    await flushPromises()
    await uploadReadyMedia(wrapper)

    const cases: Array<[string, string, number]> = [
      ['MEDIA_FILE_NOT_READY', '文件尚未完成安全扫描', 409],
      ['PROVIDER_CAPABILITY_UNSUPPORTED', '当前连接未通过媒体发送能力验证', 409],
      ['MEDIA_TYPE_UNSUPPORTED', '文件类型不在媒体发送白名单内', 422],
      ['MEDIA_TOO_LARGE', '文件超过 10 MiB 媒体发送上限', 422],
    ]
    for (const [code, expected, status] of cases) {
      vi.mocked(api.sendConversationMedia).mockRejectedValueOnce(
        new ApiError(code, '发送被拒绝', status),
      )
      const send = document.body.querySelector(
        '[data-test="send-media"]',
      ) as HTMLButtonElement
      send.click()
      await flushPromises()
      expect(document.body.textContent).toContain(expected)
    }
  })

  it('treats a 500 INTERNAL text send failure as unconfirmed, not a business conflict', async () => {
    vi.mocked(api.sendConversationText).mockRejectedValueOnce(
      new ApiError('INTERNAL', '内部错误', 500, undefined, 'trace-internal'),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="回复内容"] textarea').setValue('服务端错误')
    const send = wrapper
      .findAll('button')
      .find(button => button.text() === '发送回复')
    await send!.trigger('click')
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('服务端内部错误')
    expect(text).toContain('本次发送结果未确认')
    expect(text).toContain('trace_id=trace-internal')
    expect(text).toContain('不要改内容重复提交')
    expect(text).not.toContain('INTERNAL')
    expect(text).not.toContain('HTTP 500')
  })

  it('treats a 500 INTERNAL media send failure as unconfirmed', async () => {
    const wrapper = render()
    await flushPromises()
    await uploadReadyMedia(wrapper)
    vi.mocked(api.sendConversationMedia).mockRejectedValueOnce(
      new ApiError('INTERNAL', '内部错误', 500, undefined, 'trace-media-500'),
    )
    const send = document.body.querySelector(
      '[data-test="send-media"]',
    ) as HTMLButtonElement
    send.click()
    await flushPromises()

    // 错误提示可能是页面内浮层或 toast：取「本页容器 + toast」文本，不扫整份 body
    const text = wrapper.text() + Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')
    expect(text).toContain('服务端内部错误')
    expect(text).toContain('本次发送结果未确认')
    expect(text).toContain('trace_id=trace-media-500')
    expect(text).not.toContain('INTERNAL')
  })

  it('does not resolve prototype keys as media send error copy', async () => {
    const wrapper = render()
    await flushPromises()
    await uploadReadyMedia(wrapper)
    vi.mocked(api.sendConversationMedia).mockRejectedValueOnce(
      new ApiError('constructor', '发送被拒绝', 409),
    )
    const send = document.body.querySelector(
      '[data-test="send-media"]',
    ) as HTMLButtonElement
    send.click()
    await flushPromises()

    // 错误提示可能是页面内浮层或 toast：取「本页容器 + toast」文本，不扫整份 body
    const text = wrapper.text() + Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')
    expect(text).toContain('发送被拒绝')
    expect(text).not.toContain('function')
    expect(text).not.toContain('native code')
  })

  it('ignores a second media send while the first is still in flight', async () => {
    const wrapper = render()
    await flushPromises()
    await uploadReadyMedia(wrapper)
    let rejectSend!: (error: unknown) => void
    const pending = new Promise<never>((_resolve, reject) => {
      rejectSend = reject
    })
    vi.mocked(api.sendConversationMedia).mockReturnValueOnce(pending as never)
    const send = document.body.querySelector(
      '[data-test="send-media"]',
    ) as HTMLButtonElement
    send.click()
    await flushPromises()

    expect(send.disabled).toBe(true)
    send.click()
    await flushPromises()
    expect(api.sendConversationMedia).toHaveBeenCalledTimes(1)

    rejectSend(new ApiError('INTERNAL', '内部错误', 500))
    await flushPromises()
    expect(send.disabled).toBe(false)
  })

  it('shows a concise Chinese reason for known message failure codes', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        {
          ...messages[1]!,
          status: 'failed',
          error_code: 'recipient_snapshot_invalid',
        },
        {
          ...mediaMessage,
          status: 'failed',
          error_code: 'media_file_unavailable',
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'failed-known',
    })
    const wrapper = render()
    await flushPromises()

    expect(
      wrapper.findAll('[data-test="message-failure-note"]'),
    ).toHaveLength(2)
    expect(wrapper.text()).toContain('收件人信息已失效')
    expect(wrapper.text()).toContain('媒体文件已不可用')
    expect(wrapper.text()).not.toContain('recipient_snapshot_invalid')
    expect(wrapper.text()).not.toContain('media_file_unavailable')
  })

  it('falls back to the generic failure copy for unknown error codes', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        {
          ...mediaMessage,
          status: 'failed',
          error_code: 'provider_send_rejected',
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'failed-unknown',
    })
    const wrapper = render()
    await flushPromises()

    expect(
      wrapper.get('[data-test="message-failure-note"]').text(),
    ).toContain('发送失败，不会自动重试')
    expect(
      wrapper.get('[data-test="message-failure-note"]').text(),
    ).toContain('失败原因由服务端记录')
    expect(
      wrapper.get('[data-test="message-failure-note"]').text(),
    ).toContain('请联系管理员核对发送结果')
    expect(
      wrapper.get('[data-test="message-failure-note"]').text(),
    ).not.toContain('重试同一条内容')
    expect(
      wrapper.get('[data-test="message-failure-note"]').text(),
    ).not.toContain('重新上传')
    expect(wrapper.text()).not.toContain('provider_send_rejected')
  })

  it('falls back to the generic failure copy when error_code is null or missing', async () => {
    const failedWithoutCode: MessageView = {
      ...messages[1]!,
      status: 'failed',
    }
    delete failedWithoutCode.error_code
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        { ...messages[1]!, status: 'failed', error_code: null },
        failedWithoutCode,
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'failed-missing-code',
    })
    const wrapper = render()
    await flushPromises()

    const notes = wrapper.findAll('[data-test="message-failure-note"]')
    expect(notes).toHaveLength(2)
    notes.forEach(note => {
      expect(note.text()).toContain('发送失败，不会自动重试')
      expect(note.text()).toContain('失败原因由服务端记录')
    })
  })

  it('does not apply failure copy to queued, unknown or accepted messages', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        {
          ...mediaMessage,
          status: 'queued',
          error_code: 'media_file_unavailable',
        },
        {
          ...mediaMessage,
          id: 'message-media-unknown',
          status: 'unknown',
          reconciliation_required: true,
          error_code: 'media_file_unavailable',
        },
        {
          ...mediaMessage,
          id: 'message-media-accepted',
          status: 'accepted',
          error_code: 'recipient_snapshot_invalid',
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'not-failed',
    })
    const wrapper = render()
    await flushPromises()

    expect(
      wrapper.findAll('[data-test="message-failure-note"]'),
    ).toHaveLength(0)
    expect(wrapper.text()).not.toContain('媒体文件已不可用')
    expect(wrapper.text()).not.toContain('收件人信息已失效')
    expect(wrapper.text()).toContain('发送中')
    expect(wrapper.text()).toContain('待对账')
    expect(wrapper.text()).toContain('已接受')
  })

  it('falls back to the generic failure copy for prototype keys', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: ['constructor', 'toString', '__proto__'].map((code, index) => ({
        ...mediaMessage,
        id: `message-prototype-${index}`,
        status: 'failed',
        error_code: code,
      })),
      page: { limit: 100, next_cursor: null },
      trace_id: 'failed-prototype-keys',
    })
    const wrapper = render()
    await flushPromises()

    const notes = wrapper.findAll('[data-test="message-failure-note"]')
    expect(notes).toHaveLength(3)
    notes.forEach(note => {
      expect(note.text()).toContain('发送失败，不会自动重试')
      expect(note.text()).toContain('失败原因由服务端记录')
      expect(note.text()).not.toContain('constructor')
      expect(note.text()).not.toContain('toString')
      expect(note.text()).not.toContain('__proto__')
      expect(note.text()).not.toContain('[object Object]')
    })
  })
  it('sends an approved template message with validated variables', async () => {
    const template = {
      id: 'template-1',
      connection_id: 'connection-1',
      name: '预约提醒',
      locale: 'zh_CN',
      template_version: 2,
      approval: 'approved' as const,
      body_schema: {
        send_v1: {
          category: 'utility',
          component: 'body_text',
          parameters: [
            { key: 'name', required: true },
            { key: 'when', required: false },
          ],
        },
      },
      version: 1,
    }
    vi.mocked(api.listMessageTemplates).mockResolvedValue({
      data: [template],
      page: { limit: 50, next_cursor: null },
      trace_id: 'templates',
    })
    vi.mocked(api.getConversationReplyBases).mockResolvedValue({
      data: {
        conversation_id: 'conversation-1',
        connection_ready: true,
        allowed_purposes: ['service'],
        bases: [],
        template_bases: [
          { type: 'inbound_reply' as const, id: 'message-1', expires_at: '2099-01-01T00:00:00Z' },
          { type: 'inbound_reply' as const, id: 'message-2' },
        ],
      },
      trace_id: 'reply-bases-window',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="open-template-dialog"]').trigger('click')
    await flushPromises()
    expect(api.listMessageTemplates).toHaveBeenCalledWith({
      connection_id: 'connection-1',
      approval: 'approved',
      limit: 50,
    })

    await wrapper.find('[data-test="template-select"]').setValue('template-1')
    await flushPromises()
    const basisLabels = wrapper
      .findAll('[data-test="template-basis"] option')
      .map(option => option.text())
      .join(' ')
    expect(basisLabels).toContain('有效至')
    expect(basisLabels).toContain('服务窗内有效')
    expect(basisLabels).not.toContain('24 小时')
    expect(wrapper.find('[data-test="template-validation"]').text()).toContain(
      '缺少必填参数',
    )
    const inputs = wrapper.findAll('input[placeholder="变量值原样发送"]')
    expect(inputs).toHaveLength(2)
    await inputs[0]!.setValue('张三')
    await flushPromises()
    expect(wrapper.find('[data-test="template-validation"]').exists()).toBe(false)

    await wrapper.find('[data-test="send-template"]').trigger('click')
    await flushPromises()

    expect(api.sendConversationTemplate).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({
        kind: 'template',
        message_template_id: 'template-1',
        locale: 'zh_CN',
        variables: { name: '张三', when: '' },
        purpose: 'service',
        business_basis: {
          type: 'inbound_reply',
          id: 'message-1',
        },
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('maps template worker failure codes and falls back for unknown codes', async () => {
    vi.mocked(api.listConversationMessages).mockResolvedValueOnce({
      data: [
        {
          ...templateMessage,
          id: 'template-failed-1',
          status: 'failed',
          error_code: 'template_provider_rejected',
        },
        {
          ...templateMessage,
          id: 'template-failed-2',
          status: 'failed',
          error_code: 'constructor',
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'template-failures',
    })
    const wrapper = render()
    await flushPromises()

    const notes = wrapper.findAll('[data-test="message-failure-note"]')
    expect(notes).toHaveLength(2)
    expect(notes[0]!.text()).toContain('模板被上游明确拒绝')
    expect(notes[1]!.text()).toContain('发送失败，不会自动重试')
    expect(notes[1]!.text()).not.toContain('constructor')
    expect(wrapper.text()).toContain('模板消息')
    expect(wrapper.text()).toContain('zh_CN')
  })

  it('sends marketing templates only with the current consent basis', async () => {
    vi.mocked(api.getConversationReplyBases).mockResolvedValue({
      data: {
        conversation_id: 'conversation-1',
        connection_ready: true,
        allowed_purposes: ['service'],
        bases: [],
        template_bases: [
          { type: 'marketing_consent' as const, id: 'consent-1' },
        ],
      },
      trace_id: 'reply-bases-marketing',
    })
    vi.mocked(api.listMessageTemplates).mockResolvedValue({
      data: [{
        id: 'template-marketing-1',
        connection_id: 'connection-1',
        name: '活动通知',
        locale: 'zh_CN',
        template_version: 1,
        approval: 'approved' as const,
        body_schema: {
          send_v1: {
            category: 'marketing',
            component: 'body_text',
            parameters: [],
          },
        },
        version: 1,
      }],
      page: { limit: 50, next_cursor: null },
      trace_id: 'templates-marketing',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="open-template-dialog"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="template-select"]').setValue('template-marketing-1')
    await flushPromises()
    expect(wrapper.find('[data-test="template-validation"]').exists()).toBe(false)
    await wrapper.find('[data-test="send-template"]').trigger('click')
    await flushPromises()

    expect(api.sendConversationTemplate).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({
        kind: 'template',
        message_template_id: 'template-marketing-1',
        purpose: 'marketing',
        business_basis: {
          type: 'marketing_consent',
          id: 'consent-1',
        },
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('disables template sending when the connection exposes no template bases', async () => {
    vi.mocked(api.getConversationReplyBases).mockResolvedValue({
      data: {
        conversation_id: 'conversation-1',
        connection_ready: true,
        allowed_purposes: ['service'],
        bases: [],
        template_bases: [],
      },
      trace_id: 'reply-bases-empty',
    })
    vi.mocked(api.listMessageTemplates).mockResolvedValue({
      data: [{
        id: 'template-1',
        connection_id: 'connection-1',
        name: '预约提醒',
        locale: 'zh_CN',
        template_version: 2,
        approval: 'approved' as const,
        body_schema: {
          send_v1: {
            category: 'utility',
            component: 'body_text',
            parameters: [{ key: 'name', required: true }],
          },
        },
        version: 1,
      }],
      page: { limit: 50, next_cursor: null },
      trace_id: 'templates',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[data-test="open-template-dialog"]').trigger('click')
    await flushPromises()
    await wrapper.find('[data-test="template-select"]').setValue('template-1')
    await flushPromises()
    expect(wrapper.find('[data-test="template-validation"]').text()).toContain(
      '当前连接不支持模板发送或没有可用依据',
    )
  })

})

  it('lists the member attachment library from the server when the media dialog opens', async () => {
    vi.mocked(api.listMessageAttachments).mockResolvedValueOnce({
      data: [{
        id: 'lib-file-1',
        filename: 'invoice.pdf',
        detected_mime: 'application/pdf',
        size_bytes: 2048,
        created_at: '2026-11-25T10:00:00Z',
      }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'attachment-library',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()

    expect(api.listMessageAttachments).toHaveBeenCalledWith(
      expect.objectContaining({ limit: 20 }),
    )
    const library = document.body.querySelector('[data-test="media-library"]')
    expect(library?.textContent).toContain('invoice.pdf')
    expect(library?.textContent).toContain('2 KiB')
    expect(
      document.body.querySelector('[data-test="media-library-use"]'),
    ).toBeTruthy()
  })

  it('shows the empty fallback when the member has no uploaded attachments', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()

    expect(
      document.body.querySelector('[data-test="media-library-empty"]'),
    ).toBeTruthy()
    expect(document.body.textContent).toContain(
      '还没有上传过附件，先用上方按钮上传一个。',
    )
  })

  it('passes the opaque library cursor back unchanged when loading more', async () => {
    const cursor = 'eyJ2IjoxLCJhbmNob3IiOiJhYmMifQ_-'
    vi.mocked(api.listMessageAttachments)
      .mockResolvedValueOnce({
        data: [{
          id: 'lib-file-1',
          filename: 'first.pdf',
          detected_mime: 'application/pdf',
          size_bytes: 2048,
          created_at: '2026-11-25T10:00:00Z',
        }],
        page: { limit: 20, next_cursor: cursor },
        trace_id: 'attachment-library-1',
      })
      .mockResolvedValueOnce({
        data: [{
          id: 'lib-file-2',
          filename: 'second.png',
          detected_mime: 'image/png',
          size_bytes: 5120,
          created_at: '2026-11-24T10:00:00Z',
        }],
        page: { limit: 20, next_cursor: null },
        trace_id: 'attachment-library-2',
      })
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()
    const more = document.body.querySelector(
      '[data-test="media-library-more"]',
    ) as HTMLButtonElement
    expect(more).toBeTruthy()
    more.click()
    await flushPromises()

    // The server hands out strict unpadded Base64URL; the picker must treat it
    // as opaque and never decode, pad or re-encode it.
    expect(api.listMessageAttachments).toHaveBeenLastCalledWith({
      limit: 20,
      cursor,
    })
    expect(document.body.textContent).toContain('first.pdf')
    expect(document.body.textContent).toContain('second.png')
  })

  it('sends a previously uploaded attachment without uploading it again', async () => {
    vi.mocked(api.listMessageAttachments).mockResolvedValue({
      data: [{
        id: 'lib-file-1',
        filename: 'invoice.pdf',
        detected_mime: 'application/pdf',
        size_bytes: 2048,
        created_at: '2026-11-25T10:00:00Z',
      }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'attachment-library',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()
    const use = document.body.querySelector(
      '[data-test="media-library-use"]',
    ) as HTMLButtonElement
    use.click()
    await flushPromises()

    expect(api.createFileUploadIntent).not.toHaveBeenCalled()
    const send = document.body.querySelector(
      '[data-test="send-media"]',
    ) as HTMLButtonElement
    send.click()
    await flushPromises()

    expect(api.sendConversationMedia).toHaveBeenCalledWith(
      'conversation-1',
      expect.objectContaining({
        kind: 'media',
        file_id: 'lib-file-1',
        purpose: 'service',
      }),
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('reloads the attachment library after a remount so the list survives a refresh', async () => {
    vi.mocked(api.listMessageAttachments).mockResolvedValue({
      data: [{
        id: 'lib-file-1',
        filename: 'invoice.pdf',
        detected_mime: 'application/pdf',
        size_bytes: 2048,
        created_at: '2026-11-25T10:00:00Z',
      }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'attachment-library',
    })
    const first = render()
    await flushPromises()
    await first.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()
    expect(api.listMessageAttachments).toHaveBeenCalledTimes(1)
    first.unmount()

    const second = render()
    await flushPromises()
    await second.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()

    expect(api.listMessageAttachments).toHaveBeenCalledTimes(2)
    expect(document.body.textContent).toContain('invoice.pdf')
  })

  it('keeps uploading usable when the attachment library fails to load', async () => {
    vi.mocked(api.listMessageAttachments).mockRejectedValueOnce(
      new Error('library down'),
    )
    const wrapper = render()
    await flushPromises()

    await wrapper.get('[data-test="open-media-dialog"]').trigger('click')
    await flushPromises()

    expect(
      document.body.querySelector('[data-test="media-library-error"]'),
    ).toBeTruthy()
    expect(
      document.body.querySelector('[data-testid="media-file-input"]'),
    ).toBeTruthy()
  })
