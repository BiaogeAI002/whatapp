import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api, type QuickReplyView } from '@wa/api-client'
import QuickRepliesView from '../src/features/workspace/views/QuickRepliesView.vue'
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
  const wrapper = mount(QuickRepliesView, {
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
        permissions: ['quick_replies.read', 'quick_replies.write'],
        member: {
          id: 'member-1',
          organization_id: 'org-1',
        },
      },
    })
  })
  vi.spyOn(api, 'listQuickReplies').mockResolvedValue({
    data: [quickReply],
    page: { limit: 100, next_cursor: null },
    trace_id: 'quick-list',
  })
  vi.spyOn(api, 'createQuickReply').mockResolvedValue({
    data: quickReply,
    trace_id: 'quick-create',
  })
  vi.spyOn(api, 'updateQuickReply').mockResolvedValue({
    data: { ...quickReply, title: '更新欢迎语', version: 2 },
    trace_id: 'quick-update',
  })
  vi.spyOn(api, 'disableQuickReply').mockResolvedValue()
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('QuickRepliesView', () => {
  it('lists real quick replies and shows organization scope', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listQuickReplies).toHaveBeenCalledWith({
      q: undefined,
      enabled: undefined,
      limit: 100,
    })
    expect(wrapper.text()).toContain('欢迎语')
    expect(wrapper.text()).toContain('本组织')
    expect(wrapper.text()).toContain('您好，感谢咨询。')
  })

  it('loads additional quick reply pages with the opaque cursor', async () => {
    const second: QuickReplyView = {
      ...quickReply,
      id: 'quick-2',
      title: '第二页话术',
      version: 1,
    }
    vi.mocked(api.listQuickReplies)
      .mockResolvedValueOnce({
        data: [quickReply],
        page: { limit: 100, next_cursor: 'quick-cursor' },
        trace_id: 'quick-list-first',
      })
      .mockResolvedValueOnce({
        data: [second],
        page: { limit: 100, next_cursor: null },
        trace_id: 'quick-list-second',
      })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button')
      .find(button => button.text() === '加载更多话术')!
      .trigger('click')
    await flushPromises()

    expect(api.listQuickReplies).toHaveBeenLastCalledWith({
      q: undefined,
      enabled: undefined,
      limit: 100,
      cursor: 'quick-cursor',
    })
    expect(wrapper.text()).toContain('欢迎语')
    expect(wrapper.text()).toContain('第二页话术')
  })

  it('creates a quick reply with idempotency and the current organization scope', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '新建话术')!.trigger('click')
    await wrapper.find('[aria-label="话术标题"]').setValue('常见问题')
    await wrapper.find('[aria-label="话术分类"]').setValue('售后')
    await wrapper.find('[aria-label="话术正文"]').setValue('我们会尽快处理。')
    await wrapper.find('[aria-label="话术范围"]').setValue('organization')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存话术',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()

    expect(api.createQuickReply).toHaveBeenCalledWith(
      {
        title: '常见问题',
        category: '售后',
        body: '我们会尽快处理。',
        enabled: true,
        organization_id: 'org-1',
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('updates and disables with the resource version', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '编辑')!.trigger('click')
    await wrapper.find('[aria-label="话术标题"]').setValue('更新欢迎语')
    const save = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '保存话术',
    ) as HTMLButtonElement | undefined
    save?.click()
    await flushPromises()
    expect(api.updateQuickReply).toHaveBeenCalledWith(
      'quick-1',
      expect.objectContaining({ title: '更新欢迎语' }),
      1,
    )

    await wrapper.findAll('button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(api.disableQuickReply).toHaveBeenCalledWith('quick-1', 1)
  })

  it('hides write actions for read-only members and surfaces trace ids', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['quick_replies.read'],
          member: { id: 'member-2', organization_id: 'org-1' },
        },
      })
    })
    vi.mocked(api.listQuickReplies).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-quick'),
    )
    const wrapper = render()
    await flushPromises()
    expect(wrapper.findAll('button').some(button => button.text() === '新建话术')).toBe(false)
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-quick',
    )
  })
})
