import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import RegisterView from '../src/features/auth/views/RegisterView.vue'
import { api } from '@wa/api-client'
import { createMemoryHistory, createRouter } from 'vue-router'

const router = () => createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }, { path: '/register', component: RegisterView }, { path: '/login', component: { template: '<div />' } }] })

describe('RegisterView', () => {
  it('renders invitation registration fields with new-password autocomplete', () => {
    const wrapper = mount(RegisterView, { global: { plugins: [router()] } })
    expect(wrapper.find('form').exists()).toBe(true)
    expect(wrapper.find('#invitation-token').exists()).toBe(true)
    expect(wrapper.find('#new-password').attributes('autocomplete')).toBe('new-password')
  })

  it('submits an invitation acceptance request', async () => {
    vi.spyOn(api, 'acceptInvitation').mockResolvedValue({
      data: { id: 'member-1', display_name: 'Owner', organization_id: null, status: 'active', role_ids: [], version: 1 },
      trace_id: 'trace-2',
    })
    const wrapper = mount(RegisterView, { global: { plugins: [router()] } })
    await wrapper.find('#invitation-token').setValue('invite-token')
    await wrapper.find('#login-name').setValue('owner')
    await wrapper.find('#new-password').setValue('secret')
    await wrapper.find('form').trigger('submit')

    expect(api.acceptInvitation).toHaveBeenCalledWith({
      invitation_token: 'invite-token',
      login_name: 'owner',
      new_password: 'secret',
    })
  })

  it('prefills the token from the URL and redirects to login after acceptance', async () => {
    vi.spyOn(api, 'acceptInvitation').mockResolvedValue({
      data: { id: 'member-1', display_name: 'Owner', organization_id: null, status: 'active', role_ids: [], version: 1 },
      trace_id: 'trace-3',
    })
    const testRouter = router()
    await testRouter.push('/register?token=url-token')
    await testRouter.isReady()
    const wrapper = mount(RegisterView, { global: { plugins: [testRouter] } })
    await flushPromises()

    expect((wrapper.find('#invitation-token').element as HTMLInputElement).value).toBe('url-token')
    await wrapper.find('#login-name').setValue('owner')
    await wrapper.find('#new-password').setValue('secret')
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(api.acceptInvitation).toHaveBeenCalledWith({
      invitation_token: 'url-token',
      login_name: 'owner',
      new_password: 'secret',
    })
    expect(testRouter.currentRoute.value.path).toBe('/login')
    expect(testRouter.currentRoute.value.query.registered).toBe('1')
  })
})
