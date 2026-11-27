import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox, ElSelect } from 'element-plus'
import {
  ApiError,
  api,
  type ConsentEventView,
  type ContactView,
} from '@wa/api-client'
import ConsentsView from '../src/features/workspace/views/ConsentsView.vue'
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
  phone: null,
  phone_masked: '+86****8000',
  display_name: '客户 A',
  tags: ['vip'],
  source: 'manual',
  suppressed: true,
  version: 2,
}

const consent: ConsentEventView = {
  id: '22222222-2222-4222-8222-222222222222',
  contact_id: contact.id,
  channel: 'whatsapp',
  purpose: 'marketing',
  action: 'withdraw',
  source: 'member_request',
  evidence_ref: 'request-1',
  policy_version: 'policy-v1',
  occurred_at: '2026-10-25T12:00:00Z',
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ConsentsView, {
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
        permissions: ['contacts.read', 'contacts.consent'],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'listContacts').mockResolvedValue({
    data: [contact],
    page: { limit: 100, next_cursor: null },
    trace_id: 'contact-list',
  })
  vi.spyOn(api, 'getContact').mockResolvedValue({
    data: contact,
    trace_id: 'contact-read',
  })
  vi.spyOn(api, 'listConsents').mockResolvedValue({
    data: [consent],
    page: { limit: 100, next_cursor: null },
    trace_id: 'consent-list',
  })
  vi.spyOn(api, 'createConsent').mockResolvedValue({
    data: consent,
    trace_id: 'consent-create',
  })
  vi.spyOn(api, 'optOutContact').mockResolvedValue()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message, .el-message-box').forEach(node => node.remove())
})

describe('ConsentsView', () => {
  it('loads the next consent page for the selected contact', async () => {
    vi.mocked(api.listConsents).mockResolvedValueOnce({
      data: [consent], page: { limit: 100, next_cursor: consent.id }, trace_id: 'first',
    }).mockResolvedValueOnce({
      data: [{ ...consent, id: '44444444-4444-4444-8444-444444444444', evidence_ref: 'older-event' }],
      page: { limit: 100, next_cursor: null }, trace_id: 'second',
    })
    const wrapper = render()
    await flushPromises()
    bodyButton('加载更多同意事件')?.click()
    await flushPromises()
    expect(api.listConsents).toHaveBeenLastCalledWith(contact.id, { cursor: consent.id })
    expect(wrapper.text()).toContain('older-event')
    expect(wrapper.text()).toContain('request-1')
    expect(bodyButton('加载更多同意事件')).toBeUndefined()
  })

  it('keeps the current contact when an older detail request completes last', async () => {
    const other = { ...contact, id: '33333333-3333-4333-8333-333333333333', display_name: '客户 B' }
    vi.mocked(api.listContacts).mockResolvedValue({
      data: [contact, other], page: { limit: 100, next_cursor: null }, trace_id: 'list',
    })
    let finishFirst!: (value: Awaited<ReturnType<typeof api.getContact>>) => void
    vi.mocked(api.getContact).mockImplementationOnce(() => new Promise(resolve => {
      finishFirst = resolve
    })).mockResolvedValueOnce({ data: other, trace_id: 'other' })
    const wrapper = render()
    await flushPromises()
    wrapper.findComponent(ElSelect).vm.$emit('update:modelValue', other.id)
    wrapper.findComponent(ElSelect).vm.$emit('change', other.id)
    await flushPromises()
    finishFirst({ data: contact, trace_id: 'late' })
    await flushPromises()
    expect(wrapper.find('.contact-summary').text()).toContain('客户 B')
    expect(wrapper.find('.contact-summary').text()).not.toContain('客户 A')
  })

  it('binds opt-out confirmation to the contact that opened it', async () => {
    const other = { ...contact, id: '33333333-3333-4333-8333-333333333333', display_name: '客户 B' }
    vi.mocked(api.listContacts).mockResolvedValue({
      data: [contact, other], page: { limit: 100, next_cursor: null }, trace_id: 'list',
    })
    let confirm!: () => void
    vi.spyOn(ElMessageBox, 'confirm').mockImplementation(() => new Promise(resolve => {
      confirm = () => resolve('confirm' as never)
    }))
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="退订原因"]').setValue('requested')
    bodyButton('登记退订')?.click()
    await flushPromises()
    wrapper.findComponent(ElSelect).vm.$emit('update:modelValue', other.id)
    wrapper.findComponent(ElSelect).vm.$emit('change', other.id)
    await flushPromises()
    confirm()
    await flushPromises()
    expect(api.optOutContact).not.toHaveBeenCalled()
  })

  it('selects a contact and renders append-only consent history', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listContacts).toHaveBeenCalledWith({ limit: 100 })
    expect(api.getContact).toHaveBeenCalledWith(contact.id)
    expect(api.listConsents).toHaveBeenCalledWith(contact.id)
    expect(wrapper.text()).toContain('F10-A · connected')
    expect(wrapper.text()).toContain('客户 A')
    expect(wrapper.text()).toContain('已屏蔽')
    expect(wrapper.text()).toContain('request-1')
    expect(wrapper.text()).toContain('policy-v1')
    const headers = wrapper
      .findAll('.el-table__header th')
      .map(th => th.text())
      .filter(text => text.length > 0)
    expect(headers).toEqual(['决定', '目的', '渠道', '来源', '证据引用', '政策版本', '事件时间'])
  })

  it('records grant and withdraw evidence through the consent API', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="同意动作"]').setValue('grant')
    await wrapper.find('[aria-label="同意目的"]').setValue('marketing')
    await wrapper.find('[aria-label="同意渠道"]').setValue('whatsapp')
    await wrapper.find('[aria-label="同意来源"]').setValue('signed_form')
    await wrapper.find('[aria-label="证据引用"]').setValue('form-2026-10')
    await wrapper.find('[aria-label="政策版本"]').setValue('policy-v1')
    bodyButton('登记同意事件')?.click()
    await flushPromises()

    expect(api.createConsent).toHaveBeenCalledWith(
      contact.id,
      expect.objectContaining({
        action: 'grant',
        purpose: 'marketing',
        channel: 'whatsapp',
        source: 'signed_form',
        evidence_ref: 'form-2026-10',
        policy_version: 'policy-v1',
        occurred_at: expect.any(String),
      }),
    )
  })

  it('records opt-out only after confirmation', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="退订渠道"]').setValue('whatsapp')
    await wrapper.find('[aria-label="退订原因"]').setValue('requested')
    bodyButton('登记退订')?.click()
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(api.optOutContact).toHaveBeenCalledWith(contact.id, {
      channel: 'whatsapp',
      reason: 'requested',
    })
  })

  it('hides consent mutations from members without contacts.consent', async () => {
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

    expect(wrapper.text()).toContain('仅可查看')
    expect(wrapper.findAll('button').some(button => button.text() === '登记同意事件')).toBe(false)
    expect(wrapper.findAll('button').some(button => button.text() === '登记退订')).toBe(false)
  })
})

function errorText(wrapper: ReturnType<typeof mount>) {
  const alert = wrapper.find('.el-alert--error .el-alert__title')
  return alert.exists() ? alert.text() : ''
}
function authenticated(permissions: string[]) {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions, member: { id: 'member-x' } } })
  })
}
function unauthenticated() {
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'unauthenticated', session: undefined })
  })
}

describe('读取权限与空态', () => {
  it('shows the FORBIDDEN reason without requesting contacts', async () => {
    authenticated(['contacts.consent'])
    const wrapper = render()
    await flushPromises()

    expect(errorText(wrapper)).toBe('HTTP 403 · FORBIDDEN · 缺少联系人读取权限')
    expect(api.listContacts).not.toHaveBeenCalled()
    expect(wrapper.find('.el-empty').text()).toContain('暂无联系人')
    expect(wrapper.findAll('.el-select__wrapper').length).toBeGreaterThan(0)
    expect(wrapper.text()).not.toContain('追加式同意历史')
  })

  it('shows the empty state without API calls when M is not authenticated', async () => {
    unauthenticated()
    const wrapper = render()
    await flushPromises()

    expect(api.listContacts).not.toHaveBeenCalled()
    expect(errorText(wrapper)).toBe('')
    expect(wrapper.text()).toContain('暂无联系人，请先在联系人页创建')
  })

  it('shows the empty state when the tenant has no contacts', async () => {
    vi.mocked(api.listContacts).mockResolvedValueOnce({
      data: [], page: { limit: 100, next_cursor: null }, trace_id: 'empty',
    })
    const wrapper = render()
    await flushPromises()

    expect(api.getContact).not.toHaveBeenCalled()
    expect(api.listConsents).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('暂无联系人，请先在联系人页创建')
  })

  it('shows the empty history state when the selected contact has no consent events', async () => {
    vi.mocked(api.listConsents).mockResolvedValueOnce({
      data: [], page: { limit: 100, next_cursor: null }, trace_id: 'history-empty',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('客户 A')
    expect(wrapper.text()).toContain('该联系人还没有同意事件')
    expect(bodyButton('加载更多同意事件')).toBeUndefined()
  })

  it('surfaces a contact read failure instead of keeping the auto-selected summary', async () => {
    vi.mocked(api.getContact).mockRejectedValueOnce(
      new ApiError('NOT_FOUND', '联系人不存在', 404, null, 'contact-404'),
    )
    const wrapper = render()
    await flushPromises()

    expect(errorText(wrapper)).toBe('HTTP 404 · NOT_FOUND · 联系人不存在 · trace_id=contact-404')
    expect(wrapper.text()).not.toContain('追加式同意历史')
    expect(wrapper.text()).toContain('暂无联系人')
  })
})

describe('分页失败与跨联系人隔离', () => {
  it('keeps the loaded history and reports a failed next page', async () => {
    vi.mocked(api.listConsents)
      .mockResolvedValueOnce({
        data: [consent], page: { limit: 100, next_cursor: 'cursor-page-2' }, trace_id: 'p1',
      })
      .mockRejectedValueOnce(new ApiError('INTERNAL', '历史读取失败', 500))
    const wrapper = render()
    await flushPromises()
    bodyButton('加载更多同意事件')?.click()
    await flushPromises()

    expect(errorText(wrapper)).toBe('HTTP 500 · INTERNAL · 历史读取失败')
    expect(wrapper.text()).toContain('request-1')
    expect(bodyButton('加载更多同意事件')).toBeTruthy()
  })

  it('drops a next page that resolves after the operator switched contact', async () => {
    const other = { ...contact, id: '33333333-3333-4333-8333-333333333333', display_name: '客户 B' }
    vi.mocked(api.listContacts).mockResolvedValueOnce({
      data: [contact, other], page: { limit: 100, next_cursor: null }, trace_id: 'list',
    })
    let releaseStale!: (value: unknown) => void
    let calls = 0
    vi.mocked(api.listConsents).mockImplementation((id: string) => {
      calls += 1
      if (calls === 1) {
        return Promise.resolve({
          data: [consent], page: { limit: 100, next_cursor: 'cursor-page-2' }, trace_id: 'p1',
        }) as never
      }
      if (calls === 2) {
        return new Promise(resolve => { releaseStale = resolve }) as never
      }
      return Promise.resolve({
        data: [{ ...consent, id: '55555555-5555-4555-8555-555555555555', evidence_ref: 'b-event' }],
        page: { limit: 100, next_cursor: null },
        trace_id: 'p-b',
      }) as never
    })
    const wrapper = render()
    await flushPromises()

    bodyButton('加载更多同意事件')?.click()
    await flushPromises()
    wrapper.findComponent(ElSelect).vm.$emit('update:modelValue', other.id)
    wrapper.findComponent(ElSelect).vm.$emit('change', other.id)
    await flushPromises()
    releaseStale({
      data: [{ ...consent, id: '66666666-6666-4666-8666-666666666666', evidence_ref: 'a-stale-event' }],
      page: { limit: 100, next_cursor: null },
      trace_id: 'stale',
    })
    await flushPromises()

    expect(wrapper.text()).toContain('客户 B')
    expect(wrapper.text()).toContain('b-event')
    expect(wrapper.text()).not.toContain('a-stale-event')
  })
})

describe('表单校验与写入失败', () => {
  it('requires source, evidence and policy before creating a consent', async () => {
    const wrapper = render()
    await flushPromises()
    bodyButton('登记同意事件')?.click()
    await flushPromises()

    expect(errorText(wrapper)).toBe('请填写来源、证据引用和政策版本')
    expect(api.createConsent).not.toHaveBeenCalled()
  })

  it('keeps the form values and reports a 422 rejection', async () => {
    vi.mocked(api.createConsent).mockRejectedValueOnce(
      new ApiError('POLICY_VERSION_UNKNOWN', '政策版本无效', 422, null, 'policy-422'),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="同意来源"]').setValue('signed_form')
    await wrapper.find('[aria-label="证据引用"]').setValue('form-2026-10')
    await wrapper.find('[aria-label="政策版本"]').setValue('policy-v9')
    bodyButton('登记同意事件')?.click()
    await flushPromises()

    expect(errorText(wrapper)).toBe('HTTP 422 · POLICY_VERSION_UNKNOWN · 政策版本无效 · trace_id=policy-422')
    expect((wrapper.find('[aria-label="同意来源"]').element as HTMLInputElement).value).toBe('signed_form')
    expect((wrapper.find('[aria-label="证据引用"]').element as HTMLInputElement).value).toBe('form-2026-10')
  })

  it('requires a channel and reason before opening the opt-out confirmation', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="退订渠道"]').setValue('')
    bodyButton('登记退订')?.click()
    await flushPromises()

    expect(errorText(wrapper)).toBe('请填写退订渠道和原因')
    expect(ElMessageBox.confirm).not.toHaveBeenCalled()
    expect(api.optOutContact).not.toHaveBeenCalled()
  })

  it('does not opt out when the confirmation is cancelled and keeps the reason', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel' as never)
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="退订原因"]').setValue('requested-by-customer')
    bodyButton('登记退订')?.click()
    await flushPromises()

    expect(api.optOutContact).not.toHaveBeenCalled()
    expect((wrapper.find('[aria-label="退订原因"]').element as HTMLInputElement).value).toBe('requested-by-customer')
  })

  it('reports a rejected opt-out without claiming success', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    vi.mocked(api.optOutContact).mockRejectedValueOnce(
      new ApiError('FORBIDDEN', '缺少同意写入权限', 403),
    )
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="退订原因"]').setValue('requested')
    bodyButton('登记退订')?.click()
    await flushPromises()

    expect(errorText(wrapper)).toBe('HTTP 403 · FORBIDDEN · 缺少同意写入权限')
    // 成功提示是 ElMessage toast：只看 toast 自身文本，不扫整份 body
    expect(Array.from(document.body.querySelectorAll('.el-message')).map(node => node.textContent ?? '').join('')).not.toContain('退订已登记')
  })
})

describe('字段兜底渲染', () => {
  it('renders fallbacks for unnamed contacts, missing numbers, empty tags and grant events', async () => {
    const bare = {
      ...contact,
      display_name: '',
      phone: null,
      phone_masked: null,
      tags: [],
      suppressed: false,
    }
    vi.mocked(api.getContact).mockResolvedValueOnce({ data: bare, trace_id: 'bare' } as never)
    vi.mocked(api.listConsents).mockResolvedValueOnce({
      data: [{ ...consent, action: 'grant' }], page: { limit: 100, next_cursor: null }, trace_id: 'grant',
    } as never)
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('.contact-summary').text()).toContain('未命名联系人')
    expect(wrapper.find('.contact-summary').text()).toContain('未保存')
    expect(wrapper.find('.contact-summary').text()).toContain('—')
    expect(wrapper.find('.contact-summary').text()).toContain('未屏蔽')
    expect(wrapper.find('.el-table').text()).toContain('同意')
    expect(wrapper.find('.el-table').text()).not.toContain('撤回')
  })
  it('renders dropdown options from display name and phone with dirty-data fallbacks', async () => {
    const unnamed = {
      ...contact,
      id: '44444444-4444-4444-8444-444444444444',
      display_name: '',
      phone: null,
      phone_masked: '+86****9000',
    }
    const numberless = {
      ...contact,
      id: '55555555-5555-4555-8555-555555555555',
      display_name: '客户 C',
      phone: null,
      phone_masked: null,
    }
    vi.mocked(api.listContacts).mockResolvedValue({
      data: [contact, unnamed, numberless],
      page: { limit: 100, next_cursor: null },
      trace_id: 'dirty-list',
    })
    const wrapper = render()
    await flushPromises()

    const trigger = wrapper.find('.el-select__wrapper')
    expect(trigger.exists()).toBe(true)
    trigger.element.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    trigger.element.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await flushPromises()

    const labels = Array.from(
      document.body.querySelectorAll('.el-select-dropdown__item'),
    ).map(item => item.textContent?.trim() ?? '')
    expect(labels).toContain('客户 A · +86****8000')
    expect(labels).toContain('未命名 · +86****9000')
    expect(labels).toContain('客户 C · 无号码')
  })
})
