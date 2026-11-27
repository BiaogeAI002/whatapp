import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { api } from '@wa/api-client'
import AuthPlaceholderView from '../src/features/workspace/views/AuthPlaceholderView.vue'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(AuthPlaceholderView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function tab(label: string): HTMLElement {
  return Array.from(document.body.querySelectorAll('.el-tabs__item')).find(item =>
    item.textContent?.includes(label),
  ) as HTMLElement
}
const PLACEHOLDER = '这是前端流程占位，未调用认证/改密接口，请勿输入真实秘密。'

let requestSpy: MockInstance<typeof api.requestPasswordReset>
let confirmSpy: MockInstance<typeof api.confirmPasswordReset>

beforeEach(() => {
  requestSpy = vi.spyOn(api, 'requestPasswordReset').mockResolvedValue({ trace_id: 'x' } as never)
  confirmSpy = vi.spyOn(api, 'confirmPasswordReset').mockResolvedValue({ trace_id: 'y' } as never)
})

afterEach(() => {
  requestSpy.mockRestore()
  confirmSpy.mockRestore()
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('AuthPlaceholderView demo boundary', () => {
  it('shows the profile tab as read-only demo data and never calls the reset APIs', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('账号与安全')
    expect(text).toContain('仅前端演示视角')
    // 个人资料字段是 disabled 的演示值：值在 input.value 里，不在文本节点里
    const inputs = Array.from(document.body.querySelectorAll('.settings-form input')) as HTMLInputElement[]
    expect(inputs.length).toBeGreaterThanOrEqual(2)
    expect(inputs.map(item => item.value)).toEqual(
      expect.arrayContaining(['前端演示用户', 'demo@example.test']),
    )
    expect(inputs.every(item => item.disabled)).toBe(true)
    expect(requestSpy).not.toHaveBeenCalled()
    expect(confirmSpy).not.toHaveBeenCalled()
  })

  it('keeps the MFA tab a placeholder: steps and empty state, no real binding call', async () => {
    render()
    await flushPromises()

    tab('MFA绑定').click()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('获取挑战')
    expect(text).toContain('扫描认证器')
    expect(text).toContain('确认验证码')
    expect(text).toContain('真实二维码和密钥只能由绑定接口一次性返回')

    bodyButton('检查确认入口')?.click()
    await flushPromises()
    expect(document.body.textContent).toContain(PLACEHOLDER)
    expect(requestSpy).not.toHaveBeenCalled()
    expect(confirmSpy).not.toHaveBeenCalled()
  })

  // 两个入口各一条独立用例：各自重新挂载，避免「第一次的占位提示 + 零调用」替第二次作证
  it.each(['请求重置入口', '确认改密入口'])(
    'states that the password tab entry %s is a placeholder, not the real reset flow',
    async (label: string) => {
      const wrapper = render()
      await flushPromises()

      tab('密码重置').click()
      await flushPromises()

      const placeholderInput = document.body.querySelector(
        '.settings-form input[placeholder="仅演示，不输入真实令牌"]',
      )
      expect(placeholderInput).not.toBeNull()
      expect((placeholderInput as HTMLInputElement).disabled).toBe(false)

      // 点击前必须没有任何占位提示：否则「点击后仍有提示」可能只是旧提示没消失
      expect(wrapper.text()).not.toContain(PLACEHOLDER)

      const entry = bodyButton(label)
      expect(entry).toBeDefined()
      expect(entry!.disabled).toBe(false)
      entry!.click()
      await flushPromises()

      // 本次点击新增且只新增一条占位提示
      const hints = Array.from(document.body.querySelectorAll('.el-message')).filter(node =>
        node.textContent?.includes(PLACEHOLDER),
      )
      expect(hints).toHaveLength(1)
      expect(requestSpy).not.toHaveBeenCalled()
      expect(confirmSpy).not.toHaveBeenCalled()
    },
  )

  it('keeps login channels disabled instead of implying they are enabled', async () => {
    render()
    await flushPromises()

    tab('登录渠道').click()
    await flushPromises()

    expect(document.body.textContent).toContain('尚未启用')
    expect(bodyButton('短信登录')?.disabled).toBe(true)
    expect(bodyButton('OAuth')?.disabled).toBe(true)
  })

  it('binds the demo inputs in the MFA and password tabs without calling the reset APIs', async () => {
    render()
    await flushPromises()

    tab('MFA绑定').click()
    await flushPromises()
    const code = Array.from(
      document.body.querySelectorAll('.settings-form input'),
    ).find(item => !(item as HTMLInputElement).disabled) as HTMLInputElement
    code.value = '123456'
    code.dispatchEvent(new Event('input'))
    await flushPromises()

    expect(code.value).toBe('123456')
    expect(requestSpy).not.toHaveBeenCalled()
    expect(confirmSpy).not.toHaveBeenCalled()

    tab('密码重置').click()
    await flushPromises()
    const token = document.body.querySelector(
      '.settings-form input[placeholder="仅演示，不输入真实令牌"]',
    ) as HTMLInputElement
    // 两个 tab 共用同一个演示值 ref：切过来能读到刚才输入的内容
    expect(token.value).toBe('123456')
    token.value = 'demo-token'
    token.dispatchEvent(new Event('input'))
    await flushPromises()

    expect(token.value).toBe('demo-token')
    // 输入本身不被当成真实请求：两个重置 API 仍零调用
    expect(requestSpy).not.toHaveBeenCalled()
    expect(confirmSpy).not.toHaveBeenCalled()
  })
})
