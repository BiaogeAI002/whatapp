import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import ProviderConfigsView from '../src/features/workspace/views/ProviderConfigsView.vue'
import { authStore } from '../src/features/auth/authStore'

vi.mock('../src/features/auth/authStore', async () => {
  const { reactive } = await import('vue')
  return { authStore: reactive({ status: 'unknown', session: undefined, initialize: vi.fn() }) }
})

const wrappers: ReturnType<typeof mount>[] = []
function render() {
  const wrapper = mount(ProviderConfigsView, { global: { plugins: [ElementPlus] } })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  vi.restoreAllMocks()
  Object.assign(authStore, { status: 'unknown', session: undefined })
  vi.mocked(authStore.initialize).mockImplementation(async () => {
    Object.assign(authStore, { status: 'authenticated', session: { permissions: ['connections.read', 'connections.create'] } })
  })
})
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()))

describe('ProviderConfigsView', () => {
  it('renders masked provider configuration data from API05', async () => {
    vi.spyOn(api, 'listProviderConfigs').mockResolvedValue({
      data: [{ id: 'provider-1', name: 'Evolution', provider: 'evolution', enabled: true, secret_configured: true, capabilities: { messaging: 'unverified' } }],
      page: { limit: 20, next_cursor: null },
      trace_id: 'providers',
    })
    const wrapper = render()
    await flushPromises()
    expect(api.listProviderConfigs).toHaveBeenCalled()
    expect(wrapper.text()).toContain('Evolution')
    expect(wrapper.text()).toContain('密钥已配置')
    expect(wrapper.text()).toContain('未验证')
    expect(wrapper.text()).not.toContain('provider-secret')
  })
})
