import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import ElementPlus from 'element-plus'

vi.mock('vue-router', async () => {
  const { route } = await import('./helpers/reactiveRoute')
  return { useRoute: () => route }
})

import ResourceView from '../src/features/workspace/views/ResourceView.vue'
import { route } from './helpers/reactiveRoute'
import { demo, perspective } from '../src/features/workspace/demo'

const wrappers: VueWrapper[] = []
function render() {
  const wrapper = mount(ResourceView, {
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
function rowButton(text: string, button: string) {
  const row = Array.from(document.body.querySelectorAll('.el-table__body tr')).find(item =>
    item.textContent?.includes(text),
  ) as HTMLTableRowElement | undefined
  return Array.from(row?.querySelectorAll('button') ?? []).find(
    item => item.textContent?.trim() === button,
  ) as HTMLButtonElement | undefined
}
function searchInput(): HTMLInputElement {
  return document.body.querySelector('input[aria-label^="搜索"]') as HTMLInputElement
}
function dialogInputs(): HTMLInputElement[] {
  return Array.from(document.body.querySelectorAll('.el-dialog input')) as HTMLInputElement[]
}
function setInput(element: HTMLInputElement, value: string) {
  element.value = value
  element.dispatchEvent(new Event('input'))
}
function tableRows(): string[] {
  return Array.from(document.body.querySelectorAll('.el-table__body tr')).map(
    row => row.textContent ?? '',
  )
}

beforeEach(() => {
  route.path = '/tenants'
  perspective.role = '管理员'
  demo.reset()
})

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount())
  document.querySelectorAll('.el-message').forEach(node => node.remove())
})

describe('ResourceView platform gate', () => {
  it('blocks a platform page for non-admin perspectives and shows it for admin', async () => {
    perspective.role = '客服'
    const blocked = render()
    await flushPromises()
    expect(blocked.text()).toContain('当前视角不可访问')
    expect(tableRows()).toHaveLength(0)

    perspective.role = '管理员'
    const allowed = render()
    await flushPromises()
    expect(allowed.text()).not.toContain('当前视角不可访问')
    expect(tableRows().length).toBeGreaterThan(0)
  })
})

describe('ResourceView local data table', () => {
  it('filters rows by the search box and restores them through the empty-state action', async () => {
    render()
    await flushPromises()

    expect(document.body.textContent).toContain('3 条本地示例')
    expect(tableRows()).toHaveLength(3)

    setInput(searchInput(), '演示项目 A')
    await flushPromises()
    expect(tableRows()).toHaveLength(1)
    expect(document.body.textContent).toContain('1 条本地示例')

    setInput(searchInput(), '不存在的记录 xyz')
    await flushPromises()
    expect(tableRows()).toHaveLength(0)
    expect(document.body.textContent).toContain('没有匹配记录')

    bodyButton('清除筛选')?.click()
    await flushPromises()
    expect(tableRows()).toHaveLength(3)
  })
})

describe('ResourceView draft editing', () => {
  it('saves an edited draft locally and states that nothing was submitted to the backend', async () => {
    render()
    await flushPromises()

    rowButton('演示项目 A', '编辑')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('编辑租户管理')
    setInput(dialogInputs()[0]!, '演示项目 A 改')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('已保存本地演示草稿；尚未提交后端。')
    expect(demo.rows('tenants')[0]).toMatchObject({ name: '演示项目 A 改' })
  })

  it('refuses an empty name before writing any local row', async () => {
    render()
    await flushPromises()

    rowButton('演示项目 A', '编辑')?.click()
    await flushPromises()
    setInput(dialogInputs()[0]!, '   ')
    bodyButton('保存本地草稿')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('请填写名称')
    expect(demo.rows('tenants')[0]).toMatchObject({ name: '演示项目 A' })
  })
})

describe('ResourceView guarded action entries', () => {
  it('confirms only the action entry and says the backend still has to execute it', async () => {
    render()
    await flushPromises()

    bodyButton('停用')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('该操作需要后端权限、版本和业务状态校验')

    bodyButton('确认入口')?.click()
    await flushPromises()

    expect(document.body.textContent).toContain('「停用」操作入口已确认；需要后端服务后才执行。')
  })
})
