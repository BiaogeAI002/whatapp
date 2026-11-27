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
