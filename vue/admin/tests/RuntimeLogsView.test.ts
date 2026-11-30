import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api, type RuntimeLogView } from '@wa/api-client'
import RuntimeLogsView from '../src/features/workspace/views/RuntimeLogsView.vue'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  const { reactive } = await import('vue')
  return {
    platformAuthStore: reactive({
      status: 'unknown',
      session: undefined,
      initialize: vi.fn(),
    }),
  }
})

const log: RuntimeLogView = {
  occurred_at: '2026-11-03T05:00:01+0000',
  level: 'warning',
  event: 'business_error',
  component: 'app.core.errors',
  request_id: 'req-runtime-1',
  summary: 'Business request rejected',
  metadata: { status: 409, code: 'STATE_CONFLICT' },
  instance_id: '22222222-2222-4222-8222-222222222222',
  stream: 'app',
}

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(RuntimeLogsView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: {
        PlatformAuthPanel: {
          template: '<button data-test="platform-login">平台登录</button>',
        },
      },
    },
  })
  wrappers.push(wrapper)
  return wrapper
}

function authenticate(permissions = ['platform.runtime_logs.read']) {
  Object.assign(platformAuthStore, {
    status: 'authenticated',
    session: {
      platform_member_id: '50000000-0000-4000-8000-000000000001',
      display_name: '运行运维',
      permissions,
      authz_version: 1,
      expires_at: '2026-10-30T10:00:00Z',
    },
  })
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(platformAuthStore, { status: 'authenticated', session: undefined })
  authenticate()
  vi.spyOn(api, 'listPlatformRuntimeLogs').mockResolvedValue({
    data: [log],
    trace_id: 'runtime-list',
  })
})

afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('RuntimeLogsView', () => {
  it('renders safe log summary without demo fallback', async () => {
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).toHaveBeenCalledWith({ limit: 50 })
    expect(wrapper.text()).toContain('F21.01-E · connected')
    expect(wrapper.text()).toContain('business_error')
    expect(wrapper.text()).toContain('Business request rejected')
    expect(wrapper.text()).not.toContain('本地演示')
  })

  it('requires a platform session', async () => {
    Object.assign(platformAuthStore, { status: 'unauthenticated', session: undefined })
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请先建立平台 P 会话')
    expect(wrapper.text()).not.toContain('business_error')
  })

  it('keeps the page empty without the runtime log permission', async () => {
    authenticate([])
    const wrapper = render()
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('缺少 platform.runtime_logs.read 权限')
    expect(wrapper.text()).not.toContain('business_error')
  })

  it('shows a loading skeleton while the request is in flight', async () => {
    let resolve: (value: Awaited<ReturnType<typeof api.listPlatformRuntimeLogs>>) => void
    vi.spyOn(api, 'listPlatformRuntimeLogs').mockReturnValue(
      new Promise(r => {
        resolve = r
      }),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.find('.el-skeleton').exists()).toBe(true)

    resolve!({ data: [log], trace_id: 'runtime-list' })
    await flushPromises()
    expect(wrapper.find('.el-skeleton').exists()).toBe(false)
    expect(wrapper.text()).toContain('business_error')
  })

  it('shows an empty state for an empty result without demo fallback', async () => {
    vi.spyOn(api, 'listPlatformRuntimeLogs').mockResolvedValue({
      data: [],
      trace_id: 'runtime-empty',
    })
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('当前筛选范围没有运行日志')
    expect(wrapper.text()).not.toContain('本地演示')
  })

  it('shows a backend error without demo fallback', async () => {
    vi.spyOn(api, 'listPlatformRuntimeLogs').mockRejectedValue(
      new ApiError(
        'INTERNAL',
        '运行日志读取失败',
        500,
        undefined,
        'trace-runtime-err',
      ),
    )
    const wrapper = render()
    await flushPromises()

    expect(wrapper.text()).toContain('INTERNAL')
    expect(wrapper.text()).toContain('trace-runtime-err')
    expect(wrapper.text()).not.toContain('本地演示')
    expect(wrapper.text()).not.toContain('business_error')
  })

  it('sends the exact trimmed filters and resets them to the default query', async () => {
    const wrapper = render()
    await flushPromises()
    vi.mocked(api.listPlatformRuntimeLogs).mockClear()

    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'error')
    await wrapper.find('input[aria-label="运行组件筛选"]').setValue('  app.core.errors  ')
    await wrapper.find('input[aria-label="运行事件筛选"]').setValue(' business_error ')
    await wrapper.find('input[aria-label="请求 ID 筛选"]').setValue(' req-runtime-1 ')
    await wrapper.findAll('button').find(button => button.text() === '查询')!.trigger('click')
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).toHaveBeenLastCalledWith({
      level: 'error',
      component: 'app.core.errors',
      event: 'business_error',
      request_id: 'req-runtime-1',
      limit: 50,
    })

    await wrapper.findAll('button').find(button => button.text() === '重置')!.trigger('click')
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).toHaveBeenLastCalledWith({ limit: 50 })
    expect((wrapper.find('input[aria-label="运行组件筛选"]').element as HTMLInputElement).value).toBe('')
    expect((wrapper.find('input[aria-label="请求 ID 筛选"]').element as HTMLInputElement).value).toBe('')
  })

  it('opens the detail drawer with structured metadata and explicit fallbacks', async () => {
    const errorLog: RuntimeLogView = {
      occurred_at: '2026-11-03T05:00:02+0000',
      level: 'error',
      event: '',
      component: 'app.runtime',
      request_id: null,
      summary: 'Runtime failure',
      metadata: { reason: 'timeout' },
      instance_id: '33333333-3333-4333-8333-333333333333',
      stream: 'error',
    }
    vi.mocked(api.listPlatformRuntimeLogs).mockResolvedValue({
      data: [log, errorLog],
      trace_id: 'runtime-detail',
    })
    const wrapper = render()
    await flushPromises()

    const detailButtons = wrapper.findAll('button').filter(button => button.text() === '详情')
    expect(detailButtons).toHaveLength(2)
    await detailButtons[1].trigger('click')
    await flushPromises()

    const drawer = document.body.querySelector('.el-drawer')
    expect(drawer, 'detail drawer must be rendered').toBeTruthy()
    expect(drawer!.textContent).toContain('运行日志详情')
    expect(drawer!.textContent).toContain('app.runtime')
    expect(drawer!.textContent).toContain('错误')
    expect(drawer!.textContent).toContain('未提供')
    expect(drawer!.textContent).toContain('reason')
    expect(drawer!.textContent).toContain('timeout')
  })

  it('reloads the log list after the platform login panel authenticates', async () => {
    Object.assign(platformAuthStore, { status: 'unauthenticated', session: undefined })
    const wrapper = mount(RuntimeLogsView, {
      attachTo: document.body,
      global: {
        plugins: [ElementPlus],
        stubs: {
          PlatformAuthPanel: {
            emits: ['authenticated'],
            template:
              '<button data-test="platform-login" @click="$emit(\'authenticated\')">平台登录</button>',
          },
        },
      },
    })
    wrappers.push(wrapper)
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).not.toHaveBeenCalled()

    authenticate()
    await wrapper.find('[data-test="platform-login"]').trigger('click')
    await flushPromises()

    expect(api.listPlatformRuntimeLogs).toHaveBeenCalledWith({ limit: 50 })
    expect(wrapper.text()).toContain('business_error')
  })

  it('leaves the page empty when the session check finishes unauthenticated', async () => {
    Object.assign(platformAuthStore, { status: 'unknown', session: undefined })
    vi.mocked(platformAuthStore.initialize).mockImplementation(async () => {
      Object.assign(platformAuthStore, { status: 'unauthenticated', session: undefined })
    })
    const wrapper = render()
    await flushPromises()

    expect(platformAuthStore.initialize).toHaveBeenCalledTimes(1)
    expect(api.listPlatformRuntimeLogs).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请先建立平台 P 会话')
  })
})
