import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type KeywordHitView, type KeywordMonitorSummary, type KeywordScanView } from '@wa/api-client'
import KeywordHitsView from '../src/features/workspace/views/KeywordHitsView.vue'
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

const summary: KeywordMonitorSummary = {
  rule_count: 2,
  enabled_count: 1,
  hit_count: 3,
  new_count: 2,
  baseline_seq: 1,
  latest_hit_seq: 3,
  last_scan: null,
}
const hit: KeywordHitView = {
  id: 'keyword-hit-1',
  rule_id: 'keyword-rule-1',
  rule_version: 2,
  message_id: 'message-1',
  conversation_id: 'conversation-1',
  hit_seq: 3,
  matched_at: '2026-10-23T12:00:00Z',
  body_preview: '请报价',
}
const scan: KeywordScanView = {
  id: 'keyword-scan-1',
  job_id: 'keyword-job-1',
  mode: 'range',
  status: 'pending',
  from_at: '2026-10-23T11:00:00Z',
  to_at: '2026-10-23T12:00:00Z',
  processed: 0,
  succeeded: 0,
  failed: 0,
  error_code: null,
  last_success_watermark: null,
  created_at: '2026-10-23T12:00:01Z',
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(KeywordHitsView, {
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
          'keyword_hits.read',
          'messages.read',
          'keyword_scan.run',
        ],
        member: { id: 'member-1' },
      },
    })
  })
  vi.spyOn(api, 'getKeywordMonitorSummary').mockResolvedValue({
    data: summary,
    trace_id: 'keyword-summary',
  })
  vi.spyOn(api, 'listKeywordHits').mockResolvedValue({
    data: [hit],
    page: { limit: 100, next_cursor: null },
    trace_id: 'keyword-hits',
  })
  vi.spyOn(api, 'captureKeywordBaseline').mockResolvedValue({
    data: { baseline_seq: 3, version: 1 },
    trace_id: 'keyword-baseline',
  })
  vi.spyOn(api, 'createKeywordScan').mockResolvedValue({
    data: scan,
    trace_id: 'keyword-scan-create',
  })
  vi.spyOn(api, 'getKeywordScan').mockResolvedValue({
    data: { ...scan, status: 'succeeded', processed: 2, succeeded: 2 },
    trace_id: 'keyword-scan-read',
  })
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'visible',
  })
  vi.useRealTimers()
})

describe('KeywordHitsView', () => {
  it('loads real summary and hit rows without advancing the baseline', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.getKeywordMonitorSummary).toHaveBeenCalled()
    expect(api.listKeywordHits).toHaveBeenCalledWith({
      rule_id: undefined,
      conversation_id: undefined,
      only_new: false,
      chat_id_query: undefined,
      content_query: undefined,
      from_at: undefined,
      to_at: undefined,
      limit: 100,
    })
    expect(api.captureKeywordBaseline).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('总命中3')
    expect(wrapper.text()).toContain('新增2')
    expect(wrapper.text()).toContain('请报价')
  })

  it('captures the new-hit baseline only through the explicit action', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '从现在起看新增')!.trigger('click')
    await flushPromises()

    expect(api.captureKeywordBaseline).toHaveBeenCalledTimes(1)
    expect(api.getKeywordMonitorSummary).toHaveBeenCalledTimes(2)
  })

  it('creates a bounded scan Job and displays its actual status', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.findAll('button').find(button => button.text() === '立即扫描')!.trigger('click')
    const endInput = document.body.querySelector(
      '[aria-label="扫描结束时间"]',
    ) as HTMLInputElement | null
    // HTML datetime-local omits :00 seconds at exact minute boundaries; either canonical
    // form still preserves the minute-level window the user selected.
    expect(endInput?.value).toMatch(/T\d{2}:\d{2}(?::\d{2}(?:\.\d{3})?)?$/)
    const submit = Array.from(document.body.querySelectorAll('button')).find(
      button => button.textContent?.trim() === '提交扫描',
    ) as HTMLButtonElement | undefined
    submit?.click()
    await flushPromises()

    expect(api.createKeywordScan).toHaveBeenCalledWith(
      expect.objectContaining({
        mode: 'range',
        from_at: expect.any(String),
        to_at: expect.any(String),
      }),
    )
    expect(wrapper.text()).toContain('pending')
  })

  it('keeps list filters literal and separate', async () => {
    const wrapper = render()
    await flushPromises()
    await wrapper.find('[aria-label="会话 ID 查询"]').setValue('chat_%_id')
    await wrapper.find('[aria-label="正文查询"]').setValue('100%')
    await wrapper.findAll('button').find(button => button.text() === '查询命中')!.trigger('click')
    await flushPromises()

    expect(api.listKeywordHits).toHaveBeenLastCalledWith(
      expect.objectContaining({
        chat_id_query: 'chat_%_id',
        content_query: '100%',
        only_new: false,
      }),
    )
  })

  it('pauses automatic GET refresh while the page is hidden', async () => {
    vi.useFakeTimers()
    let visibility: DocumentVisibilityState = 'hidden'
    Object.defineProperty(document, 'visibilityState', {
      configurable: true,
      get: () => visibility,
    })
    render()
    await flushPromises()
    expect(api.getKeywordMonitorSummary).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(31_000)
    expect(api.getKeywordMonitorSummary).toHaveBeenCalledTimes(1)

    visibility = 'visible'
    document.dispatchEvent(new Event('visibilitychange'))
    await vi.advanceTimersByTimeAsync(30_000)
    expect(api.getKeywordMonitorSummary).toHaveBeenCalledTimes(2)
  })
})

describe('KeywordHitsView error shapes, filters and dialog closing', () => {
  it('describes API errors with code and trace id, plain errors, and unknown failures differently', async () => {
    const wrapper = render()
    await flushPromises()

    vi.mocked(api.listKeywordHits).mockRejectedValueOnce(
      new ApiError('INTERNAL', '读取失败', 500, null, 'trace-9'),
    )
    await wrapper.findAll('button').find(button => button.text() === '查询命中')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('HTTP 500 · INTERNAL · 读取失败 · trace_id=trace-9')

    vi.mocked(api.listKeywordHits).mockRejectedValueOnce(new Error('网络中断'))
    await wrapper.findAll('button').find(button => button.text() === '查询命中')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('网络中断')

    vi.mocked(api.listKeywordHits).mockRejectedValueOnce('boom')
    await wrapper.findAll('button').find(button => button.text() === '查询命中')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('关键词命中操作失败')
  })

  it('keeps the rule, conversation and only-new filters in the next query', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.find('[aria-label="规则 ID"]').setValue('keyword-rule-1')
    await wrapper.find('[aria-label="会话 ID"]').setValue('conversation-1')
    const onlyNew = Array.from(document.body.querySelectorAll('.el-checkbox')).find(item =>
      item.textContent?.includes('只看新增'),
    ) as HTMLElement
    ;(onlyNew.querySelector('input') as HTMLInputElement).click()
    await flushPromises()

    // 自动刷新间隔改成「关闭」：选值更新 + change 事件都要落到本地状态
    const refresh = wrapper.findAllComponents({ name: 'ElSelect' })[0]!
    refresh.vm.$emit('update:modelValue', 0)
    refresh.vm.$emit('change', 0)
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '查询命中')!.trigger('click')
    await flushPromises()

    expect(api.listKeywordHits).toHaveBeenLastCalledWith(
      expect.objectContaining({
        rule_id: 'keyword-rule-1',
        conversation_id: 'conversation-1',
        only_new: true,
      }),
    )
  })

  it('appends older hits when the next cursor is present', async () => {
    vi.mocked(api.listKeywordHits)
      .mockResolvedValueOnce({
        data: [hit],
        page: { limit: 100, next_cursor: 'cursor-1' },
        trace_id: 'keyword-hits-first',
      })
      .mockResolvedValueOnce({
        data: [{ ...hit, id: 'keyword-hit-2', hit_seq: 2, body_preview: '第二页命中' }],
        page: { limit: 100, next_cursor: null },
        trace_id: 'keyword-hits-next',
      })

    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('请报价')

    await wrapper.findAll('button').find(button => button.text() === '加载更多命中')!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('第二页命中')
    // 第二页查询要带上游标；加载完 cursor 为空，按钮消失
    expect(api.listKeywordHits).toHaveBeenLastCalledWith(
      expect.objectContaining({ cursor: 'cursor-1' }),
    )
    expect(wrapper.findAll('button').some(button => button.text() === '加载更多命中')).toBe(false)
  })

  it('closes the scan dialog from cancel without creating a scan', async () => {
    const wrapper = render()
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '立即扫描')!.trigger('click')
    await flushPromises()
    const dialog = wrapper.findComponent({ name: 'ElDialog' })
    expect(dialog.props('modelValue')).toBe(true)

    dialog.findAllComponents({ name: 'ElSelect' })[0]!.vm.$emit('update:modelValue', 'gap_fill')
    await wrapper.find('[aria-label="扫描开始时间"]').setValue('2026-10-20T10:00')
    await wrapper.find('[aria-label="扫描结束时间"]').setValue('2026-10-20T12:00')
    await flushPromises()

    await wrapper.findAll('button').find(button => button.text() === '取消')!.trigger('click')
    await flushPromises()

    expect(api.createKeywordScan).not.toHaveBeenCalled()
    expect(dialog.props('modelValue')).toBe(false)
    dialog.vm.$emit('update:modelValue', false)
    await flushPromises()
  })
})
