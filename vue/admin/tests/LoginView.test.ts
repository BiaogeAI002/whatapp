import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import LoginView from '../src/features/auth/views/LoginView.vue'
import { ApiError, api, type ChallengeView, type SessionView } from '@wa/api-client'
import { createMemoryHistory, createRouter } from 'vue-router'

const session: SessionView = {
  member: { id: 'member-1', display_name: '管理员', organization_id: null, status: 'active', role_ids: [], version: 1 },
  tenant_code: 'acme',
  permissions: [],
  menus: [],
  expires_at: 'later',
  access_mode: 'normal',
  authz_version: 1,
}

const challenge: ChallengeView = { challenge_kind: 'mfa', challenge_id: 'challenge-1', enrollment_challenge_id: null, expires_at: 'later' }

async function submitCredentials(wrapper: VueWrapper) {
  await wrapper.find('#tenant-code').setValue('acme')
  await wrapper.find('#username').setValue('owner@example.com')
  await wrapper.find('#current-password').setValue('secret')
  await wrapper.find('form').trigger('submit')
  await flushPromises()
}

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

describe('LoginView login outcome branches', () => {
  it('enters the workspace when the tenant session is returned', async () => {
    vi.spyOn(api, 'loginTenant').mockResolvedValue({ data: session, trace_id: 'trace-login' })
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)

    expect(push).toHaveBeenCalledWith('/')
    expect(appRouter.currentRoute.value.path).toBe('/')
    expect(wrapper.text()).not.toContain('需要 MFA 验证')
  })

  it('keeps the challenge id and submits it with the authenticator code', async () => {
    vi.spyOn(api, 'loginTenant').mockResolvedValue({ data: challenge, trace_id: 'trace-login' })
    const verify = vi.spyOn(api, 'verifyTenantMfa').mockResolvedValue({ data: session, trace_id: 'trace-mfa' })
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)

    expect(wrapper.text()).toContain('需要 MFA 验证')
    const mfaInput = wrapper.find('#mfa-code')
    expect(mfaInput.exists()).toBe(true)
    await mfaInput.setValue('123456')
    const verifyButton = wrapper.findAll('button').find(button => button.text().includes('验证并登录'))
    expect(verifyButton).toBeTruthy()
    await verifyButton!.trigger('click')
    await flushPromises()

    expect(verify).toHaveBeenCalledWith({ challenge_id: 'challenge-1', code: '123456' })
    expect(push).toHaveBeenCalledWith('/')
  })

  it('asks for MFA enrollment when the challenge carries no challenge id', async () => {
    vi.spyOn(api, 'loginTenant').mockResolvedValue({
      data: { challenge_kind: 'mfa', challenge_id: null, enrollment_challenge_id: 'enroll-1', expires_at: 'later' },
      trace_id: 'trace-login',
    })
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)

    expect(wrapper.text()).toContain('需要先完成 MFA 绑定，请继续完成账号初始化。')
    expect(wrapper.find('#mfa-code').exists()).toBe(false)
    expect(push).not.toHaveBeenCalled()
  })

  it('shows the ApiError message instead of a generic login failure', async () => {
    vi.spyOn(api, 'loginTenant').mockRejectedValue(new ApiError('AUTH_INVALID', '账号或密码不正确', 401))
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)

    expect(wrapper.text()).toContain('账号或密码不正确')
    expect(wrapper.text()).not.toContain('登录失败，请稍后重试。')
    expect(push).not.toHaveBeenCalled()
  })

  it('falls back to a generic login failure for a non-ApiError throw', async () => {
    vi.spyOn(api, 'loginTenant').mockRejectedValue(new Error('boom'))
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)

    expect(wrapper.text()).toContain('登录失败，请稍后重试。')
    expect(wrapper.text()).not.toContain('boom')
    expect(push).not.toHaveBeenCalled()
  })

  it('falls back to a generic MFA failure and stays on the login page', async () => {
    vi.spyOn(api, 'loginTenant').mockResolvedValue({ data: challenge, trace_id: 'trace-login' })
    vi.spyOn(api, 'verifyTenantMfa').mockRejectedValue(new Error('boom'))
    const appRouter = router()
    const push = vi.spyOn(appRouter, 'push')
    const wrapper = mount(LoginView, { global: { plugins: [appRouter] } })

    await submitCredentials(wrapper)
    await wrapper.find('#mfa-code').setValue('123456')
    const verifyButton = wrapper.findAll('button').find(button => button.text().includes('验证并登录'))
    await verifyButton!.trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('MFA 验证失败，请稍后重试。')
    expect(push).not.toHaveBeenCalled()
  })
})
