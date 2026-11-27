import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import PublicationsView from '../src/features/workspace/views/PublicationsView.vue'
import { pagePublishingDemo } from '../src/features/workspace/pagePublishingDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(PublicationsView, {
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
function slotFacts(): string {
  return document.body.querySelector('.slot-facts')?.textContent ?? ''
}
function currentPublication() {
  return pagePublishingDemo.publications.find(
    item => item.id === pagePublishingDemo.slot.currentPublicationId,
  )!
}

beforeEach(() => {
  pagePublishingDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('PublicationsView publish', () => {
  it('publishes an immutable snapshot and moves the slot pointer', async () => {
    render()
    await flushPromises()

    expect(pagePublishingDemo.publications).toHaveLength(3)
    expect(pagePublishingDemo.slot.version).toBe(3)

    bodyButton('发布新版本')?.click()
    await flushPromises()
    bodyButton('确认发布本地版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已创建本地发布记录')
    expect(pagePublishingDemo.publications).toHaveLength(4)
    expect(pagePublishingDemo.slot.version).toBe(4)
    expect(currentPublication()).toMatchObject({
      configId: 'config-support',
      snapshotVersion: 2,
      status: 'published',
    })
    expect(slotFacts()).toContain('v4')
    expect(slotFacts()).toContain('v2')
    expect(document.body.textContent).toContain('当前指针')
  })

  it('rejects a stale slot expectation after another session publishes', async () => {
    render()
    await flushPromises()

    // 打开对话框时捕获 v3；随后另一会话先发布一次，把位置推到 v4
    bodyButton('发布新版本')?.click()
    await flushPromises()
    pagePublishingDemo.publish({
      configId: 'config-support',
      expectedConfigVersion: 2,
      expectedSlotVersion: 3,
    })

    bodyButton('确认发布本地版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('发布位置版本已变化，请刷新后重试')
    // 冲突不落库：只有另一会话那一条新记录
    expect(pagePublishingDemo.publications).toHaveLength(4)
    expect(pagePublishingDemo.slot.version).toBe(4)
  })
})

describe('PublicationsView disable and enable', () => {
  it('disables then re-enables the current publication with version bumps', async () => {
    render()
    await flushPromises()

    bodyButton('停用')?.click()
    await flushPromises()
    bodyButton('确认停用')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已停用本地发布')
    expect(currentPublication().status).toBe('disabled')
    expect(pagePublishingDemo.slot.version).toBe(4)
    expect(slotFacts()).toContain('已停用')

    bodyButton('重新启用')?.click()
    await flushPromises()
    bodyButton('确认重新启用')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已重新启用本地发布')
    expect(currentPublication().status).toBe('published')
    expect(pagePublishingDemo.slot.version).toBe(5)
  })
})

describe('PublicationsView share', () => {
  it('shows the unresolved share entry without creating a publication', async () => {
    render()
    await flushPromises()

    const before = pagePublishingDemo.publications.length
    const versionBefore = pagePublishingDemo.slot.version

    bodyButton('分享')?.click()
    await flushPromises()
    bodyButton('检查分享入口')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('分享信息等待后端生成')
    expect(document.body.textContent).toContain('等待 API13 返回公开地址')
    expect(document.body.textContent).toContain('等待后端生成')
    // 分享是只读检查：不改发布记录、不推进位置版本
    expect(pagePublishingDemo.publications).toHaveLength(before)
    expect(pagePublishingDemo.slot.version).toBe(versionBefore)
  })
})
