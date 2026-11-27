import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import TemplateMarketView from '../src/features/workspace/views/TemplateMarketView.vue'
import { pagePublishingDemo } from '../src/features/workspace/pagePublishingDemo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(TemplateMarketView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      // 产品模板用 HTML <search> 元素包筛选条；单测里 stub 掉可避免 Vue 未解析组件告警
      stubs: { search: { template: '<div><slot /></div>' } },
    },
  })
  wrappers.push(wrapper)
  return wrapper
}
function cards(): HTMLElement[] {
  return Array.from(document.body.querySelectorAll('.template-card')) as HTMLElement[]
}
function cardOf(name: string): HTMLElement {
  return cards().find(card => card.textContent?.includes(name))!
}
function cardButton(name: string, text: string): HTMLButtonElement | undefined {
  return Array.from(cardOf(name).querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function bodyButton(text: string) {
  return Array.from(document.body.querySelectorAll('button')).find(
    item => item.textContent?.trim() === text,
  ) as HTMLButtonElement | undefined
}
function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label="搜索模板"]') as HTMLInputElement
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function previewTitle(): string {
  return document.body.querySelector('#template-preview-title')?.textContent ?? ''
}

beforeEach(() => {
  pagePublishingDemo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('TemplateMarketView catalog', () => {
  it('filters by search text and restores the full catalog through the empty-state action', async () => {
    render()
    await flushPromises()

    expect(cards()).toHaveLength(4)
    expect(document.body.textContent).toContain('4 个结果')

    setInput(searchInput(), '客服')
    await flushPromises()
    expect(cards()).toHaveLength(1)
    expect(cards()[0]!.textContent).toContain('客服门户')

    setInput(searchInput(), '不存在的模板 xyz')
    await flushPromises()
    expect(cards()).toHaveLength(0)
    expect(document.body.textContent).toContain('没有符合条件的模板')

    bodyButton('清除筛选')?.click()
    await flushPromises()
    expect(cards()).toHaveLength(4)
  })
})

describe('TemplateMarketView install', () => {
  it('installs a fixed version once and keeps the already-installed state disabled', async () => {
    render()
    await flushPromises()

    expect(cardButton('轻量目录', '安装固定版本')?.disabled).toBe(false)

    cardButton('轻量目录', '安装固定版本')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已安装 轻量目录 的本地演示版本')
    expect(
      pagePublishingDemo.installs.filter(item => item.templateVersionId === 'template-catalog'),
    ).toHaveLength(1)
    expect(cardButton('轻量目录', '已安装')?.disabled).toBe(true)
    expect(cards().find(card => card.textContent?.includes('轻量目录'))?.textContent).toContain('已安装')
  })

  it('keeps a withdrawn template uninstallable', async () => {
    render()
    await flushPromises()

    const withdrawn = cardOf('旧版活动页')
    expect(withdrawn.textContent).toContain('已撤回')
    const install = Array.from(withdrawn.querySelectorAll('button')).find(
      item => item.textContent?.trim() === '安装固定版本',
    ) as HTMLButtonElement
    expect(install.disabled).toBe(true)
    // 已安装过的客服门户同样不可重复安装
    expect(cardButton('客服门户', '已安装')?.disabled).toBe(true)
  })
})

describe('TemplateMarketView preview', () => {
  it('switches the preview target without creating installs or publications', async () => {
    render()
    await flushPromises()

    const installsBefore = pagePublishingDemo.installs.length
    const publicationsBefore = pagePublishingDemo.publications.length
    const slotVersionBefore = pagePublishingDemo.slot.version
    expect(previewTitle()).toBe('客服门户')

    cardButton('品牌叙事', '预览')?.click()
    await flushPromises()

    expect(previewTitle()).toBe('品牌叙事')
    expect(pagePublishingDemo.preview).toMatchObject({ templateId: 'template-studio' })
    // 预览无副作用：不安装、不发布、不动位置版本
    expect(pagePublishingDemo.installs).toHaveLength(installsBefore)
    expect(pagePublishingDemo.publications).toHaveLength(publicationsBefore)
    expect(pagePublishingDemo.slot.version).toBe(slotVersionBefore)
    expect(document.body.textContent).toContain('不创建访客、消息或发布记录')
  })
})

describe('TemplateMarketView preview controls and filters', () => {
  it('switches the preview device and locale without installing anything', async () => {
    const wrapper = render()
    await flushPromises()
    const installsBefore = pagePublishingDemo.installs.length

    wrapper.findComponent({ name: 'ElRadioGroup' }).vm.$emit('change', 'mobile')
    await flushPromises()
    expect(pagePublishingDemo.preview.device).toBe('mobile')
    expect(document.body.querySelector('.device-frame')?.classList.contains('mobile')).toBe(true)

    wrapper.findAllComponents({ name: 'ElSelect' }).at(-1)!.vm.$emit('change', 'en-US')
    await flushPromises()
    expect(pagePublishingDemo.preview.locale).toBe('en-US')
    expect(document.body.textContent).toContain('en-US')
    expect(pagePublishingDemo.installs).toHaveLength(installsBefore)
  })

  it('falls back to the target template own device and locale when previewing it', async () => {
    const wrapper = render()
    await flushPromises()

    wrapper.findComponent({ name: 'ElRadioGroup' }).vm.$emit('change', 'mobile')
    wrapper.findAllComponents({ name: 'ElSelect' }).at(-1)!.vm.$emit('change', 'en-US')
    await flushPromises()
    expect(pagePublishingDemo.preview).toMatchObject({ device: 'mobile', locale: 'en-US' })

    cardButton('轻量目录', '预览')?.click()
    await flushPromises()

    // 轻量目录只支持 desktop + zh-CN，预览必须回退到它自己的能力范围
    expect(pagePublishingDemo.preview).toMatchObject({
      templateId: 'template-catalog',
      device: 'desktop',
      locale: 'zh-CN',
    })
    expect(document.body.querySelector('.device-frame')?.classList.contains('desktop')).toBe(true)
  })

  it('applies category, device and locale filters to the catalog', async () => {
    const wrapper = render()
    await flushPromises()
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    expect(selects.length).toBeGreaterThanOrEqual(4)

    selects[1]!.vm.$emit('update:modelValue', 'mobile')
    await flushPromises()
    expect(cards()).toHaveLength(3)

    selects[0]!.vm.$emit('update:modelValue', '客户服务')
    await flushPromises()
    expect(cards()).toHaveLength(1)
    expect(cards()[0]!.textContent).toContain('客服门户')

    bodyButton('重置')?.click()
    await flushPromises()
    expect(cards()).toHaveLength(4)

    selects[2]!.vm.$emit('update:modelValue', 'en-US')
    await flushPromises()
    expect(cards()).toHaveLength(2)
  })
})
