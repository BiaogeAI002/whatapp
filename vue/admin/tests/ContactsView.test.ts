import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type ContactView } from '@wa/api-client'
import ContactsView from '../src/features/workspace/views/ContactsView.vue'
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

const contact: ContactView = {
  id: '11111111-1111-4111-8111-111111111111',
  phone: '+8613800138000',
  phone_masked: '+86****8000',
  display_name: '客户 A',
  tags: ['lead', 'vip'],
  source: 'manual',
  suppressed: false,
  version: 1,
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ContactsView, {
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
        permissions: [
          'contacts.read',
          'contacts.write',
          'contacts.pii.read',
        ],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listContacts').mockResolvedValue({
    data: [contact],
    page: { limit: 100, next_cursor: null },
    trace_id: 'contact-list',
  })
  vi.spyOn(api, 'createContact').mockResolvedValue({
    data: contact,
    trace_id: 'contact-create',
  })
  vi.spyOn(api, 'updateContact').mockResolvedValue({
    data: { ...contact, display_name: '客户 A2', version: 2 },
    trace_id: 'contact-update',
  })
  vi.spyOn(api, 'createExport').mockResolvedValue({
    data: {
      id: '22222222-2222-4222-8222-222222222222',
      kind: 'export_generate',
      status: 'pending',
      processed: 0,
      succeeded: 0,
      failed: 0,
      resource: {
        type: 'export',
        id: '33333333-3333-4333-8333-333333333333',
        url: '/api/v1/exports/33333333-3333-4333-8333-333333333333',
      },
      result_resource: null,
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/22222222-2222-4222-8222-222222222222',
      version: 1,
    },
    trace_id: 'contact-export-create',
  })
  vi.spyOn(api, 'getJob').mockResolvedValue({
    data: {
      id: '22222222-2222-4222-8222-222222222222',
      kind: 'export_generate',
      status: 'succeeded',
      processed: 1,
      succeeded: 1,
      failed: 0,
      resource: {
        type: 'export',
        id: '33333333-3333-4333-8333-333333333333',
        url: '/api/v1/exports/33333333-3333-4333-8333-333333333333',
      },
      result_resource: {
        type: 'export',
        id: '33333333-3333-4333-8333-333333333333',
        url: '/api/v1/exports/33333333-3333-4333-8333-333333333333',
      },
      error_code: null,
      created_at: '2026-10-26T10:00:00Z',
      status_url: '/api/v1/jobs/22222222-2222-4222-8222-222222222222',
      version: 2,
    },
    trace_id: 'contact-export-job',
  })
  vi.spyOn(api, 'getExport').mockResolvedValue({
    data: {
      id: '33333333-3333-4333-8333-333333333333',
      dataset: 'contacts',
      status: 'succeeded',
      file_id: '44444444-4444-4444-8444-444444444444',
      expires_at: '2026-10-27T10:00:00Z',
      created_at: '2026-10-26T10:00:00Z',
      version: 2,
    },
    trace_id: 'contact-export-read',
  })
  vi.spyOn(api, 'createExportDownloadTicket').mockResolvedValue({
    data: {
      ticket_url: '/api/v1/file-downloads/contact-export-ticket',
      expires_at: '2026-10-26T10:01:00Z',
    },
    trace_id: 'contact-export-ticket',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ContactsView', () => {
  it('lists tenant contacts with permission-aware phone and tags', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listContacts).toHaveBeenCalledWith({
      q: undefined,
      tag: undefined,
      limit: 100,
    })
    expect(wrapper.text()).toContain('F10-A/F10.03-A · connected')
    expect(wrapper.text()).toContain('客户 A')
    expect(wrapper.text()).toContain('+8613800138000')
    expect(wrapper.text()).toContain('lead')
    expect(wrapper.text()).toContain('vip')
    expect(wrapper.text()).not.toContain('导入联系人')
    expect(wrapper.text()).not.toContain('营销发送')
  })

  it('creates and edits a contact with exact PATCH version', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '新建联系人')!.trigger('click')
    await wrapper.find('[aria-label="联系人号码"]').setValue('13800138000')
    await wrapper.find('[aria-label="默认地区"]').setValue('CN')
    await wrapper.find('[aria-label="联系人名称"]').setValue('客户 A')
    await wrapper.find('[aria-label="联系人来源"]').setValue('manual')
    await wrapper.find('[aria-label="联系人标签"]').setValue('lead, vip')
    bodyButton('保存联系人')?.click()
    await flushPromises()

    expect(api.createContact).toHaveBeenCalledWith({
      phone: '13800138000',
      default_region: 'CN',
      display_name: '客户 A',
      source: 'manual',
      tags: ['lead', 'vip'],
    })

    await wrapper.findAll('button').find(button => button.text() === '编辑')!.trigger('click')
    await wrapper.find('[aria-label="联系人名称"]').setValue('客户 A2')
    await wrapper.find('[aria-label="联系人标签"]').setValue('customer')
    bodyButton('保存联系人')?.click()
    await flushPromises()

    expect(api.updateContact).toHaveBeenCalledWith(
      contact.id,
      { display_name: '客户 A2', tags: ['customer'] },
      1,
    )
  })

  it('sends search and tag filters to the server', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="搜索联系人"]').setValue('客户')
    await wrapper.find('[aria-label="标签筛选"]').setValue('vip')
    await wrapper.find('[aria-label="搜索联系人"]').trigger('keyup.enter')
    await flushPromises()

    expect(api.listContacts).toHaveBeenLastCalledWith({
      q: '客户',
      tag: 'vip',
      limit: 100,
    })
  })

  it('creates, polls and downloads a permission-aware contact export', async () => {
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined)
    const wrapper = render()
    await flushPromises()

    await wrapper
      .findAll('button')
      .find(button => button.text() === '导出联系人')!
      .trigger('click')
    await wrapper.find('[aria-label="导出标签"]').setValue('vip')
    await wrapper.find('[aria-label="导出完整号码"]').setValue(true)
    bodyButton('开始导出')?.click()
    await new Promise(resolve => setTimeout(resolve, 550))
    await flushPromises()

    expect(api.createExport).toHaveBeenCalledWith(
      {
        dataset: 'contacts',
        filters: { tag: 'vip' },
        include_full_phone: true,
      },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    )
    expect(api.getJob).toHaveBeenCalledWith(
      '22222222-2222-4222-8222-222222222222',
    )
    expect(api.getExport).toHaveBeenCalledWith(
      '33333333-3333-4333-8333-333333333333',
    )
    expect(api.createExportDownloadTicket).toHaveBeenCalledWith(
      '33333333-3333-4333-8333-333333333333',
    )
    expect(click).toHaveBeenCalled()
  })

  it('hides the full-phone option without PII permission', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['contacts.read'],
          member: { id: 'member-masked' },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    await wrapper
      .findAll('button')
      .find(button => button.text() === '导出联系人')!
      .trigger('click')
    expect(wrapper.text()).toContain('默认导出脱敏号码')
    expect(wrapper.find('[aria-label="导出完整号码"]').exists()).toBe(false)
  })

  it('surfaces trace ids and version conflicts without losing the list', async () => {
    vi.mocked(api.updateContact).mockRejectedValueOnce(
      new ApiError('VERSION_CONFLICT', '版本冲突', 409, undefined, 'trace-contact'),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '编辑')!.trigger('click')
    await wrapper.find('[aria-label="联系人名称"]').setValue('过期编辑')
    bodyButton('保存联系人')?.click()
    await flushPromises()

    expect(wrapper.text()).toContain(
      'HTTP 409 · VERSION_CONFLICT · 版本冲突 · trace_id=trace-contact',
    )
    expect(wrapper.text()).toContain('客户 A')
  })

  it('hides all mutation controls from read-only members', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, {
        status: 'authenticated',
        session: {
          permissions: ['contacts.read'],
          member: { id: 'member-2' },
        },
      })
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.findAll('button').some(button => button.text() === '新建联系人')).toBe(false)
    expect(wrapper.findAll('button').some(button => button.text() === '编辑')).toBe(false)
  })
})
