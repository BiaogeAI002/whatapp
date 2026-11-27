import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'

const router = vi.hoisted(() => ({ push: vi.fn(async () => {}) }))
const route = vi.hoisted(() => ({ query: { token: 'tok-abc' } as Record<string, unknown> }))

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => router,
  RouterLink: { template: '<a><slot /></a>' },
}))

import ResetPasswordView from '../src/features/auth/views/ResetPasswordView.vue'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ResetPasswordView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function input(id: string): HTMLInputElement {
  return document.body.querySelector(`#${id}`) as HTMLInputElement
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function submitButton(): HTMLButtonElement {
  return Array.from(document.body.querySelectorAll('button')).find(item =>
    item.textContent?.includes('更新密码'),
  ) as HTMLButtonElement
}

let confirmSpy: MockInstance<typeof api.confirmPasswordReset>

beforeEach(() => {
  route.query = { token: 'tok-abc' }
  router.push.mockClear()
  confirmSpy = vi.spyOn(api, 'confirmPasswordReset').mockResolvedValue({
    trace_id: 'trace-confirm',
  } as never)
})

afterEach(() => {
  confirmSpy.mockRestore()
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('ResetPasswordView token binding', () => {
  it('prefills the token from the query string and trims it before submitting', async () => {
    render()
    await flushPromises()

    expect(input('reset-token').value).toBe('tok-abc')

    setInput(input('reset-token'), '  tok-abc  ')
    setInput(input('reset-new-password'), 'new-secret-1')
    submitButton().click()
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalledWith({
      token: 'tok-abc',
      new_password: 'new-secret-1',
    })
    // 成功后跳到登录页并带上重置完成标记
    expect(router.push).toHaveBeenCalledWith({ path: '/login', query: { reset: '1' } })
  })

  it('passes the password through untouched, including spaces a password may contain', async () => {
    render()
    await flushPromises()

    setInput(input('reset-new-password'), ' pass word ')
    submitButton().click()
    await flushPromises()

    expect(confirmSpy).toHaveBeenCalledWith({ token: 'tok-abc', new_password: ' pass word ' })
  })

  it('shows the API error, keeps the form and never navigates on failure', async () => {
    confirmSpy.mockRejectedValueOnce(new ApiError('TOKEN_EXPIRED', '重置令牌已失效，请重新申请', 410))

    render()
    await flushPromises()

    setInput(input('reset-new-password'), 'new-secret-1')
    submitButton().click()
    await flushPromises()

    expect(document.body.textContent).toContain('重置令牌已失效，请重新申请')
    expect(router.push).not.toHaveBeenCalled()
    expect(document.body.querySelector('#reset-new-password')).not.toBeNull()
    expect(submitButton().disabled).toBe(false)
  })
})
