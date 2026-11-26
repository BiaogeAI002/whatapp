import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import MessageAttachmentView from
  '../src/features/workspace/components/MessageAttachmentView.vue'
import { resetMediaPreviewBudget } from
  '../src/features/workspace/mediaPreviewBudget'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  resetMediaPreviewBudget()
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

const pdfTicketEnvelope = {
  data: {
    ticket_url: '/api/v1/file-downloads/ticket',
    expires_at: '2026-11-20T10:01:00Z',
  },
  trace_id: 'ticket',
}

function stubObjectUrl(url: string) {
  const create = vi.fn().mockReturnValue(url)
  const revoke = vi.fn()
  Object.defineProperty(URL, 'createObjectURL', {
    configurable: true,
    value: create,
  })
  Object.defineProperty(URL, 'revokeObjectURL', {
    configurable: true,
    value: revoke,
  })
  return { create, revoke }
}

function pdfAttachment(
  overrides: Partial<{
    status: 'ready' | 'scanning' | 'rejected'
    downloadable: boolean
    mime: string
    filename: string
  }> = {},
) {
  return {
    status: 'ready' as const,
    media_type: 'document' as const,
    filename: 'contract.pdf',
    mime: 'application/pdf',
    size_bytes: 2048,
    downloadable: true,
    error_code: null,
    ...overrides,
  }
}


function imageAttachment() {
  return {
    status: 'ready' as const,
    media_type: 'image' as const,
    filename: 'photo.png',
    mime: 'image/png',
    size_bytes: 5,
    downloadable: true,
    error_code: null,
  }
}

function deferredBlob() {
  let resolve!: (blob: Blob) => void
  const promise = new Promise<Blob>(settle => {
    resolve = settle
  })
  return { promise, resolve }
}

describe('MessageAttachmentView PDF preview', () => {
  it('previews a ready PDF through a private ticket inside a sandboxed iframe', async () => {
    const ticket = vi
      .spyOn(api, 'createMessageAttachmentTicket')
      .mockResolvedValue(pdfTicketEnvelope)
    const blob = vi
      .spyOn(api, 'downloadPrivateBlob')
      .mockResolvedValue(new Blob(['pdf'], { type: 'application/pdf' }))
    const { revoke } = stubObjectUrl('blob:pdf-preview')
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {})

    const wrapper = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-1',
        attachment: pdfAttachment(),
      },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(anchorClick).not.toHaveBeenCalled()

    const preview = wrapper
      .findAll('button')
      .find(button => button.text() === '预览 PDF')
    expect(preview).toBeTruthy()
    await preview!.trigger('click')
    await flushPromises()

    expect(ticket).toHaveBeenCalledWith('message-1')
    expect(blob).toHaveBeenCalledWith('/api/v1/file-downloads/ticket')
    const iframe = wrapper.find('iframe')
    expect(iframe.exists()).toBe(true)
    expect(iframe.attributes('src')).toBe('blob:pdf-preview')
    expect(iframe.attributes('sandbox')).toBe('')
    expect(iframe.attributes('title')).toBe('PDF 预览')
    expect(anchorClick).not.toHaveBeenCalled()

    wrapper.unmount()
    expect(revoke).toHaveBeenCalledWith('blob:pdf-preview')
  })

  it('downloads a PDF only when the download action is used', async () => {
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue(
      pdfTicketEnvelope,
    )
    vi.spyOn(api, 'downloadPrivateBlob').mockResolvedValue(
      new Blob(['pdf'], { type: 'application/pdf' }),
    )
    stubObjectUrl('blob:pdf-download')
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {})

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: pdfAttachment() },
      global: { plugins: [ElementPlus] },
    })
    const download = wrapper
      .findAll('button')
      .find(button => button.text() === '下载 contract.pdf')
    expect(download).toBeTruthy()
    await download!.trigger('click')
    await flushPromises()

    expect(anchorClick).toHaveBeenCalledTimes(1)
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  it('reports a failed PDF preview without leaving an iframe behind', async () => {
    vi.spyOn(api, 'createMessageAttachmentTicket').mockRejectedValueOnce(
      new Error('ticket unavailable'),
    )
    stubObjectUrl('blob:never-used')

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: pdfAttachment() },
      global: { plugins: [ElementPlus] },
    })
    const preview = wrapper
      .findAll('button')
      .find(button => button.text() === '预览 PDF')
    await preview!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('附件读取失败')
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  it('keeps the plain download action for non-PDF documents', () => {
    const wrapper = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-1',
        attachment: pdfAttachment({
          filename: 'reports.docx',
          mime: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        }),
      },
      global: { plugins: [ElementPlus] },
    })
    expect(wrapper.text()).toContain('下载 reports.docx')
    expect(wrapper.text()).not.toContain('预览 PDF')
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  it('shows no preview or download controls for a PDF that is not downloadable', () => {
    const wrapper = mount(MessageAttachmentView, {
      props: {
        messageId: 'message-1',
        attachment: pdfAttachment({ downloadable: false }),
      },
      global: { plugins: [ElementPlus] },
    })
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.find('iframe').exists()).toBe(false)
  })
})

describe('MessageAttachmentView in-flight guard', () => {
  it('discards a Blob that arrives after the component is unmounted', async () => {
    const deferred = deferredBlob()
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue(
      pdfTicketEnvelope,
    )
    vi.spyOn(api, 'downloadPrivateBlob').mockReturnValue(deferred.promise)
    const { create } = stubObjectUrl('blob:late-image')

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: imageAttachment() },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(create).not.toHaveBeenCalled()

    wrapper.unmount()
    deferred.resolve(new Blob(['image'], { type: 'image/png' }))
    await flushPromises()

    expect(create).not.toHaveBeenCalled()
  })

  it('drops a pending PDF download when the attachment stops being downloadable', async () => {
    const deferred = deferredBlob()
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue(
      pdfTicketEnvelope,
    )
    vi.spyOn(api, 'downloadPrivateBlob').mockReturnValue(deferred.promise)
    const { create } = stubObjectUrl('blob:late-pdf')
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {})

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: pdfAttachment() },
      global: { plugins: [ElementPlus] },
    })
    const download = wrapper
      .findAll('button')
      .find(button => button.text() === '下载 contract.pdf')
    await download!.trigger('click')
    await flushPromises()

    await wrapper.setProps({
      attachment: pdfAttachment({ downloadable: false }),
    })
    deferred.resolve(new Blob(['pdf'], { type: 'application/pdf' }))
    await flushPromises()

    expect(create).not.toHaveBeenCalled()
    expect(anchorClick).not.toHaveBeenCalled()
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(wrapper.find('button').exists()).toBe(false)
  })

  it('does not click a download link when the component unmounts mid-flight', async () => {
    const deferred = deferredBlob()
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue(
      pdfTicketEnvelope,
    )
    vi.spyOn(api, 'downloadPrivateBlob').mockReturnValue(deferred.promise)
    const { create } = stubObjectUrl('blob:late-download')
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {})

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: pdfAttachment() },
      global: { plugins: [ElementPlus] },
    })
    const download = wrapper
      .findAll('button')
      .find(button => button.text() === '下载 contract.pdf')
    await download!.trigger('click')
    await flushPromises()

    wrapper.unmount()
    deferred.resolve(new Blob(['pdf'], { type: 'application/pdf' }))
    await flushPromises()

    expect(create).not.toHaveBeenCalled()
    expect(anchorClick).not.toHaveBeenCalled()
  })
})

class FakeIntersectionObserver {
  static instances: FakeIntersectionObserver[] = []
  elements = new Set<Element>()
  private callback: IntersectionObserverCallback

  constructor(callback: IntersectionObserverCallback) {
    this.callback = callback
    FakeIntersectionObserver.instances.push(this)
  }

  observe(element: Element) {
    this.elements.add(element)
  }

  unobserve(element: Element) {
    this.elements.delete(element)
  }

  disconnect() {
    this.elements.clear()
  }

  takeRecords() {
    return []
  }

  static intersectAll() {
    for (const observer of FakeIntersectionObserver.instances) {
      const entries = [...observer.elements].map(target => ({
        isIntersecting: true,
        target,
      })) as IntersectionObserverEntry[]
      observer.callback(entries, observer as unknown as IntersectionObserver)
    }
  }
}

describe('MessageAttachmentView image budget', () => {
  it('defers an image load until the attachment is near the viewport', async () => {
    vi.stubGlobal('IntersectionObserver', FakeIntersectionObserver)
    FakeIntersectionObserver.instances = []
    const ticket = vi
      .spyOn(api, 'createMessageAttachmentTicket')
      .mockResolvedValue(pdfTicketEnvelope)
    vi.spyOn(api, 'downloadPrivateBlob').mockResolvedValue(
      new Blob(['image'], { type: 'image/png' }),
    )
    stubObjectUrl('blob:lazy-image')

    const wrapper = mount(MessageAttachmentView, {
      props: { messageId: 'message-1', attachment: imageAttachment() },
      global: { plugins: [ElementPlus] },
    })
    await flushPromises()
    expect(ticket).not.toHaveBeenCalled()
    expect(wrapper.find('img').exists()).toBe(false)

    FakeIntersectionObserver.intersectAll()
    await flushPromises()
    expect(ticket).toHaveBeenCalledTimes(1)
    expect(wrapper.find('img').attributes('src')).toBe('blob:lazy-image')
  })

  it('revokes the oldest preview when more than eight are retained', async () => {
    const urls = Array.from({ length: 10 }, (_, index) => `blob:image-${index}`)
    let created = 0
    const { revoke } = stubObjectUrl('unused')
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn(() => urls[created++]),
    })
    vi.spyOn(api, 'createMessageAttachmentTicket').mockResolvedValue(
      pdfTicketEnvelope,
    )
    vi.spyOn(api, 'downloadPrivateBlob').mockResolvedValue(
      new Blob(['image'], { type: 'image/png' }),
    )

    const wrappers = Array.from({ length: 9 }, () =>
      mount(MessageAttachmentView, {
        props: { messageId: 'message-1', attachment: imageAttachment() },
        global: { plugins: [ElementPlus] },
      }),
    )
    await flushPromises()

    expect(revoke).toHaveBeenCalledWith('blob:image-0')
    const evicted = wrappers[0]
    expect(evicted.find('img').exists()).toBe(false)
    const reload = evicted
      .findAll('button')
      .find(button => button.text() === '加载图片')
    expect(reload).toBeTruthy()
    await reload!.trigger('click')
    await flushPromises()
    expect(evicted.find('img').attributes('src')).toBe('blob:image-9')
  })
})
