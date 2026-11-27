import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createMemoryHistory, createRouter } from 'vue-router'
import LayoutView from '../src/app/layout/LayoutView.vue'
import { authStore } from '../src/features/auth/authStore'
import { demo } from '../src/features/workspace/demo'

const wrappers: ReturnType<typeof mount>[] = []

async function renderAt(path = '/') {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div>home</div>' } },
      { path: '/products', component: { template: '<div>products</div>' } },
      { path: '/translations', component: { template: '<div>translations</div>' } },
      { path: '/login', component: { template: '<div>login</div>' } },
      { path: '/:pathMatch(.*)*', component: { template: '<div>fallback</div>' } },
    ],
  })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(LayoutView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus, router] },
  })
  wrappers.push(wrapper)
  await flushPromises()
  return { wrapper, router }
}

function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label="搜索菜单"]') as HTMLInputElement
}

beforeEach(() => {
  vi.restoreAllMocks()
  vi.spyOn(authStore, 'logout').mockResolvedValue(undefined as never)
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('LayoutView navigation shell', () => {
  it('renders grouped navigation, the current breadcrumb title and the connected-page notice', async () => {
    const { wrapper } = await renderAt('/products')

    expect(wrapper.text()).toContain('工作空间')
    expect(wrapper.text()).toContain('功能目录')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    expect(wrapper.findAll('.route-tabs a').length).toBeGreaterThan(0)
    expect(wrapper.find('.route-tabs').text()).toContain('功能目录')
  })

  it('filters the menu by search text and shows the empty hint when nothing matches', async () => {
    const { wrapper } = await renderAt('/')

    const input = searchInput()
    input.value = '翻译'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(wrapper.text()).toContain('翻译任务')
    expect(wrapper.text()).toContain('客户运营')

    input.value = '没有这个菜单'
    input.dispatchEvent(new Event('input'))
    await flushPromises()
    expect(wrapper.text()).toContain('没有匹配菜单')
  })

  it('collapses and expands the sidebar', async () => {
    const { wrapper } = await renderAt('/')
    const toggle = wrapper.find('[aria-label="折叠侧栏"]')

    await toggle.trigger('click')
    await flushPromises()
    expect(wrapper.find('.page-sidebar').classes()).toContain('is-collapsed')
    expect(wrapper.find('.page-main').classes()).toContain('is-expanded')

    await toggle.trigger('click')
    await flushPromises()
    expect(wrapper.find('.page-sidebar').classes()).not.toContain('is-collapsed')
  })

  it('opens a tab for a visited route and closes the active tab back to the previous one', async () => {
    const { wrapper, router } = await renderAt('/')
    await router.push('/products')
    await flushPromises()
    expect(wrapper.find('.route-tabs').text()).toContain('功能目录')

    const close = wrapper.find('[aria-label="关闭功能目录"]')
    expect(close.exists()).toBe(true)
    await close.trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/')
    expect(wrapper.find('.route-tabs').text()).not.toContain('功能目录')
  })

  it('shows the demo-only notice and falls back on an unknown page', async () => {
    const { wrapper, router } = await renderAt('/translations')
    expect(wrapper.find('.workspace-banner').text()).toContain('本页为本地演示')

    await router.push('/does-not-exist')
    await flushPromises()
    expect(wrapper.find('.workspace-banner').text()).toContain('工作空间包含已接入 API')
    expect(wrapper.find('.workspace-banner').text()).toContain('请查看各页面接入状态')
  })

  it('resets local demos from the user menu and logs out on exit', async () => {
    const { wrapper, router } = await renderAt('/')
    const reset = vi.spyOn(demo, 'reset')
    const dropdown = wrapper.findComponent({ name: 'ElDropdown' })

    dropdown.vm.$emit('command', 'reset')
    await flushPromises()
    expect(reset).toHaveBeenCalled()
    expect(authStore.logout).not.toHaveBeenCalled()

    dropdown.vm.$emit('command', 'exit')
    await flushPromises()
    expect(authStore.logout).toHaveBeenCalled()
    expect(router.currentRoute.value.path).toBe('/login')
  })
})
