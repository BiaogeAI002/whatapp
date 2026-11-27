import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import ProductsView from '../src/features/workspace/views/ProductsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ProductsView, { global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions: ['tenant.read'] } })
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ProductsView', () => {
  it('renders the server catalog with unverified badges and no activation actions', async () => {
    vi.spyOn(api, 'listProducts').mockResolvedValue({
      data: [
        {
          code: 'whatsapp_business_messaging',
          name: 'WhatsApp 企业消息',
          availability: 'unverified',
          reason_code: 'CAPABILITY_UNVERIFIED',
        },
      ],
      trace_id: 'trace-products',
    })
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('API04 已接入')
    expect(wrapper.text()).toContain('WhatsApp 企业消息')
    expect(wrapper.text()).toContain('未验证')
    // DEC12/AC04.02：unverified 卡片不得渲染启用/激活类操作
    expect(wrapper.findAll('button').some(button => /启用|激活/.test(button.text()))).toBe(false)
  })

  it('surfaces permission errors without falling back to demo rows', async () => {
    vi.spyOn(api, 'listProducts').mockRejectedValue(new ApiError('FORBIDDEN', '权限不足', 403, null, 'trace-403'))
    const wrapper = render()
    await flushPromises()
    expect(wrapper.text()).toContain('HTTP 403')
    expect(wrapper.text()).toContain('权限不足')
    expect(wrapper.text()).toContain('trace-403')
    expect(wrapper.text()).not.toContain('本地示例')
  })

  it('does not request the catalog when the session is not authenticated', async () => {
    vi.mocked(authStore.initialize).mockImplementation(async () => {
      Object.assign(authStore, { status: 'unauthenticated', session: undefined })
    })
    const list = vi.spyOn(api, 'listProducts')
    const wrapper = render()
    await flushPromises()

    expect(list).not.toHaveBeenCalled()
    expect(wrapper.find('.el-alert--error').exists()).toBe(false)
    expect(wrapper.text()).toContain('功能目录')
  })
})
