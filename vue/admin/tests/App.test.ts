import { describe, expect, it } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createRouter, createWebHistory } from 'vue-router'
import ElementPlus from 'element-plus'
import App from '../src/App.vue'
import LayoutView from '../src/app/layout/LayoutView.vue'

describe('App shell', () => {
  it('renders router view content', async () => {
    const router = createRouter({
      history: createWebHistory(),
      routes: [{ path: '/', component: LayoutView }],
    })
    await router.push('/')
    await router.isReady()
    const wrapper = mount(App, { global: { plugins: [router, ElementPlus] } })
    expect(wrapper.text()).toContain('工作台概览')
  }, 15_000)

  it('labels support routes as connected and demo routes as local demos', async () => {
    const router = createRouter({ history: createWebHistory(), routes: [{ path: '/:pathMatch(.*)*', component: LayoutView }] })
    await router.push('/support-access')
    await router.isReady()
    const wrapper = mount(LayoutView, { global: { plugins: [router, ElementPlus] } })
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    expect(wrapper.find('.workspace-banner').text()).not.toContain('后端接口与调度待接入')
    await router.push('/products')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/connections')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/provider-configs')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/conversations')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/contacts')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/consents')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/contact-imports')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    await router.push('/platform-jobs')
    expect(wrapper.find('.workspace-banner').text()).toContain('当前页面已接入后端 API')
    wrapper.unmount()
  }, 15_000)

  it('swaps the rendered route content when the router navigates', async () => {
    const router = createRouter({
      history: createWebHistory(),
      routes: [
        { path: '/', component: { template: '<div>首页内容</div>' } },
        { path: '/second', component: { template: '<div>第二个页面</div>' } },
      ],
    })
    await router.push('/')
    await router.isReady()
    const wrapper = mount(App, { global: { plugins: [router, ElementPlus] } })
    expect(wrapper.text()).toContain('首页内容')
    expect(wrapper.text()).not.toContain('第二个页面')

    await router.push('/second')
    await flushPromises()

    expect(wrapper.text()).toContain('第二个页面')
    expect(wrapper.text()).not.toContain('首页内容')
    wrapper.unmount()
  }, 15_000)
})
