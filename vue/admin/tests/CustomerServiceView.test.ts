import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { api } from '@wa/api-client'
import ConversationView from '../src/features/workspace/views/ConversationView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return {
    authStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const conversation = {
  id: '11111111-1111-4111-8111-111111111111',
  visitor_session_id: '22222222-2222-4222-8222-222222222222',
  visitor_label: '访客 22222222',
  publication_id: null,
  previous_conversation_id: null,
  assignee_id: null,
  status: 'open' as const,
  last_message_seq: 1,
  last_message_at: '2026-10-25T12:00:00Z',
  unread_count: 1,
  my_read_seq: 0,
  hidden_before_seq: 0,
  version: 1,
}

const message = {
  id: '33333333-3333-4333-8333-333333333333',
  conversation_id: conversation.id,
  sender_type: 'visitor' as const,
  sender_id: conversation.visitor_session_id,
  client_message_id: '44444444-4444-4444-8444-444444444444',
  seq: 1,
  text: '请问怎么购买？',
  occurred_at: '2026-10-25T12:00:00Z',
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ConversationView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: [
          'visitor_conversations.read',
          'visitor_conversations.write',
          'visitor_conversations.assign',
        ],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
    data: [conversation],
    page: { limit: 20, next_cursor: null },
    trace_id: 'web-list',
  })
  vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
    data: conversation,
    trace_id: 'web-detail',
  })
  vi.spyOn(api, 'listVisitorMessages').mockResolvedValue({
    data: [message],
    page: { limit: 100, next_cursor: null },
    trace_id: 'web-messages',
  })
  vi.spyOn(api, 'claimVisitorConversation').mockResolvedValue({
    data: {
      ...conversation,
      status: 'assigned',
      assignee_id: 'member-1',
      version: 2,
    },
    trace_id: 'web-claim',
  })
  vi.spyOn(api, 'markVisitorConversationRead').mockResolvedValue({
    data: {
      ...conversation,
      status: 'assigned',
      assignee_id: 'member-1',
      unread_count: 0,
      my_read_seq: 1,
      version: 2,
    },
    trace_id: 'web-read',
  })
  vi.spyOn(api, 'hideVisitorMessages').mockResolvedValue()
  vi.spyOn(api, 'waitVisitorConversation').mockResolvedValue({
    data: {
      ...conversation,
      status: 'waiting',
      assignee_id: 'member-1',
      unread_count: 0,
      version: 3,
    },
    trace_id: 'web-wait',
  })
  vi.spyOn(api, 'resolveVisitorConversation').mockResolvedValue({
    data: {
      ...conversation,
      status: 'resolved',
      assignee_id: 'member-1',
      unread_count: 0,
      version: 4,
    },
    trace_id: 'web-resolve',
  })
  vi.spyOn(api, 'closeVisitorConversation').mockResolvedValue({
    data: {
      ...conversation,
      status: 'closed',
      assignee_id: 'member-1',
      unread_count: 0,
      version: 5,
    },
    trace_id: 'web-close',
  })
  vi.spyOn(api, 'sendVisitorMessage').mockResolvedValue({
    data: {
      ...message,
      id: '55555555-5555-4555-8555-555555555555',
      sender_type: 'member',
      sender_id: 'member-1',
      client_message_id: '66666666-6666-4666-8666-666666666666',
      seq: 2,
      text: '您好，请讲。',
    },
    trace_id: 'web-send',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('CustomerServiceView', () => {
  it('renders the real connected web-support workspace', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listVisitorConversations).toHaveBeenCalledWith({
      status: undefined,
      limit: 20,
    })
    expect(api.getVisitorConversation).toHaveBeenCalledWith(conversation.id)
    expect(api.listVisitorMessages).toHaveBeenCalledWith(
      conversation.id,
      { limit: 100 },
    )
    expect(wrapper.text()).toContain('F07.01-A · connected')
    expect(wrapper.text()).toContain('访客 22222222')
    expect(wrapper.text()).toContain('请问怎么购买？')
  })

  it('claims, marks read and sends through real APIs', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '接手')!.trigger('click')
    await flushPromises()
    expect(api.claimVisitorConversation).toHaveBeenCalledWith(conversation.id, 1)
    await wrapper.findAll('button').find(button => button.text() === '标记已读')!.trigger('click')
    await flushPromises()
    expect(api.markVisitorConversationRead).toHaveBeenCalledWith(conversation.id, {
      message_id: message.id,
    })

    await wrapper.find('[aria-label="网站客服回复"]').setValue('您好，请讲。')
    await wrapper.findAll('button').find(button => button.text() === '发送')!.trigger('click')
    await flushPromises()
    expect(api.sendVisitorMessage).toHaveBeenCalledWith(
      conversation.id,
      expect.objectContaining({ text: '您好，请讲。' }),
    )
  })

  it('hides history without changing the selected conversation data', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '隐藏此前')!.trigger('click')
    await flushPromises()
    expect(api.hideVisitorMessages).toHaveBeenCalledWith(conversation.id, {
      message_id: message.id,
    })
  })

  it('applies wait, resolve and close after claiming', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '接手')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '等待访客')!.trigger('click')
    await flushPromises()
    expect(api.waitVisitorConversation).toHaveBeenCalledWith(conversation.id, 2)
    await wrapper.findAll('button').find(button => button.text() === '解决')!.trigger('click')
    await flushPromises()
    expect(api.resolveVisitorConversation).toHaveBeenCalledWith(conversation.id, 3)
    await wrapper.findAll('button').find(button => button.text() === '关闭')!.trigger('click')
    await flushPromises()
    expect(api.closeVisitorConversation).toHaveBeenCalledWith(conversation.id, 4)
  })
})
