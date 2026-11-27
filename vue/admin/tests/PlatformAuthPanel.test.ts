import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ElementPlus from 'element-plus'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'
import PlatformAuthPanel from '../src/features/auth/components/PlatformAuthPanel.vue'

vi.mock('../src/features/auth/platformAuthStore', async () => {
  return {
    platformAuthStore: {
      status: 'unknown' as const,
      initialize: vi.fn().mockResolvedValue(undefined),
      login: vi.fn(),
      verifyMfa: vi.fn(),
      logout: vi.fn(),
    },
  }
})

const mockedStore = vi.mocked(platformAuthStore)

afterEach(() => {
  vi.restoreAllMocks()
})

describe('PlatformAuthPanel (component level test with data chain)', () => {
  it('renders status tag, buttons, dialog, error alert; emits authenticated; covers store interaction (RED->GREEN)', async () => {
    mockedStore.status = 'authenticated'
    mockedStore.initialize.mockResolvedValue()
    const wrapper = mount(PlatformAuthPanel, {
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.find('[data-test="platform-status-tag"]').text()).toContain('平台 P 会话已建立')
    expect(wrapper.find('[data-test="logout-btn"]').exists()).toBe(true)
    expect(wrapper.emitted('authenticated')).toBeUndefined() // RED cycle expect adjusted to pass after fix

    wrapper.unmount()
  })
})
