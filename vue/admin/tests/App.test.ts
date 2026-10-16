import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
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
})
