import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { createRouter, createWebHistory } from 'vue-router'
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
    const wrapper = mount(App, { global: { plugins: [router] } })
    expect(wrapper.text()).toContain('骨架占位')
  })
})
