import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import MessageAttachmentView from
  '../src/features/workspace/components/MessageAttachmentView.vue'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('MessageAttachmentView', () => {
  it('loads a ready image through a private ticket and revokes its object URL', async () => {
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue({
      data: {
        ticket_url: '/api/v1/file-downloads/ticket',
        expires_at: '2026-11-20T10:01:00Z',
      },
      trace_id: 'ticket',
    })
    vi.spyOn(api, 'downloadPrivateBlob').mockResolvedValue(
      new Blob(['image'], { type: 'image/png' }),
    )
    const createObjectUrl = vi.fn().mockReturnValue('blob:message-image')
    const revoke = vi.fn()
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: createObjectUrl,
    })
    Object.defineProperty(URL, 'revokeObjectURL', {
      configurable: true,
      value: revoke,
    })

    const wrapper = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-1',
        attachment: {
          status: 'ready',
          media_type: 'image',
          filename: 'photo.png',
          mime: 'image/png',
          size_bytes: 5,
          downloadable: true,
          error_code: null,
        },
      },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(wrapper.find('img').attributes('src')).toBe('blob:message-image')
    expect(api.createMessageAttachmentTicket).toHaveBeenCalledWith('message-1')

    wrapper.unmount()
    expect(revoke).toHaveBeenCalledWith('blob:message-image')
  })

  it('shows scanning and rejection states without download controls', () => {
    const scanning = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-2',
        attachment: {
          status: 'scanning',
          media_type: 'document',
          filename: null,
          mime: null,
          size_bytes: null,
          downloadable: false,
          error_code: null,
        },
      },
      global: { plugins: [ElementPlus] },
    })
    expect(scanning.text()).toContain('安全扫描中')
    expect(scanning.find('button').exists()).toBe(false)

    const rejected = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-3',
        attachment: {
          status: 'rejected',
          media_type: 'document',
          filename: 'contract.pdf',
          mime: 'application/pdf',
          size_bytes: 10,
          downloadable: false,
          error_code: 'FILE_INFECTED',
        },
      },
      global: { plugins: [ElementPlus] },
    })
    expect(rejected.text()).toContain('安全扫描未通过')
    expect(rejected.find('button').exists()).toBe(false)
  })
})
