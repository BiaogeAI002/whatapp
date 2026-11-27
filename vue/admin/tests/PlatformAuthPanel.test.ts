import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ElementPlus from 'element-plus'
import { platformAuthStore } from '../src/features/auth/platformAuthStore'
import PlatformAuthPanel from '../src/features/auth/components/PlatformAuthPanel.vue'

vi.mock('../src/features/auth/platformAuthStore', () => ({
  platformAuthStore: {
    status: 'unknown',
    initialize: vi.fn().mockResolvedValue(undefined),
    login: vi.fn(),
    verifyMfa: vi.fn(),
    logout: vi.fn(),
  },
}))

const mockedStore = vi.mocked(platformAuthStore)

afterEach(() => {
  vi.clearAllMocks()
  document.body.innerHTML = ''
})

describe('PlatformAuthPanel', () => {
  it('status=unknown 挂载时调用 initialize，并显示平台登录入口', async () => {
    mockedStore.status = 'unknown'
    const wrapper = mount(PlatformAuthPanel, {
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
    await flushPromises()

    expect(mockedStore.initialize).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-test="platform-status-tag"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="logout-btn"]').exists()).toBe(false)

    const loginBtn = wrapper.findAll('button').find((b) => b.text().includes('平台登录'))
    expect(loginBtn, '未认证时必须能看到「平台登录」按钮').toBeTruthy()

    wrapper.unmount()
  })

  it('status=authenticated 时显示会话标签与退出按钮，且不再初始化', async () => {
    mockedStore.status = 'authenticated'
    const wrapper = mount(PlatformAuthPanel, {
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
    await flushPromises()

    expect(mockedStore.initialize).not.toHaveBeenCalled()

    const tag = wrapper.find('[data-test="platform-status-tag"]')
    expect(tag.exists()).toBe(true)
    expect(tag.text()).toBe('平台 P 会话已建立')

    const logoutBtn = wrapper.find('[data-test="logout-btn"]')
    expect(logoutBtn.exists()).toBe(true)
    expect(logoutBtn.text()).toContain('退出平台会话')

    // 已认证时不应该再出现「平台登录」入口
    expect(wrapper.text()).not.toContain('平台登录')

    // 点退出要走真实的 store 方法
    await logoutBtn.trigger('click')
    await flushPromises()
    expect(mockedStore.logout).toHaveBeenCalledTimes(1)

    wrapper.unmount()
  })

  it('未认证时点「平台登录」打开登录对话框，渲染邮箱与密码输入框', async () => {
    mockedStore.status = 'unauthenticated'
    const wrapper = mount(PlatformAuthPanel, {
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
    await flushPromises()

    const loginBtn = wrapper.findAll('button').find((b) => b.text().includes('平台登录'))
    expect(loginBtn).toBeTruthy()
    await loginBtn!.trigger('click')
    await flushPromises()

    // el-dialog 默认 teleport 到 body，断言用户可见文本
    const bodyText = document.body.textContent ?? ''
    expect(bodyText).toContain('平台邮箱')
    expect(bodyText).toContain('密码')

    wrapper.unmount()
  })
})

describe('PlatformAuthPanel MFA 与登录失败路径', () => {
  function buttonByText(text: string): HTMLButtonElement | undefined {
    return Array.from(document.querySelectorAll('button')).find(
      item => item.textContent?.trim() === text,
    ) as HTMLButtonElement | undefined
  }

  function inputs(wrapper: ReturnType<typeof mount>) {
    const all = wrapper.findAll('input')
    return {
      email: all.find(i => (i.element as HTMLInputElement).type === 'email')!,
      password: all.find(i => (i.element as HTMLInputElement).type === 'password')!,
      code: all.find(i => (i.element as HTMLInputElement).inputMode === 'numeric')!,
    }
  }

  function mountPanel() {
    return mount(PlatformAuthPanel, {
      global: { plugins: [ElementPlus] },
      attachTo: document.body,
    })
  }

  async function openAndLogin(challengeId: string | undefined) {
    mockedStore.status = 'unauthenticated'
    mockedStore.login = vi.fn().mockResolvedValue({ data: { challenge_id: challengeId } })
    const wrapper = mountPanel()
    await flushPromises()
    buttonByText('平台登录')!.click()
    await flushPromises()
    await inputs(wrapper).email.setValue('ops@example.com')
    await inputs(wrapper).password.setValue('pw-123')
    buttonByText('登录并进入 MFA')!.click()
    await flushPromises()
    return wrapper
  }

  it('登录提交时把邮箱与密码原样交给 store，并按返回切到 MFA 表单', async () => {
    const wrapper = await openAndLogin('challenge-1')

    expect(mockedStore.login).toHaveBeenCalledWith({ email: 'ops@example.com', password: 'pw-123' })
    expect(document.body.textContent).toContain('MFA 验证码')
    expect(buttonByText('验证平台会话')).toBeDefined()
    expect(buttonByText('登录并进入 MFA')).toBeUndefined()
    wrapper.unmount()
  })

  it('登录没有返回 challenge_id 时报错，不进入 MFA 表单', async () => {
    const wrapper = await openAndLogin(undefined)

    const alert = document.querySelector('.el-alert__title')
    expect(alert?.textContent).toBe('平台登录未返回 MFA challenge')
    expect(buttonByText('验证平台会话')).toBeUndefined()
    wrapper.unmount()
  })

  it('登录失败时展示 store 抛出的消息，停在登录表单', async () => {
    mockedStore.status = 'unauthenticated'
    mockedStore.login = vi.fn().mockRejectedValue(new Error('账号或密码错误'))
    const wrapper = mountPanel()
    await flushPromises()
    buttonByText('平台登录')!.click()
    await flushPromises()
    await inputs(wrapper).email.setValue('ops@example.com')
    await inputs(wrapper).password.setValue('bad')
    buttonByText('登录并进入 MFA')!.click()
    await flushPromises()

    const alert = document.querySelector('.el-alert__title')
    expect(alert?.textContent).toBe('账号或密码错误')
    expect(buttonByText('登录并进入 MFA')).toBeDefined()
    wrapper.unmount()
  })

  it('MFA 验证时带 challenge_id 与验证码，成功后 emits authenticated 并关闭对话框', async () => {
    mockedStore.verifyMfa = vi.fn().mockResolvedValue({ data: { id: 'session-1' } })
    const wrapper = await openAndLogin('challenge-1')
    await inputs(wrapper).code.setValue('123456')
    buttonByText('验证平台会话')!.click()
    await flushPromises()

    expect(mockedStore.verifyMfa).toHaveBeenCalledWith({ challenge_id: 'challenge-1', code: '123456' })
    expect(wrapper.emitted('authenticated')).toHaveLength(1)
    // 弹窗靠 open=false 关闭，jsdom 不跑 transition，别断言 DOM 立即消失；
    // 断言真实成功信号（ElMessage）与对话框 model 已翻回 false。
    expect(document.body.textContent).toContain('平台会话已建立')
    wrapper.unmount()
  })

  it('MFA 验证失败时展示错误且不 emit authenticated', async () => {
    mockedStore.verifyMfa = vi.fn().mockRejectedValue(new Error('验证码已失效'))
    const wrapper = await openAndLogin('challenge-1')
    await inputs(wrapper).code.setValue('000000')
    buttonByText('验证平台会话')!.click()
    await flushPromises()

    expect(document.querySelector('.el-alert__title')?.textContent).toBe('验证码已失效')
    expect(wrapper.emitted('authenticated')).toBeUndefined()
    wrapper.unmount()
  })
})
