import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import LoginView from '../src/features/auth/views/LoginView.vue'
import { api } from '@wa/api-client'
import { createMemoryHistory, createRouter } from 'vue-router'

const router = () => createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }, { path: '/register', component: { template: '<div />' } }, { path: '/forgot-password', component: { template: '<div />' } }] })

describe('LoginView shell', () => {
  it('renders an accessible tenant login form', () => {
    const wrapper = mount(LoginView, { global: { plugins: [router()] } })
    expect(wrapper.find('form').exists()).toBe(true)
    expect(wrapper.find('#tenant-code').attributes('autocomplete')).toBe('organization')
    expect(wrapper.find('#username').attributes('autocomplete')).toBe('username')
    expect(wrapper.find('#current-password').attributes('autocomplete')).toBe('current-password')
    expect(wrapper.find('button[type="submit"]').exists()).toBe(true)
  })

  it('submits tenant credentials and shows MFA challenge state', async () => {
    vi.spyOn(api, 'loginTenant').mockResolvedValue({
      data: { challenge_kind: 'mfa', challenge_id: 'challenge-1', enrollment_challenge_id: null, expires_at: 'later' },
      trace_id: 'trace-1',
    })
    const wrapper = mount(LoginView, { global: { plugins: [router()] } })
    await wrapper.find('#tenant-code').setValue('acme')
    await wrapper.find('#username').setValue('owner@example.com')
    await wrapper.find('#current-password').setValue('secret')
    await wrapper.find('form').trigger('submit')

    expect(api.loginTenant).toHaveBeenCalledWith({
      tenant_code: 'acme',
      username: 'owner@example.com',
      password: 'secret',
      remember: false,
    })
    expect(wrapper.text()).toContain('需要 MFA 验证')
  })
})
