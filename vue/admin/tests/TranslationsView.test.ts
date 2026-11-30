import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type TranslationView } from '@wa/api-client'
import type { TranslationsAdapter } from '@wa/api-client'
import TranslationsView from '../src/features/workspace/views/TranslationsView.vue'

const MESSAGE_ID = '11111111-1111-4111-8111-111111111111'
const OTHER_ID = '22222222-2222-4222-8222-222222222222'

function view(overrides: Partial<TranslationView> = {}): TranslationView {
  return {
    job_id: 'job-1',
    message_id: MESSAGE_ID,
    source_channel: 'whatsapp',
    target_locale: 'en',
    translated_text: null,
    provider: 'mock',
    status: 'pending',
    error_code: null,
    confirmed_at: null,
    created_at: '2026-11-30T06:00:00Z',
    version: 1,
    ...overrides,
  }
}

function fakeAdapter(overrides: Partial<TranslationsAdapter> = {}) {
  const calls = {
    create: [] as Array<{ messageId: string; body: unknown }>,
    confirm: [] as string[],
  }
  const adapter: TranslationsAdapter = {
    async create(messageId, body) {
      calls.create.push({ messageId, body })
      return view()
    },
    async get() {
      return view()
    },
    async confirm(jobId) {
      calls.confirm.push(jobId)
      return view({
        status: 'succeeded',
        translated_text: 'Hello, your order has shipped',
        confirmed_at: '2026-11-30T06:05:00Z',
      })
    },
    async poll() {
      return view({ status: 'succeeded', translated_text: 'Hello, your order has shipped' })
    },
    ...overrides,
  }
  return { adapter, calls }
}

const wrappers: ReturnType<typeof mount>[] = []
function render(adapter: TranslationsAdapter) {
  const wrapper = mount(TranslationsView, {
    props: { adapter },
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}

function button(label: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === label,
  ) as HTMLButtonElement | undefined
}

async function fill(wrapper: ReturnType<typeof mount>, id = MESSAGE_ID) {
  await wrapper.find('[aria-label="消息 ID"]').setValue(id)
  button('翻译')?.click()
  await flushPromises()
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(api, 'getMessage').mockResolvedValue({
    data: {
      id: MESSAGE_ID,
      conversation_id: 'conversation-1',
      connection_id: 'connection-1',
      direction: 'inbound',
      kind: 'text',
      body: '您好，订单已发货',
      caption: null,
      file_id: null,
      external_message_id: 'wamid.1',
      occurred_at: '2026-11-30T05:59:00Z',
      status: null,
      reconciliation_required: false,
      version: 1,
    },
    trace_id: 'message-read',
  } as never)
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message, .el-message-box').forEach(node => node.remove())
  vi.restoreAllMocks()
})

describe('翻译页：发起与对照', () => {
  it('translates the selected message, shows both texts and offers confirm only', async () => {
    const { adapter, calls } = fakeAdapter()
    const wrapper = render(adapter)
    await fill(wrapper)

    expect(calls.create).toEqual([{ messageId: MESSAGE_ID, body: { source_channel: 'whatsapp', target_locale: 'en' } }])
    expect(wrapper.find('.translation-source').text()).toContain('您好，订单已发货')
    expect(wrapper.find('.translation-target').text()).toContain('Hello, your order has shipped')
    expect(button('确认译文可用')).toBeTruthy()
    // 确认只标记可用：页面不含任何发送按钮。
    expect(button('发送')).toBeUndefined()
  })

  it('confirms by job_id, marks confirmed_at and never sends', async () => {
    const { adapter, calls } = fakeAdapter()
    const wrapper = render(adapter)
    await fill(wrapper)

    button('确认译文可用')?.click()
    await flushPromises()

    expect(calls.confirm).toEqual(['job-1'])
    expect(wrapper.find('.translation-confirmed').text()).toContain('确认可用')
    expect(wrapper.find('.translation-status').text()).toContain('已确认')
    expect(button('确认译文可用')).toBeUndefined()
  })

  it('keeps the source readable and shows error_code when translation fails', async () => {
    const { adapter } = fakeAdapter({
      async poll() {
        return view({ status: 'failed', error_code: 'TRANSLATION_PROVIDER_ERROR' })
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    expect(wrapper.find('.translation-failed').text()).toContain('TRANSLATION_PROVIDER_ERROR')
    expect(wrapper.find('.translation-source').text()).toContain('您好，订单已发货')
    expect(button('确认译文可用')).toBeUndefined()
  })

  it('explains the missing provider on 409 TRANSLATION_PROVIDER_UNAVAILABLE', async () => {
    const { adapter, calls } = fakeAdapter({
      async create() {
        throw new ApiError('TRANSLATION_PROVIDER_UNAVAILABLE', '未配置供应商', 409)
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    expect(wrapper.find('.translation-error').text()).toContain('当前未配置翻译供应商')
    expect(wrapper.find('.translation-error').text()).toContain('原文仍可读')
  })

  it('rejects a non-UUID message id before any API call', async () => {
    const { adapter, calls } = fakeAdapter()
    const wrapper = render(adapter)
    await fill(wrapper, 'not-a-uuid')

    expect(wrapper.find('.translation-error').text()).toContain('36 位 UUID')
    expect(api.getMessage).not.toHaveBeenCalled()
    expect(calls.create).toHaveLength(0)
  })
})

describe('翻译页：陈旧响应与幂等', () => {
  it('drops a translation that resolves after the operator switched message', async () => {
    let release!: (value: TranslationView) => void
    const { adapter } = fakeAdapter({
      async poll() {
        return new Promise<TranslationView>(resolve => { release = resolve })
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    // 轮询未回时切到另一条消息：旧响应不能写进界面。
    await wrapper.find('[aria-label="消息 ID"]').setValue(OTHER_ID)
    release(view({ status: 'succeeded', translated_text: 'stale translation' }))
    await flushPromises()

    expect(wrapper.text()).not.toContain('stale translation')
  })

  it('never renders translated_text for a failed record even if the response carries it', async () => {
    const { adapter } = fakeAdapter({
      async poll() {
        return {
          ...view({ status: 'failed', error_code: 'TRANSLATION_PROVIDER_ERROR' }),
          translated_text: 'leaked text',
        }
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    expect(wrapper.find('.translation-failed').text()).toContain('TRANSLATION_PROVIDER_ERROR')
    expect(wrapper.find('.translation-target').text()).toBe('暂无译文')
    expect(wrapper.text()).not.toContain('leaked text')
  })

  it('re-enables the translate button when the message id changes during polling', async () => {
    let release!: (value: TranslationView) => void
    const { adapter } = fakeAdapter({
      async poll() {
        return new Promise<TranslationView>(resolve => { release = resolve })
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    const translateButton = button('翻译')!
    expect(translateButton.disabled).toBe(true)

    // 轮询中操作员改了消息 ID：结果作废，按钮必须恢复可用。
    await wrapper.find('[aria-label="消息 ID"]').setValue(OTHER_ID)
    await flushPromises()
    expect(button('翻译')!.disabled).toBe(false)

    release(view({ status: 'succeeded', translated_text: 'stale translation' }))
    await flushPromises()
    expect(wrapper.text()).not.toContain('stale translation')
    expect(button('翻译')!.disabled).toBe(false)
  })

  it('shows the raw error_code for a 409 that is not the provider-unavailable code', async () => {
    const { adapter } = fakeAdapter({
      async create() {
        throw new ApiError('TRANSLATION_CONFLICT', '译文状态冲突', 409)
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    const text = wrapper.find('.translation-error').text()
    expect(text).toContain('HTTP 409 · TRANSLATION_CONFLICT')
    expect(text).not.toContain('未配置翻译供应商')
  })

  it('shows an already-confirmed record as confirmed without a confirm button', async () => {
    const { adapter } = fakeAdapter({
      async poll() {
        return view({
          status: 'succeeded',
          translated_text: 'Hello',
          confirmed_at: '2026-11-30T06:05:00Z',
        })
      },
    })
    const wrapper = render(adapter)
    await fill(wrapper)

    expect(wrapper.find('.translation-status').text()).toContain('已确认')
    expect(button('确认译文可用')).toBeUndefined()
  })
})
