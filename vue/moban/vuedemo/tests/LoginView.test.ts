import { afterEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { api } from '@wa/api-client'
import { VersionBadge } from '@wa/ui'
import { NCard } from 'naive-ui'
import LoginView from '../src/features/auth/views/LoginView.vue'

enableAutoUnmount(afterEach)
afterEach(() => vi.restoreAllMocks())

describe('LoginView shell', () => {
  it('renders placeholder login card', async () => {
    vi.spyOn(api, 'getVersion').mockResolvedValue({ service_version: '1.2.3', api_version: '1' })
    const card = mount(LoginView).getComponent(NCard)
    expect(card.text()).toContain('登录（骨架占位）')
    expect(card.get('button').text()).toBe('登录')
    await flushPromises()
  })

  it('shows the service version returned on mount in the badge', async () => {
    const getVersion = vi.spyOn(api, 'getVersion').mockResolvedValue({
      service_version: '7.4.2', api_version: '3.1',
    })
    const wrapper = mount(LoginView)
    await flushPromises()
    expect(getVersion).toHaveBeenCalledTimes(1)
    expect(wrapper.getComponent(VersionBadge).text()).toBe('v7.4.2')
    expect(wrapper.text()).not.toContain('后端未连接')
  })

  it('shows a disconnected message when the version request fails', async () => {
    const getVersion = vi.spyOn(api, 'getVersion').mockRejectedValue(new Error('offline'))
    const wrapper = mount(LoginView)
    await flushPromises()
    expect(getVersion).toHaveBeenCalledTimes(1)
    expect(wrapper.get('p').text()).toContain('后端未连接')
    expect(wrapper.getComponent(VersionBadge).text()).toBe('v…')
  })
})
