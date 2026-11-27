import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import {
  ApiError,
  api,
  type MemberView,
  type VisitorConversationView,
  type VisitorMessageView,
} from '@wa/api-client'
import ConversationView from '../src/features/workspace/views/ConversationView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const openConversation: VisitorConversationView = {
  id: 'conv-open-1',
  visitor_session_id: 'session-open-1',
  visitor_label: '访客·华东',
  status: 'open',
  assignee_id: null,
  unread_count: 2,
  my_read_seq: 3,
  hidden_before_seq: 0,
  last_message_seq: 5,
  last_message_at: '2026-11-27T05:00:00Z',
  previous_conversation_id: null,
  publication_id: null,
  version: 1,
}

const assignedConversation: VisitorConversationView = {
  ...openConversation,
  id: 'conv-assigned-1',
  visitor_label: '访客·华南',
  status: 'assigned',
  assignee_id: 'member-self',
  unread_count: 0,
  last_message_seq: 5,
  version: 5,
}

const visitorMessage: VisitorMessageView = {
  id: 'msg-visitor-1',
  conversation_id: 'conv-open-1',
  client_message_id: 'client-visitor-1',
  sender_id: 'visitor-1',
  sender_type: 'visitor',
  seq: 4,
  text: '我想问一下交付周期',
  occurred_at: '2026-11-27T04:59:00Z',
  version: 1,
}

const memberMessage: VisitorMessageView = {
  id: 'msg-member-1',
  conversation_id: 'conv-open-1',
  client_message_id: 'client-member-1',
  sender_id: 'member-self',
  sender_type: 'member',
  seq: 5,
  text: '一般三到五个工作日',
  occurred_at: '2026-11-27T05:00:00Z',
  version: 1,
}

const activeMember: MemberView = {
  id: 'member-other',
  display_name: '客服·小林',
  status: 'active',
} as MemberView

const FULL_PERMISSIONS = [
  'visitor_conversations.read',
  'visitor_conversations.write',
  'visitor_conversations.assign',
  'members.read',
]

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ConversationView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function bodyText(): string {
  return document.body.textContent ?? ''
}

function buttonByText(text: string): HTMLButtonElement | undefined {
  return Array.from(document.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}

function buttonOrThrow(text: string): HTMLButtonElement {
  const button = buttonByText(text)
  if (!button) throw new Error(`找不到按钮：${text}`)
  return button
}

function descriptionValue(label: string): string | undefined {
  const labelCell = Array.from(document.querySelectorAll('.el-descriptions__label')).find(
    node => node.textContent?.trim() === label,
  )
  return (labelCell?.nextElementSibling as HTMLElement | null)?.textContent?.trim() ?? undefined
}

function seedSession(permissions: string[]) {
  Object.assign(authStore, {
    status: 'authenticated',
    session: {
      permissions,
      member: { id: 'member-self', display_name: '本人' },
    },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.stubGlobal('crypto', {
    randomUUID: () => 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
  })
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    seedSession(FULL_PERMISSIONS)
  })
  vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
    data: [openConversation],
    page: { limit: 20, next_cursor: null },
    trace_id: 'visitor-conversations',
  })
  vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
    data: openConversation,
    trace_id: 'visitor-conversation-detail',
  })
  vi.spyOn(api, 'listVisitorMessages').mockResolvedValue({
    data: [visitorMessage, memberMessage],
    page: { limit: 100, next_cursor: null },
    trace_id: 'visitor-messages',
  })
  vi.spyOn(api, 'listMembers').mockResolvedValue({
    data: [activeMember],
    page: { limit: 100, next_cursor: null },
    trace_id: 'members',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
  vi.unstubAllGlobals()
})

describe('ConversationView 权限闸门', () => {
  it('没有 visitor_conversations.read 时不发列表请求，只显示缺权限提示', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      seedSession(['visitor_conversations.write'])
    })
    render()
    await flushPromises()

    expect(api.listVisitorConversations).not.toHaveBeenCalled()
    expect(bodyText()).toContain('当前成员缺少网站客服读取权限')
    expect(document.querySelectorAll('.conversation-item')).toHaveLength(0)
  })
})

describe('ConversationView 列表与详情', () => {
  it('按状态与条数拉列表，自动选中第一条并渲染访客、状态与消息正文', async () => {
    render()
    await flushPromises()

    expect(api.listVisitorConversations).toHaveBeenCalledWith({ status: undefined, limit: 20 })
    expect(api.getVisitorConversation).toHaveBeenCalledWith('conv-open-1')
    expect(api.listVisitorMessages).toHaveBeenCalledWith('conv-open-1', { limit: 100 })

    expect(document.querySelectorAll('.conversation-item')).toHaveLength(1)
    const text = bodyText()
    expect(text).toContain('访客·华东')
    expect(text).toContain('待接手')
    expect(text).toContain('我想问一下交付周期')
    expect(text).toContain('一般三到五个工作日')
    expect(text).toContain('#4')
    expect(text).toContain('#5')
    expect(text).toContain('客服')
  })

  it('筛选状态改为等访客后，按 status=waiting 重新拉列表并渲染新状态', async () => {
    const wrapper = render()
    await flushPromises()

    vi.mocked(api.listVisitorConversations).mockClear()
    vi.mocked(api.listVisitorConversations).mockResolvedValue({
      data: [{ ...openConversation, status: 'waiting' }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'visitor-conversations-filtered',
    })

    const select = wrapper.findAllComponents({ name: 'ElSelect' })[0]
    select.vm.$emit('update:modelValue', 'waiting')
    select.vm.$emit('change', 'waiting')
    await flushPromises()

    expect(api.listVisitorConversations).toHaveBeenCalledWith({ status: 'waiting', limit: 20 })
    expect(bodyText()).toContain('等访客')
  })
})

describe('ConversationView 接手与状态流转', () => {
  it('接手时带上当前 version，成功后状态变处理中且接手按钮消失', async () => {
    vi.spyOn(api, 'claimVisitorConversation').mockResolvedValue({
      data: { ...openConversation, status: 'assigned', assignee_id: 'member-self', version: 2 },
      trace_id: 'claim',
    })

    render()
    await flushPromises()

    buttonOrThrow('接手').click()
    await flushPromises()

    expect(api.claimVisitorConversation).toHaveBeenCalledWith('conv-open-1', 1)
    expect(bodyText()).toContain('处理中')
    expect(buttonByText('接手')).toBeUndefined()
    expect(buttonByText('等待访客')).toBeDefined()
    expect(buttonByText('解决')).toBeDefined()
  })

  it('状态操作失败时展示接口错误与 trace_id，不静默吞掉', async () => {
    vi.spyOn(api, 'claimVisitorConversation').mockRejectedValue(
      new ApiError('VERSION_CONFLICT', '会话已被其他人接手', 409),
    )

    render()
    await flushPromises()
    buttonByText('接手')!.click()
    await flushPromises()

    expect(bodyText()).toContain('会话已被其他人接手')
    expect(bodyText()).toContain('trace_id')
    expect(bodyText()).toContain('待接手')
  })
})

describe('ConversationView 回复', () => {
  it('发送时带 client_message_id 与 trim 后正文，成功后消息进流，且下一次状态操作带退进后的 version', async () => {
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      data: [assignedConversation],
      page: { limit: 20, next_cursor: null },
      trace_id: 'assigned-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      data: assignedConversation,
      trace_id: 'assigned-detail',
    })
    vi.spyOn(api, 'sendVisitorMessage').mockResolvedValue({
      data: {
        id: 'msg-sent-1',
        conversation_id: 'conv-assigned-1',
        client_message_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        sender_id: 'member-self',
        sender_type: 'member',
        seq: 6,
        text: '已为您安排',
        occurred_at: '2026-11-27T05:10:00Z',
        version: 2,
      },
      trace_id: 'sent',
    })

    const wrapper = render()
    await flushPromises()

    await wrapper.find('textarea').setValue('  已为您安排  ')
    await flushPromises()

    const send = buttonOrThrow('发送')
    expect(send.disabled).toBe(false)
    send.click()
    await flushPromises()

    expect(api.sendVisitorMessage).toHaveBeenCalledWith('conv-assigned-1', {
      client_message_id: 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      text: '已为您安排',
    })
    expect(bodyText()).toContain('已为您安排')
    expect(bodyText()).toContain('#6')

    // 发送成功后 selected.version 退进 1（5 → 6）。只断言「消息版本」这个标签是恒真的，
    // 删掉 L179 的 version+1 也不会红；改为验证下一次状态操作带出的新值。
    vi.spyOn(api, 'waitVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'waiting', version: 7 },
      trace_id: 'wait-after-send',
    })
    buttonOrThrow('等待访客').click()
    await flushPromises()
    expect(api.waitVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 6)
  })

  it('发送失败时把正文放回输入框并显示错误，不让用户重打', async () => {
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      data: [assignedConversation],
      page: { limit: 20, next_cursor: null },
      trace_id: 'assigned-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      data: assignedConversation,
      trace_id: 'assigned-detail',
    })
    vi.spyOn(api, 'sendVisitorMessage').mockRejectedValue(
      new ApiError('FORBIDDEN', '当前成员不能回复该会话', 403),
    )

    const wrapper = render()
    await flushPromises()
    await wrapper.find('textarea').setValue('这段要保留')
    await flushPromises()
    buttonByText('发送')!.click()
    await flushPromises()

    const textarea = wrapper.find('textarea').element as HTMLTextAreaElement
    expect(textarea.value).toBe('这段要保留')
    expect(bodyText()).toContain('当前成员不能回复该会话')
  })
})

describe('ConversationView 状态流转 CAS 版本', () => {
  function seedAssigned() {
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      // list 里是 version 5
      data: [assignedConversation],
      page: { limit: 20, next_cursor: null },
      trace_id: 'assigned-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      // detail 故意给 7：列表 5 / 详情 7 才能证明 CAS 取的是详情那份数据
      data: { ...assignedConversation, version: 7 },
      trace_id: 'assigned-detail',
    })
  }

  it('等待访客：带当前 version 调 waitVisitorConversation，成功后状态推进为等访客', async () => {
    seedAssigned()
    vi.spyOn(api, 'waitVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'waiting', version: 6 },
      trace_id: 'wait',
    })

    render()
    await flushPromises()
    buttonByText('等待访客')!.click()
    await flushPromises()

    expect(api.waitVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 7)
    expect(bodyText()).toContain('等访客')
    expect(buttonByText('等待访客')).toBeUndefined()
    expect(buttonByText('解决')).toBeDefined()
  })

  it('等待访客成功后，下一次「解决」用响应里返回的 version 6，而不是旧的 7', async () => {
    seedAssigned()
    vi.spyOn(api, 'waitVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'waiting', version: 6 },
      trace_id: 'wait',
    })
    vi.spyOn(api, 'resolveVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'resolved', version: 7 },
      trace_id: 'resolve',
    })

    render()
    await flushPromises()
    buttonOrThrow('等待访客').click()
    await flushPromises()
    expect(api.waitVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 7)

    // 链式校验：响应里的 6 必须被存下来，下一次操作要用它，而不是沿用 7
    buttonOrThrow('解决').click()
    await flushPromises()
    expect(api.resolveVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 6)
    expect(bodyText()).toContain('已解决')
  })

  it('解决：带当前 version 调 resolveVisitorConversation，成功后解决按钮消失', async () => {
    seedAssigned()
    vi.spyOn(api, 'resolveVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'resolved', version: 6 },
      trace_id: 'resolve',
    })

    render()
    await flushPromises()
    buttonByText('解决')!.click()
    await flushPromises()

    expect(api.resolveVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 7)
    expect(bodyText()).toContain('已解决')
    expect(buttonByText('解决')).toBeUndefined()
    expect(buttonByText('等待访客')).toBeUndefined()
  })

  it('关闭：带当前 version 调 closeVisitorConversation，关闭后发送被禁用', async () => {
    seedAssigned()
    const sendSpy = vi.spyOn(api, 'sendVisitorMessage')
    vi.spyOn(api, 'closeVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, status: 'closed', version: 6 },
      trace_id: 'close',
    })

    const wrapper = render()
    await flushPromises()
    buttonByText('关闭')!.click()
    await flushPromises()

    expect(api.closeVisitorConversation).toHaveBeenCalledWith('conv-assigned-1', 7)
    expect(bodyText()).toContain('已关闭')
    expect(buttonByText('关闭')).toBeUndefined()

    await wrapper.find('textarea').setValue('关闭后不该能发')
    await flushPromises()
    expect(buttonByText('发送')!.disabled).toBe(true)
    expect(sendSpy).not.toHaveBeenCalled()
  })
})

describe('ConversationView 转交与独立已读', () => {
  function seedAssigned() {
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      // list 里是 version 5
      data: [assignedConversation],
      page: { limit: 20, next_cursor: null },
      trace_id: 'assigned-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      // detail 故意给 7：列表 5 / 详情 7 才能证明 CAS 取的是详情那份数据
      data: { ...assignedConversation, version: 7 },
      trace_id: 'assigned-detail',
    })
  }

  it('转交：确认后带目标成员与当前 version 调 transferVisitorConversation', async () => {
    const { ElMessageBox } = await import('element-plus')
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    seedAssigned()
    vi.spyOn(api, 'transferVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, assignee_id: 'member-other', version: 6 },
      trace_id: 'transfer',
    })

    render()
    await flushPromises()
    buttonOrThrow('转交').click()
    await flushPromises()

    expect(confirm).toHaveBeenCalled()
    expect(api.transferVisitorConversation).toHaveBeenCalledWith(
      'conv-assigned-1',
      { membership_id: 'member-other' },
      7,
    )
  })

  it('标记已读：用最新一条消息 id 调 markVisitorConversationRead，并回填本人已读游标', async () => {
    seedAssigned()
    vi.spyOn(api, 'markVisitorConversationRead').mockResolvedValue({
      data: { ...assignedConversation, my_read_seq: 9 },
      trace_id: 'read',
    })

    render()
    await flushPromises()
    buttonByText('标记已读')!.click()
    await flushPromises()

    expect(api.markVisitorConversationRead).toHaveBeenCalledWith('conv-assigned-1', {
      message_id: 'msg-member-1',
    })
    expect(descriptionValue('本人已读')).toBe('9')
  })

  it('隐藏此前：用最新消息 id 调 hideVisitorMessages，成功后消息流清空', async () => {
    const { ElMessageBox } = await import('element-plus')
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    seedAssigned()
    const hide = vi.spyOn(api, 'hideVisitorMessages').mockResolvedValue({} as never)

    render()
    await flushPromises()
    buttonByText('隐藏此前')!.click()
    await flushPromises()

    expect(confirm).toHaveBeenCalled()
    expect(hide).toHaveBeenCalledWith('conv-assigned-1', { message_id: 'msg-member-1' })
    expect(bodyText()).toContain('当前成员没有可见消息')
  })
})

describe('ConversationView 权限决定的数据源与可写性', () => {
  it('缺少 members.read 时不请求成员列表，也不渲染转交行', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      seedSession([
        'visitor_conversations.read',
        'visitor_conversations.write',
        'visitor_conversations.assign',
      ])
    })
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      data: [assignedConversation],
      page: { limit: 20, next_cursor: null },
      trace_id: 'assigned-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      data: assignedConversation,
      trace_id: 'assigned-detail',
    })

    render()
    await flushPromises()

    expect(api.listMembers).not.toHaveBeenCalled()
    expect(buttonByText('转交')).toBeUndefined()
  })

  it('会话负责人不是本人时发送按钮禁用且不发请求', async () => {
    const sendSpy = vi.spyOn(api, 'sendVisitorMessage')
    vi.spyOn(api, 'listVisitorConversations').mockResolvedValue({
      data: [{ ...assignedConversation, assignee_id: 'member-other' }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'other-assignee-list',
    })
    vi.spyOn(api, 'getVisitorConversation').mockResolvedValue({
      data: { ...assignedConversation, assignee_id: 'member-other' },
      trace_id: 'other-assignee-detail',
    })

    const wrapper = render()
    await flushPromises()
    await wrapper.find('textarea').setValue('不是负责人不该能发')
    await flushPromises()

    const send = buttonOrThrow('发送')
    expect(send.disabled).toBe(true)
    send.click()
    await flushPromises()
    expect(sendSpy).not.toHaveBeenCalled()
  })
})
