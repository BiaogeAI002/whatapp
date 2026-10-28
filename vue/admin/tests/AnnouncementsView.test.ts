import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { ApiError, api, type AnnouncementView } from '@wa/api-client'
import AnnouncementsView from '../src/features/workspace/views/AnnouncementsView.vue'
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

const organization = {
  id: '22222222-2222-4222-8222-222222222222',
  name: '客服部',
  enabled: true,
}
const announcement: AnnouncementView = {
  id: '11111111-1111-4111-8111-111111111111',
  title: '服务维护公告',
  body: '<script>alert(1)</script> 仅作为文本显示',
  published: true,
  expires_at: '2026-10-30T12:00:00.000000Z',
  organizations: [organization],
  version: 2,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(AnnouncementsView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function bodyButton(label: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    button => button.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, {
      status: 'authenticated',
      session: {
        permissions: ['announcements.read', 'announcements.write'],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listAnnouncements').mockResolvedValue({
    data: [announcement],
    page: { limit: 100, next_cursor: null },
    trace_id: 'announcement-list',
  })
  vi.spyOn(api, 'listAnnouncementOrganizations').mockResolvedValue({
    data: [organization],
    page: { limit: 1, next_cursor: null },
    trace_id: 'announcement-organizations',
  })
  vi.spyOn(api, 'createAnnouncement').mockResolvedValue({
    data: { ...announcement, published: false, version: 1 },
    trace_id: 'announcement-create',
  })
  vi.spyOn(api, 'updateAnnouncement').mockResolvedValue({
    data: { ...announcement, published: true, version: 3 },
    trace_id: 'announcement-update',
  })
  vi.spyOn(api, 'stopAnnouncement').mockResolvedValue()
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('AnnouncementsView', () => {
  it('renders real announcements as safe text with explicit organization scope', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listAnnouncements).toHaveBeenCalledWith({
      q: undefined,
      published: undefined,
      limit: 100,
    })
    expect(wrapper.text()).toContain('F20.03-A · connected')
    expect(wrapper.text()).toContain('服务维护公告')
    expect(wrapper.text()).toContain('<script>alert(1)</script> 仅作为文本显示')
    expect(wrapper.text()).toContain('客服部')
    expect(wrapper.find('script').exists()).toBe(false)
  })

  it('renders a published announcement with a past deadline as expired', async () => {
    vi.mocked(api.listAnnouncements).mockResolvedValueOnce({
      data: [
        {
          ...announcement,
          expires_at: '2026-10-27T12:00:00.000000Z',
        },
      ],
      page: { limit: 100, next_cursor: null },
      trace_id: 'announcement-expired',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('已到期')
  })

  it('creates a draft with idempotency and selected organization IDs', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '新建公告')!.trigger('click')
    await wrapper.find('[aria-label="公告标题"]').setValue('新公告')
    await wrapper.find('[aria-label="公告正文"]').setValue('正文内容')
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    selects.at(-1)!.vm.$emit('update:modelValue', [organization.id])
    bodyButton('保存草稿')?.click()
    await flushPromises()

    expect(api.createAnnouncement).toHaveBeenCalledWith(
      {
        title: '新公告',
        body: '正文内容',
        organization_ids: [organization.id],
        expires_at: null,
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
  })

  it('publishes and stops with the current announcement version', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const readOnlyVersion: AnnouncementView = {
      ...announcement,
      published: false,
      version: 1,
    }
    vi.mocked(api.listAnnouncements).mockResolvedValueOnce({
      data: [readOnlyVersion],
      page: { limit: 100, next_cursor: null },
      trace_id: 'announcement-draft',
    })
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '发布')!.trigger('click')
    await flushPromises()
    expect(api.updateAnnouncement).toHaveBeenCalledWith(
      announcement.id,
      { published: true },
      1,
    )

    vi.mocked(api.listAnnouncements).mockResolvedValueOnce({
      data: [announcement],
      page: { limit: 100, next_cursor: null },
      trace_id: 'announcement-published',
    })
    await wrapper.findAll('button').find(button => button.text() === '刷新')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '停用')!.trigger('click')
    await flushPromises()
    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(api.stopAnnouncement).toHaveBeenCalledWith(announcement.id, 2)
  })

  it('hides writes and surfaces trace ids for forbidden responses', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['announcements.read'],
          member: { id: 'member-reader' },
        },
      })
    })
    vi.mocked(api.listAnnouncements).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '权限不足', 403, undefined, 'trace-announcement'),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.findAll('button').some(button => button.text() === '新建公告')).toBe(false)
    expect(wrapper.text()).toContain(
      'HTTP 403 · FORBIDDEN · 权限不足 · trace_id=trace-announcement',
    )
  })
})
