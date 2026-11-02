import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox, ElSelect } from 'element-plus'
import {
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

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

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
    expect(wrapper.text()).not.toContain('营销发送')
    expect(wrapper.text()).not.toContain('公开订阅确认')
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
