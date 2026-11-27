import { afterEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import PublicView from '../src/features/workspace/views/PublicView.vue'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(PublicView, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] },
  })
  wrappers.push(wrapper)
  return wrapper
}
function messagesCount() {
  return document.querySelectorAll('.preview-message').length
}
async function switchToContact() {
  const button = Array.from(document.querySelectorAll('button')).find(b =>
    b.textContent?.includes('联系团队'),
  ) as HTMLButtonElement
  button.click()
  await flushPromises()
}

afterEach(() => {
  wrappers.splice(0).forEach(w => w.unmount())
})

describe('PublicView local preview and inquiry chain', () => {
  it('switches tabs and renders static content without real backend', async () => {
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('公开站点预览')
    expect(document.body.textContent).toContain('让客户更容易找到你')
    expect(document.body.textContent).not.toContain('本地咨询演示')
    expect(messagesCount()).toBe(0)

    await switchToContact()

    expect(document.body.textContent).toContain('本地咨询演示')
    expect(document.body.textContent).not.toContain('让客户更容易找到你')
    expect(messagesCount()).toBe(0)
  })

  it('adds local inquiry to message list on send (data chain)', async () => {
    const wrapper = render()
    await flushPromises()
    await switchToContact()

    await wrapper.find('textarea').setValue('测试咨询内容')

    const button = Array.from(document.querySelectorAll('button')).find(b => b.textContent?.includes('添加本地咨询')) as HTMLButtonElement
    button.click()
    await flushPromises()

    expect(messagesCount()).toBe(1)
    expect(document.body.textContent).toContain('测试咨询内容')
    // PublicView 不 import @wa/api-client、无 console/fetch（grep 0 处），
    // 原 `expect(console.log spy).not.toHaveBeenCalled()` 恒真，已删。
  })

  it('keeps the send button disabled for a whitespace inquiry (UI guard)', async () => {
    const wrapper = render()
    await flushPromises()
    await switchToContact()

    await wrapper.find('textarea').setValue('   ')

    const button = Array.from(document.querySelectorAll('button')).find(b => b.textContent?.includes('添加本地咨询')) as HTMLButtonElement
    expect(button.disabled).toBe(true)

    button.click()
    await flushPromises()

    expect(messagesCount()).toBe(0)
    // send() 内层的 `if (inquiry.trim())` 只在 UI 守卫被绕过时可达；
    // 本用例守的是 `:disabled` 绑定，内层守卫属防御性冗余。
  })
})
