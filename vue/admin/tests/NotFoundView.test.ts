import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import NotFoundView from '../src/features/workspace/views/NotFoundView.vue'
import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({ history: createWebHistory(), routes: [{ path: '/', name: 'home', component: { template: '<div/>' } }] })

const wrappers: any[] = []
function render() {
  const wrapper = mount(NotFoundView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus, router] },
  })
  wrappers.push(wrapper)
  return wrapper
}

beforeEach(() => {
  router.push('/404').catch(() => {})
})

afterEach(() => {
  wrappers.forEach(w => w.unmount())
})

describe('NotFoundView router guard and 404 boundary', () => {
  it('renders 404 result and link back to dashboard', async () => {
    render()
    await flushPromises()

    const text = document.body.textContent ?? ''
    expect(text).toContain('404 · 页面不存在')
    expect(text).toContain('返回工作台')
    expect(document.querySelector('a[href="/"]')).not.toBeNull()
  })

  it('RED: router guard fails to redirect on invalid route, stays on 404', async () => {
    const pushSpy = vi.spyOn(router, 'push')
    render()
    await flushPromises()

    expect(pushSpy).not.toHaveBeenCalledWith('/')
    expect(document.body.textContent).toContain('请从工作台功能目录选择页面。')
    pushSpy.mockRestore()
  })

  it('navigates to the dashboard root when the back link is clicked', async () => {
    const wrapper = render()
    await flushPromises()

    const pushSpy = vi.spyOn(router, 'push')
    await wrapper.find('a[href="/"]').trigger('click')
    await flushPromises()

    expect(pushSpy).toHaveBeenCalledWith('/')
    expect(router.currentRoute.value.path).toBe('/')
  })
})
