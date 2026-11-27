import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { ApiError, api } from '@wa/api-client'
import ForgotPasswordView from '../src/features/auth/views/ForgotPasswordView.vue'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ForgotPasswordView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      stubs: { RouterLink: { template: '<a><slot /></a>' } },
    },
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
    item.textContent?.includes('发送重置邮件'),
  ) as HTMLButtonElement
}

let requestSpy: MockInstance<typeof api.requestPasswordReset>

beforeEach(() => {
  requestSpy = vi.spyOn(api, 'requestPasswordReset').mockResolvedValue({
    trace_id: 'trace-reset',
  } as never)
})

afterEach(() => {
  requestSpy.mockRestore()
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('ForgotPasswordView request flow', () => {
  it('sends trimmed tenant code and email, then shows the neutral queued-mail copy', async () => {
    render()
    await flushPromises()

    setInput(input('reset-tenant'), '  acme  ')
    setInput(input('reset-email'), '  owner@example.test  ')
    submitButton().click()
    await flushPromises()

    expect(requestSpy).toHaveBeenCalledWith({
      tenant_code: 'acme',
      email: 'owner@example.test',
    })
    expect(document.body.textContent).toContain('如果账号有效，重置邮件已进入投递队列')
    // 成功后表单收起，不能回到可重复提交状态
    expect(document.body.querySelector('#reset-email')).toBeNull()
  })

  it('keeps the answer neutral so a submitted request never reveals whether the account exists', async () => {
    render()
    await flushPromises()

    setInput(input('reset-tenant'), 'acme')
    setInput(input('reset-email'), 'nobody@example.test')
    submitButton().click()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('如果账号有效')
    expect(text).toContain('系统不会透露账号是否存在')
    // 不得出现任何「不存在 / 未注册 / 找不到」之类可枚举账号的措辞
    expect(text).not.toMatch(/不存在|未注册|找不到该账号/)
  })

  it('surfaces the API error message and keeps the form editable for a retry', async () => {
    requestSpy.mockRejectedValueOnce(new ApiError('RATE_LIMITED', '请求过于频繁，请稍后再试', 429))

    render()
    await flushPromises()

    setInput(input('reset-tenant'), 'acme')
    setInput(input('reset-email'), 'owner@example.test')
    submitButton().click()
    await flushPromises()

    expect(document.body.textContent).toContain('请求过于频繁，请稍后再试')
    expect(document.body.querySelector('#reset-email')).not.toBeNull()
    expect(submitButton().disabled).toBe(false)
  })

  it('falls back to a neutral retry message for a non-API failure', async () => {
    requestSpy.mockRejectedValueOnce(new TypeError('网络失败'))

    const wrapper = render()
    await flushPromises()

    setInput(input('reset-tenant'), 'acme')
    setInput(input('reset-email'), 'owner@example.test')
    submitButton().click()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('请求失败，请稍后重试。')
    expect(text).not.toContain('网络失败')
    expect(document.body.querySelector('#reset-email')).not.toBeNull()
  })

  it('keeps the submit button loading while the request is in flight, then clears it', async () => {
    let rejectRequest!: (reason: unknown) => void
    requestSpy.mockImplementationOnce(
      () => new Promise((_resolve, reject) => { rejectRequest = reject }) as never,
    )

    const wrapper = render()
    await flushPromises()

    setInput(input('reset-tenant'), 'acme')
    setInput(input('reset-email'), 'owner@example.test')
    submitButton().click()
    await flushPromises()

    expect(submitButton().classList.contains('is-loading')).toBe(true)
    expect(submitButton().disabled).toBe(true)
    expect(wrapper.text()).not.toContain('如果账号有效')

    rejectRequest(new TypeError('network down'))
    await flushPromises()

    expect(submitButton().classList.contains('is-loading')).toBe(false)
    expect(submitButton().disabled).toBe(false)
  })
})
